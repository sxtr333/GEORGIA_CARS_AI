import asyncio
import logging
from urllib.parse import urlencode

import aiohttp

from bot.deal_analyzer import normalize_make, normalize_model
from bot.listing_urls import normalize_autodev_url
from bot.models import CarListing

logger = logging.getLogger(__name__)


async def fetch_autodev_bulk_bands(
    session: aiohttp.ClientSession,
    api_key: str,
    max_price: int,
    min_year: int,
    *,
    pages_per_band: int = 100,
    page_delay_seconds: float = 0.12,
) -> list[CarListing]:
    listings: list[CarListing] = []

    for min_price, band_max, label in _build_price_bands(max_price):
        band_items = await fetch_autodev_bulk(
            session,
            api_key=api_key,
            min_price=min_price,
            max_price=band_max,
            min_year=min_year,
            max_pages=pages_per_band,
            page_delay_seconds=page_delay_seconds,
        )
        listings.extend(band_items)
        logger.info("Auto.dev band %s: %s listings", label, len(band_items))

    unique = _dedupe(listings)
    logger.info("Auto.dev all bands fetched %s unique listings", len(unique))
    return unique


async def fetch_autodev_bulk_regions(
    session: aiohttp.ClientSession,
    api_key: str,
    zip_hubs: list[tuple[str, str]],
    max_price: int,
    min_year: int,
    *,
    distance_miles: int = 100,
    pages_per_hub: int = 30,
    page_delay_seconds: float = 0.12,
) -> list[CarListing]:
    listings: list[CarListing] = []

    for city_name, zip_code in zip_hubs:
        hub_items = await fetch_autodev_bulk(
            session,
            api_key=api_key,
            min_price=1,
            max_price=max_price,
            min_year=min_year,
            zip_code=zip_code,
            distance_miles=distance_miles,
            state="GA",
            max_pages=pages_per_hub,
            page_delay_seconds=page_delay_seconds,
        )
        listings.extend(hub_items)
        logger.info("Auto.dev region %s (%s): %s listings", city_name, zip_code, len(hub_items))

    unique = _dedupe(listings)
    logger.info("Auto.dev all regions fetched %s unique listings", len(unique))
    return unique


async def fetch_autodev_bulk(
    session: aiohttp.ClientSession,
    api_key: str,
    max_price: int,
    min_year: int,
    *,
    min_price: int = 1,
    zip_code: str | None = None,
    distance_miles: int | None = None,
    state: str | None = "GA",
    max_pages: int = 0,
    page_delay_seconds: float = 0.15,
) -> list[CarListing]:
    listings: list[CarListing] = []
    page = 1
    next_url: str | None = None

    while True:
        if max_pages and page > max_pages:
            break

        if next_url:
            page_items, next_url = await _fetch_autodev_url(session, api_key=api_key, url=next_url)
        else:
            page_items, next_url = await _fetch_autodev_page(
                session,
                api_key=api_key,
                min_price=min_price,
                max_price=max_price,
                min_year=min_year,
                zip_code=zip_code,
                distance_miles=distance_miles,
                state=state,
                sort="updatedAt.desc",
                page=page,
                include_total=page == 1,
            )

        if not page_items:
            logger.info("Auto.dev bulk finished at page %s", page)
            break

        listings.extend(page_items)
        if page % 10 == 0:
            logger.info("Auto.dev bulk progress: page %s, total %s", page, len(listings))

        if not next_url:
            break

        page += 1
        await asyncio.sleep(page_delay_seconds)

    unique = _dedupe(listings)
    logger.info("Auto.dev bulk fetched %s unique listings", len(unique))
    return unique


async def fetch_autodev_listings(
    session: aiohttp.ClientSession,
    api_key: str,
    max_price: int,
    min_year: int,
    *,
    new_pages: int = 5,
    market_pages: int = 3,
) -> list[CarListing]:
    listings: list[CarListing] = []

    fetch_plan = [
        ("updatedAt.desc", new_pages, "new listings"),
        ("price.asc", market_pages, "market comps"),
    ]

    for sort, pages, label in fetch_plan:
        for page in range(1, pages + 1):
            page_items, _next = await _fetch_autodev_page(
                session,
                api_key=api_key,
                min_price=1,
                max_price=max_price,
                min_year=min_year,
                sort=sort,
                page=page,
            )
            if not page_items:
                logger.info("Auto.dev %s stopped at page %s", label, page)
                break
            listings.extend(page_items)

    unique = _dedupe(listings)
    logger.info("Auto.dev fetched %s unique listings", len(unique))
    return unique


async def _fetch_autodev_page(
    session: aiohttp.ClientSession,
    *,
    api_key: str,
    min_price: int,
    max_price: int,
    min_year: int,
    sort: str,
    page: int,
    zip_code: str | None = None,
    distance_miles: int | None = None,
    state: str | None = "GA",
    include_total: bool = False,
) -> tuple[list[CarListing], str | None]:
    params = {
        "retailListing.price": f"{min_price}-{max_price}",
        "vehicle.year": f"{min_year}-2026",
        "sort": sort,
        "limit": 20,
        "page": page,
    }
    if state:
        params["retailListing.state"] = state
    if zip_code:
        params["zip"] = zip_code
    if distance_miles:
        params["distance"] = distance_miles
    if include_total:
        params["includes"] = "total"
    url = f"https://api.auto.dev/listings?{urlencode(params)}"
    return await _fetch_autodev_url(session, api_key=api_key, url=url)


async def _fetch_autodev_url(
    session: aiohttp.ClientSession,
    *,
    api_key: str,
    url: str,
) -> tuple[list[CarListing], str | None]:
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    try:
        async with session.get(url, headers=headers, timeout=30) as resp:
            if resp.status != 200:
                logger.warning("Auto.dev request returned %s for %s", resp.status, url[:120])
                return [], None
            payload = await resp.json()
    except aiohttp.ClientError as exc:
        logger.warning("Auto.dev request failed: %s", exc)
        return [], None

    if payload.get("total") is not None:
        logger.info("Auto.dev total matching listings: %s", payload["total"])

    next_link = (payload.get("links") or {}).get("next")
    return _parse_autodev_payload(payload), next_link


def _parse_autodev_payload(payload: dict) -> list[CarListing]:
    listings: list[CarListing] = []

    for item in payload.get("data", []):
        vehicle = item.get("vehicle") or {}
        retail = item.get("retailListing") or {}
        history = item.get("history") or {}
        vin = item.get("vin") or vehicle.get("vin")
        if not vin:
            continue

        year = vehicle.get("year")
        make = vehicle.get("make")
        model = vehicle.get("model")
        trim = vehicle.get("trim", "")
        title_parts = [str(part) for part in (year, make, model, trim) if part]
        title = " ".join(title_parts) or "Unknown car"

        price = retail.get("price")
        city = retail.get("city") or "Georgia"
        carfax_url = retail.get("carfaxUrl")
        listing_url = normalize_autodev_url(
            vdp=retail.get("vdp"),
            carfax_url=carfax_url,
            vin=vin,
            year=int(year) if year else None,
            make=str(make) if make else None,
            model=str(model) if model else None,
            city=city,
        )
        mileage = retail.get("miles") or (item.get("wholesaleListing") or {}).get("miles")
        image_url = retail.get("primaryImage")
        accidents = history.get("accidents") if history else None
        owner_count = history.get("ownerCount") if history else None

        listings.append(
            CarListing(
                listing_id=f"ad-{vin}",
                title=title,
                url=listing_url,
                price=price,
                city=city,
                mileage=mileage,
                image_url=image_url,
                source="Auto.dev",
                make=normalize_make(str(make)) if make else None,
                model=normalize_model(str(model)) if model else None,
                year=int(year) if year else None,
                accidents=accidents,
                owner_count=owner_count,
                carfax_url=carfax_url,
            )
        )

    return listings


def _dedupe(listings: list[CarListing]) -> list[CarListing]:
    seen: set[str] = set()
    unique: list[CarListing] = []
    for listing in listings:
        if listing.listing_id in seen:
            continue
        seen.add(listing.listing_id)
        unique.append(listing)
    return unique


def _build_price_bands(max_price: int) -> list[tuple[int, int, str]]:
    step = 5000
    if max_price <= step:
        return [(1, max_price, f"$1-${max_price:,}")]

    bands: list[tuple[int, int, str]] = []
    start = 1
    while start < max_price:
        end = min(start + step - 1, max_price)
        label = f"${start:,}-${end:,}"
        bands.append((start, end, label))
        start = end + 1
    return bands
