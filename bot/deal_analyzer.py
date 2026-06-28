import re
from statistics import median

from bot.models import CarListing

MAKE_MODEL_YEAR_RE = re.compile(
    r"^\s*((?:19|20)\d{2})\s+([A-Za-z0-9-]+)\s+(.+?)(?:\s+-\s+|\s*$)",
    re.IGNORECASE,
)
MILEAGE_RE = re.compile(
    r"(\d{1,3})[,.]?(\d{3})\s*(?:mi|miles|mile)\b",
    re.IGNORECASE,
)

KNOWN_MAKES = {
    "acura", "audi", "bmw", "buick", "cadillac", "chevrolet", "chevy", "chrysler",
    "dodge", "ford", "gmc", "honda", "hyundai", "infiniti", "jeep", "kia", "lexus",
    "lincoln", "mazda", "mercedes", "mercedes-benz", "mini", "mitsubishi", "nissan",
    "pontiac", "ram", "subaru", "tesla", "toyota", "volkswagen", "vw", "volvo",
}

MILEAGE_ADJUST_PER_10K = 150


def normalize_make(raw: str) -> str:
    value = raw.strip().lower()
    if value == "chevy":
        return "chevrolet"
    if value == "vw":
        return "volkswagen"
    if value == "mercedes-benz":
        return "mercedes"
    return value


def normalize_model(raw: str) -> str:
    model = raw.strip().lower()
    model = re.split(r"\s[-(/]", model, maxsplit=1)[0]
    model = re.sub(r"\s+", " ", model).strip()
    return model


def parse_vehicle_from_title(title: str) -> tuple[str | None, str | None, int | None]:
    match = MAKE_MODEL_YEAR_RE.match(title.strip())
    if not match:
        return None, None, None

    year = int(match.group(1))
    make = normalize_make(match.group(2))
    model = normalize_model(match.group(3))

    if make not in KNOWN_MAKES and len(make) < 2:
        return None, None, year

    return make, model, year


def parse_mileage(text: str) -> int | None:
    match = MILEAGE_RE.search(text)
    if not match:
        return None
    return int(match.group(1) + match.group(2))


def _group_key(make: str, model: str, year: int) -> str:
    return f"{make}|{model}|{year}"


class _MarketGroup:
    __slots__ = ("prices", "mileages")

    def __init__(self) -> None:
        self.prices: list[int] = []
        self.mileages: list[int] = []


def _build_market_groups(listings: list[CarListing]) -> dict[str, _MarketGroup]:
    groups: dict[str, _MarketGroup] = {}
    for listing in listings:
        if listing.price is None or listing.make is None or listing.model is None or listing.year is None:
            continue
        key = _group_key(listing.make, listing.model, listing.year)
        group = groups.setdefault(key, _MarketGroup())
        group.prices.append(listing.price)
        if listing.mileage is not None:
            group.mileages.append(listing.mileage)
    return groups


def _lookup_market(
    make: str,
    model: str,
    year: int,
    groups: dict[str, _MarketGroup],
    min_samples: int,
) -> tuple[float | None, float | None, int]:
    for candidate_year in (year, year - 1, year + 1):
        group = groups.get(_group_key(make, model, candidate_year))
        if group and len(group.prices) >= min_samples:
            mileage_median = median(group.mileages) if group.mileages else None
            return median(group.prices), mileage_median, len(group.prices)
    return None, None, 0


def _adjusted_fair_price(
    market_median: float,
    listing_mileage: int | None,
    market_mileage: float | None,
) -> int:
    if listing_mileage is None or market_mileage is None:
        return int(market_median)

    mileage_delta = listing_mileage - market_mileage
    adjustment = (mileage_delta / 10_000) * MILEAGE_ADJUST_PER_10K
    return max(int(market_median - adjustment), 500)


def _build_analysis_notes(listing: CarListing) -> list[str]:
    notes: list[str] = []

    if listing.accidents is True:
        notes.append("Accident reported")
    elif listing.accidents is False:
        notes.append("No accidents reported")

    if listing.owner_count is not None:
        if listing.owner_count <= 1:
            notes.append(f"{listing.owner_count} owner")
        else:
            notes.append(f"{listing.owner_count} owners")

    if (
        listing.mileage is not None
        and listing.market_median_mileage is not None
    ):
        delta = listing.mileage - listing.market_median_mileage
        if delta <= -20_000:
            notes.append(f"{abs(delta):,} mi below market avg mileage")
        elif delta >= 20_000:
            notes.append(f"{delta:,} mi above market avg mileage")

    if listing.price is not None and listing.mileage and listing.mileage > 0:
        per_10k = listing.price / (listing.mileage / 10_000)
        notes.append(f"${per_10k:,.0f} per 10k miles")

    return notes


def enrich_listing_metadata(listing: CarListing) -> CarListing:
    if not (listing.make and listing.model and listing.year):
        make, model, year = parse_vehicle_from_title(listing.title)
        listing.make = listing.make or make
        listing.model = listing.model or model
        listing.year = listing.year or year

    if listing.mileage is None:
        listing.mileage = parse_mileage(listing.title)

    return listing


def score_listings(
    listings: list[CarListing],
    *,
    deal_threshold_pct: float,
    suspicious_threshold_pct: float,
    min_samples: int = 3,
) -> list[CarListing]:
    enriched = [enrich_listing_metadata(listing) for listing in listings]
    groups = _build_market_groups(enriched)

    for listing in enriched:
        if (
            listing.price is None
            or listing.make is None
            or listing.model is None
            or listing.year is None
        ):
            listing.deal_rating = "unknown"
            listing.analysis_notes = _build_analysis_notes(listing)
            continue

        market_median, market_mileage, sample_size = _lookup_market(
            listing.make,
            listing.model,
            listing.year,
            groups,
            min_samples,
        )
        if market_median is None or market_median <= 0:
            listing.deal_rating = "unknown"
            listing.analysis_notes = _build_analysis_notes(listing)
            continue

        listing.market_median = int(market_median)
        listing.market_samples = sample_size
        if market_mileage is not None:
            listing.market_median_mileage = int(market_mileage)

        listing.adjusted_fair_price = _adjusted_fair_price(
            market_median,
            listing.mileage,
            market_mileage,
        )
        listing.discount_pct = round(
            (1 - listing.price / listing.adjusted_fair_price) * 100,
            1,
        )
        listing.analysis_notes = _build_analysis_notes(listing)

        if listing.discount_pct >= suspicious_threshold_pct:
            listing.deal_rating = "suspicious"
        elif listing.discount_pct >= deal_threshold_pct:
            listing.deal_rating = "hot"
        elif listing.discount_pct >= deal_threshold_pct / 2:
            listing.deal_rating = "good"
        elif listing.discount_pct >= -5:
            listing.deal_rating = "fair"
        else:
            listing.deal_rating = "above"

    enriched.sort(key=_sort_key)
    return enriched


def _sort_key(listing: CarListing) -> tuple[int, float, int]:
    rating_order = {
        "hot": 0,
        "good": 1,
        "fair": 2,
        "unknown": 3,
        "above": 4,
        "suspicious": 5,
    }
    discount = listing.discount_pct if listing.discount_pct is not None else -999
    price = listing.price if listing.price is not None else 10**9
    return (rating_order.get(listing.deal_rating, 99), -discount, price)
