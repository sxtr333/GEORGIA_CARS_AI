import logging
import re
from urllib.parse import urlencode

import aiohttp
import feedparser

from bot.config import GEORGIA_FEEDS
from bot.deal_analyzer import parse_mileage, parse_vehicle_from_title
from bot.models import CarListing

logger = logging.getLogger(__name__)

PRICE_RE = re.compile(r"\$[\d,]+")
YEAR_RE = re.compile(r"\b(19|20)\d{2}\b")


def _build_feed_url(base_url: str, max_price: int, min_year: int) -> str:
    params = {
        "format": "rss",
        "max_price": max_price,
        "min_auto_year": min_year,
        "sort": "date",
    }
    return f"{base_url}?{urlencode(params)}"


def _extract_price(text: str) -> int | None:
    match = PRICE_RE.search(text)
    if not match:
        return None
    digits = match.group(0).replace("$", "").replace(",", "")
    try:
        return int(digits)
    except ValueError:
        return None


def _extract_year(title: str) -> int | None:
    match = YEAR_RE.search(title)
    if not match:
        return None
    return int(match.group(0))


def _listing_id(url: str) -> str:
    return url.rstrip("/").split("/")[-1].replace(".html", "")


def _parse_feed(city: str, content: str, max_price: int, min_year: int) -> list[CarListing]:
    feed = feedparser.parse(content)
    listings: list[CarListing] = []

    for entry in feed.entries:
        url = getattr(entry, "link", "")
        if not url:
            continue

        title = getattr(entry, "title", "Unknown car").strip()
        description = getattr(entry, "summary", getattr(entry, "description", "")).strip()
        combined_text = f"{title}\n{description}"
        price = _extract_price(title) or _extract_price(description)
        year = _extract_year(title)
        make, model, parsed_year = parse_vehicle_from_title(title)

        if price is not None and price > max_price:
            continue
        if year is not None and year < min_year:
            continue

        listings.append(
            CarListing(
                listing_id=f"cl-{_listing_id(url)}",
                title=title,
                url=url,
                price=price,
                city=city,
                mileage=parse_mileage(combined_text),
                image_url=None,
                source="Craigslist",
                make=make,
                model=model,
                year=year or parsed_year,
            )
        )

    return listings


async def fetch_craigslist_listings(
    session: aiohttp.ClientSession,
    max_price: int,
    min_year: int,
) -> list[CarListing]:
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        ),
        "Accept": "application/rss+xml, application/xml, text/xml, */*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
    }
    all_listings: list[CarListing] = []
    blocked_cities: list[str] = []

    for city, base_url in GEORGIA_FEEDS:
        feed_url = _build_feed_url(base_url, max_price, min_year)
        try:
            async with session.get(feed_url, headers=headers, timeout=20) as resp:
                if resp.status != 200:
                    blocked_cities.append(city)
                    continue
                content = await resp.text()
        except aiohttp.ClientError:
            blocked_cities.append(city)
            continue

        parsed = _parse_feed(city, content, max_price, min_year)
        all_listings.extend(parsed)
        if parsed:
            logger.info("Craigslist %s: %s listings", city, len(parsed))

    if blocked_cities:
        logger.warning(
            "Craigslist blocked or unavailable for: %s",
            ", ".join(blocked_cities),
        )

    return all_listings
