import asyncio
import logging
from urllib.parse import urlencode

from bot.models import CarListing
from bot.providers.govdeals import _parse_govdeals_html

logger = logging.getLogger(__name__)

SEARCH_URL = "https://www.govdeals.com/en/search"


async def fetch_govdeals_playwright(
    max_price: int,
    min_year: int,
    *,
    state: str = "GA",
    max_results: int = 40,
    headless: bool = True,
) -> list[CarListing]:
    try:
        from playwright.async_api import async_playwright
    except ImportError as exc:
        logger.warning("Playwright not installed: %s", exc)
        return []

    params = {
        "searchText": "vehicle car truck",
        "locationState": state,
        "sortBy": "1",
    }
    url = f"{SEARCH_URL}?{urlencode(params)}"

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=headless)
        page = await browser.new_page()
        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=60000)
            await page.wait_for_timeout(5000)
            html = await page.content()
        except Exception as exc:
            logger.warning("GovDeals Playwright failed: %s", exc)
            await browser.close()
            return []

        await browser.close()

    listings = _parse_govdeals_html(html, max_price=max_price, min_year=min_year)
    if not listings:
        logger.info("GovDeals Playwright: no listings parsed")
        return []

    logger.info("GovDeals Playwright fetched %s listings", len(listings))
    return listings[:max_results]
