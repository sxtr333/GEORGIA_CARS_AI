import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")


@dataclass(frozen=True)
class Settings:
    bot_token: str
    max_price: int
    min_year: int
    check_interval_minutes: int
    autodev_api_key: str | None
    ebay_client_id: str | None
    ebay_client_secret: str | None
    enable_govdeals: bool
    enable_bat: bool
    enable_copart: bool
    enable_facebook: bool
    enable_facebook_notify: bool
    enable_scheduled_scan: bool
    enable_auto_collect: bool
    enable_govdeals_playwright: bool
    enable_playwright: bool
    playwright_max_per_city: int
    playwright_max_per_mode: int
    playwright_max_pages: int
    autodev_new_pages: int
    autodev_market_pages: int
    ebay_limit: int
    bat_max_results: int
    copart_max_results: int
    copart_pages_per_yard: int
    govdeals_max_results: int
    fb_max_results: int
    fb_max_scrolls: int
    collect_fb_max_per_city: int
    fb_email: str | None
    fb_password: str | None
    fb_storage_state_path: Path
    fb_cookies_path: Path | None
    collect_max_price: int
    collect_min_year: int
    collect_max_pages: int
    collect_pages_per_band: int
    collect_pages_per_zip: int
    collect_zip_distance: int
    collect_interval_hours: int
    deal_threshold_pct: float
    suspicious_threshold_pct: float
    db_path: Path
    enable_ai_judge: bool
    ollama_url: str
    ollama_model: str
    ai_max_candidates: int
    ai_max_results: int
    ai_min_confidence: float
    ai_request_timeout_sec: int
    ai_total_timeout_sec: int
    ai_gpu_parallel: int
    ai_gpu_layers: int
    cpu_limit_pct: float
    cuda_device_id: int
    flip_base_recon_cost: int
    flip_fees_pct: float
    flip_resale_haircut_pct: float
    flip_min_net_profit: int
    ai_max_per_source: int
    ai_deals_cooldown_hours: int
    ai_pick_min_discount_pct: float


def get_settings() -> Settings:
    token = os.getenv("BOT_TOKEN", "").strip()
    if not token:
        raise RuntimeError("BOT_TOKEN is not set in .env")

    api_key = os.getenv("AUTO_DEV_API_KEY", "").strip() or None
    ebay_client_id = os.getenv("EBAY_CLIENT_ID", "").strip() or None
    ebay_client_secret = os.getenv("EBAY_CLIENT_SECRET", "").strip() or None
    fb_email = os.getenv("FB_EMAIL", "").strip() or None
    fb_password = os.getenv("FB_PASSWORD", "").strip() or None
    fb_cookies_raw = os.getenv("FB_COOKIES_PATH", "").strip()
    project_root = Path(__file__).resolve().parent.parent

    return Settings(
        bot_token=token,
        max_price=int(os.getenv("MAX_PRICE", "30000")),
        min_year=int(os.getenv("MIN_YEAR", "2010")),
        check_interval_minutes=int(os.getenv("CHECK_INTERVAL_MINUTES", "15")),
        autodev_api_key=api_key,
        ebay_client_id=ebay_client_id,
        ebay_client_secret=ebay_client_secret,
        enable_govdeals=os.getenv("ENABLE_GOVDEALS", "true").lower() in {"1", "true", "yes"},
        enable_bat=os.getenv("ENABLE_BAT", "true").lower() in {"1", "true", "yes"},
        enable_copart=os.getenv("ENABLE_COPART", "true").lower() in {"1", "true", "yes"},
        enable_facebook=os.getenv("ENABLE_FACEBOOK", "true").lower() in {"1", "true", "yes"},
        enable_facebook_notify=os.getenv("ENABLE_FACEBOOK_NOTIFY", "false").lower()
        in {"1", "true", "yes"},
        enable_scheduled_scan=os.getenv("ENABLE_SCHEDULED_SCAN", "false").lower()
        in {"1", "true", "yes"},
        enable_auto_collect=os.getenv("ENABLE_AUTO_COLLECT", "true").lower()
        in {"1", "true", "yes"},
        enable_govdeals_playwright=os.getenv("ENABLE_GOVDEALS_PLAYWRIGHT", "true").lower()
        in {"1", "true", "yes"},
        enable_playwright=os.getenv("ENABLE_PLAYWRIGHT", "true").lower() in {"1", "true", "yes"},
        playwright_max_per_city=int(os.getenv("PLAYWRIGHT_MAX_PER_CITY", "80")),
        playwright_max_per_mode=int(os.getenv("PLAYWRIGHT_MAX_PER_MODE", "40")),
        playwright_max_pages=int(os.getenv("PLAYWRIGHT_MAX_PAGES", "3")),
        autodev_new_pages=int(os.getenv("AUTO_DEV_NEW_PAGES", "5")),
        autodev_market_pages=int(os.getenv("AUTO_DEV_MARKET_PAGES", "3")),
        ebay_limit=int(os.getenv("EBAY_LIMIT", "50")),
        bat_max_results=int(os.getenv("BAT_MAX_RESULTS", "50")),
        copart_max_results=int(os.getenv("COPART_MAX_RESULTS", "40")),
        copart_pages_per_yard=int(os.getenv("COPART_PAGES_PER_YARD", "2")),
        govdeals_max_results=int(os.getenv("GOVDEALS_MAX_RESULTS", "40")),
        fb_max_results=int(os.getenv("FB_MAX_RESULTS", "40")),
        fb_max_scrolls=int(os.getenv("FB_MAX_SCROLLS", "4")),
        collect_fb_max_per_city=int(os.getenv("COLLECT_FB_MAX_PER_CITY", "50")),
        fb_email=fb_email,
        fb_password=fb_password,
        fb_storage_state_path=project_root / "data" / "facebook_state.json",
        fb_cookies_path=Path(fb_cookies_raw) if fb_cookies_raw else None,
        collect_max_price=int(os.getenv("COLLECT_MAX_PRICE", "30000")),
        collect_min_year=int(os.getenv("COLLECT_MIN_YEAR", "2000")),
        collect_max_pages=int(os.getenv("COLLECT_MAX_PAGES", "100")),
        collect_pages_per_band=int(os.getenv("COLLECT_PAGES_PER_BAND", "120")),
        collect_pages_per_zip=int(os.getenv("COLLECT_PAGES_PER_ZIP", "30")),
        collect_zip_distance=int(os.getenv("COLLECT_ZIP_DISTANCE", "100")),
        collect_interval_hours=int(os.getenv("COLLECT_INTERVAL_HOURS", "6")),
        deal_threshold_pct=float(os.getenv("DEAL_THRESHOLD_PCT", "15")),
        suspicious_threshold_pct=float(os.getenv("SUSPICIOUS_THRESHOLD_PCT", "70")),
        db_path=project_root / "data" / "bot.db",
        enable_ai_judge=os.getenv("ENABLE_AI_JUDGE", "true").lower() in {"1", "true", "yes"},
        ollama_url=os.getenv("OLLAMA_URL", "http://127.0.0.1:11434"),
        ollama_model=os.getenv("OLLAMA_MODEL", "darkidol-russian:latest"),
        ai_max_candidates=int(os.getenv("AI_MAX_CANDIDATES", "12")),
        ai_max_results=int(os.getenv("AI_MAX_RESULTS", "5")),
        ai_min_confidence=float(os.getenv("AI_MIN_CONFIDENCE", "0.55")),
        ai_request_timeout_sec=int(os.getenv("AI_REQUEST_TIMEOUT_SEC", "45")),
        ai_total_timeout_sec=int(os.getenv("AI_TOTAL_TIMEOUT_SEC", "180")),
        ai_gpu_parallel=int(os.getenv("AI_GPU_PARALLEL", "1")),
        ai_gpu_layers=int(os.getenv("AI_GPU_LAYERS", "999")),
        cpu_limit_pct=float(os.getenv("CPU_LIMIT_PCT", "70")),
        cuda_device_id=int(os.getenv("CUDA_DEVICE_ID", "0")),
        flip_base_recon_cost=int(os.getenv("FLIP_BASE_RECON_COST", "800")),
        flip_fees_pct=float(os.getenv("FLIP_FEES_PCT", "5")),
        flip_resale_haircut_pct=float(os.getenv("FLIP_RESALE_HAIRCUT_PCT", "8")),
        flip_min_net_profit=int(os.getenv("FLIP_MIN_NET_PROFIT", "400")),
        ai_max_per_source=int(os.getenv("AI_MAX_PER_SOURCE", "4")),
        ai_deals_cooldown_hours=int(os.getenv("AI_DEALS_COOLDOWN_HOURS", "48")),
        ai_pick_min_discount_pct=float(os.getenv("AI_PICK_MIN_DISCOUNT_PCT", "15")),
    )


# Craigslist RSS feeds for Georgia metro areas (cars & trucks)
GEORGIA_FEEDS = [
    ("Atlanta", "https://atlanta.craigslist.org/search/cta"),
    ("Augusta", "https://augusta.craigslist.org/search/cta"),
    ("Savannah", "https://savannah.craigslist.org/search/cta"),
    ("Macon", "https://macon.craigslist.org/search/cta"),
    ("Columbus", "https://columbusga.craigslist.org/search/cta"),
    ("Athens", "https://athens.craigslist.org/search/cta"),
    ("Northwest GA", "https://nwga.craigslist.org/search/cta"),
    ("Gainesville", "https://gainesville.craigslist.org/search/cta"),
    ("Statesboro", "https://statesboro.craigslist.org/search/cta"),
    ("Valdosta", "https://valdosta.craigslist.org/search/cta"),
    ("Albany", "https://albanyga.craigslist.org/search/cta"),
    ("Brunswick", "https://brunswick.craigslist.org/search/cta"),
]

# Auto.dev zip hubs for regional bulk collection across Georgia
GEORGIA_ZIP_HUBS = [
    ("Atlanta", "30309"),
    ("Marietta", "30060"),
    ("Alpharetta", "30004"),
    ("Gainesville", "30501"),
    ("Athens", "30601"),
    ("Macon", "31201"),
    ("Savannah", "31401"),
    ("Augusta", "30901"),
    ("Columbus", "31901"),
    ("Warner Robins", "31088"),
    ("Valdosta", "31601"),
    ("Albany", "31701"),
    ("Brunswick", "31520"),
    ("Statesboro", "30458"),
    ("Rome", "30161"),
]

# Copart yard_number values for Georgia locations (freeFormSearch: yard_number:N)
GEORGIA_COPART_YARDS = [
    (107, "GA - ATLANTA EAST"),
    (146, "GA - ATLANTA SOUTH"),
    (157, "GA - ATLANTA NORTH"),
    (173, "GA - FAIRBURN"),
    (175, "GA - CARTERSVILLE"),
    (187, "GA - MACON"),
    (87, "GA - SAVANNAH"),
    (88, "GA - TIFTON"),
]

GEORGIA_FB_MARKETPLACES = [
    ("Atlanta", "atlanta"),
    ("Savannah", "savannah"),
    ("Augusta", "augusta"),
    ("Macon", "macon"),
    ("Columbus", "columbus"),
    ("Athens", "athens"),
]
