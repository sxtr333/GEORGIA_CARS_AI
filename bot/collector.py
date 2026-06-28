import asyncio
import logging
from dataclasses import dataclass

import aiohttp

from bot.config import GEORGIA_ZIP_HUBS
from bot.parser import fetch_georgia_listings
from bot.providers.autodev import fetch_autodev_bulk_bands, fetch_autodev_bulk_regions
from bot.storage import Storage

logger = logging.getLogger(__name__)


@dataclass
class CollectionResult:
    fetched: int
    inserted: int
    updated: int
    by_source: dict[str, int]
    notes: str


async def collect_market_data(
    storage: Storage,
    *,
    autodev_api_key: str | None,
    ebay_client_id: str | None,
    ebay_client_secret: str | None,
    enable_govdeals: bool,
    enable_bat: bool,
    enable_copart: bool,
    enable_facebook: bool,
    enable_govdeals_playwright: bool,
    enable_playwright: bool,
    playwright_max_per_city: int,
    collect_max_price: int,
    collect_min_year: int,
    collect_max_pages: int,
    collect_pages_per_band: int,
    collect_pages_per_zip: int,
    collect_zip_distance: int,
    playwright_max_per_mode: int,
    playwright_max_pages: int,
    alert_max_price: int,
    alert_min_year: int,
    autodev_new_pages: int,
    autodev_market_pages: int,
    ebay_limit: int,
    bat_max_results: int,
    copart_max_results: int,
    copart_pages_per_yard: int,
    fb_max_results: int,
    fb_max_scrolls: int,
    collect_fb_max_per_city: int,
    fb_email: str | None,
    fb_password: str | None,
    fb_storage_state_path,
    fb_cookies_path,
    govdeals_max_results: int,
) -> CollectionResult:
    run_id = storage.start_collection_run(
        "Auto.dev,Craigslist,Playwright,eBay,GovDeals,BaT,Copart,Facebook"
    )
    inserted = 0
    updated = 0
    by_source: dict[str, int] = {}
    notes: list[str] = []

    async with aiohttp.ClientSession() as session:
        raw_listings = []

        if autodev_api_key:
            bulk = await fetch_autodev_bulk_bands(
                session,
                api_key=autodev_api_key,
                max_price=collect_max_price,
                min_year=collect_min_year,
                pages_per_band=collect_pages_per_band,
            )
            raw_listings.extend(bulk)
            notes.append(f"Auto.dev bands: {len(bulk)} up to ${collect_max_price:,}")

            regional = await fetch_autodev_bulk_regions(
                session,
                api_key=autodev_api_key,
                zip_hubs=GEORGIA_ZIP_HUBS,
                max_price=collect_max_price,
                min_year=collect_min_year,
                distance_miles=collect_zip_distance,
                pages_per_hub=collect_pages_per_zip,
            )
            raw_listings.extend(regional)
            notes.append(f"Auto.dev regions: {len(regional)} from {len(GEORGIA_ZIP_HUBS)} GA hubs")

        channel_listings = await fetch_georgia_listings(
            session,
            max_price=collect_max_price,
            min_year=collect_min_year,
            autodev_api_key=None,
            ebay_client_id=ebay_client_id,
            ebay_client_secret=ebay_client_secret,
            enable_govdeals=enable_govdeals,
            enable_bat=enable_bat and enable_playwright,
            enable_copart=enable_copart,
            enable_facebook=enable_facebook and enable_playwright,
            enable_govdeals_playwright=enable_govdeals_playwright and enable_playwright,
            enable_playwright=enable_playwright,
            playwright_max_per_city=playwright_max_per_city,
            playwright_max_per_mode=playwright_max_per_mode,
            playwright_max_pages=playwright_max_pages,
            autodev_new_pages=0,
            autodev_market_pages=0,
            ebay_limit=ebay_limit,
            bat_max_results=bat_max_results,
            copart_max_results=copart_max_results,
            copart_pages_per_yard=copart_pages_per_yard,
            fb_max_results=fb_max_results,
            fb_max_scrolls=fb_max_scrolls,
            fb_max_per_city=collect_fb_max_per_city,
            fb_email=fb_email,
            fb_password=fb_password,
            fb_storage_state_path=fb_storage_state_path,
            fb_cookies_path=fb_cookies_path,
            govdeals_max_results=govdeals_max_results,
        )
        raw_listings.extend(channel_listings)

        seen: set[str] = set()
        unique_listings = []
        for listing in raw_listings:
            if listing.listing_id in seen:
                continue
            seen.add(listing.listing_id)
            unique_listings.append(listing)

        for listing in unique_listings:
            action = storage.upsert_market_listing(listing)
            by_source[listing.source] = by_source.get(listing.source, 0) + 1
            if action == "inserted":
                inserted += 1
            else:
                updated += 1

    if "Craigslist blocked" not in " ".join(notes):
        cl_count = by_source.get("Craigslist", 0)
        if cl_count == 0 and not enable_playwright:
            notes.append("Craigslist RSS: blocked or empty")

    result = CollectionResult(
        fetched=len(unique_listings),
        inserted=inserted,
        updated=updated,
        by_source=by_source,
        notes=" | ".join(notes),
    )
    storage.finish_collection_run(
        run_id,
        fetched=result.fetched,
        inserted=result.inserted,
        updated=result.updated,
        notes=result.notes,
    )
    fixed_urls = storage.fix_autodev_listing_urls()
    if fixed_urls:
        logger.info("Fixed %s Auto.dev listing URLs in database", fixed_urls)
        notes = result.notes
        if notes:
            notes = f"{notes} | Auto.dev URLs fixed: {fixed_urls}"
        else:
            notes = f"Auto.dev URLs fixed: {fixed_urls}"
        result = CollectionResult(
            fetched=result.fetched,
            inserted=result.inserted,
            updated=result.updated,
            by_source=result.by_source,
            notes=notes,
        )
    logger.info(
        "Collection done: fetched=%s inserted=%s updated=%s",
        result.fetched,
        result.inserted,
        result.updated,
    )
    return result


def format_collection_result(result: CollectionResult, db_stats: dict) -> str:
    sources = ", ".join(f"{name}: {count}" for name, count in sorted(result.by_source.items()))
    lines = [
        "Market database updated.",
        "",
        f"This run: fetched {result.fetched}, new {result.inserted}, updated {result.updated}",
        f"Sources this run: {sources or 'none'}",
        "",
        f"Total in database: {db_stats['total_active']:,}",
    ]
    if db_stats["by_source"]:
        db_sources = ", ".join(
            f"{name}: {count:,}" for name, count in sorted(db_stats["by_source"].items())
        )
        lines.append(f"All sources: {db_sources}")
    if result.notes:
        lines.append(f"Notes: {result.notes}")
    lines.append("")
    lines.append("Phase 2: AI agent will score this database and send only real deals.")
    return "\n".join(lines)
