import html
import random

from bot.ai_judge import AIJudgment
from bot.models import CarListing

DEAL_LABELS = {
    "hot": "hot",
    "good": "good",
    "fair": "fair",
    "above": "above market",
    "suspicious": "suspicious",
    "unknown": "no comps",
}

VERDICT_LABELS = {
    "buy": "BUY",
    "inspect": "INSPECT",
    "skip": "SKIP",
}

RISK_LABELS = {
    "ok": "low",
    "scam": "scam",
    "salvage": "salvage",
    "rental": "rental",
    "high_mileage": "high miles",
    "thin_margin": "thin margin",
    "unknown": "unclear",
}


def _esc(value: str | int | None) -> str:
    if value is None:
        return "—"
    return html.escape(str(value))


def _money(value: int | None) -> str:
    return f"${value:,}" if value is not None else "—"


def format_welcome() -> str:
    return (
        "<b>Georgia Car Bot</b>\n"
        "<i>GA market · flip math · dry humor</i>\n\n"
        "База пополняется <b>сама до $30k</b> — Auto.dev, Craigslist, Facebook, Copart…\n\n"
        "<b>Четыре режима AI:</b>\n"
        "🟢 до <b>$5k</b> · 🟡 <b>$5–10k</b> · 🔵 <b>$10–15k</b> · 🟣 <b>$15–30k</b>\n\n"
        "Жми режим — получишь лучшие флипы с AI-разбором по марже."
    )


def format_goodbye() -> str:
    return (
        "<b>Отписка включена.</b>\n"
        "Больше не будем присылать сделки.\n"
        "Вернуться: /start"
    )


def format_listing(
    listing: CarListing,
    judgment: AIJudgment | None = None,
    *,
    ai_mode: bool = False,
    mode_label: str | None = None,
) -> str:
    mileage = f"{listing.mileage:,} mi" if listing.mileage else "mileage n/a"
    vehicle = " · ".join(
        part
        for part in (
            str(listing.year) if listing.year else None,
            listing.make,
            listing.model,
        )
        if part
    )

    lines = [
        f"<b>{_esc(listing.title)}</b>",
        f"{_esc(listing.source)} · {_esc(listing.city)}, GA",
    ]
    if mode_label:
        lines.append(f"<i>Режим: {_esc(mode_label)}</i>")
    lines.append("")
    lines.append(f"Ask: <b>{_money(listing.price)}</b>  ·  {mileage}")
    if vehicle:
        lines.append(f"Spec: {_esc(vehicle)}")

    if listing.adjusted_fair_price and listing.discount_pct is not None:
        lines.append(
            f"Market fair ~{_money(listing.adjusted_fair_price)} "
            f"({listing.discount_pct:+.1f}% vs ask)"
        )
    elif listing.market_median:
        comps = f", {listing.market_samples} comps" if listing.market_samples else ""
        lines.append(f"Market median {_money(listing.market_median)}{comps}")

    if listing.estimated_net_profit is not None:
        lines.extend(
            [
                "",
                "<b>Flip model</b>",
                f"Resale ~{_money(listing.estimated_resale)}",
                f"Recon/fees ~{_money((listing.estimated_recon_cost or 0) + (listing.estimated_fees or 0))}",
                f"Net profit ~<b>{_money(listing.estimated_net_profit)}</b>"
                + (f" ({listing.flip_roi_pct:.0f}% ROI)" if listing.flip_roi_pct else ""),
            ]
        )

    if listing.analysis_notes:
        lines.append(f"Flags: {_esc(' · '.join(listing.analysis_notes[:3]))}")

    if ai_mode and judgment:
        lines.extend(
            [
                "",
                f"<b>AI · {VERDICT_LABELS.get(judgment.verdict, judgment.verdict)}</b> "
                f"({judgment.confidence * 100:.0f}% · risk: {RISK_LABELS.get(judgment.risk, judgment.risk)})",
                _esc(judgment.reason_ru),
                f"<b>Profit:</b> {_esc(judgment.profit_take_ru)}",
            ]
        )
        if judgment.net_profit_usd is not None:
            lines.append(f"AI net: <b>{_money(judgment.net_profit_usd)}</b> → resale {_money(judgment.resale_usd)}")
        lines.append(f"<i>{_esc(judgment.punchline_ru)}</i>")

    return "\n".join(lines)


def format_status(
    *,
    subscribers: int,
    seen_listings: int,
    collect_max_price: int,
    collect_min_year: int,
    ai_min_year: int,
    interval_minutes: int,
    autodev_enabled: bool,
    ebay_enabled: bool,
    govdeals_enabled: bool,
    bat_enabled: bool,
    copart_enabled: bool,
    facebook_enabled: bool,
    facebook_notify: bool,
    scheduled_scan: bool,
    auto_collect: bool,
    collect_interval_hours: int,
    ai_enabled: bool,
    ai_model: str,
    deal_threshold_pct: float,
    autodev_new_pages: int,
    autodev_market_pages: int,
    craigslist_cities: int,
    market_listings: int,
    db_by_source: dict[str, int] | None = None,
    flip_min_net_profit: int = 400,
) -> str:
    db_by_source = db_by_source or {}
    source_lines = []
    for name in ("Auto.dev", "Craigslist", "Facebook Marketplace", "Copart", "Bring a Trailer", "GovDeals"):
        if name in db_by_source:
            source_lines.append(f"  {name}: {db_by_source[name]:,}")

    ai_line = f"AI: <b>on</b> ({_esc(ai_model)})" if ai_enabled else "AI: off"

    return (
        "<b>Status</b>\n\n"
        f"Subscribers: {subscribers}\n"
        f"Sent alerts: {seen_listings}\n"
        f"Database: {market_listings:,} listings\n\n"
        f"<b>Auto-collect:</b> {_money(collect_max_price)} cap, year ≥{collect_min_year}\n"
        f"{'on' if auto_collect else 'off'}"
        + (f", every {collect_interval_hours} h" if auto_collect else "")
        + "\n"
        f"<b>AI search:</b> 4 tiers up to $30k, year ≥{ai_min_year}\n"
        f"Scan: {interval_minutes} min"
        + (" (auto on)" if scheduled_scan else " (off)")
        + "\n"
        f"Deal threshold: {deal_threshold_pct:.0f}% below fair\n"
        f"Min flip profit: {_money(flip_min_net_profit)}\n\n"
        + ("<b>In database:</b>\n" + "\n".join(source_lines) + "\n\n" if source_lines else "")
        + f"Live sources: Auto.dev, Craigslist"
        + (", Facebook→DB only" if facebook_enabled and not facebook_notify else "")
        + (", Facebook→chat" if facebook_enabled and facebook_notify else "")
        + (", Copart" if copart_enabled else "")
        + (", BaT" if bat_enabled else "")
        + (", GovDeals" if govdeals_enabled else "")
        + (", eBay" if ebay_enabled else "")
        + f"\nCraigslist cities: {craigslist_cities}\n"
        + ai_line
    )


def format_database(db_stats: dict, bot_stats: dict) -> str:
    lines = [
        "<b>Database</b>",
        f"Active listings: <b>{db_stats['total_active']:,}</b>",
        f"Collect cap: <b>до $30,000</b> (year ≥2000)",
    ]
    if db_stats.get("max_listing_price"):
        lines.append(f"Max price in DB: <b>${db_stats['max_listing_price']:,}</b>")
    lines.extend(["", "<b>By source:</b>"])
    if db_stats.get("by_source"):
        for source, count in sorted(db_stats["by_source"].items(), key=lambda x: -x[1]):
            lines.append(f"  {_esc(source)}: {count:,}")
    else:
        lines.append("  empty — жди авто-сбор (обычно в фоне)")

    if db_stats.get("price_bands"):
        lines.extend(["", "<b>By price (AI tiers):</b>"])
        for label, count in db_stats["price_bands"]:
            lines.append(f"  {_esc(label)}: {count:,}")

    fb_count = (db_stats.get("by_source") or {}).get("Facebook Marketplace", 0)
    if fb_count == 0:
        lines.extend(
            [
                "",
                "<i>Facebook в базе пока 0 — подтянется при авто-сборе.</i>",
            ]
        )

    last = db_stats.get("last_run")
    if last:
        lines.extend(
            [
                "",
                "<b>Last collect:</b>",
                f"  fetched {last.get('fetched', 0):,}",
                f"  new {last.get('inserted', 0):,}",
                f"  updated {last.get('updated', 0):,}",
                f"  at {last.get('finished_at', '?')}",
            ]
        )

    lines.extend(
        [
            "",
            f"Alerts sent: {bot_stats['seen_listings']}",
            "",
            "Жми AI-режим ($5k / $5–10k / $10–15k / $15–30k) — разбор по марже.",
        ]
    )
    return "\n".join(lines)


def format_scan_summary(listings: list[CarListing]) -> str:
    sources: dict[str, int] = {}
    ratings: dict[str, int] = {}
    for listing in listings:
        sources[listing.source] = sources.get(listing.source, 0) + 1
        ratings[listing.deal_rating] = ratings.get(listing.deal_rating, 0) + 1

    source_text = ", ".join(f"{name}: {count}" for name, count in sorted(sources.items()))
    rating_text = ", ".join(f"{DEAL_LABELS.get(k, k)}: {v}" for k, v in sorted(ratings.items()))

    return (
        "<b>Scan done</b>\n"
        f"Checked: {len(listings)}\n"
        f"Sources → {_esc(source_text)}\n"
        f"Ratings → {_esc(rating_text)}"
    )


def format_deals_empty(mode_label: str, price_range: str) -> str:
    return (
        f"<b>Нет сделок — {mode_label}</b> ({price_range})\n"
        "Либо всё уже показывали, либо рынок в этом диапазоне пуст.\n"
        "База обновляется в фоне — попробуй другой режим или позже."
    )


def format_deals_start(mode_label: str, price_range: str) -> str:
    return (
        f"<b>AI flip · {mode_label}</b> ({price_range})\n"
        "Сортирую по марже: net profit → ROI → скидка к рынку.\n"
        "Ollama режет мусор, оставляет inspect/buy.\n\n"
        "<i>Ответ придёт отдельно. Бот не блокируется.</i>"
    )


def format_task_busy(task_name: str) -> str:
    labels = {
        "deals": "AI-сделки",
        "scan": "Скан",
        "collect": "Collect",
        "auctions": "Аукционы",
    }
    return f"Уже выполняется: <b>{labels.get(task_name, task_name)}</b>. Подожди."


def format_scan_start() -> str:
    return "Скан live-источников (Auto.dev, Craigslist). Facebook — только в базу через Collect."


def format_collect_start() -> str:
    return "Collect: подтягиваю всю базу, включая Facebook Marketplace…"


def format_auctions_start() -> str:
    return "Скан аукционов: Copart, BaT, GovDeals, eBay…"


def format_deals_summary(
    mode_label: str,
    candidate_count: int,
    source_summary: str,
    approved_count: int,
) -> str:
    return (
        f"<b>{mode_label} — готово.</b>\n"
        f"Кандидатов: {candidate_count} ({_esc(source_summary)}).\n"
        f"AI одобрил: <b>{approved_count}</b> (сортировка по марже)."
    )


def format_ai_mode_picker() -> str:
    return (
        "<b>Выбери ценовой режим AI</b>\n"
        "<i>База собрана до $30k — выбирай свой диапазон</i>\n\n"
        "🟢 <b>до $5k</b> — макс. ROI\n"
        "🟡 <b>$5–10k</b> — баланс\n"
        "🔵 <b>$10–15k</b> — солидная маржа\n"
        "🟣 <b>$15–30k</b> — крупный flip"
    )


def format_feedback_yes() -> str:
    return random.choice(
        [
            "Записал. Carfax — ваш новый лучший друг.",
            "Ок. Надеюсь, машина не разочарует так же быстро, как Tinder.",
            "Пометил. Profit на бумаге — это ещё не profit в гараже.",
        ]
    )


def format_feedback_no() -> str:
    return random.choice(
        [
            "Skip. Иногда лучшая сделка — та, которую не сделал.",
            "В корзину. Маржа слабее, чем оправдания продавца.",
            "Отклонено. Ryzen одобряет ваше сомнение.",
        ]
    )


def format_collection_result(result, db_stats: dict) -> str:
    sources = ", ".join(f"{name}: {count}" for name, count in sorted(result.by_source.items()))
    return (
        "<b>Collect finished</b>\n\n"
        f"Fetched: {result.fetched:,}\n"
        f"New: {result.inserted:,}\n"
        f"Updated: {result.updated:,}\n\n"
        f"Sources → {_esc(sources)}\n\n"
        f"Database: {db_stats['total_active']:,}\n"
        "<i>Теперь AI видит Facebook/Copart, если они подтянулись.</i>"
    )
