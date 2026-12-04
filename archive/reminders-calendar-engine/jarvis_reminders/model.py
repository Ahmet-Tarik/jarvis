"""Core data types shared by sources, scheduler, store, and notifiers."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class Occurrence:
    """One concrete meeting instance (a recurring series expands to many)."""

    uid: str
    start_utc: datetime  # timezone-aware, UTC
    end_utc: datetime
    title: str
    link: str | None = None
    origin_tz: str | None = None  # IANA name the organizer used, e.g. "Europe/Berlin"
    cancelled: bool = False
    source: str = ""

    @property
    def occurrence_id(self) -> str:
        return f"{self.uid}|{self.start_utc.isoformat()}"


@dataclass(frozen=True)
class Reminder:
    """A decision to notify about one occurrence at one offset."""

    occurrence: Occurrence
    offset_min: int
    kind: str  # "reminder" | "started" | "cancelled"
    late: bool = False  # fired noticeably after its scheduled time (e.g. after sleep)
    new_start_utc: datetime | None = None  # for "cancelled" when it was actually moved

    @property
    def key(self) -> str:
        if self.kind == "cancelled":
            return f"{self.occurrence.occurrence_id}|cancel"
        return f"{self.occurrence.occurrence_id}|{self.offset_min}"
