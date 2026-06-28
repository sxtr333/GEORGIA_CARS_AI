import asyncio
import json
import logging
import re
from pathlib import Path
from urllib.parse import urlencode

from bot.config import GEORGIA_FB_MARKETPLACES
from bot.deal_analyzer import parse_mileage, parse_vehicle_from_title, KNOWN_MAKES
from bot.models import CarListing

logger = logging.getLogger(__name__)

NON_CAR_RE = re.compile(
    r"\b(atv|utv|trailer|gooseneck|golf cart|club car|dirt bike|snowmobile|"
    r"polaris|harley|kawasaki kfx|talaria|aprilia|artic cat|5x8 enclosed)\b",
    re.I,
)
PRICE_RE = re.compile(r"\$[\d,]+")
ITEM_ID_RE = re.compile(r"/marketplace/item/(\d+)")

EXTRACT_JS = """
() => {
  const out = [];
  const seen = new Set();
  for (const a of document.querySelectorAll('a[href*="/marketplace/item/"]')) {
    const href = (a.href || '').split('?')[0];
    if (!href || seen.has(href)) continue;
    seen.add(href);
    const label = a.getAttribute('aria-label') || '';
    let cardText = label;
    let node = a;
    for (let i = 0; i < 8 && node; i++) {
      const t = (node.innerText || '').replace(/\\s+/g, ' ').trim();
      if (t.length > cardText.length && t.length < 700) cardText = t;
      node = node.parentElement;
    }
    const img = a.querySelector('img') || node?.querySelector('img');
    out.push({
      href,
      label,
      text: cardText.slice(0, 320),
      image: img?.src || null,
    });
  }
  return out;
}
"""

PRICE_FROM_PAGE_JS = """
() => {
  const meta = document.querySelector('meta[property="product:price:amount"]');
  if (meta?.content) {
    const n = parseInt(meta.content, 10);
    if (n > 0) return n;
  }
  const text = (document.body?.innerText || '').slice(0, 8000);
  const matches = [...text.matchAll(/\\$([\\d,]+)/g)].map((m) => parseInt(m[1].replace(/,/g, ''), 10));
  const reasonable = matches.filter((n) => n >= 300 && n <= 150000);
  return reasonable.length ? reasonable[0] : null;
}
"""


async def fetch_facebook_listings(
    max_price: int,
    min_year: int,
    *,
    email: str | None = None,
    password: str | None = None,
    storage_state_path: Path | None = None,
    cookies_path: Path | None = None,
    max_results: int = 40,
    max_scrolls: int = 4,
    max_per_city: int | None = None,
    headless: bool = True,
) -> list[CarListing]:
    try:
        from playwright.async_api import async_playwright
    except ImportError as exc:
        logger.warning("Playwright not installed: %s", exc)
        return []

    listings: list[CarListing] = []
    seen_ids: set[str] = set()

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=headless)
        context = await _create_context(
            browser,
            storage_state_path=storage_state_path,
            cookies_path=cookies_path,
        )
        page = await context.new_page()

        logged_in = await _ensure_logged_in(page, email=email, password=password)
        if not logged_in:
            logger.warning(
                "Facebook: not logged in. Run `python -m bot.fb_login` and save session first."
            )
            await browser.close()
            return []

        if storage_state_path:
            await _save_storage_state(context, storage_state_path)

        for city_name, slug in GEORGIA_FB_MARKETPLACES:
            city_limit = max_per_city if max_per_city is not None else max_results
            if max_per_city is None and len(listings) >= max_results:
                break

            search_url = _build_search_url(slug, max_price=max_price, min_year=min_year)
            try:
                await page.goto(search_url, wait_until="domcontentloaded", timeout=90000)
                await page.wait_for_timeout(2500)
                await _dismiss_popups(page)
                rows = await _collect_rows(page, max_scrolls=max_scrolls)
            except Exception as exc:
                logger.warning("Facebook Marketplace failed for %s: %s", city_name, exc)
                continue

            city_added = 0
            for row in rows:
                listing = _parse_row(row, city_name=city_name, min_year=min_year, max_price=max_price)
                if listing is None or listing.listing_id in seen_ids:
                    continue
                seen_ids.add(listing.listing_id)
                listings.append(listing)
                city_added += 1
                if city_added >= city_limit:
                    break
                if max_per_city is None and len(listings) >= max_results:
                    break

            if city_added:
                logger.info("Facebook Marketplace %s: %s listings", city_name, city_added)

            await asyncio.sleep(0.8)

        if storage_state_path:
            await _save_storage_state(context, storage_state_path)

        await _enrich_fb_prices(page, listings, max_enrich=60)

        await browser.close()

    if listings:
        logger.info("Facebook Marketplace total: %s listings", len(listings))
    else:
        logger.info("Facebook Marketplace: no listings parsed")
    return listings


async def login_and_save_state(
    *,
    email: str | None,
    password: str | None,
    storage_state_path: Path,
    cookies_path: Path | None = None,
    headed: bool = True,
    wait_seconds: int = 120,
) -> bool:
    try:
        from playwright.async_api import async_playwright
    except ImportError as exc:
        logger.error("Playwright not installed: %s", exc)
        return False

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=not headed)
        context = await _create_context(
            browser,
            storage_state_path=storage_state_path if storage_state_path.exists() else None,
            cookies_path=cookies_path,
        )
        page = await context.new_page()

        if email and password:
            await _login_with_password(page, email=email, password=password)
            await page.goto(
                "https://www.facebook.com/marketplace/atlanta/vehicles",
                wait_until="domcontentloaded",
                timeout=90000,
            )
            await page.wait_for_timeout(2500)
        else:
            await page.goto("https://www.facebook.com/login", wait_until="domcontentloaded", timeout=90000)

        if await _is_logged_in(page):
            storage_state_path.parent.mkdir(parents=True, exist_ok=True)
            await context.storage_state(path=str(storage_state_path))
            logger.info("Facebook session saved to %s", storage_state_path)
            await browser.close()
            return True

        if headed and not email:
            logger.warning(
                "Manual login mode: complete login in the browser window "
                "(2FA/checkpoint if needed)."
            )
        elif email:
            logger.info(
                "Waiting for Facebook login to finish (2FA/checkpoint if needed). "
                "Waiting up to %s seconds...",
                wait_seconds,
            )
        else:
            logger.info(
                "Waiting up to %s seconds for login...",
                wait_seconds,
            )

        deadline = asyncio.get_event_loop().time() + wait_seconds
        last_status = ""
        while asyncio.get_event_loop().time() < deadline:
            if await _is_logged_in(page):
                break
            status = await _login_page_status(page)
            if status != last_status:
                logger.info("Facebook page status: %s", status)
                last_status = status
            await page.wait_for_timeout(2000)

        if not await _is_logged_in(page):
            status = await _login_page_status(page)
            screenshot_path = storage_state_path.parent / "fb_login_failed.png"
            try:
                await page.screenshot(path=str(screenshot_path), full_page=True)
                logger.error(
                    "Facebook login timed out (status: %s). Screenshot: %s",
                    status,
                    screenshot_path,
                )
            except Exception as exc:
                logger.error("Facebook login timed out (status: %s). Screenshot failed: %s", status, exc)
            await browser.close()
            return False

        storage_state_path.parent.mkdir(parents=True, exist_ok=True)
        await context.storage_state(path=str(storage_state_path))
        logger.info("Facebook session saved to %s", storage_state_path)
        await browser.close()
        return True


async def _create_context(browser, *, storage_state_path: Path | None, cookies_path: Path | None):
    kwargs: dict = {
        "locale": "en-US",
        "user_agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        ),
    }
    if storage_state_path and storage_state_path.exists():
        kwargs["storage_state"] = str(storage_state_path)

    context = await browser.new_context(**kwargs)

    if cookies_path and cookies_path.exists():
        cookies = _load_cookies(cookies_path)
        if cookies:
            await context.add_cookies(cookies)

    return context


async def _ensure_logged_in(page, *, email: str | None, password: str | None) -> bool:
    await page.goto(
        "https://www.facebook.com/marketplace/atlanta/vehicles",
        wait_until="domcontentloaded",
        timeout=90000,
    )
    await page.wait_for_timeout(2000)

    if await _is_logged_in(page):
        return True

    if email and password:
        await _login_with_password(page, email=email, password=password)
        await page.goto(
            "https://www.facebook.com/marketplace/atlanta/vehicles",
            wait_until="domcontentloaded",
            timeout=90000,
        )
        await page.wait_for_timeout(2500)

    return await _is_logged_in(page)


async def _login_with_password(page, *, email: str, password: str) -> None:
    await page.goto("https://www.facebook.com/login", wait_until="domcontentloaded", timeout=90000)
    await page.wait_for_timeout(1500)

    email_input = page.locator('input[name="email"]')
    pass_input = page.locator('input[name="pass"]')
    if await email_input.count():
        await email_input.fill(email)
    if await pass_input.count():
        await pass_input.fill(password)

    login_button = page.locator('button[name="login"], #loginbutton')
    if await login_button.count():
        await login_button.first.click()
        await page.wait_for_timeout(5000)


async def _is_logged_in(page) -> bool:
    cookies = await page.context.cookies("https://www.facebook.com")
    cookie_names = {item.get("name") for item in cookies}
    if "c_user" in cookie_names and "xs" in cookie_names:
        return True

    return await page.evaluate(
        """
        () => {
          const hasLogin = !!document.querySelector('input[name="email"], input[name="pass"], #loginbutton');
          const hasMarketplace = document.querySelectorAll('a[href*="/marketplace/item/"]').length > 0;
          const hasProfileMenu = !!document.querySelector('[aria-label="Your profile"], [aria-label="Account"]');
          const onCheckpoint = /checkpoint|two-factor|confirm your identity|security check/i.test(
            (document.body?.innerText || '').slice(0, 4000)
          );
          const onMarketplace = window.location.pathname.includes('/marketplace');
          return !hasLogin && !onCheckpoint && (hasMarketplace || onMarketplace || hasProfileMenu);
        }
        """
    )


async def _login_page_status(page) -> str:
    return await page.evaluate(
        """
        () => {
          const url = window.location.href;
          const text = (document.body?.innerText || '').slice(0, 2000).toLowerCase();
          if (text.includes('checkpoint') || text.includes('confirm your identity')) return 'checkpoint';
          if (text.includes('two-factor') || text.includes('login code') || text.includes('authentication app')) {
            return 'two_factor';
          }
          if (document.querySelector('input[name="email"], input[name="pass"], #loginbutton')) return 'login_form';
          if (window.location.pathname.includes('/marketplace')) return 'marketplace';
          if (text.includes('incorrect') || text.includes('wrong password')) return 'bad_credentials';
          return 'unknown (' + url + ')';
        }
        """
    )


async def _dismiss_popups(page) -> None:
    for label in ["Allow all cookies", "Accept All", "Only allow essential cookies", "Not now"]:
        button = page.get_by_role("button", name=label)
        if await button.count():
            try:
                await button.first.click(timeout=2000)
                await page.wait_for_timeout(800)
            except Exception:
                pass


async def _collect_rows(page, *, max_scrolls: int) -> list[dict]:
    rows: list[dict] = []
    seen_hrefs: set[str] = set()

    for _ in range(max_scrolls):
        batch = await page.evaluate(EXTRACT_JS)
        for row in batch:
            href = row.get("href", "")
            if href in seen_hrefs:
                continue
            seen_hrefs.add(href)
            rows.append(row)

        await page.mouse.wheel(0, 2500)
        await page.wait_for_timeout(1500)

    return rows


def _build_search_url(slug: str, *, max_price: int, min_year: int) -> str:
    params = {
        "maxPrice": max_price,
        "minPrice": 500,
        "minYear": min_year,
        "sortBy": "creation_time_descend",
        "exact": "false",
    }
    return f"https://www.facebook.com/marketplace/{slug}/vehicles?{urlencode(params)}"


def _parse_row(
    row: dict,
    *,
    city_name: str,
    min_year: int,
    max_price: int,
) -> CarListing | None:
    url = row.get("href") or ""
    match = ITEM_ID_RE.search(url)
    if not match:
        return None

    item_id = match.group(1)
    label = row.get("label") or ""
    text = row.get("text") or label
    if not text:
        return None

    price = _extract_price(label or text)
    if price is not None and price > max_price:
        return None

    title = _extract_title(label, text)
    if NON_CAR_RE.search(title):
        return None

    make, model, year = parse_vehicle_from_title(title)
    if make and make not in KNOWN_MAKES:
        return None
    if year is not None and year < min_year:
        return None

    location = _extract_location(label, text) or city_name
    mileage = parse_mileage(text)

    return CarListing(
        listing_id=f"fb-{item_id}",
        title=title,
        url=url,
        price=price,
        city=location,
        mileage=mileage,
        image_url=row.get("image"),
        source="Facebook Marketplace",
        make=make,
        model=model,
        year=year,
        listing_type="retail",
    )


def _extract_price(text: str) -> int | None:
    values: list[int] = []
    for match in PRICE_RE.finditer(text):
        digits = match.group(0).replace("$", "").replace(",", "")
        try:
            val = int(digits)
        except ValueError:
            continue
        if 300 <= val <= 150_000:
            values.append(val)
    return values[0] if values else None


async def _enrich_fb_prices(page, listings: list[CarListing], *, max_enrich: int) -> None:
    missing = [listing for listing in listings if listing.price is None]
    if not missing:
        return

    enriched = 0
    for listing in missing[:max_enrich]:
        try:
            await page.goto(listing.url, wait_until="domcontentloaded", timeout=45000)
            await page.wait_for_timeout(1200)
            price = await page.evaluate(PRICE_FROM_PAGE_JS)
            if isinstance(price, int) and 300 <= price <= 150_000:
                listing.price = price
                enriched += 1
        except Exception as exc:
            logger.debug("Facebook price enrich failed for %s: %s", listing.listing_id, exc)
        await asyncio.sleep(0.4)

    if enriched:
        logger.info("Facebook: enriched prices for %s/%s listings", enriched, len(missing))


def _extract_title(label: str, text: str) -> str:
    if label:
        parts = [part.strip() for part in label.split(",") if part.strip()]
        for part in parts:
            if not part.startswith("$") and not re.search(r"\bmi\b", part, re.I):
                return part[:120]
    lines = [line.strip() for line in text.split("$", 1)[0].splitlines() if line.strip()]
    return lines[0][:120] if lines else "Facebook Marketplace vehicle"


def _extract_location(label: str, text: str) -> str | None:
    for blob in (label, text):
        parts = [part.strip() for part in blob.split(",") if part.strip()]
        for part in reversed(parts):
            if part.startswith("$"):
                continue
            if re.search(r"\b\d{4}\b", part) and len(part) < 40:
                continue
            if len(part) < 60:
                return part
    return None


def _load_cookies(path: Path) -> list[dict]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("Facebook cookies file invalid (%s): %s", path, exc)
        return []

    if isinstance(payload, dict) and "cookies" in payload:
        payload = payload["cookies"]
    if not isinstance(payload, list):
        return []

    cookies: list[dict] = []
    for item in payload:
        if not isinstance(item, dict) or not item.get("name") or not item.get("value"):
            continue
        cookie = dict(item)
        if "domain" not in cookie:
            cookie["domain"] = ".facebook.com"
        if "path" not in cookie:
            cookie["path"] = "/"
        cookies.append(cookie)
    return cookies


async def _save_storage_state(context, path: Path) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        await context.storage_state(path=str(path))
    except Exception as exc:
        logger.warning("Could not save Facebook session to %s: %s", path, exc)
