import aiohttp
from pathlib import Path

from bot.deal_analyzer import score_listings
from bot.models import CarListing
from bot.providers.autodev import fetch_autodev_listings
from bot.providers.bringatrailer import fetch_bat_listings
from bot.providers.copart import fetch_copart_listings
from bot.providers.craigslist import fetch_craigslist_listings
from bot.providers.craigslist_playwright import fetch_craigslist_playwright
from bot.providers.ebay import fetch_ebay_listings
from bot.providers.facebook import fetch_facebook_listings
from bot.providers.govdeals import fetch_govdeals_listings
from bot.providers.govdeals_playwright import fetch_govdeals_playwright


async def fetch_georgia_listings(
    session: aiohttp.ClientSession,
    max_price: int,
    min_year: int,
    autodev_api_key: str | None = None,
    ebay_client_id: str | None = None,
    ebay_client_secret: str | None = None,
    enable_govdeals: bool = True,
    enable_bat: bool = False,
    enable_copart: bool = False,
    enable_facebook: bool = False,
    enable_govdeals_playwright: bool = False,
    enable_playwright: bool = False,
    playwright_max_per_city: int = 80,
    playwright_max_per_mode: int = 40,
    playwright_max_pages: int = 3,
    *,
    autodev_new_pages: int = 5,
    autodev_market_pages: int = 3,
    ebay_limit: int = 50,
    bat_max_results: int = 50,
    copart_max_results: int = 40,
    copart_pages_per_yard: int = 2,
    fb_max_results: int = 40,
    fb_max_scrolls: int = 4,
    fb_max_per_city: int | None = None,
    fb_email: str | None = None,
    fb_password: str | None = None,
    fb_storage_state_path: Path | None = None,
    fb_cookies_path: Path | None = None,
    govdeals_max_results: int = 40,
    deal_threshold_pct: float = 15.0,
    suspicious_threshold_pct: float = 70.0,
) -> list[CarListing]:
    listings: list[CarListing] = []
    seen_ids: set[str] = set()

    async def merge(items: list[CarListing]) -> None:
        for item in items:
            if item.listing_id in seen_ids:
                continue
            seen_ids.add(item.listing_id)
            listings.append(item)

    if autodev_api_key and autodev_new_pages > 0:
        await merge(
            await fetch_autodev_listings(
                session,
                api_key=autodev_api_key,
                max_price=max_price,
                min_year=min_year,
                new_pages=autodev_new_pages,
                market_pages=autodev_market_pages,
            )
        )

    await merge(await fetch_craigslist_listings(session, max_price, min_year))

    if enable_playwright:
        await merge(
            await fetch_craigslist_playwright(
                max_price,
                min_year,
                max_per_mode=playwright_max_per_mode,
                max_pages=playwright_max_pages,
            )
        )

    if ebay_client_id and ebay_client_secret:
        await merge(
            await fetch_ebay_listings(
                session,
                client_id=ebay_client_id,
                client_secret=ebay_client_secret,
                max_price=max_price,
                min_year=min_year,
                limit=ebay_limit,
            )
        )

    if enable_govdeals:
        await merge(
            await fetch_govdeals_listings(
                session,
                max_price=max_price,
                min_year=min_year,
            )
        )

    if enable_govdeals_playwright:
        await merge(
            await fetch_govdeals_playwright(
                max_price=max_price,
                min_year=min_year,
                max_results=govdeals_max_results,
            )
        )

    if enable_bat:
        await merge(
            await fetch_bat_listings(
                max_price=max_price,
                min_year=min_year,
                max_results=bat_max_results,
            )
        )

    if enable_facebook:
        await merge(
            await fetch_facebook_listings(
                max_price=max_price,
                min_year=min_year,
                email=fb_email,
                password=fb_password,
                storage_state_path=fb_storage_state_path,
                cookies_path=fb_cookies_path,
                max_results=fb_max_results,
                max_scrolls=fb_max_scrolls,
                max_per_city=fb_max_per_city,
            )
        )

    if enable_copart:
        await merge(
            await fetch_copart_listings(
                session,
                max_price=max_price,
                min_year=min_year,
                max_results=copart_max_results,
                pages_per_yard=copart_pages_per_yard,
            )
        )

    return score_listings(
        listings,
        deal_threshold_pct=deal_threshold_pct,
        suspicious_threshold_pct=suspicious_threshold_pct,
    )
