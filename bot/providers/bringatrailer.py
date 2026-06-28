import asyncio
import logging
import re

from bot.deal_analyzer import parse_mileage, parse_vehicle_from_title
from bot.models import CarListing

logger = logging.getLogger(__name__)

BASE_URL = "https://bringatrailer.com"
SEARCH_URLS = [
    ("Bring a Trailer", f"{BASE_URL}/auctions/?location=georgia-usa"),
    ("Bring a Trailer", f"{BASE_URL}/auctions/"),
]

BID_RE = re.compile(
    r"Bid:\s*(?:USD|CAD|EUR|GBP|AUD)?\s*[\$€£]?\s*([\d,]+)",
    re.IGNORECASE,
)
LOCATION_RE = re.compile(r"\b(USA|CAN|DEU|GBR|AUS|FRA|ITA|JPN|CHE|NLD|BEL|SWE|NOR|ESP|PRT|NZL|ZAF)\b")
SLUG_RE = re.compile(r"/listing/([^/?#]+)/?")

EXTRACT_JS = """
() => {
  const out = [];
  const seen = new Set();
  for (const card of document.querySelectorAll('a.listing-card[href*="/listing/"]')) {
    const href = card.href.split('?')[0];
    if (seen.has(href)) continue;
    seen.add(href);
    const img = card.querySelector('img');
    out.push({
      href,
      text: (card.innerText || '').replace(/\\s+/g, ' ').trim(),
      title: (img?.getAttribute('alt') || '').trim(),
      image: img?.src || null,
    });
  }
  return out;
}
"""


async def fetch_bat_listings(
    max_price: int,
    min_year: int,
    *,
    max_results: int = 50,
    headless: bool = True,
    usa_only: bool = True,
) -> list[CarListing]:
    try:
        from playwright.async_api import async_playwright
    except ImportError as exc:
        logger.warning("Playwright not installed: %s", exc)
        return []

    listings: list[CarListing] = []
    seen_ids: set[str] = set()

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=headless)
        page = await browser.new_page()

        for source_label, search_url in SEARCH_URLS:
            if len(listings) >= max_results:
                break
            try:
                await page.goto(search_url, wait_until="domcontentloaded", timeout=90000)
                await page.wait_for_timeout(2500)
                rows = await page.evaluate(EXTRACT_JS)
            except Exception as exc:
                logger.warning("Bring a Trailer failed for %s: %s", search_url, exc)
                continue

            added = 0
            for row in rows:
                listing = _parse_row(row, source=source_label, usa_only=usa_only)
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
                added += 1
                if len(listings) >= max_results:
                    break

            if added:
                logger.info("Bring a Trailer %s: %s listings", search_url, added)

            await asyncio.sleep(0.5)

        await browser.close()

    logger.info("Bring a Trailer total: %s listings", len(listings))
    return listings


def _parse_row(row: dict, *, source: str, usa_only: bool) -> CarListing | None:
    url = row.get("href") or ""
    text = row.get("text") or ""
    title = (row.get("title") or "").strip()
    if not url or not text:
        return None

    slug_match = SLUG_RE.search(url)
    if not slug_match:
        return None
    slug = slug_match.group(1)

    location_match = LOCATION_RE.search(text)
    location = location_match.group(1) if location_match else "USA"
    if usa_only and location != "USA":
        return None

    bid_match = BID_RE.search(text)
    price = None
    if bid_match:
        try:
            price = int(bid_match.group(1).replace(",", ""))
        except ValueError:
            price = None

    if not title:
        title = _title_from_slug(slug)

    make, model, year = parse_vehicle_from_title(title)
    if year is None:
        year = _year_from_slug(slug)

    mileage = parse_mileage(text)
    if mileage is None:
        km_match = re.search(r"([\d,]+)\s*k?\s*kilometers", text, re.IGNORECASE)
        if km_match:
            try:
                km = int(km_match.group(1).replace(",", ""))
                mileage = int(km * 0.621371)
            except ValueError:
                mileage = None

    city = "Georgia" if "georgia" in url.lower() else location

    return CarListing(
        listing_id=f"bat-{slug}",
        title=title,
        url=url,
        price=price,
        city=city,
        mileage=mileage,
        image_url=row.get("image"),
        source=source,
        make=make,
        model=model,
        year=year,
        listing_type="auction",
        current_bid=price,
    )


def _title_from_slug(slug: str) -> str:
    parts = slug.split("-")
    if parts and parts[0].isdigit():
        year = parts[0]
        rest = " ".join(part.capitalize() for part in parts[1:])
        return f"{year} {rest}".strip()
    return slug.replace("-", " ").title()


def _year_from_slug(slug: str) -> int | None:
    first = slug.split("-", 1)[0]
    if first.isdigit() and len(first) == 4:
        return int(first)
    return None
