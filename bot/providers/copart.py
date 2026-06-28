import asyncio
import logging

import aiohttp

from bot.config import GEORGIA_COPART_YARDS
from bot.deal_analyzer import parse_vehicle_from_title
from bot.models import CarListing

logger = logging.getLogger(__name__)

SEARCH_URL = "https://www.copart.com/public/lots/search-results"
BOOTSTRAP_URL = "https://www.copart.com/lotSearchResults"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Content-Type": "application/json",
    "Origin": "https://www.copart.com",
    "Referer": "https://www.copart.com/lotSearchResults",
}


async def fetch_copart_listings(
    session: aiohttp.ClientSession,
    max_price: int,
    min_year: int,
    *,
    max_results: int = 40,
    pages_per_yard: int = 2,
    page_size: int = 20,
    page_delay_seconds: float = 0.25,
) -> list[CarListing]:
    listings: list[CarListing] = []
    seen_ids: set[str] = set()

    await _bootstrap_session(session)

    for yard_number, yard_name in GEORGIA_COPART_YARDS:
        if len(listings) >= max_results:
            break

        yard_added = 0
        for page in range(pages_per_yard):
            if len(listings) >= max_results:
                break

            payload = _build_payload(yard_number=yard_number, page=page, page_size=page_size)
            data = await _post_search(session, payload)
            if data is None:
                logger.warning("Copart yard %s (%s): request blocked or failed", yard_name, yard_number)
                break

            content = _extract_content(data)
            if not content:
                break

            for item in content:
                listing = _parse_item(item, yard_name=yard_name)
                if listing is None:
                    continue
                if listing.year is not None and listing.year < min_year:
                    continue
                if listing.price is not None and listing.price > max_price:
                    continue
                if listing.listing_id in seen_ids:
                    continue

                seen_ids.add(listing.listing_id)
                listings.append(listing)
                yard_added += 1
                if len(listings) >= max_results:
                    break

            await asyncio.sleep(page_delay_seconds)

        if yard_added:
            logger.info("Copart %s: %s listings", yard_name, yard_added)

    if listings:
        logger.info("Copart fetched %s listings", len(listings))
    else:
        logger.info("Copart: no listings parsed")
    return listings


async def _bootstrap_session(session: aiohttp.ClientSession) -> None:
    try:
        async with session.get(
            BOOTSTRAP_URL,
            headers={**HEADERS, "Accept": "text/html,application/xhtml+xml"},
            timeout=30,
        ) as resp:
            await resp.text()
    except aiohttp.ClientError as exc:
        logger.warning("Copart bootstrap failed: %s", exc)


def _build_payload(*, yard_number: int, page: int, page_size: int) -> dict:
    return {
        "query": [f"yard_number:{yard_number}"],
        "filter": {},
        "sort": ["auction_date_type desc", "auction_date_utc asc"],
        "page": page,
        "size": page_size,
        "start": page * page_size,
        "watchListOnly": False,
        "freeFormSearch": True,
        "hideImages": False,
        "defaultSort": False,
        "specificRowProvided": False,
        "displayName": "",
        "searchName": "",
        "backUrl": "",
    }


async def _post_search(session: aiohttp.ClientSession, payload: dict) -> dict | None:
    try:
        async with session.post(SEARCH_URL, json=payload, headers=HEADERS, timeout=30) as resp:
            content_type = resp.headers.get("content-type", "")
            if resp.status != 200 or "json" not in content_type:
                logger.warning("Copart search returned %s (%s)", resp.status, content_type[:40])
                return None
            return await resp.json()
    except aiohttp.ClientError as exc:
        logger.warning("Copart search request failed: %s", exc)
        return None


def _extract_content(payload: dict) -> list[dict]:
    return payload.get("data", {}).get("results", {}).get("content") or payload.get("content") or []


def _parse_item(item: dict, *, yard_name: str) -> CarListing | None:
    lot_number = str(item.get("ln") or item.get("lotNumberStr") or item.get("lotNumber") or "")
    if not lot_number:
        return None

    vehicle_type = item.get("vehicleTypeCode") or ""
    if vehicle_type and vehicle_type not in {"VEHTYPE_V", "VEHTYPE_C"}:
        return None

    member_type = (item.get("memberVehicleType") or "").upper()
    if member_type and member_type not in {
        "AUTOMOBILE",
        "SEDAN",
        "SUV",
        "CREW PICKUP",
        "EXTENDED CAB",
        "REGULAR CAB",
        "HATCHBACK",
        "COUPE",
        "CONVERTIBLE",
        "WAGON",
        "VAN",
        "MINIVAN",
        "PICKUP",
        "TRUCK",
    }:
        return None

    year = item.get("lcy") or item.get("year")
    make = item.get("mkn") or item.get("make")
    model = item.get("lm") or item.get("model")
    title_parts = [str(part) for part in (year, make, model) if part]
    title = " ".join(title_parts) or item.get("ld") or f"Copart lot {lot_number}"

    try:
        year_int = int(year) if year else None
    except (TypeError, ValueError):
        year_int = None

    bid_raw = item.get("hb")
    details = item.get("dynamicLotDetails") or {}
    if bid_raw is None:
        bid_raw = details.get("currentBid")
    try:
        price = int(float(bid_raw)) if bid_raw is not None else None
    except (TypeError, ValueError):
        price = None

    mileage = _parse_int(item.get("orr") or item.get("odometer"))
    city = item.get("locCity") or yard_name.replace("GA - ", "")
    damage = item.get("dd")
    notes = []
    if damage:
        notes.append(f"damage: {damage}")
    sale_status = details.get("saleStatus")
    if sale_status:
        notes.append(str(sale_status).replace("_", " ").lower())

    parsed_make, parsed_model, parsed_year = parse_vehicle_from_title(title)

    return CarListing(
        listing_id=f"copart-{lot_number}",
        title=title,
        url=f"https://www.copart.com/lot/{lot_number}",
        price=price,
        city=str(city),
        mileage=mileage,
        image_url=item.get("tims") or item.get("img"),
        source="Copart",
        make=parsed_make or (_lower(make) if make else None),
        model=parsed_model or (_lower(model) if model else None),
        year=parsed_year or year_int,
        listing_type="auction",
        current_bid=price,
        analysis_notes=notes or None,
    )


def _parse_int(value) -> int | None:
    if value is None:
        return None
    try:
        return int(float(str(value).replace(",", "")))
    except (TypeError, ValueError):
        return None


def _lower(value) -> str:
    return str(value).strip().lower()
