"""AI search modes by price tier — tuned for flip margin."""

from __future__ import annotations

from dataclasses import dataclass

from bot.models import CarListing


@dataclass(frozen=True)
class AIMode:
    id: str
    label: str
    button_text: str
    min_price: int
    max_price: int
    min_net_profit: int
    min_discount_pct: float
    min_gross_spread: int
    base_recon_cost: int
    resale_haircut_pct: float
    min_roi_pct: float
    emoji: str

    @property
    def price_range_label(self) -> str:
        return f"${self.min_price:,} – ${self.max_price:,}"


AI_MODES: dict[str, AIMode] = {
    "budget": AIMode(
        id="budget",
        label="Бюджет",
        button_text="💰 до $5k",
        min_price=500,
        max_price=5_000,
        min_net_profit=200,
        min_discount_pct=12.0,
        min_gross_spread=500,
        base_recon_cost=650,
        resale_haircut_pct=7.0,
        min_roi_pct=8.0,
        emoji="🟢",
    ),
    "mid": AIMode(
        id="mid",
        label="Средний",
        button_text="💰 $5–10k",
        min_price=5_001,
        max_price=10_000,
        min_net_profit=400,
        min_discount_pct=13.0,
        min_gross_spread=750,
        base_recon_cost=750,
        resale_haircut_pct=8.0,
        min_roi_pct=6.0,
        emoji="🟡",
    ),
    "premium": AIMode(
        id="premium",
        label="Премиум",
        button_text="💰 $10–15k",
        min_price=10_001,
        max_price=15_000,
        min_net_profit=650,
        min_discount_pct=10.0,
        min_gross_spread=1_100,
        base_recon_cost=850,
        resale_haircut_pct=9.0,
        min_roi_pct=5.0,
        emoji="🔵",
    ),
    "luxury": AIMode(
        id="luxury",
        label="Люкс",
        button_text="💰 $15–30k",
        min_price=15_001,
        max_price=30_000,
        min_net_profit=900,
        min_discount_pct=8.0,
        min_gross_spread=1_500,
        base_recon_cost=950,
        resale_haircut_pct=10.0,
        min_roi_pct=4.0,
        emoji="🟣",
    ),
}

AI_MODE_BUTTONS = {mode.button_text: mode.id for mode in AI_MODES.values()}


def get_ai_mode(mode_id: str) -> AIMode:
    mode = AI_MODES.get(mode_id)
    if mode is None:
        raise ValueError(f"Unknown AI mode: {mode_id}")
    return mode


def margin_score(listing: CarListing, mode: AIMode) -> float:
    net = listing.estimated_net_profit if listing.estimated_net_profit is not None else -5000
    roi = listing.flip_roi_pct or 0.0
    discount = listing.discount_pct or 0.0
    gross = listing.estimated_gross_profit or 0

    if mode.id == "budget":
        return net * 0.35 + roi * 18 + discount * 10 + gross * 0.08
    if mode.id == "mid":
        return net * 0.55 + roi * 12 + discount * 6 + gross * 0.12
    if mode.id == "premium":
        return net * 0.8 + roi * 6 + discount * 4 + gross * 0.15
    return net * 0.9 + roi * 4 + discount * 3 + gross * 0.18


def qualifies_for_mode(listing: CarListing, mode: AIMode) -> bool:
    from bot.junk_filter import is_junk_listing

    if listing.deal_rating not in {"hot", "good"}:
        return False
    if listing.price is None:
        return False
    if not mode.min_price <= listing.price <= mode.max_price:
        return False
    if is_junk_listing(title=listing.title, price=listing.price):
        return False

    net = listing.estimated_net_profit
    discount = listing.discount_pct or 0.0
    gross = listing.estimated_gross_profit
    roi = listing.flip_roi_pct or 0.0

    if net is not None and net >= mode.min_net_profit:
        return True
    if net is not None and net >= 0 and roi >= mode.min_roi_pct:
        return True
    if discount >= mode.min_discount_pct and (net is None or net >= -200):
        return True
    if listing.deal_rating == "hot" and gross is not None and gross >= mode.min_gross_spread:
        return True
    return False
