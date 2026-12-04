"""SQLite state: what was sent (delivery proof), skipped, or failed, plus run health.

A row with status 'sent' holds the Telegram message_id returned by the API,
which is the evidence that the reminder was actually delivered to Telegram.
"""
from __future__ import annotations

import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from .model import Occurrence, Reminder

SCHEMA = """
CREATE TABLE IF NOT EXISTS notifications (
    key         TEXT PRIMARY KEY,
    kind        TEXT NOT NULL,
    uid         TEXT NOT NULL,
    start_utc   TEXT NOT NULL,
    end_utc     TEXT NOT NULL,
    offset_min  INTEGER NOT NULL,
    title       TEXT NOT NULL,
    link        TEXT,
    status      TEXT NOT NULL CHECK (status IN ('sent','failed','skipped')),
    attempts    INTEGER NOT NULL DEFAULT 0,
    last_error  TEXT,
    channel     TEXT,
    message_id  TEXT,
    sent_at     TEXT,
    updated_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT NOT NULL);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        new = not path.exists()
        self.db = sqlite3.connect(path, timeout=10)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(SCHEMA)
        if new:
            os.chmod(path, 0o600)

    def close(self) -> None:
        self.db.close()

    # ---- notifications -------------------------------------------------
    def done_keys(self) -> set[str]:
        """Keys that must never fire again (sent or deliberately skipped)."""
        rows = self.db.execute("SELECT key FROM notifications WHERE status IN ('sent','skipped')")
        return {r[0] for r in rows}

    def record(self, rem: Reminder, status: str, *, channel: str = "", message_id: str | None = None,
               error: str | None = None) -> None:
        o = rem.occurrence
        self.db.execute(
            """INSERT INTO notifications (key, kind, uid, start_utc, end_utc, offset_min, title, link,
                                          status, attempts, last_error, channel, message_id, sent_at, updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(key) DO UPDATE SET
                 status=excluded.status, attempts=notifications.attempts + excluded.attempts,
                 last_error=excluded.last_error, channel=excluded.channel,
                 message_id=excluded.message_id, sent_at=excluded.sent_at, updated_at=excluded.updated_at""",
            (rem.key, rem.kind, o.uid, o.start_utc.isoformat(), o.end_utc.isoformat(), rem.offset_min,
             o.title, o.link, status, 0 if status == "skipped" else 1, error, channel, message_id,
             _now() if status == "sent" else None, _now()),
        )
        self.db.commit()

    def reminded_upcoming(self, now: datetime) -> list[Occurrence]:
        """Occurrences that already got a reminder and have not started yet."""
        rows = self.db.execute(
            """SELECT DISTINCT uid, start_utc, end_utc, title, link FROM notifications
               WHERE status='sent' AND kind IN ('reminder','started') AND start_utc > ?""",
            (now.astimezone(timezone.utc).isoformat(),),
        )
        return [
            Occurrence(uid=u, start_utc=datetime.fromisoformat(s), end_utc=datetime.fromisoformat(e),
                       title=t, link=l)
            for u, s, e, t, l in rows
        ]

    def recent(self, limit: int = 20) -> list[tuple]:
        return list(self.db.execute(
            "SELECT updated_at, status, kind, offset_min, title, start_utc, channel, message_id, last_error "
            "FROM notifications ORDER BY updated_at DESC LIMIT ?", (limit,)))

    # ---- run health ----------------------------------------------------
    def get(self, k: str, default: str | None = None) -> str | None:
        row = self.db.execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
        return row[0] if row else default

    def put(self, k: str, v: str) -> None:
        self.db.execute("INSERT INTO meta (k, v) VALUES (?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, v))
        self.db.commit()

    def delete(self, k: str) -> None:
        self.db.execute("DELETE FROM meta WHERE k=?", (k,))
        self.db.commit()
