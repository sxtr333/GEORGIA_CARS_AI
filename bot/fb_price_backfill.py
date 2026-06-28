"""Re-fetch Facebook Marketplace prices for DB rows missing price."""

import asyncio
import logging

from bot.config import get_settings
from bot.providers.facebook import PRICE_FROM_PAGE_JS, _create_context, _ensure_logged_in, _save_storage_state
from bot.storage import Storage

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


async def backfill_facebook_prices(*, max_items: int = 60) -> int:
    settings = get_settings()
    storage = Storage(settings.db_path)
    rows = storage._conn.execute(
        """
        SELECT listing_id, url, title
        FROM market_listings
        WHERE is_active = 1
          AND source = 'Facebook Marketplace'
          AND price IS NULL
        LIMIT ?
        """,
        (max_items,),
    ).fetchall()
    if not rows:
        logger.info("No Facebook listings need price backfill")
        storage.close()
        return 0

    try:
        from playwright.async_api import async_playwright
    except ImportError as exc:
        logger.error("Playwright required: %s", exc)
        storage.close()
        return 0

    updated = 0
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        context = await _create_context(
            browser,
            storage_state_path=settings.fb_storage_state_path,
            cookies_path=settings.fb_cookies_path,
        )
        page = await context.new_page()
        logged_in = await _ensure_logged_in(page, email=settings.fb_email, password=settings.fb_password)
        if not logged_in:
            logger.error("Facebook not logged in — run: .venv/bin/python -m bot.fb_login --headed")
            await browser.close()
            storage.close()
            return 0

        for row in rows:
            url = row["url"]
            if not url:
                continue
            try:
                await page.goto(url, wait_until="domcontentloaded", timeout=45000)
                await page.wait_for_timeout(2500)
                price = await page.evaluate(PRICE_FROM_PAGE_JS)
                if isinstance(price, int) and 300 <= price <= 150_000:
                    storage._conn.execute(
                        "UPDATE market_listings SET price = ?, last_seen_at = CURRENT_TIMESTAMP WHERE listing_id = ?",
                        (price, row["listing_id"]),
                    )
                    updated += 1
                    logger.info("FB %s → $%s", row["listing_id"], price)
            except Exception as exc:
                logger.warning("Failed %s: %s", row["listing_id"], exc)
            await asyncio.sleep(0.5)

        if updated:
            storage._conn.commit()
        if settings.fb_storage_state_path:
            await _save_storage_state(context, settings.fb_storage_state_path)
        await browser.close()

    storage.close()
    logger.info("Facebook price backfill updated %s listings", updated)
    return updated


def main() -> None:
    asyncio.run(backfill_facebook_prices())


if __name__ == "__main__":
    main()
