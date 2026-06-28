from urllib.parse import quote_plus

from bot.models import CarListing

BAD_VDP_HOSTS = ("autolist.com", "api.auto.dev", "auto.dev/listings")


def is_http_url(url: str | None) -> bool:
    if not url:
        return False
    return url.strip().lower().startswith(("http://", "https://"))


def is_bad_listing_url(url: str | None) -> bool:
    if not is_http_url(url):
        return True
    lowered = url.lower()
    return any(host in lowered for host in BAD_VDP_HOSTS)


def normalize_autodev_url(
    *,
    vdp: str | None,
    carfax_url: str | None,
    vin: str,
    year: int | None,
    make: str | None,
    model: str | None,
    city: str | None = None,
) -> str:
    if vdp and not is_bad_listing_url(vdp):
        return vdp

    if carfax_url:
        return carfax_url

    return google_search_url(
        year=year,
        make=make,
        model=model,
        vin=vin,
        city=city,
    )


def google_search_url(
    *,
    year: int | None = None,
    make: str | None = None,
    model: str | None = None,
    vin: str | None = None,
    city: str | None = None,
    title: str | None = None,
) -> str:
    parts = [str(p) for p in (year, make, model, title, vin, city, "Georgia", "for sale") if p]
    query = quote_plus(" ".join(parts))
    return f"https://www.google.com/search?q={query}"


def best_open_url(listing: CarListing) -> str:
    if listing.source == "Facebook Marketplace":
        if is_http_url(listing.url):
            return listing.url
        return google_search_url(
            year=listing.year,
            make=listing.make,
            model=listing.model,
            city=listing.city,
            title=listing.title,
        )

    if listing.source == "Auto.dev":
        if is_http_url(listing.url) and not is_bad_listing_url(listing.url):
            return listing.url
        if is_http_url(listing.carfax_url):
            return listing.carfax_url
        vin = listing.listing_id.removeprefix("ad-") if listing.listing_id.startswith("ad-") else None
        return google_search_url(
            year=listing.year,
            make=listing.make,
            model=listing.model,
            vin=vin,
            city=listing.city,
            title=listing.title,
        )

    if is_http_url(listing.url):
        return listing.url
    return google_search_url(
        year=listing.year,
        make=listing.make,
        model=listing.model,
        city=listing.city,
        title=listing.title,
    )
