import asyncio
import logging
from pathlib import Path

from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message, ReplyKeyboardRemove
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from bot.ai_modes import get_ai_mode, margin_score
from bot.ai_judge import judge_candidates, warm_ollama_model
from bot.config import GEORGIA_FEEDS, get_settings
from bot.flip_analyzer import candidate_source_summary, pick_ai_candidates
from bot.formatter import (
    format_ai_mode_picker,
    format_database,
    format_deals_empty,
    format_deals_start,
    format_deals_summary,
    format_feedback_no,
    format_feedback_yes,
    format_goodbye,
    format_listing,
    format_status,
    format_task_busy,
    format_welcome,
)
from bot.keyboards import (
    AI_MODE_BUTTON_TEXTS,
    AI_MODE_BUTTONS,
    BTN_DATABASE,
    BTN_STATUS,
    ai_mode_picker_keyboard,
    back_to_menu_keyboard,
    listing_keyboard,
    main_inline_menu,
    main_reply_keyboard,
)
from bot.resource_limits import WorkerPools, apply_cpu_affinity, apply_runtime_env, build_subprocess_env
from bot.storage import Storage
from bot.task_runner import BackgroundTasks

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

settings = get_settings()
apply_runtime_env(cuda_device_id=settings.cuda_device_id)
apply_cpu_affinity(settings.cpu_limit_pct)

storage = Storage(settings.db_path)
worker_pools = WorkerPools(cpu_pct=settings.cpu_limit_pct)
background = BackgroundTasks()
bot = Bot(
    token=settings.bot_token,
    default=DefaultBotProperties(parse_mode=ParseMode.HTML),
)
dp = Dispatcher()
scheduler = AsyncIOScheduler()

DEAL_RATINGS = {"hot", "good"}
MENU_BUTTONS = {
    BTN_DATABASE,
    BTN_STATUS,
} | AI_MODE_BUTTON_TEXTS


async def send_listing_message(
    chat_id: int,
    listing,
    text: str,
    *,
    reply_markup=None,
) -> None:
    if listing.image_url:
        try:
            await bot.send_photo(chat_id, photo=listing.image_url, caption=text, reply_markup=reply_markup)
            return
        except Exception as exc:
            logger.warning("Photo failed for %s, sending text: %s", listing.listing_id, exc)
    await bot.send_message(chat_id, text, reply_markup=reply_markup)


async def send_html(
    chat_id: int,
    text: str,
    *,
    reply_markup=None,
) -> None:
    await bot.send_message(chat_id, text, reply_markup=reply_markup)


@dp.message(Command("start"))
async def cmd_start(message: Message) -> None:
    storage.add_subscriber(message.chat.id, message.from_user.username if message.from_user else None)
    await message.answer(
        format_welcome(),
        reply_markup=main_reply_keyboard(),
    )
    await message.answer(
        "⚡ <b>Quick menu</b>",
        reply_markup=main_inline_menu(),
    )


@dp.message(Command("stop"))
async def cmd_stop(message: Message) -> None:
    storage.remove_subscriber(message.chat.id)
    await message.answer(format_goodbye(), reply_markup=ReplyKeyboardRemove())


@dp.message(Command("menu"))
async def cmd_menu(message: Message) -> None:
    await message.answer("🏠 <b>Меню</b>", reply_markup=main_inline_menu())


@dp.message(Command("status"))
async def cmd_status(message: Message) -> None:
    await _send_status(message.chat.id)


@dp.message(Command("deals"))
async def cmd_deals(message: Message) -> None:
    await _send_ai_mode_picker(message.chat.id)


async def _send_ai_mode_picker(chat_id: int) -> None:
    await send_html(chat_id, format_ai_mode_picker(), reply_markup=ai_mode_picker_keyboard())


@dp.message(F.text.in_(MENU_BUTTONS))
async def menu_button_handler(message: Message) -> None:
    text = message.text or ""
    if text in AI_MODE_BUTTON_TEXTS:
        mode_id = AI_MODE_BUTTONS[text]
        await _run_ai_deals(message, mode_id=mode_id)
    elif text == BTN_DATABASE:
        await _send_database(message.chat.id)
    elif text == BTN_STATUS:
        await _send_status(message.chat.id)


@dp.callback_query(F.data == "menu:home")
async def cb_menu_home(callback: CallbackQuery) -> None:
    await callback.answer()
    if callback.message:
        await callback.message.answer(format_welcome(), reply_markup=main_inline_menu())


@dp.message(Command("database"))
async def cmd_database(message: Message) -> None:
    await _send_database(message.chat.id)


@dp.callback_query(F.data == "menu:deals")
async def cb_menu_deals(callback: CallbackQuery) -> None:
    await callback.answer()
    await _send_ai_mode_picker(callback.from_user.id)


@dp.callback_query(F.data.startswith("menu:deals:"))
async def cb_menu_deals_mode(callback: CallbackQuery) -> None:
    mode_id = (callback.data or "").split(":", 2)[-1]
    await callback.answer("AI flip scan…")
    if callback.message:
        await _run_ai_deals(callback.message, mode_id=mode_id, chat_id=callback.from_user.id)


@dp.callback_query(F.data == "menu:database")
async def cb_menu_database(callback: CallbackQuery) -> None:
    await callback.answer()
    await _send_database(callback.from_user.id)


@dp.callback_query(F.data == "menu:status")
async def cb_menu_status(callback: CallbackQuery) -> None:
    await callback.answer()
    await _send_status(callback.from_user.id)


@dp.callback_query(F.data.startswith("deal:yes:"))
async def cb_deal_yes(callback: CallbackQuery) -> None:
    await callback.answer("Записал ✅")
    if callback.message:
        await callback.message.answer(format_feedback_yes(), reply_markup=back_to_menu_keyboard())


@dp.callback_query(F.data.startswith("deal:no:"))
async def cb_deal_no(callback: CallbackQuery) -> None:
    await callback.answer("В мусор 🗑")
    if callback.message:
        await callback.message.answer(format_feedback_no(), reply_markup=back_to_menu_keyboard())


@dp.callback_query(F.data.startswith("noop:"))
async def cb_noop(callback: CallbackQuery) -> None:
    await callback.answer("Жди, не трогай.", show_alert=False)


async def _send_status(chat_id: int) -> None:
    stats = storage.stats()
    db_stats = storage.database_stats()
    await send_html(
        chat_id,
        format_status(
            subscribers=stats["subscribers"],
            seen_listings=stats["seen_listings"],
            collect_max_price=settings.collect_max_price,
            collect_min_year=settings.collect_min_year,
            ai_min_year=settings.min_year,
            interval_minutes=settings.check_interval_minutes,
            autodev_enabled=settings.autodev_api_key is not None,
            ebay_enabled=bool(settings.ebay_client_id and settings.ebay_client_secret),
            govdeals_enabled=settings.enable_govdeals,
            bat_enabled=settings.enable_bat,
            copart_enabled=settings.enable_copart,
            facebook_enabled=settings.enable_facebook,
            facebook_notify=settings.enable_facebook_notify,
            scheduled_scan=settings.enable_scheduled_scan,
            auto_collect=settings.enable_auto_collect,
            collect_interval_hours=settings.collect_interval_hours,
            ai_enabled=settings.enable_ai_judge,
            ai_model=settings.ollama_model,
            deal_threshold_pct=settings.deal_threshold_pct,
            autodev_new_pages=settings.autodev_new_pages,
            autodev_market_pages=settings.autodev_market_pages,
            craigslist_cities=len(GEORGIA_FEEDS),
            market_listings=stats["market_listings"],
            db_by_source=db_stats.get("by_source"),
            flip_min_net_profit=settings.flip_min_net_profit,
        ),
        reply_markup=back_to_menu_keyboard(),
    )


async def _send_database(chat_id: int) -> None:
    db_stats = storage.database_stats()
    bot_stats = storage.stats()
    await send_html(
        chat_id,
        format_database(db_stats, bot_stats),
        reply_markup=back_to_menu_keyboard(),
    )


async def _run_ai_deals(message: Message, *, mode_id: str, chat_id: int | None = None) -> None:
    target = chat_id or message.chat.id
    try:
        mode = get_ai_mode(mode_id)
    except ValueError:
        await _send_ai_mode_picker(target)
        return

    if background.is_running("deals"):
        await send_html(target, format_task_busy("deals"))
        return

    await send_html(target, format_deals_start(mode.label, mode.price_range_label))
    background.spawn("deals", _ai_deals_job(target, mode))


async def _ai_deals_job(target: int, mode) -> None:
    loop = asyncio.get_running_loop()
    candidates = await loop.run_in_executor(
        worker_pools.thread_pool,
        _pick_ai_candidates_sync,
        mode.id,
    )
    if not candidates:
        await send_html(
            target,
            format_deals_empty(mode.label, mode.price_range_label),
            reply_markup=ai_mode_picker_keyboard(),
        )
        return

    if settings.enable_ai_judge:
        approved = await judge_candidates(
            candidates,
            ollama_url=settings.ollama_url,
            model=settings.ollama_model,
            min_confidence=settings.ai_min_confidence,
            max_results=settings.ai_max_results,
            request_timeout_sec=settings.ai_request_timeout_sec,
            total_timeout_sec=settings.ai_total_timeout_sec,
            gpu_parallel=settings.ai_gpu_parallel,
            gpu_layers=settings.ai_gpu_layers,
        )
    else:
        from bot.ai_judge import _fallback_judgment

        approved = [
            (listing, _fallback_judgment(listing, mode=mode))
            for listing in candidates[: settings.ai_max_results]
            if listing.deal_rating in DEAL_RATINGS
        ]

    if not approved and settings.enable_ai_judge:
        from bot.ai_judge import _fallback_judgment

        approved = []
        for listing in candidates[: settings.ai_max_results]:
            judgment = _fallback_judgment(listing, mode=mode)
            if judgment.verdict in {"buy", "inspect"}:
                approved.append((listing, judgment))

    approved.sort(key=lambda pair: margin_score(pair[0], mode), reverse=True)

    if not approved:
        await send_html(
            target,
            format_deals_empty(mode.label, mode.price_range_label),
            reply_markup=ai_mode_picker_keyboard(),
        )
        return

    sent = 0
    mode_tag = f"{mode.emoji} {mode.label}"
    for listing, judgment in approved[: settings.ai_max_results]:
        caption = format_listing(listing, judgment, ai_mode=True, mode_label=mode_tag)
        keyboard = listing_keyboard(listing, mode_id=mode.id)
        try:
            await send_listing_message(target, listing, caption, reply_markup=keyboard)
            storage.mark_ai_deal_shown(listing.listing_id)
            storage.mark_seen(
                listing_id=listing.listing_id,
                title=listing.title,
                url=listing.url,
                price=listing.price,
                city=listing.city,
            )
            sent += 1
        except Exception as exc:
            logger.warning("Failed to send AI deal to %s: %s", target, exc)
        await asyncio.sleep(0.12)

    await send_html(
        target,
        format_deals_summary(mode.label, len(candidates), candidate_source_summary(candidates), sent),
        reply_markup=ai_mode_picker_keyboard(),
    )


def _pick_ai_candidates_sync(mode_id: str) -> list:
    mode = get_ai_mode(mode_id)
    listings = storage.load_active_listings(
        min_price=mode.min_price,
        max_price=mode.max_price,
        min_year=settings.min_year,
        limit=8000,
    )
    if not listings:
        return []

    return pick_ai_candidates(
        listings,
        storage.load_recent_ai_deals_shown_ids(hours=settings.ai_deals_cooldown_hours),
        mode,
        deal_threshold_pct=settings.deal_threshold_pct,
        suspicious_threshold_pct=settings.suspicious_threshold_pct,
        max_candidates=settings.ai_max_candidates,
        max_per_source=settings.ai_max_per_source,
        fees_pct=settings.flip_fees_pct,
    )


async def run_collection_subprocess() -> tuple[int, str]:
    project_root = Path(__file__).resolve().parent.parent
    python_bin = project_root / ".venv" / "bin" / "python"
    env = build_subprocess_env(
        cuda_device_id=settings.cuda_device_id,
        cpu_pct=settings.cpu_limit_pct,
    )
    proc = await asyncio.create_subprocess_exec(
        str(python_bin),
        "-m",
        "bot.collect",
        cwd=str(project_root),
        env=env,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    stdout, _ = await proc.communicate()
    text = stdout.decode("utf-8", errors="replace") if stdout else ""
    return proc.returncode or 0, text


async def scheduled_collection() -> None:
    if background.is_running("collect"):
        logger.info("Skip auto-collect: already running")
        return

    async def job() -> None:
        logger.info("Auto-collect started (background)")
        code, output = await run_collection_subprocess()
        db_stats = storage.database_stats()
        logger.info(
            "Auto-collect finished exit=%s, db=%s listings\n%s",
            code,
            db_stats.get("total_active"),
            output[-400:],
        )

    background.spawn("collect", job())


async def _startup_collection() -> None:
    await asyncio.sleep(10)
    if not settings.enable_auto_collect:
        return
    await scheduled_collection()


async def _warm_ai_model() -> None:
    if not settings.enable_ai_judge:
        return
    ok = await warm_ollama_model(
        ollama_url=settings.ollama_url,
        model=settings.ollama_model,
    )
    logger.info("Ollama warm-up on GPU: %s", "ok" if ok else "failed")


async def scheduled_ai_deals() -> None:
    subscribers = storage.get_subscribers()
    if not subscribers:
        return
    if background.is_running("deals"):
        logger.info("Skip scheduled AI deals: already running")
        return

    mode = get_ai_mode("budget")
    loop = asyncio.get_running_loop()
    candidates = await loop.run_in_executor(worker_pools.thread_pool, _pick_ai_candidates_sync, mode.id)
    if not candidates:
        return

    if settings.enable_ai_judge:
        approved = await judge_candidates(
            candidates,
            ollama_url=settings.ollama_url,
            model=settings.ollama_model,
            min_confidence=settings.ai_min_confidence,
            max_results=min(3, settings.ai_max_results),
            request_timeout_sec=settings.ai_request_timeout_sec,
            total_timeout_sec=settings.ai_total_timeout_sec,
            gpu_parallel=settings.ai_gpu_parallel,
            gpu_layers=settings.ai_gpu_layers,
        )
    else:
        from bot.ai_judge import _fallback_judgment

        approved = [
            (listing, _fallback_judgment(listing, mode=mode))
            for listing in candidates[:3]
        ]

    approved.sort(key=lambda pair: margin_score(pair[0], mode), reverse=True)
    mode_tag = f"{mode.emoji} {mode.label}"

    for listing, judgment in approved[:3]:
        caption = format_listing(listing, judgment, ai_mode=True, mode_label=mode_tag)
        keyboard = listing_keyboard(listing, mode_id=mode.id)
        for chat_id in subscribers:
            try:
                await send_listing_message(chat_id, listing, caption, reply_markup=keyboard)
                storage.mark_ai_deal_shown(listing.listing_id)
                storage.mark_seen(
                    listing_id=listing.listing_id,
                    title=listing.title,
                    url=listing.url,
                    price=listing.price,
                    city=listing.city,
                )
            except Exception as exc:
                logger.warning("Scheduled AI deal send failed for %s: %s", chat_id, exc)
            await asyncio.sleep(0.1)


async def main() -> None:
    asyncio.create_task(_warm_ai_model(), name="warm-ollama")
    if settings.enable_auto_collect:
        asyncio.create_task(_startup_collection(), name="startup-collect")
        scheduler.add_job(
            scheduled_collection,
            "interval",
            hours=settings.collect_interval_hours,
            id="georgia_market_collect",
            replace_existing=True,
        )
    scheduler.add_job(
        scheduled_ai_deals,
        "interval",
        hours=2,
        id="georgia_ai_deals",
        replace_existing=True,
    )
    scheduler.start()

    logger.info(
        "Bot started. CPU cap %.0f%%, GPU %s, auto-collect=%s every %s h, AI deals every 2 h.",
        settings.cpu_limit_pct,
        settings.cuda_device_id,
        settings.enable_auto_collect,
        settings.collect_interval_hours,
    )
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
