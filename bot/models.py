from dataclasses import dataclass


@dataclass
class CarListing:
    listing_id: str
    title: str
    url: str
    price: int | None
    city: str
    mileage: int | None = None
    image_url: str | None = None
    source: str = "Unknown"
    make: str | None = None
    model: str | None = None
    year: int | None = None
    market_median: int | None = None
    market_median_mileage: int | None = None
    adjusted_fair_price: int | None = None
    market_samples: int = 0
    discount_pct: float | None = None
    deal_rating: str = "unknown"
    listing_type: str = "retail"
    current_bid: int | None = None
    auction_end: str | None = None
    accidents: bool | None = None
    owner_count: int | None = None
    carfax_url: str | None = None
    analysis_notes: list[str] | None = None
    ai_verdict: str | None = None
    ai_confidence: float | None = None
    ai_risk: str | None = None
    ai_reason_ru: str | None = None
    ai_roast_ru: str | None = None
    estimated_resale: int | None = None
    estimated_recon_cost: int | None = None
    estimated_fees: int | None = None
    estimated_gross_profit: int | None = None
    estimated_net_profit: int | None = None
    flip_roi_pct: float | None = None
