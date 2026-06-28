import asyncio
import logging

from bot.collector import collect_market_data, format_collection_result
from bot.config import get_settings
from bot.storage import Storage

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


async def main() -> None:
    settings = get_settings()
    storage = Storage(settings.db_path)

    logger.info(
        "Starting bulk collection: GA, up to $%s, from %s, pages/band=%s, pages/zip=%s",
        settings.collect_max_price,
        settings.collect_min_year,
        settings.collect_pages_per_band,
        settings.collect_pages_per_zip,
    )

    result = await collect_market_data(
        storage,
        autodev_api_key=settings.autodev_api_key,
        ebay_client_id=settings.ebay_client_id,
        ebay_client_secret=settings.ebay_client_secret,
        enable_govdeals=settings.enable_govdeals,
        enable_bat=settings.enable_bat,
        enable_copart=settings.enable_copart,
        enable_facebook=settings.enable_facebook,
        enable_govdeals_playwright=settings.enable_govdeals_playwright,
        enable_playwright=settings.enable_playwright,
        playwright_max_per_city=settings.playwright_max_per_city,
        collect_max_price=settings.collect_max_price,
        collect_min_year=settings.collect_min_year,
        collect_max_pages=settings.collect_max_pages,
        collect_pages_per_band=settings.collect_pages_per_band,
        collect_pages_per_zip=settings.collect_pages_per_zip,
        collect_zip_distance=settings.collect_zip_distance,
        playwright_max_per_mode=settings.playwright_max_per_mode,
        playwright_max_pages=settings.playwright_max_pages,
        alert_max_price=settings.max_price,
        alert_min_year=settings.min_year,
        autodev_new_pages=0,
        autodev_market_pages=0,
        ebay_limit=settings.ebay_limit,
        bat_max_results=settings.bat_max_results,
        copart_max_results=settings.copart_max_results,
        copart_pages_per_yard=settings.copart_pages_per_yard,
        fb_max_results=settings.fb_max_results,
        fb_max_scrolls=settings.fb_max_scrolls,
        collect_fb_max_per_city=settings.collect_fb_max_per_city,
        fb_email=settings.fb_email,
        fb_password=settings.fb_password,
        fb_storage_state_path=settings.fb_storage_state_path,
        fb_cookies_path=settings.fb_cookies_path,
        govdeals_max_results=settings.govdeals_max_results,
    )
    db_stats = storage.database_stats()
    print(format_collection_result(result, db_stats))
    storage.close()


if __name__ == "__main__":
    asyncio.run(main())
