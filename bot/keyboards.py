from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton, ReplyKeyboardMarkup

from bot.ai_modes import AI_MODES, AI_MODE_BUTTONS
from bot.listing_urls import best_open_url, google_search_url, is_bad_listing_url
from bot.models import CarListing

BTN_DATABASE = "📊 База"
BTN_STATUS = "⚙️ Статус"

BTN_AI_BUDGET = AI_MODES["budget"].button_text
BTN_AI_MID = AI_MODES["mid"].button_text
BTN_AI_PREMIUM = AI_MODES["premium"].button_text
BTN_AI_LUXURY = AI_MODES["luxury"].button_text

AI_MODE_BUTTON_TEXTS = set(AI_MODE_BUTTONS.keys())


def main_reply_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=BTN_AI_BUDGET), KeyboardButton(text=BTN_AI_MID)],
            [KeyboardButton(text=BTN_AI_PREMIUM), KeyboardButton(text=BTN_AI_LUXURY)],
            [KeyboardButton(text=BTN_DATABASE), KeyboardButton(text=BTN_STATUS)],
        ],
        resize_keyboard=True,
        input_field_placeholder="AI-режим или команда",
        is_persistent=True,
    )


def ai_mode_picker_keyboard() -> InlineKeyboardMarkup:
    rows = []
    for mode in AI_MODES.values():
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"{mode.emoji} {mode.label} ({mode.price_range_label})",
                    callback_data=f"menu:deals:{mode.id}",
                )
            ]
        )
    rows.append([InlineKeyboardButton(text="← Меню", callback_data="menu:home")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def main_inline_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="💰 AI-сделки", callback_data="menu:deals")],
            [
                InlineKeyboardButton(text="📊 База", callback_data="menu:database"),
                InlineKeyboardButton(text="⚙️ Статус", callback_data="menu:status"),
            ],
        ]
    )


def listing_keyboard(listing: CarListing, *, mode_id: str = "budget") -> InlineKeyboardMarkup:
    open_url = best_open_url(listing)
    rows: list[list[InlineKeyboardButton]] = [
        [InlineKeyboardButton(text="↗ Открыть лот", url=open_url)],
    ]
    if listing.source == "Auto.dev" and is_bad_listing_url(listing.url):
        vin = listing.listing_id.removeprefix("ad-") if listing.listing_id.startswith("ad-") else None
        google_url = google_search_url(
            year=listing.year,
            make=listing.make,
            model=listing.model,
            vin=vin,
            city=listing.city,
            title=listing.title,
        )
        rows.append([InlineKeyboardButton(text="🔎 Google", url=google_url)])
    rows.extend(
        [
            [
                InlineKeyboardButton(text="✓ Беру", callback_data=f"deal:yes:{listing.listing_id}"),
                InlineKeyboardButton(text="✕ Skip", callback_data=f"deal:no:{listing.listing_id}"),
            ],
            [
                InlineKeyboardButton(text="Ещё сделку", callback_data=f"menu:deals:{mode_id}"),
                InlineKeyboardButton(text="Режимы", callback_data="menu:deals"),
            ],
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def back_to_menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="← Меню", callback_data="menu:home")]]
    )
