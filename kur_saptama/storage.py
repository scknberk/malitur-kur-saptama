from __future__ import annotations

import json
import os
import platform
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

TR_TZ = timezone(timedelta(hours=3))


def now_tr_str(fmt: str = "%Y-%m-%d %H:%M:%S") -> str:
    """Return current Turkey local time (UTC+3), consistent on cloud Linux servers too."""
    return datetime.now(TR_TZ).strftime(fmt)


def get_app_data_dir() -> Path:
    """Return cross-platform writable data directory for Windows, macOS, and Linux."""
    system = platform.system()
    if system == "Windows":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
        data_dir = base / "KurSaptama"
    elif system == "Darwin":
        data_dir = Path.home() / "Library" / "Application Support" / "KurSaptama"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
        data_dir = base / "KurSaptama"
    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir


DEFAULT_SETTINGS: dict[str, Any] = {
    "auto_refresh_minutes": 15,
    "theme": "dark",
    "reference_provider": "kapalicarsi",
    "kapalicarsi_source": "altinkaynak",
    "tcmb_rate_type": "forex",
    "include_market_in_avg": True,
    "decimal_places": 4,
    "show_buy_sell": True,
    "malitur_usd": None,
    "malitur_eur": None,
    "malitur_updated_at": None,
    "remote_pin": "",
    "cloud_sync_url": "https://malitur-kur-saptama.onrender.com",
}


class RateStorage:
    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path or (get_app_data_dir() / "kur_saptama.db")
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=10)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS snapshots (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    fetched_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS rate_entries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    snapshot_id INTEGER NOT NULL,
                    provider_key TEXT NOT NULL,
                    provider_name TEXT NOT NULL,
                    category TEXT NOT NULL DEFAULT 'agency',
                    usd REAL,
                    eur REAL,
                    usd_buy REAL,
                    eur_buy REAL,
                    status TEXT NOT NULL,
                    source_url TEXT,
                    note TEXT,
                    elapsed_ms INTEGER DEFAULT 0,
                    FOREIGN KEY (snapshot_id) REFERENCES snapshots(id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_rate_entries_snapshot
                    ON rate_entries(snapshot_id);
                CREATE INDEX IF NOT EXISTS idx_rate_entries_provider
                    ON rate_entries(provider_key, id);

                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                """
            )

    def save_snapshot(self, results: list[dict[str, Any]], fetched_at: str | None = None) -> dict[str, Any]:
        ts = fetched_at or now_tr_str("%Y-%m-%d %H:%M:%S")
        with self._connect() as conn:
            cur = conn.execute("INSERT INTO snapshots (fetched_at) VALUES (?)", (ts,))
            snapshot_id = cur.lastrowid
            for item in results:
                conn.execute(
                    """
                    INSERT INTO rate_entries (
                        snapshot_id, provider_key, provider_name, category,
                        usd, eur, usd_buy, eur_buy, status, source_url, note, elapsed_ms
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        snapshot_id,
                        item.get("key", ""),
                        item.get("name", ""),
                        item.get("category", "agency"),
                        item.get("usd"),
                        item.get("eur"),
                        item.get("usd_buy"),
                        item.get("eur_buy"),
                        item.get("status", "error"),
                        item.get("source_url", ""),
                        item.get("note", ""),
                        int(item.get("elapsed_ms", 0) or 0),
                    ),
                )
        return {"snapshot_id": snapshot_id, "fetched_at": ts}

    def get_latest_snapshot(self) -> dict[str, Any] | None:
        with self._connect() as conn:
            snap = conn.execute(
                "SELECT id, fetched_at FROM snapshots ORDER BY id DESC LIMIT 1"
            ).fetchone()
            if not snap:
                return None
            rows = conn.execute(
                "SELECT * FROM rate_entries WHERE snapshot_id = ? ORDER BY id ASC",
                (snap["id"],),
            ).fetchall()
            return {
                "snapshot_id": snap["id"],
                "fetched_at": snap["fetched_at"],
                "rates": [self._row_to_dict(r) for r in rows],
            }

    def get_previous_valid_rates(self, before_snapshot_id: int | None = None) -> dict[str, dict[str, float | None]]:
        """Get the most recent previous valid USD/EUR values for each provider to show deltas."""
        with self._connect() as conn:
            if before_snapshot_id is None:
                snaps = conn.execute(
                    "SELECT id FROM snapshots ORDER BY id DESC LIMIT 2"
                ).fetchall()
                if len(snaps) < 2:
                    return {}
                target_id = snaps[1]["id"]
            else:
                snap = conn.execute(
                    "SELECT id FROM snapshots WHERE id < ? ORDER BY id DESC LIMIT 1",
                    (before_snapshot_id,),
                ).fetchone()
                if not snap:
                    return {}
                target_id = snap["id"]

            rows = conn.execute(
                "SELECT provider_key, usd, eur FROM rate_entries WHERE snapshot_id = ?",
                (target_id,),
            ).fetchall()
            return {
                r["provider_key"]: {"usd": r["usd"], "eur": r["eur"]}
                for r in rows
            }

    def get_history(self, limit: int = 25) -> list[dict[str, Any]]:
        with self._connect() as conn:
            snaps = conn.execute(
                "SELECT id, fetched_at FROM snapshots ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
            history: list[dict[str, Any]] = []
            for snap in snaps:
                rows = conn.execute(
                    "SELECT * FROM rate_entries WHERE snapshot_id = ? ORDER BY id ASC",
                    (snap["id"],),
                ).fetchall()
                history.append(
                    {
                        "snapshot_id": snap["id"],
                        "fetched_at": snap["fetched_at"],
                        "rates": [self._row_to_dict(r) for r in rows],
                    }
                )
            return history

    def clear_history(self) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM rate_entries")
            conn.execute("DELETE FROM snapshots")

    def get_settings(self) -> dict[str, Any]:
        merged = dict(DEFAULT_SETTINGS)
        env_pin = os.environ.get("REMOTE_PIN", "").strip()
        if env_pin:
            merged["remote_pin"] = env_pin
        with self._connect() as conn:
            rows = conn.execute("SELECT key, value FROM settings").fetchall()
            for row in rows:
                try:
                    merged[row["key"]] = json.loads(row["value"])
                except json.JSONDecodeError:
                    merged[row["key"]] = row["value"]
        if env_pin and not str(merged.get("remote_pin") or "").strip():
            merged["remote_pin"] = env_pin
        return merged

    def save_settings(self, updates: dict[str, Any]) -> dict[str, Any]:
        with self._connect() as conn:
            for key, val in updates.items():
                conn.execute(
                    "INSERT INTO settings (key, value) VALUES (?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (key, json.dumps(val)),
                )
        return self.get_settings()

    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "key": row["provider_key"],
            "name": row["provider_name"],
            "category": row["category"],
            "usd": row["usd"],
            "eur": row["eur"],
            "usd_buy": row["usd_buy"],
            "eur_buy": row["eur_buy"],
            "status": row["status"],
            "source_url": row["source_url"],
            "note": row["note"],
            "elapsed_ms": row["elapsed_ms"],
        }
