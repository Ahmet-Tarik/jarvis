# Copyright 2025 The OpenJarvis Authors (original ApprovalStore)
# Copyright 2026 the user's JARVIS (modifications)
# SPDX-License-Identifier: Apache-2.0
#
# Adapted from OpenJarvis src/openjarvis/tools/approval_store.py
# (https://github.com/open-jarvis/OpenJarvis @ 68d4290663984508db94a6a59ade45c2b17859ed),
# licensed under the Apache License 2.0 — see third_party/openjarvis/LICENSE.
# MODIFIED: "pending action awaiting approval" → "commitment awaiting completion";
# statuses open/asked/done/dropped/expired; follow-up scheduling fields
# (due_at, next_check_at, attempts, max_attempts, last_asked_at); UTC timestamps;
# removed permission_memory/tiers; added list_due/list_active/latest_asked/snooze.
"""CommitmentStore — SQLite-backed store of things Kullanıcı said he would do."""
from __future__ import annotations

import sqlite3
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

STATUS_OPEN = "open"        # captured, not asked yet
STATUS_ASKED = "asked"      # JARVIS asked "did you do it?" and is waiting
STATUS_DONE = "done"        # Kullanıcı confirmed completion
STATUS_DROPPED = "dropped"  # Kullanıcı cancelled it
STATUS_EXPIRED = "expired"  # asked max_attempts times without an answer (cf. scheduler "error")
ACTIVE = (STATUS_OPEN, STATUS_ASKED)

_COLS = ("id, text, source_text, created_at, due_at, next_check_at, status, attempts, "
         "max_attempts, last_asked_at, decision_at, origin")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def iso(d: datetime | None) -> str | None:
    return d.astimezone(timezone.utc).isoformat(timespec="seconds") if d else None


@dataclass
class Commitment:
    id: str
    text: str
    source_text: str
    created_at: str
    due_at: Optional[str]
    next_check_at: str
    status: str = STATUS_OPEN
    attempts: int = 0
    max_attempts: int = 3
    last_asked_at: Optional[str] = None
    decision_at: Optional[str] = None
    origin: str = "telegram"

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_row(cls, row: tuple) -> "Commitment":
        return cls(*row)


class CommitmentStore:
    def __init__(self, db_path: str | Path) -> None:
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(db_path), timeout=10)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.executescript("""
            CREATE TABLE IF NOT EXISTS commitments (
                id TEXT PRIMARY KEY,
                text TEXT NOT NULL,
                source_text TEXT NOT NULL,
                created_at TEXT NOT NULL,
                due_at TEXT,
                next_check_at TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'open',
                attempts INTEGER NOT NULL DEFAULT 0,
                max_attempts INTEGER NOT NULL DEFAULT 3,
                last_asked_at TEXT,
                decision_at TEXT,
                origin TEXT NOT NULL DEFAULT 'telegram'
            );
            CREATE INDEX IF NOT EXISTS idx_commitments_due ON commitments(status, next_check_at);
        """)
        self._conn.commit()

    # -- create / read (cf. ApprovalStore.queue_action / get_action) -------------
    def add(self, text: str, source_text: str, next_check_at: datetime, due_at: datetime | None = None,
            max_attempts: int = 3, origin: str = "telegram", created_at: datetime | None = None) -> Commitment:
        c = Commitment(id=uuid.uuid4().hex[:6], text=text, source_text=source_text, created_at=iso(created_at or utcnow()),
                       due_at=iso(due_at), next_check_at=iso(next_check_at), max_attempts=max_attempts, origin=origin)
        self._conn.execute(f"INSERT INTO commitments ({_COLS}) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                           tuple(c.to_dict().values()))
        self._conn.commit()
        return c

    def get(self, cid: str) -> Optional[Commitment]:
        row = self._conn.execute(f"SELECT {_COLS} FROM commitments WHERE id = ?", (cid,)).fetchone()
        return Commitment.from_row(row) if row else None

    def find_active_duplicate(self, text: str) -> Optional[Commitment]:
        row = self._conn.execute(
            f"SELECT {_COLS} FROM commitments WHERE lower(text) = lower(?) AND status IN (?,?)",
            (text, *ACTIVE)).fetchone()
        return Commitment.from_row(row) if row else None

    def list_active(self) -> List[Commitment]:
        rows = self._conn.execute(
            f"SELECT {_COLS} FROM commitments WHERE status IN (?,?) ORDER BY next_check_at", ACTIVE).fetchall()
        return [Commitment.from_row(r) for r in rows]

    def list_due(self, now: datetime) -> List[Commitment]:
        rows = self._conn.execute(
            f"SELECT {_COLS} FROM commitments WHERE status IN (?,?) AND next_check_at <= ? ORDER BY next_check_at",
            (*ACTIVE, iso(now))).fetchall()
        return [Commitment.from_row(r) for r in rows]

    def latest_asked(self, since: datetime) -> Optional[Commitment]:
        row = self._conn.execute(
            f"SELECT {_COLS} FROM commitments WHERE status = ? AND last_asked_at >= ? "
            "ORDER BY last_asked_at DESC LIMIT 1", (STATUS_ASKED, iso(since))).fetchone()
        return Commitment.from_row(row) if row else None

    def latest_created(self, since: datetime) -> Optional[Commitment]:
        row = self._conn.execute(
            f"SELECT {_COLS} FROM commitments WHERE status IN (?,?) AND created_at >= ? "
            "ORDER BY created_at DESC LIMIT 1", (*ACTIVE, iso(since))).fetchone()
        return Commitment.from_row(row) if row else None

    # -- update (cf. ApprovalStore.update_status) ----------------------------------
    def mark_asked(self, cid: str, now: datetime, next_check_at: datetime) -> None:
        self._conn.execute(
            "UPDATE commitments SET status = ?, attempts = attempts + 1, last_asked_at = ?, next_check_at = ? WHERE id = ?",
            (STATUS_ASKED, iso(now), iso(next_check_at), cid))
        self._conn.commit()

    def resolve(self, cid: str, status: str) -> None:
        self._conn.execute("UPDATE commitments SET status = ?, decision_at = ? WHERE id = ?",
                           (status, iso(utcnow()), cid))
        self._conn.commit()

    def snooze(self, cid: str, until: datetime) -> None:
        """Back to 'open' with a new check time; the attempt counter is kept."""
        self._conn.execute("UPDATE commitments SET status = ?, next_check_at = ? WHERE id = ?",
                           (STATUS_OPEN, iso(until), cid))
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()
