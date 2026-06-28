import asyncio
import logging
import re
from urllib.parse import urlencode

from bot.config import GEORGIA_FEEDS
from bot.deal_analyzer import parse_vehicle_from_title
from bot.models import CarListing

logger = logging.getLogger(__name__)

PRICE_RE = re.compile(r"\$[\d,]+")
MILEAGE_RE = re.compile(r"([\d,]+)\s*(?:k\s*)?mi\b", re.IGNORECASE)

SEARCH_MODES = [
    {"source": "Craigslist", "params": {"sort": "date"}},
    {"source": "Craigslist (Owner)", "params": {"sort": "date", "purveyor": "owner"}},
    {"source": "Craigslist (Dealer)", "params": {"sort": "date", "purveyor": "dealer"}},
    {"source": "Craigslist (Cheapest)", "params": {"sort": "priceasc", "purveyor": "owner"}},
    {"source": "Craigslist (Newest year)", "params": {"sort": "year_desc"}},
]

CRAIGSLIST_PAGE_SIZE = 120

EXTRACT_JS = """
() => {
  const out = [];
  const seen = new Set();
  for (const a of document.querySelectorAll('a[href*="/d/"]')) {
    const href = a.href;
    if (!/(ctd|cto)\\/d\\//.test(href)) continue;
    if (seen.has(href)) continue;
    const title = (a.innerText || '').trim();
    if (!title || title.length < 4) continue;
    seen.add(href);
    const card = a.closest('li, article, div.cl-search-result, .result-row') || a.parentElement;
    const cardText = card ? card.innerText : title;
    out.push({ href, title, cardText });
  }
  return out;
}
"""


async def fetch_craigslist_playwright(
    max_price: int,
    min_year: int,
    *,
    max_per_mode: int = 40,
    max_pages: int = 3,
    headless: bool = True,
    city_delay_seconds: float = 0.8,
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

        for city_name, base_url in GEORGIA_FEEDS:
            for mode in SEARCH_MODES:
                mode_count = 0
                for page_idx in range(max_pages):
                    params = {
                        "max_price": max_price,
                        "min_auto_year": min_year,
                        **mode["params"],
                    }
                    if page_idx:
                        params["s"] = page_idx * CRAIGSLIST_PAGE_SIZE
                    search_url = f"{base_url}?{urlencode(params)}"
                    try:
                        await page.goto(search_url, wait_until="networkidle", timeout=90000)
                        await page.wait_for_timeout(1500)
                        rows = await page.evaluate(EXTRACT_JS)
                    except Exception as exc:
                        logger.warning(
                            "Playwright Craigslist failed for %s (%s page %s): %s",
                            city_name,
                            mode["source"],
                            page_idx + 1,
                            exc,
                        )
                        break

                    page_added = 0
                    for row in rows:
                        listing = _parse_row(row, city_name, mode["source"])
                        if listing is None or listing.listing_id in seen_ids:
                            continue
                        seen_ids.add(listing.listing_id)
                        listings.append(listing)
                        mode_count += 1
                        page_added += 1
                        if mode_count >= max_per_mode:
                            break

                    if mode_count >= max_per_mode or page_added == 0:
                        break

                if mode_count:
                    logger.info(
                        "Playwright %s %s: %s listings",
                        mode["source"],
                        city_name,
                        mode_count,
                    )

            await asyncio.sleep(city_delay_seconds)

        await browser.close()

    logger.info("Playwright Craigslist total: %s listings", len(listings))
    return listings


def _parse_row(row: dict, city_name: str, source: str) -> CarListing | None:
    url = row.get("href", "")
    title = (row.get("title") or "").strip()
    card_text = row.get("cardText") or title
    if not url or not title:
        return None

    listing_number = url.rstrip("/").split("/")[-1].replace(".html", "")
    price = _extract_price(card_text)
    mileage = _extract_mileage(card_text)
    make, model, year = parse_vehicle_from_title(title)
    location = _extract_location(card_text) or city_name

    if year is not None and year < 1900:
        year = None

    prefix = "clpw"
    if "Owner" in source:
        prefix = "clowner"
    elif "Dealer" in source:
        prefix = "cldealer"
    elif "Cheapest" in source:
        prefix = "clcheap"
    elif "Newest year" in source:
        prefix = "clyear"

    return CarListing(
        listing_id=f"{prefix}-{listing_number}",
        title=title,
        url=url,
        price=price,
        city=location,
        mileage=mileage,
        source=source,
        make=make,
        model=model,
        year=year,
        listing_type="retail",
    )


def _extract_price(text: str) -> int | None:
    matches = PRICE_RE.findall(text)
    if not matches:
        return None
    values = []
    for match in matches:
        digits = match.replace("$", "").replace(",", "")
        if "/mo" in text[text.find(match): text.find(match) + 20]:
            continue
        try:
            values.append(int(digits))
        except ValueError:
            continue
    return min(values) if values else None


def _extract_mileage(text: str) -> int | None:
    match = MILEAGE_RE.search(text)
    if not match:
        return None
    raw = match.group(1).replace(",", "")
    try:
        value = int(raw)
    except ValueError:
        return None
    if "k mi" in match.group(0).lower() and value < 1000:
        value *= 1000
    return value


def _extract_location(card_text: str) -> str | None:
    lines = [line.strip() for line in card_text.splitlines() if line.strip()]
    for line in reversed(lines):
        if line.startswith("$"):
            continue
        if re.search(r"\d+\s*(?:k\s*)?mi", line, re.I):
            continue
        if re.search(r"\bago\b", line, re.I):
            continue
        if len(line) < 80 and not line.startswith("•"):
            return line
    return None
