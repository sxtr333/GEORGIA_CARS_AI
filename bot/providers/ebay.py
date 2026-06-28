import base64
import logging
import time
from urllib.parse import urlencode

import aiohttp

from bot.deal_analyzer import normalize_make, normalize_model, parse_vehicle_from_title
from bot.models import CarListing

logger = logging.getLogger(__name__)

EBAY_CATEGORY_CARS = "6001"
_token_cache: dict[str, float | str | None] = {"token": None, "expires_at": 0.0}


async def _get_access_token(
    session: aiohttp.ClientSession,
    client_id: str,
    client_secret: str,
) -> str | None:
    now = time.time()
    cached_token = _token_cache.get("token")
    expires_at = float(_token_cache.get("expires_at") or 0)
    if cached_token and now < expires_at:
        return str(cached_token)

    auth = base64.b64encode(f"{client_id}:{client_secret}".encode()).decode()
    headers = {
        "Authorization": f"Basic {auth}",
        "Content-Type": "application/x-www-form-urlencoded",
    }
    data = "grant_type=client_credentials&scope=https://api.ebay.com/oauth/api_scope"

    try:
        async with session.post(
            "https://api.ebay.com/identity/v1/oauth2/token",
            headers=headers,
            data=data,
            timeout=20,
        ) as resp:
            if resp.status != 200:
                body = await resp.text()
                logger.warning("eBay OAuth failed (%s): %s", resp.status, body[:200])
                return None
            payload = await resp.json()
    except aiohttp.ClientError as exc:
        logger.warning("eBay OAuth request failed: %s", exc)
        return None

    _token_cache["token"] = payload["access_token"]
    _token_cache["expires_at"] = now + float(payload.get("expires_in", 7200)) - 60
    return str(payload["access_token"])


async def fetch_ebay_listings(
    session: aiohttp.ClientSession,
    client_id: str,
    client_secret: str,
    max_price: int,
    min_year: int,
    *,
    zip_code: str = "30301",
    distance_miles: int = 150,
    limit: int = 50,
) -> list[CarListing]:
    token = await _get_access_token(session, client_id, client_secret)
    if not token:
        return []

    filters = [
        f"price:[1..{max_price}]",
        "priceCurrency:USD",
        f"deliveryPostalCode:{zip_code}",
        f"deliveryDistance:{distance_miles}",
        "distanceUnit:mile",
        "buyingOptions:{FIXED_PRICE|AUCTION}",
    ]
    params = {
        "q": "car truck suv",
        "category_ids": EBAY_CATEGORY_CARS,
        "filter": ",".join(filters),
        "sort": "newlyListed",
        "limit": str(min(limit, 200)),
    }
    url = f"https://api.ebay.com/buy/browse/v1/item_summary/search?{urlencode(params)}"
    headers = {
        "Authorization": f"Bearer {token}",
        "X-EBAY-C-MARKETPLACE-ID": "EBAY_US",
        "Accept": "application/json",
    }

    try:
        async with session.get(url, headers=headers, timeout=30) as resp:
            if resp.status != 200:
                body = await resp.text()
                logger.warning("eBay search failed (%s): %s", resp.status, body[:200])
                return []
            payload = await resp.json()
    except aiohttp.ClientError as exc:
        logger.warning("eBay search request failed: %s", exc)
        return []

    listings: list[CarListing] = []
    for item in payload.get("itemSummaries", []):
        listing = _parse_ebay_item(item, min_year=min_year)
        if listing:
            listings.append(listing)

    logger.info("eBay fetched %s listings", len(listings))
    return listings


def _parse_ebay_item(item: dict, *, min_year: int) -> CarListing | None:
    item_id = item.get("itemId")
    title = item.get("title") or "Unknown car"
    if not item_id:
        return None

    price_block = item.get("price") or {}
    price_value = price_block.get("value")
    try:
        price = int(float(price_value)) if price_value is not None else None
    except (TypeError, ValueError):
        price = None

    make, model, year = parse_vehicle_from_title(title)
    if year is not None and year < min_year:
        return None

    buying_options = item.get("buyingOptions") or []
    listing_type = "auction" if "AUCTION" in buying_options else "retail"
    current_bid = None
    if listing_type == "auction":
        current_bid = price
        bid_block = item.get("currentBidPrice") or {}
        bid_value = bid_block.get("value")
        if bid_value is not None:
            try:
                current_bid = int(float(bid_value))
            except (TypeError, ValueError):
                pass

    location = item.get("itemLocation") or {}
    city = location.get("city") or location.get("stateOrProvince") or "Georgia"
    image_url = None
    image_block = item.get("image") or item.get("thumbnailImages", [{}])[0]
    if isinstance(image_block, dict):
        image_url = image_block.get("imageUrl")

    return CarListing(
        listing_id=f"ebay-{item_id}",
        title=title,
        url=item.get("itemWebUrl") or f"https://www.ebay.com/itm/{item_id}",
        price=current_bid if listing_type == "auction" else price,
        city=str(city),
        mileage=None,
        image_url=image_url,
        source="eBay Motors",
        make=make,
        model=model,
        year=year,
        listing_type=listing_type,
        current_bid=current_bid,
        auction_end=item.get("itemEndDate"),
    )
