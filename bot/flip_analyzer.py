"""Flip profit estimation and AI candidate selection."""

from __future__ import annotations

from collections import defaultdict

from bot.ai_modes import AIMode, margin_score, qualifies_for_mode
from bot.deal_analyzer import score_listings
from bot.models import CarListing

DEAL_RATINGS = {"hot", "good"}

SOURCE_RECON_EXTRA = {
    "Auto.dev": 250,
    "Copart": 1800,
    "Facebook Marketplace": 600,
    "Craigslist": 700,
    "Craigslist (Owner)": 700,
    "Craigslist (Dealer)": 400,
    "Craigslist (Cheapest)": 700,
    "Craigslist (Newest year)": 700,
}


def enrich_flip_estimates(
    listing: CarListing,
    *,
    base_recon_cost: int,
    fees_pct: float,
    resale_haircut_pct: float,
) -> None:
    if listing.price is None:
        return

    resale_basis = listing.adjusted_fair_price or listing.market_median
    if not resale_basis or resale_basis <= 0:
        return

    resale_price = int(resale_basis * (1 - resale_haircut_pct / 100))
    recon = base_recon_cost + SOURCE_RECON_EXTRA.get(listing.source, 500)
    if listing.listing_type == "auction":
        recon += 1200
    if listing.accidents is True:
        recon += 900

    fees = int(resale_price * fees_pct / 100)
    gross = resale_price - listing.price
    net = gross - recon - fees
    roi = (net / listing.price * 100) if listing.price > 0 else 0.0

    listing.estimated_resale = resale_price
    listing.estimated_recon_cost = recon
    listing.estimated_fees = fees
    listing.estimated_gross_profit = gross
    listing.estimated_net_profit = net
    listing.flip_roi_pct = round(roi, 1)


def enrich_all_flip_estimates(
    listings: list[CarListing],
    *,
    base_recon_cost: int,
    fees_pct: float,
    resale_haircut_pct: float,
) -> None:
    for listing in listings:
        enrich_flip_estimates(
            listing,
            base_recon_cost=base_recon_cost,
            fees_pct=fees_pct,
            resale_haircut_pct=resale_haircut_pct,
        )


def pick_ai_candidates(
    listings: list[CarListing],
    recent_ai_shown_ids: set[str],
    mode: AIMode,
    *,
    deal_threshold_pct: float,
    suspicious_threshold_pct: float,
    max_candidates: int,
    max_per_source: int,
    fees_pct: float,
) -> list[CarListing]:
    in_range = [
        listing
        for listing in listings
        if listing.price is not None and mode.min_price <= listing.price <= mode.max_price
    ]
    if not in_range:
        return []

    scored = score_listings(
        in_range,
        deal_threshold_pct=deal_threshold_pct,
        suspicious_threshold_pct=suspicious_threshold_pct,
    )
    enrich_all_flip_estimates(
        scored,
        base_recon_cost=mode.base_recon_cost,
        fees_pct=fees_pct,
        resale_haircut_pct=mode.resale_haircut_pct,
    )

    pools: dict[str, list[CarListing]] = defaultdict(list)
    for listing in scored:
        if listing.listing_id in recent_ai_shown_ids:
            continue
        if not qualifies_for_mode(listing, mode):
            continue
        pools[listing.source].append(listing)

    for source in pools:
        pools[source].sort(key=lambda item: margin_score(item, mode), reverse=True)
        pools[source] = pools[source][:max_per_source]

    if not pools:
        return []

    sources = sorted(
        pools.keys(),
        key=lambda name: margin_score(pools[name][0], mode) if pools[name] else -99999,
        reverse=True,
    )

    picked: list[CarListing] = []
    while len(picked) < max_candidates * 2 and any(pools.values()):
        for source in sources:
            if pools[source] and len(picked) < max_candidates * 2:
                picked.append(pools[source].pop(0))

    deduped = _dedupe_similar_listings(picked)
    deduped.sort(key=lambda item: margin_score(item, mode), reverse=True)
    return deduped[:max_candidates]


def _dedupe_similar_listings(listings: list[CarListing]) -> list[CarListing]:
    seen_keys: set[str] = set()
    unique: list[CarListing] = []
    for listing in listings:
        key = "|".join(
            str(part or "")
            for part in (listing.year, listing.make, listing.model, listing.price, listing.city)
        )
        if key in seen_keys:
            continue
        seen_keys.add(key)
        unique.append(listing)
    return unique


def candidate_source_summary(candidates: list[CarListing]) -> str:
    counts: dict[str, int] = defaultdict(int)
    for item in candidates:
        counts[item.source] += 1
    return ", ".join(f"{name}: {count}" for name, count in sorted(counts.items()))
