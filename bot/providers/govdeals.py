import json
import logging
import re
from urllib.parse import urlencode

import aiohttp

from bot.deal_analyzer import parse_mileage, parse_vehicle_from_title
from bot.models import CarListing

logger = logging.getLogger(__name__)

SEARCH_URL = "https://www.govdeals.com/en/search"
ASSET_URL = "https://www.govdeals.com/en/asset/{asset_id}/{slug}"


async def fetch_govdeals_listings(
    session: aiohttp.ClientSession,
    max_price: int,
    min_year: int,
    *,
    state: str = "GA",
    max_results: int = 40,
) -> list[CarListing]:
    """Best-effort GovDeals fetch.

    GovDeals is a JS app without a public free API. This provider tries to read
    listing links from the rendered search HTML. It works best from residential IPs.
    """
    params = {
        "searchText": "vehicle car truck",
        "locationState": state,
        "sortBy": "1",
    }
    url = f"{SEARCH_URL}?{urlencode(params)}"
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "en-US,en;q=0.9",
    }

    try:
        async with session.get(url, headers=headers, timeout=30) as resp:
            if resp.status != 200:
                logger.warning("GovDeals returned %s", resp.status)
                return []
            html = await resp.text()
    except aiohttp.ClientError as exc:
        logger.warning("GovDeals request failed: %s", exc)
        return []

    listings = _parse_govdeals_html(html, max_price=max_price, min_year=min_year)
    if not listings:
        logger.info(
            "GovDeals: no listings parsed (site likely requires browser/JS rendering)"
        )
        return []

    logger.info("GovDeals fetched %s listings", len(listings))
    return listings[:max_results]


def _parse_govdeals_html(html: str, *, max_price: int, min_year: int) -> list[CarListing]:
    listings: list[CarListing] = []
    seen: set[str] = set()

    asset_links = re.findall(
        r'href="(/en/asset/(\d+)/[^"]+)"[^>]*>([^<]{5,120})',
        html,
        flags=re.IGNORECASE,
    )
    for rel_url, asset_id, title in asset_links:
        if asset_id in seen:
            continue
        seen.add(asset_id)

        title = _clean_text(title)
        price = _extract_price_near(html, asset_id)
        if price is not None and price > max_price:
            continue

        make, model, year = parse_vehicle_from_title(title)
        if year is not None and year < min_year:
            continue

        slug = rel_url.split("/")[-1]
        listings.append(
            CarListing(
                listing_id=f"gd-{asset_id}",
                title=title,
                url=f"https://www.govdeals.com/en/asset/{asset_id}/{slug}",
                price=price,
                city="Georgia",
                mileage=parse_mileage(title),
                source="GovDeals",
                make=make,
                model=model,
                year=year,
                listing_type="auction",
                current_bid=price,
            )
        )

    json_blobs = re.findall(
        r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>',
        html,
        flags=re.S | re.IGNORECASE,
    )
    for blob in json_blobs:
        try:
            data = json.loads(blob)
        except json.JSONDecodeError:
            continue
        listings.extend(_parse_json_ld(data, max_price=max_price, min_year=min_year, seen=seen))

    return listings


def _parse_json_ld(
    data: object,
    *,
    max_price: int,
    min_year: int,
    seen: set[str],
) -> list[CarListing]:
    items = data if isinstance(data, list) else [data]
    listings: list[CarListing] = []

    for item in items:
        if not isinstance(item, dict):
            continue
        if item.get("@type") not in {"Product", "Offer", "Vehicle"}:
            continue

        name = _clean_text(str(item.get("name") or item.get("description") or "GovDeals vehicle"))
        url = item.get("url") or item.get("@id")
        if not url:
            continue

        asset_id_match = re.search(r"/asset/(\d+)", str(url))
        if not asset_id_match:
            continue
        asset_id = asset_id_match.group(1)
        if asset_id in seen:
            continue
        seen.add(asset_id)

        offers = item.get("offers") or {}
        if isinstance(offers, list):
            offers = offers[0] if offers else {}
        price_raw = offers.get("price") if isinstance(offers, dict) else None
        try:
            price = int(float(price_raw)) if price_raw is not None else None
        except (TypeError, ValueError):
            price = None

        if price is not None and price > max_price:
            continue

        make, model, year = parse_vehicle_from_title(name)
        if year is not None and year < min_year:
            continue

        listings.append(
            CarListing(
                listing_id=f"gd-{asset_id}",
                title=name,
                url=str(url),
                price=price,
                city="Georgia",
                source="GovDeals",
                make=make,
                model=model,
                year=year,
                listing_type="auction",
                current_bid=price,
            )
        )

    return listings


def _extract_price_near(html: str, asset_id: str) -> int | None:
    window = _extract_context(html, asset_id, radius=500)
    match = re.search(r"\$[\d,]+", window)
    if not match:
        return None
    digits = match.group(0).replace("$", "").replace(",", "")
    try:
        return int(digits)
    except ValueError:
        return None


def _extract_context(text: str, needle: str, *, radius: int) -> str:
    index = text.find(needle)
    if index < 0:
        return ""
    start = max(0, index - radius)
    end = min(len(text), index + radius)
    return text[start:end]


def _clean_text(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()
