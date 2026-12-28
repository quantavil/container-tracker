"""SQLite: the last good answer per number, and every move ever seen."""

import json
import sqlite3
import threading
from dataclasses import asdict
from pathlib import Path
from typing import Any

from .model import Event, Result

SCHEMA = """
CREATE TABLE IF NOT EXISTS shipments (
    number TEXT PRIMARY KEY, carrier TEXT NOT NULL, result TEXT NOT NULL,
    checked_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS events (
    number TEXT NOT NULL, carrier TEXT NOT NULL, date TEXT NOT NULL, name TEXT NOT NULL,
    location TEXT NOT NULL, vessel TEXT, planned INTEGER NOT NULL,
    UNIQUE (number, carrier, date, name, location)
);
"""


class Store:
    def __init__(self, path: Path) -> None:
        # One connection is shared by the web server threads, so every use takes the lock.
        self.lock = threading.RLock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.executescript(SCHEMA)

    def save(self, result: Result) -> None:
        """Keep a found result. Anything else must not overwrite what we already know."""
        if result.outcome != "found":
            return
        key = (result.number, result.carrier)
        with self.lock, self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO shipments (number, carrier, result) VALUES (?, ?, ?)",
                (*key, json.dumps(asdict(result) | {"events": []})),
            )
            # Plans change between lookups; completed moves only accumulate.
            self.db.execute("DELETE FROM events WHERE number = ? AND carrier = ? AND planned", key)
            self.db.executemany(
                "INSERT OR REPLACE INTO events VALUES (?, ?, ?, ?, ?, ?, ?)",
                [(*key, e.date, e.name, e.location, e.vessel, e.planned) for e in result.events],
            )

    def history(self, number: str, carrier: str) -> list[Event]:
        with self.lock:
            rows = self.db.execute(
                "SELECT date, name, location, vessel, planned FROM events WHERE number = ? AND carrier = ?"
                " ORDER BY date, rowid",
                (number, carrier),
            ).fetchall()
        return [Event(date, name, location, vessel, bool(planned)) for date, name, location, vessel, planned in rows]

    def get(self, number: str) -> Result | None:
        with self.lock:
            row = self.db.execute("SELECT result FROM shipments WHERE number = ?", (number,)).fetchone()
            if not row:
                return None
            result = Result(**json.loads(row[0]))
            result.events = self.history(number, result.carrier)
            return result

    def found_by_carrier(self, code: str) -> dict[str, tuple[int, int]]:
        """Saved boxes per carrier: how many share this owner code, and how many in all."""
        with self.lock:
            rows = self.db.execute(
                "SELECT carrier, SUM(substr(number, 1, 4) = ?), COUNT(*) FROM shipments GROUP BY carrier", (code,)
            ).fetchall()
        return {carrier: (same_code, total) for carrier, same_code, total in rows}

    def all(self) -> list[dict[str, Any]]:
        with self.lock:
            rows = self.db.execute(
                "SELECT number, checked_at FROM shipments ORDER BY checked_at DESC, number"
            ).fetchall()
            saved = [(self.get(number), checked_at) for number, checked_at in rows]
        return [asdict(result) | {"checked_at": f"{checked_at} UTC"} for result, checked_at in saved if result]

    def remove(self, number: str) -> bool:
        """Forget a container. False when it was not saved."""
        with self.lock, self.db:
            removed = self.db.execute("DELETE FROM shipments WHERE number = ?", (number,)).rowcount
            self.db.execute("DELETE FROM events WHERE number = ?", (number,))
        return removed > 0
