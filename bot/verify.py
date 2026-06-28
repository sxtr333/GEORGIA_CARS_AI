"""Smoke tests for Georgia Car Bot — run: .venv/bin/python -m bot.verify"""

from __future__ import annotations

import asyncio
import sys

import aiohttp

from bot.ai_modes import AI_MODES, get_ai_mode
from bot.collector import CollectionResult
from bot.config import get_settings
from bot.flip_analyzer import candidate_source_summary, pick_ai_candidates
from bot.formatter import format_collection_result, format_listing
from bot.keyboards import listing_keyboard
from bot.listing_urls import best_open_url, is_http_url, is_bad_listing_url
from bot.models import CarListing
from bot.storage import Storage


def _fail(msg: str) -> None:
    print(f"FAIL: {msg}")
    sys.exit(1)


def _ok(msg: str) -> None:
    print(f"OK: {msg}")


def check_db(storage: Storage, settings) -> None:
    db = storage.database_stats()
    if db["total_active"] < 100:
        _fail(f"database too small: {db['total_active']}")
    _ok(f"database {db['total_active']:,} active listings")

    bad_ad = storage._conn.execute(
        """
        SELECT COUNT(*) c FROM market_listings
        WHERE is_active = 1 AND source = 'Auto.dev'
          AND (url NOT LIKE 'http%' OR url IS NULL)
        """
    ).fetchone()["c"]
    if bad_ad > 0:
        _fail(f"{bad_ad} Auto.dev rows still have non-http URLs")
    _ok("all Auto.dev URLs are http(s)")

    fb_null = storage._conn.execute(
        """
        SELECT COUNT(*) c FROM market_listings
        WHERE is_active = 1 AND source = 'Facebook Marketplace' AND price IS NULL
        """
    ).fetchone()["c"]
    fb_total = (db.get("by_source") or {}).get("Facebook Marketplace", 0)
    if fb_total and fb_null == fb_total:
        print(f"WARN: all {fb_total} Facebook listings missing price — run fb_price_backfill + collect")
    elif fb_null:
        print(f"WARN: {fb_null}/{fb_total} Facebook listings missing price")
    else:
        _ok("Facebook prices present")


def check_ai_pipeline(storage: Storage, settings) -> None:
    shown = storage.load_recent_ai_deals_shown_ids(hours=settings.ai_deals_cooldown_hours)
    for mode_id in AI_MODES:
        mode = get_ai_mode(mode_id)
        listings = storage.load_active_listings(
            min_price=mode.min_price,
            max_price=mode.max_price,
            min_year=settings.min_year,
            limit=8000,
        )
        pool_size = storage._conn.execute(
            """
            SELECT COUNT(*) c FROM market_listings
            WHERE is_active=1 AND price IS NOT NULL
              AND price >= ? AND price <= ?
              AND (year IS NULL OR year >= ?)
            """,
            (mode.min_price, mode.max_price, settings.min_year),
        ).fetchone()["c"]
        if pool_size == 0:
            print(f"WARN: {mode.label} pool empty ({mode.price_range_label})")
            continue

        candidates = pick_ai_candidates(
            listings,
            shown,
            mode,
            deal_threshold_pct=settings.deal_threshold_pct,
            suspicious_threshold_pct=settings.suspicious_threshold_pct,
            max_candidates=settings.ai_max_candidates,
            max_per_source=settings.ai_max_per_source,
            fees_pct=settings.flip_fees_pct,
        )
        _ok(
            f"{mode.label} ({mode.price_range_label}): pool={pool_size:,}, "
            f"candidates={len(candidates)} ({candidate_source_summary(candidates) or 'none'})"
        )

        for listing in candidates[:2]:
            url = best_open_url(listing)
            if not is_http_url(url):
                _fail(f"bad open URL for {listing.listing_id}: {url!r}")
            kb = listing_keyboard(listing, mode_id=mode.id)
            for row in kb.inline_keyboard:
                for btn in row:
                    if btn.url and not is_http_url(btn.url):
                        _fail(f"Telegram button URL invalid: {btn.url!r}")
    _ok("AI modes + URLs valid")


def check_formatters() -> None:
    result = CollectionResult(10, 2, 8, {"Auto.dev": 10}, "test")
    text = format_collection_result(result, {"total_active": 100, "by_source": {}})
    if "Auto.dev" not in text:
        _fail("format_collection_result broken")
    _ok("formatters")


def check_listing_urls() -> None:
    sample = CarListing(
        listing_id="ad-TESTVIN12345678",
        title="2015 Toyota Camry",
        url="#-123456789",
        price=5000,
        city="Atlanta",
        source="Auto.dev",
        carfax_url="https://www.carfax.com/VehicleHistory/p/Report.cfx?vin=TEST",
    )
    if not is_bad_listing_url(sample.url):
        _fail("hash URL should be bad")
    url = best_open_url(sample)
    if not url.startswith("https://www.carfax.com"):
        _fail(f"expected carfax fallback, got {url}")
    _ok("listing URL normalization")


async def check_ollama(settings) -> None:
    if not settings.enable_ai_judge:
        print("SKIP: AI judge disabled")
        return
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(
                f"{settings.ollama_url.rstrip('/')}/api/tags",
                timeout=aiohttp.ClientTimeout(total=8),
            ) as resp:
                if resp.status != 200:
                    _fail(f"Ollama HTTP {resp.status}")
                data = await resp.json()
                names = [m.get("name", "") for m in data.get("models", [])]
                if not any(settings.ollama_model.split(":")[0] in n for n in names):
                    _fail(f"model {settings.ollama_model} not in Ollama")
                _ok(f"Ollama reachable, model {settings.ollama_model}")
    except Exception as exc:
        _fail(f"Ollama unreachable: {exc}")


async def check_telegram(settings) -> None:
    url = f"https://api.telegram.org/bot{settings.bot_token}/getMe"
    async with aiohttp.ClientSession() as session:
        async with session.get(url, timeout=aiohttp.ClientTimeout(total=10)) as resp:
            if resp.status != 200:
                _fail(f"Telegram getMe HTTP {resp.status}")
            data = await resp.json()
            if not data.get("ok"):
                _fail(f"Telegram token invalid: {data}")
            username = data["result"].get("username")
            _ok(f"Telegram bot @{username}")


async def main_async() -> None:
    settings = get_settings()
    storage = Storage(settings.db_path)
    try:
        check_listing_urls()
        check_formatters()
        check_db(storage, settings)
        check_ai_pipeline(storage, settings)
        await check_ollama(settings)
        await check_telegram(settings)
    finally:
        storage.close()
    print("\n=== ALL CHECKS PASSED ===")


def main() -> None:
    asyncio.run(main_async())


if __name__ == "__main__":
    main()
