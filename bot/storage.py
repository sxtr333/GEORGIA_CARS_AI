import sqlite3
from pathlib import Path

from bot.models import CarListing


class Storage:
    def __init__(self, db_path: Path) -> None:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS subscribers (
                chat_id INTEGER PRIMARY KEY,
                username TEXT,
                subscribed_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS seen_listings (
                listing_id TEXT PRIMARY KEY,
                title TEXT,
                url TEXT,
                price INTEGER,
                city TEXT,
                seen_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS market_listings (
                listing_id TEXT PRIMARY KEY,
                vin TEXT,
                source TEXT NOT NULL,
                title TEXT NOT NULL,
                make TEXT,
                model TEXT,
                year INTEGER,
                price INTEGER,
                mileage INTEGER,
                city TEXT,
                state TEXT DEFAULT 'GA',
                url TEXT,
                image_url TEXT,
                listing_type TEXT DEFAULT 'retail',
                accidents INTEGER,
                owner_count INTEGER,
                carfax_url TEXT,
                first_seen_at TEXT DEFAULT CURRENT_TIMESTAMP,
                last_seen_at TEXT DEFAULT CURRENT_TIMESTAMP,
                is_active INTEGER DEFAULT 1
            );

            CREATE INDEX IF NOT EXISTS idx_market_make_model_year
                ON market_listings(make, model, year);
            CREATE INDEX IF NOT EXISTS idx_market_price
                ON market_listings(price);
            CREATE INDEX IF NOT EXISTS idx_market_source
                ON market_listings(source);

            CREATE TABLE IF NOT EXISTS collection_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                started_at TEXT DEFAULT CURRENT_TIMESTAMP,
                finished_at TEXT,
                sources TEXT,
                fetched INTEGER DEFAULT 0,
                inserted INTEGER DEFAULT 0,
                updated INTEGER DEFAULT 0,
                notes TEXT
            );

            CREATE TABLE IF NOT EXISTS ai_deals_shown (
                listing_id TEXT PRIMARY KEY,
                shown_at TEXT DEFAULT CURRENT_TIMESTAMP
            );
            """
        )
        self._conn.commit()

    def add_subscriber(self, chat_id: int, username: str | None) -> None:
        self._conn.execute(
            """
            INSERT INTO subscribers (chat_id, username)
            VALUES (?, ?)
            ON CONFLICT(chat_id) DO UPDATE SET username = excluded.username
            """,
            (chat_id, username),
        )
        self._conn.commit()

    def remove_subscriber(self, chat_id: int) -> None:
        self._conn.execute("DELETE FROM subscribers WHERE chat_id = ?", (chat_id,))
        self._conn.commit()

    def get_subscribers(self) -> list[int]:
        rows = self._conn.execute("SELECT chat_id FROM subscribers").fetchall()
        return [row["chat_id"] for row in rows]

    def is_seen(self, listing_id: str) -> bool:
        row = self._conn.execute(
            "SELECT 1 FROM seen_listings WHERE listing_id = ?",
            (listing_id,),
        ).fetchone()
        return row is not None

    def mark_seen(
        self,
        listing_id: str,
        title: str,
        url: str,
        price: int | None,
        city: str,
    ) -> None:
        self._conn.execute(
            """
            INSERT OR IGNORE INTO seen_listings
            (listing_id, title, url, price, city)
            VALUES (?, ?, ?, ?, ?)
            """,
            (listing_id, title, url, price, city),
        )
        self._conn.commit()

    def start_collection_run(self, sources: str) -> int:
        cursor = self._conn.execute(
            "INSERT INTO collection_runs (sources) VALUES (?)",
            (sources,),
        )
        self._conn.commit()
        return int(cursor.lastrowid)

    def finish_collection_run(
        self,
        run_id: int,
        *,
        fetched: int,
        inserted: int,
        updated: int,
        notes: str = "",
    ) -> None:
        self._conn.execute(
            """
            UPDATE collection_runs
            SET finished_at = CURRENT_TIMESTAMP,
                fetched = ?,
                inserted = ?,
                updated = ?,
                notes = ?
            WHERE id = ?
            """,
            (fetched, inserted, updated, notes, run_id),
        )
        self._conn.commit()

    def upsert_market_listing(self, listing: CarListing) -> str:
        vin = listing.listing_id.split("-", 1)[-1] if "-" in listing.listing_id else None
        accidents = None if listing.accidents is None else int(listing.accidents)

        existing = self._conn.execute(
            "SELECT listing_id FROM market_listings WHERE listing_id = ?",
            (listing.listing_id,),
        ).fetchone()

        self._conn.execute(
            """
            INSERT INTO market_listings (
                listing_id, vin, source, title, make, model, year, price, mileage,
                city, state, url, image_url, listing_type, accidents, owner_count,
                carfax_url, is_active
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'GA', ?, ?, ?, ?, ?, ?, 1)
            ON CONFLICT(listing_id) DO UPDATE SET
                source = excluded.source,
                title = excluded.title,
                make = COALESCE(excluded.make, market_listings.make),
                model = COALESCE(excluded.model, market_listings.model),
                year = COALESCE(excluded.year, market_listings.year),
                price = COALESCE(excluded.price, market_listings.price),
                mileage = COALESCE(excluded.mileage, market_listings.mileage),
                city = excluded.city,
                url = excluded.url,
                image_url = COALESCE(excluded.image_url, market_listings.image_url),
                listing_type = excluded.listing_type,
                accidents = COALESCE(excluded.accidents, market_listings.accidents),
                owner_count = COALESCE(excluded.owner_count, market_listings.owner_count),
                carfax_url = COALESCE(excluded.carfax_url, market_listings.carfax_url),
                last_seen_at = CURRENT_TIMESTAMP,
                is_active = 1
            """,
            (
                listing.listing_id,
                vin,
                listing.source,
                listing.title,
                listing.make,
                listing.model,
                listing.year,
                listing.price,
                listing.mileage,
                listing.city,
                listing.url,
                listing.image_url,
                listing.listing_type,
                accidents,
                listing.owner_count,
                listing.carfax_url,
            ),
        )
        self._conn.commit()
        return "updated" if existing else "inserted"

    def database_stats(self) -> dict:
        total = self._conn.execute(
            "SELECT COUNT(*) AS c FROM market_listings WHERE is_active = 1"
        ).fetchone()["c"]
        by_source = self._conn.execute(
            """
            SELECT source, COUNT(*) AS c
            FROM market_listings
            WHERE is_active = 1
            GROUP BY source
            ORDER BY c DESC
            """
        ).fetchall()
        last_run = self._conn.execute(
            """
            SELECT fetched, inserted, updated, finished_at, notes
            FROM collection_runs
            ORDER BY id DESC
            LIMIT 1
            """
        ).fetchone()
        bands_row = self._conn.execute(
            """
            SELECT
              SUM(CASE WHEN price >= 500 AND price <= 5000 THEN 1 ELSE 0 END) AS b5,
              SUM(CASE WHEN price > 5000 AND price <= 10000 THEN 1 ELSE 0 END) AS b10,
              SUM(CASE WHEN price > 10000 AND price <= 15000 THEN 1 ELSE 0 END) AS b15,
              SUM(CASE WHEN price > 15000 AND price <= 30000 THEN 1 ELSE 0 END) AS b30,
              MAX(price) AS max_price
            FROM market_listings
            WHERE is_active = 1 AND price IS NOT NULL
            """
        ).fetchone()
        price_bands = [
            ("🟢 до $5k", bands_row["b5"] or 0),
            ("🟡 $5–10k", bands_row["b10"] or 0),
            ("🔵 $10–15k", bands_row["b15"] or 0),
            ("🟣 $15–30k", bands_row["b30"] or 0),
        ]
        return {
            "total_active": total,
            "by_source": {row["source"]: row["c"] for row in by_source},
            "last_run": dict(last_run) if last_run else None,
            "price_bands": price_bands,
            "max_listing_price": bands_row["max_price"],
        }

    def stats(self) -> dict[str, int]:
        subscribers = self._conn.execute("SELECT COUNT(*) AS c FROM subscribers").fetchone()
        seen = self._conn.execute("SELECT COUNT(*) AS c FROM seen_listings").fetchone()
        market = self._conn.execute(
            "SELECT COUNT(*) AS c FROM market_listings WHERE is_active = 1"
        ).fetchone()
        return {
            "subscribers": subscribers["c"],
            "seen_listings": seen["c"],
            "market_listings": market["c"],
        }

    def load_active_listings(
        self,
        *,
        min_price: int = 500,
        max_price: int,
        min_year: int,
        limit: int = 5000,
    ) -> list[CarListing]:
        rows = self._conn.execute(
            """
            SELECT listing_id, source, title, make, model, year, price, mileage,
                   city, url, image_url, listing_type, accidents, owner_count, carfax_url
            FROM market_listings
            WHERE is_active = 1
              AND price IS NOT NULL
              AND price >= ?
              AND price <= ?
              AND (year IS NULL OR year >= ?)
            ORDER BY price ASC
            LIMIT ?
            """,
            (min_price, max_price, min_year, limit),
        ).fetchall()
        return [self._row_to_listing(row) for row in rows]

    def fix_autodev_listing_urls(self) -> int:
        from bot.listing_urls import is_bad_listing_url, normalize_autodev_url

        rows = self._conn.execute(
            """
            SELECT listing_id, url, carfax_url, year, make, model, city
            FROM market_listings
            WHERE is_active = 1 AND source = 'Auto.dev'
            """
        ).fetchall()
        updated = 0
        for row in rows:
            if not is_bad_listing_url(row["url"]):
                continue
            vin = str(row["listing_id"]).removeprefix("ad-")
            new_url = normalize_autodev_url(
                vdp=row["url"],
                carfax_url=row["carfax_url"],
                vin=vin,
                year=row["year"],
                make=row["make"],
                model=row["model"],
                city=row["city"],
            )
            if new_url == row["url"]:
                continue
            self._conn.execute(
                "UPDATE market_listings SET url = ? WHERE listing_id = ?",
                (new_url, row["listing_id"]),
            )
            updated += 1
        if updated:
            self._conn.commit()
        return updated

    def load_unseen_listing_ids(self) -> set[str]:
        """IDs already sent via scan/alerts (legacy misnomer — returns *seen* IDs)."""
        return self.load_seen_listing_ids()

    def load_seen_listing_ids(self) -> set[str]:
        rows = self._conn.execute("SELECT listing_id FROM seen_listings").fetchall()
        return {row["listing_id"] for row in rows}

    def load_recent_ai_deals_shown_ids(self, *, hours: int = 48) -> set[str]:
        rows = self._conn.execute(
            """
            SELECT listing_id FROM ai_deals_shown
            WHERE datetime(shown_at) >= datetime('now', ?)
            """,
            (f"-{hours} hours",),
        ).fetchall()
        return {row["listing_id"] for row in rows}

    def mark_ai_deal_shown(self, listing_id: str) -> None:
        self._conn.execute(
            """
            INSERT INTO ai_deals_shown (listing_id, shown_at)
            VALUES (?, CURRENT_TIMESTAMP)
            ON CONFLICT(listing_id) DO UPDATE SET shown_at = CURRENT_TIMESTAMP
            """,
            (listing_id,),
        )
        self._conn.commit()

    def clear_ai_deals_shown(self, *, hours: int | None = None) -> int:
        if hours is None:
            cursor = self._conn.execute("DELETE FROM ai_deals_shown")
        else:
            cursor = self._conn.execute(
                """
                DELETE FROM ai_deals_shown
                WHERE datetime(shown_at) < datetime('now', ?)
                """,
                (f"-{hours} hours",),
            )
        self._conn.commit()
        return cursor.rowcount

    @staticmethod
    def _row_to_listing(row: sqlite3.Row) -> CarListing:
        accidents = row["accidents"]
        if accidents is not None:
            accidents = bool(accidents)
        return CarListing(
            listing_id=row["listing_id"],
            title=row["title"],
            url=row["url"],
            price=row["price"],
            city=row["city"] or "Georgia",
            mileage=row["mileage"],
            image_url=row["image_url"],
            source=row["source"],
            make=row["make"],
            model=row["model"],
            year=row["year"],
            listing_type=row["listing_type"] or "retail",
            accidents=accidents,
            owner_count=row["owner_count"],
            carfax_url=row["carfax_url"],
        )

    def close(self) -> None:
        self._conn.close()
