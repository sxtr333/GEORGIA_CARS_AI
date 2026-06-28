# GEORGIA_CARS_AI

Telegram-бот для поиска выгодных автомобилей в **Georgia (USA)** с мульти-источниковым сбором объявлений, статистическим анализом сделок и **локальным AI-судьёй** на Ollama.

> Сканирует рынок → сохраняет в SQLite → находит аномально дешёвые лоты → прогоняет через LLM с расчётом flip-маржи → отправляет в Telegram.

---

## Возможности

| Блок | Что делает |
|------|------------|
| **Сбор данных** | Параллельный парсинг Craigslist, Facebook Marketplace, GovDeals, Copart, Bring a Trailer, eBay Motors + bulk-загрузка через Auto.dev API |
| **Playwright** | Headless-браузер для сайтов с anti-bot защитой (Facebook, Craigslist HTML, GovDeals) |
| **База объявлений** | SQLite: дедупликация, история цен, статистика по источникам, feedback пользователя |
| **Deal analyzer** | Сравнение с медианой рынка, рейтинг `hot / good / fair`, фильтр мусорных объявлений |
| **Flip analyzer** | Расчёт net profit: recon cost, fees, resale haircut, ROI по ценовым сегментам |
| **AI Judge (Ollama)** | Локальная LLM оценивает лот: вердикт, риски, punchline, прогноз перепродажи — на русском |
| **4 AI-режима** | Бюджет / Средний / Премиум / Лuxury — разные пороги маржи и скидки |
| **Telegram UI** | Reply + inline клавиатуры, карточки с фото, like/dislike для обучения фильтров |
| **Scheduler** | APScheduler: авто-сбор каждые N часов, фоновые задачи без блокировки бота |
| **Resource limits** | CPU affinity, GPU layers для Ollama, лимит потоков BLAS/OpenMP |

---

## Источники данных

| Источник | Метод |
|----------|-------|
| Craigslist (Atlanta, Savannah, Augusta, …) | RSS + Playwright |
| Facebook Marketplace | Playwright + session cookies |
| GovDeals | HTTP + Playwright |
| Copart | HTTP scraping |
| Bring a Trailer | HTTP scraping |
| eBay Motors | Official API |
| Auto.dev | REST API (market comps + listings) |

---

## Стек

- **Python 3.12** · **aiogram 3** · **aiohttp** · **Playwright**
- **SQLite** · **APScheduler** · **feedparser**
- **Ollama** (локальная LLM, GPU inference)
- **systemd** user service + boot scripts

---

## Быстрый старт

### 1. Клонировать и настроить

```bash
git clone git@github-cars:sxtr333/GEORGIA_CARS_AI.git
cd GEORGIA_CARS_AI

python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium

cp .env.example .env
# заполнить BOT_TOKEN, AUTO_DEV_API_KEY и при необходимости FB_*, EBAY_*
```

### 2. Ollama (для AI-режимов)

```bash
ollama pull darkidol-russian:latest
ollama serve   # http://127.0.0.1:11434
```

### 3. Facebook (опционально)

```bash
.venv/bin/python -m bot.fb_login --headed
# сохранит сессию в data/facebook_state.json
```

### 4. Запуск

```bash
./run.sh
# или
.venv/bin/python -m bot.main
```

### 5. Проверка компонентов

```bash
.venv/bin/python -m bot.verify
```

---

## Структура проекта

```
GEORGIA_CARS_AI/
├── bot/
│   ├── main.py              # Telegram handlers + scheduler
│   ├── collector.py         # Оркестрация сбора
│   ├── ai_judge.py          # Ollama LLM judge
│   ├── flip_analyzer.py     # Flip margin math
│   ├── deal_analyzer.py     # Market comps & ratings
│   ├── storage.py           # SQLite layer
│   └── providers/           # Источники (craigslist, facebook, …)
├── scripts/
│   ├── wait-for-ollama.sh
│   └── wait-for-telegram.sh
├── data/                    # SQLite DB, logs, FB session (gitignored)
├── .env.example
├── run.sh
└── requirements.txt
```

---

## Переменные окружения

Основные (полный список — в `.env.example`):

| Переменная | Описание |
|------------|----------|
| `BOT_TOKEN` | Telegram Bot API token |
| `AUTO_DEV_API_KEY` | Auto.dev API key |
| `OLLAMA_URL` | URL Ollama (default: `http://127.0.0.1:11434`) |
| `OLLAMA_MODEL` | Модель для AI judge |
| `ENABLE_FACEBOOK` | Включить Facebook Marketplace |
| `ENABLE_PLAYWRIGHT` | Headless scraping |
| `COLLECT_INTERVAL_HOURS` | Интервал авто-сбора |
| `AI_GPU_LAYERS` | GPU layers для Ollama |

---

## Архитектура

```
┌─────────────┐     ┌──────────────┐     ┌─────────────┐
│  Providers  │────▶│   SQLite DB  │────▶│ Deal/Flip   │
│ (8 sources) │     │  + history   │     │  Analyzer   │
└─────────────┘     └──────────────┘     └──────┬──────┘
                                                │
                     ┌──────────────┐           │
                     │ Ollama Judge │◀──────────┘
                     │  (local GPU) │
                     └──────┬───────┘
                            │
                     ┌──────▼───────┐
                     │  Telegram    │
                     │  Bot (aiogram)│
                     └──────────────┘
```

---

## Автор

**[@sxtr333](https://github.com/sxtr333)**

---

## Лицензия

MIT — используй свободно, на свой риск. Бот не является финансовой рекомендацией.
