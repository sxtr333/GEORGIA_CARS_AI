import asyncio
import argparse
import logging
import os
import sys

from bot.config import get_settings
from bot.providers.facebook import login_and_save_state

logging.basicConfig(level=logging.INFO)


def _looks_like_headless_server() -> bool:
    if os.environ.get("WAYLAND_DISPLAY") or os.environ.get("XDG_SESSION_TYPE") in {"x11", "wayland"}:
        return False
    display = os.environ.get("DISPLAY", "")
    if not display:
        return True
    # xvfb-run and CI often set this marker.
    if os.environ.get("XVFB_RUN"):
        return True
    return False


async def main() -> None:
    parser = argparse.ArgumentParser(description="Log in to Facebook and save Playwright session.")
    parser.add_argument(
        "--headed",
        action="store_true",
        help="Open a visible browser window (recommended for 2FA).",
    )
    parser.add_argument(
        "--wait",
        type=int,
        default=180,
        help="Seconds to wait for manual login/2FA.",
    )
    args = parser.parse_args()

    settings = get_settings()
    has_credentials = bool(settings.fb_email and settings.fb_password)
    has_cookies = bool(settings.fb_cookies_path and settings.fb_cookies_path.exists())
    headed = args.headed

    if not has_credentials and not has_cookies:
        print(
            "Add FB_EMAIL and FB_PASSWORD to .env (recommended),\n"
            "or export cookies to a file and set FB_COOKIES_PATH in .env."
        )
        if not args.headed:
            print("\nFor manual login on a desktop PC use: python -m bot.fb_login --headed")
            raise SystemExit(1)
    if headed and not has_credentials and _looks_like_headless_server():
        print(
            "\nWARNING: This looks like a server without a real desktop.\n"
            "The browser window will NOT be visible — manual login with --headed will not work.\n"
            "Use FB_EMAIL/FB_PASSWORD in .env, or run fb_login on your home PC with a monitor.\n"
            "Alternative: export cookies from Chrome and set FB_COOKIES_PATH.\n",
            file=sys.stderr,
        )
    elif headed and not has_credentials:
        print(
            f"\nManual login: complete Facebook login in the browser within {args.wait} seconds.\n"
            "If 2FA or checkpoint appears — confirm it in the browser window.\n"
        )

    ok = await login_and_save_state(
        email=settings.fb_email,
        password=settings.fb_password,
        storage_state_path=settings.fb_storage_state_path,
        cookies_path=settings.fb_cookies_path if has_cookies else None,
        headed=headed,
        wait_seconds=args.wait,
    )
    if ok:
        print(f"Saved Facebook session to {settings.fb_storage_state_path}")
    else:
        print(
            "\nFacebook login failed. Common causes:\n"
            "  • FB_EMAIL / FB_PASSWORD missing or wrong in .env\n"
            "  • 2FA or checkpoint — run on a PC with a monitor: python -m bot.fb_login --headed\n"
            "  • Server without GUI — use credentials in .env or FB_COOKIES_PATH\n"
            "  • See data/fb_login_failed.png for the last page state\n",
            file=sys.stderr,
        )
        raise SystemExit("Facebook login failed")


if __name__ == "__main__":
    asyncio.run(main())
