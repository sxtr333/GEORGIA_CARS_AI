import asyncio
import json
import logging
import re
from dataclasses import dataclass

import aiohttp

from bot.junk_filter import is_junk_listing
from bot.models import CarListing

logger = logging.getLogger(__name__)

VERDICT_BUY = {"buy", "inspect"}

SOURCE_HINTS = {
    "Facebook Marketplace": (
        "Private seller. Often no Carfax, cash deals, flaky meetups. "
        "Good flip margin if clean — but scam/deposit risk is higher."
    ),
    "Craigslist": (
        "Mixed quality. Title issues and 'runs great' classics. "
        "Negotiate hard; inspect in daylight."
    ),
    "Auto.dev": (
        "Dealer inventory. Cleaner paperwork, less margin, more comps."
    ),
    "Copart": (
        "Salvage auction. Add rebuild/title/resale friction to profit math."
    ),
}


@dataclass(frozen=True)
class AIJudgment:
    verdict: str
    confidence: float
    risk: str
    reason_ru: str
    punchline_ru: str
    profit_take_ru: str
    net_profit_usd: int | None
    resale_usd: int | None

    @property
    def roast_ru(self) -> str:
        return self.punchline_ru


JUDGE_PROMPT = """Ты — циничный перекупщик авто в Georgia (USA). Пишешь по-русному, сухой чёрный юмор, без клоунады и без мата.
Ответ — ТОЛЬКО валидный JSON.

ДАННЫЕ ЛОТА
{listing_block}

РЫНОК (из нашей базы {market_samples} comps)
- медиана: {market_median}
- fair с учётом пробега: {fair_price}
- скидка к fair: {discount_pct}%
- стат. рейтинг: {deal_rating}

FLIP-МОДЕЛЬ (наши расчёты — можешь скорректировать в JSON)
- покупка: ${buy_price}
- ожидаемая перепродажа: ${resale_est}
- recon+риски: ${recon_est}
- комиссии/fees: ${fees_est}
- валовая маржа: ${gross_est}
- чистая маржа: ${net_est}
- ROI: {roi_est}%

КОНТЕКСТ ИСТОЧНИКА
{source_hint}

ЗАДАЧА
1) Оцени, реально ли перепродать с профитом (не теория из Excel, а GA-реальность).
2) Учти пробег, accidents, тип листинга, источник (Facebook/Craigslist/Copart/Auto.dev).
3) verdict: buy | inspect | skip
4) confidence: 0.0–1.0
5) risk: ok | scam | salvage | rental | high_mileage | thin_margin | unknown
6) reason_ru: 2 коротких предложения — по делу
7) profit_take_ru: 1 предложение — стоит ли флип и почему (цифры)
8) punchline_ru: 1 строка — остро, смешно, без тупых мемов
9) net_profit_usd: твоё число чистой прибыли после перепродажи (int)
10) resale_usd: реалистичная цена перепродажи (int)

JSON:
{{"verdict":"inspect","confidence":0.78,"risk":"thin_margin","reason_ru":"...","profit_take_ru":"...","punchline_ru":"...","net_profit_usd":900,"resale_usd":6200}}
"""


def _money(value: int | None) -> str:
    return f"${value:,}" if value is not None else "N/A"


def _listing_block(listing: CarListing) -> str:
    lines = [
        f"- title: {listing.title}",
        f"- source: {listing.source}",
        f"- type: {listing.listing_type}",
        f"- city: {listing.city}, GA",
        f"- price: {_money(listing.price)}",
        f"- mileage: {listing.mileage:,} mi" if listing.mileage else "- mileage: unknown",
        f"- year/make/model: {listing.year or '?'} {listing.make or '?'} {listing.model or '?'}",
    ]
    if listing.accidents is True:
        lines.append("- accidents: yes")
    elif listing.accidents is False:
        lines.append("- accidents: clean reported")
    if listing.owner_count is not None:
        lines.append(f"- owners: {listing.owner_count}")
    if listing.analysis_notes:
        lines.append(f"- notes: {' | '.join(listing.analysis_notes[:4])}")
    return "\n".join(lines)


def _fallback_judgment(listing: CarListing, *, mode=None) -> AIJudgment:
    junk = is_junk_listing(title=listing.title, price=listing.price)
    if junk:
        return AIJudgment(
            verdict="skip",
            confidence=0.95,
            risk="scam",
            reason_ru=f"Мусор в заголовке или цене: {junk}.",
            profit_take_ru="Профит отрицательный — даже Excel плачет.",
            punchline_ru="Покупка этого — voluntary financial self-harm.",
            net_profit_usd=listing.estimated_net_profit,
            resale_usd=listing.estimated_resale,
        )

    net = listing.estimated_net_profit
    discount = listing.discount_pct or 0
    min_net = mode.min_net_profit if mode else 400
    min_discount = mode.min_discount_pct if mode else 15

    if net is not None and net >= min_net and listing.deal_rating in {"hot", "good"}:
        return AIJudgment(
            verdict="inspect" if listing.source == "Facebook Marketplace" else "buy",
            confidence=0.68,
            risk="unknown",
            reason_ru=f"По базе маржа ~{_money(net)} — но осмотр обязателен.",
            profit_take_ru=f"Теоретически перепродажа {_money(listing.estimated_resale)} даёт ~{_money(net)} чистыми.",
            punchline_ru="Цифры хорошие. Машина — отдельный вид садизма.",
            net_profit_usd=net,
            resale_usd=listing.estimated_resale,
        )

    if listing.deal_rating == "hot" and discount >= min_discount:
        return AIJudgment(
            verdict="inspect",
            confidence=0.62,
            risk="thin_margin" if net is not None and net < 400 else "unknown",
            reason_ru=f"Скидка к рынку ~{discount:.0f}%. Flip возможен, но recon/fees съедают маржу.",
            profit_take_ru=f"Модель показывает ~{_money(net)} чистыми — AI советует осмотр, не слепой buy.",
            punchline_ru="На бумаге скидка есть. В металле — как повезёт.",
            net_profit_usd=net,
            resale_usd=listing.estimated_resale,
        )

    if net is not None and net >= 150 and listing.deal_rating in {"hot", "good"}:
        return AIJudgment(
            verdict="inspect",
            confidence=0.58,
            risk="thin_margin",
            reason_ru=f"Маржа скромная (~{_money(net)}), но лот проходит наш shortlist.",
            profit_take_ru="Имеет смысл смотреть, если recon выйдет дешевле плана.",
            punchline_ru="Не золото, но и не явный мусор.",
            net_profit_usd=net,
            resale_usd=listing.estimated_resale,
        )

    return AIJudgment(
        verdict="skip",
        confidence=0.72,
        risk="thin_margin" if net is not None and net < 400 else "unknown",
        reason_ru="Маржа слабая или данных мало — не наш флип.",
        profit_take_ru="Перепродажа не тянет на нормальный заработок.",
        punchline_ru="Экономика сделки хуже, чем ваши оправдания.",
        net_profit_usd=net,
        resale_usd=listing.estimated_resale,
    )


def _parse_judgment(raw: str, listing: CarListing) -> AIJudgment | None:
    text = raw.strip()
    if not text:
        return None

    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, re.S)
        if not match:
            return None
        try:
            payload = json.loads(match.group(0))
        except json.JSONDecodeError:
            return None

    if not isinstance(payload, dict):
        return None

    verdict = str(payload.get("verdict", "skip")).lower()
    if verdict not in {"buy", "inspect", "skip"}:
        verdict = "skip"

    try:
        confidence = float(payload.get("confidence", 0.5))
    except (TypeError, ValueError):
        confidence = 0.5
    confidence = max(0.0, min(confidence, 1.0))

    risk = str(payload.get("risk", "unknown")).lower()
    reason_ru = str(payload.get("reason_ru", "")).strip() or "Комментариев нет — уже тревожно."
    profit_take_ru = str(payload.get("profit_take_ru", "")).strip() or "Маржа под вопросом."
    punchline_ru = str(payload.get("punchline_ru", payload.get("roast_ru", ""))).strip()
    if not punchline_ru:
        punchline_ru = "Рынок GA не прощает оптимизм."

    def _int_field(key: str, fallback: int | None) -> int | None:
        value = payload.get(key, fallback)
        try:
            return int(value) if value is not None else fallback
        except (TypeError, ValueError):
            return fallback

    return AIJudgment(
        verdict=verdict,
        confidence=confidence,
        risk=risk,
        reason_ru=reason_ru,
        profit_take_ru=profit_take_ru,
        punchline_ru=punchline_ru,
        net_profit_usd=_int_field("net_profit_usd", listing.estimated_net_profit),
        resale_usd=_int_field("resale_usd", listing.estimated_resale),
    )


async def warm_ollama_model(*, ollama_url: str, model: str, timeout_sec: int = 30) -> bool:
    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(
                f"{ollama_url.rstrip('/')}/api/generate",
                json={
                    "model": model,
                    "prompt": "ok",
                    "stream": False,
                    "keep_alive": "20m",
                    "options": {"num_predict": 1, "num_gpu": 999},
                },
                timeout=aiohttp.ClientTimeout(total=timeout_sec),
            ) as response:
                return response.status == 200
    except Exception as exc:
        logger.warning("Ollama warm-up failed: %s", exc)
        return False


async def judge_listing(
    listing: CarListing,
    *,
    session: aiohttp.ClientSession,
    ollama_url: str,
    model: str,
    timeout_sec: int = 55,
    gpu_layers: int = 999,
) -> AIJudgment:
    junk = is_junk_listing(title=listing.title, price=listing.price)
    if junk:
        return _fallback_judgment(listing)

    prompt = JUDGE_PROMPT.format(
        listing_block=_listing_block(listing),
        market_samples=listing.market_samples or 0,
        market_median=_money(listing.market_median),
        fair_price=_money(listing.adjusted_fair_price),
        discount_pct=f"{listing.discount_pct:.1f}" if listing.discount_pct is not None else "N/A",
        deal_rating=listing.deal_rating,
        buy_price=listing.price or 0,
        resale_est=listing.estimated_resale or 0,
        recon_est=listing.estimated_recon_cost or 0,
        fees_est=listing.estimated_fees or 0,
        gross_est=listing.estimated_gross_profit or 0,
        net_est=listing.estimated_net_profit or 0,
        roi_est=f"{listing.flip_roi_pct:.1f}" if listing.flip_roi_pct is not None else "0",
        source_hint=SOURCE_HINTS.get(listing.source, "General retail listing."),
    )

    try:
        async with session.post(
            f"{ollama_url.rstrip('/')}/api/generate",
            json={
                "model": model,
                "prompt": prompt,
                "stream": False,
                "format": "json",
                "keep_alive": "20m",
                "options": {
                    "temperature": 0.55,
                    "top_p": 0.9,
                    "num_predict": 360,
                    "num_gpu": gpu_layers,
                },
            },
            timeout=aiohttp.ClientTimeout(total=timeout_sec),
        ) as response:
            if response.status != 200:
                logger.warning("Ollama HTTP %s for %s", response.status, listing.listing_id)
                return _fallback_judgment(listing)
            data = await response.json()
    except TimeoutError:
        logger.warning("Ollama timeout for %s", listing.listing_id)
        return _fallback_judgment(listing)
    except Exception as exc:
        logger.warning("Ollama judge failed for %s: %s", listing.listing_id, exc)
        return _fallback_judgment(listing)

    parsed = _parse_judgment(str(data.get("response", "")), listing)
    if parsed is None:
        logger.warning("Ollama bad JSON for %s", listing.listing_id)
        return _fallback_judgment(listing)
    return parsed


async def judge_candidates(
    listings: list[CarListing],
    *,
    ollama_url: str,
    model: str,
    min_confidence: float,
    max_results: int,
    request_timeout_sec: int = 55,
    total_timeout_sec: int = 200,
    gpu_parallel: int = 1,
    gpu_layers: int = 999,
) -> list[tuple[CarListing, AIJudgment]]:
    if not listings:
        return []

    approved: list[tuple[CarListing, AIJudgment]] = []
    semaphore = asyncio.Semaphore(max(1, gpu_parallel))

    async def _judge_one(listing: CarListing) -> tuple[CarListing, AIJudgment]:
        async with semaphore:
            judgment = await judge_listing(
                listing,
                session=session,
                ollama_url=ollama_url,
                model=model,
                timeout_sec=request_timeout_sec,
                gpu_layers=gpu_layers,
            )
            return listing, judgment

    async def _run(session: aiohttp.ClientSession) -> list[tuple[CarListing, AIJudgment]]:
        tasks = [asyncio.create_task(_judge_one(item)) for item in listings]
        results: list[tuple[CarListing, AIJudgment]] = []
        try:
            for task in asyncio.as_completed(tasks):
                listing, judgment = await task
                if judgment.verdict in VERDICT_BUY and judgment.confidence >= min_confidence:
                    results.append((listing, judgment))
                if len(results) >= max_results:
                    for pending in tasks:
                        if not pending.done():
                            pending.cancel()
                    break
        finally:
            await asyncio.gather(*tasks, return_exceptions=True)

        results.sort(
            key=lambda pair: (
                pair[1].net_profit_usd if pair[1].net_profit_usd is not None else -99999,
                pair[1].confidence,
            ),
            reverse=True,
        )
        return results[:max_results]

    connector = aiohttp.TCPConnector(limit=max(2, gpu_parallel + 1))
    timeout = aiohttp.ClientTimeout(total=total_timeout_sec + 5)
    async with aiohttp.ClientSession(connector=connector, timeout=timeout) as session:
        try:
            return await asyncio.wait_for(_run(session), timeout=total_timeout_sec)
        except TimeoutError:
            logger.error("AI judge total timeout after %ss", total_timeout_sec)
            return approved
