"""Pure decision logic: given meetings, the clock, and what was already sent,
decide which notifications to send now. No I/O here, so every rule is unit-tested.

Rules
- Each (occurrence, offset) fires at most once (dedup key in model.Reminder.key).
- If several offsets are due at once (e.g. the Mac slept), send only the most
  urgent one and mark the stale ones "skipped" — never a burst of 3 messages.
- If the meeting already started less than `grace_min` ago and the last
  reminder was missed, send one "started" alert; after that, stay silent.
- Cancelled occurrences never fire.
- If a reminder was already sent and the occurrence disappears or is cancelled
  (with a trusted, fresh fetch), send one "cancelled/moved" notice.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Iterable

from .model import Occurrence, Reminder


@dataclass
class Plan:
    send: list[Reminder] = field(default_factory=list)
    skip: list[Reminder] = field(default_factory=list)


def plan(
    occurrences: Iterable[Occurrence],
    now: datetime,
    offsets_min: Iterable[int],
    sent_keys: set[str],
    *,
    grace_min: int = 5,
    late_threshold_s: int = 120,
    reminded_upcoming: Iterable[Occurrence] = (),
    trust_absence: bool = True,
) -> Plan:
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    offsets = sorted({int(o) for o in offsets_min})
    grace = timedelta(minutes=grace_min)
    result = Plan()
    occurrences = list(occurrences)

    for occ in occurrences:
        if occ.cancelled or now >= occ.start_utc + grace:
            continue
        fired = [o for o in offsets if now >= occ.start_utc - timedelta(minutes=o)]
        if not fired:
            continue
        most_urgent, stale = fired[0], fired[1:]
        stale_unsent = [
            Reminder(occ, o, "reminder") for o in stale
            if Reminder(occ, o, "reminder").key not in sent_keys
        ]
        result.skip.extend(stale_unsent)
        candidate = Reminder(occ, most_urgent, "reminder")
        if candidate.key in sent_keys:
            continue
        fire_at = occ.start_utc - timedelta(minutes=most_urgent)
        result.send.append(
            Reminder(
                occ,
                most_urgent,
                "started" if now >= occ.start_utc else "reminder",
                late=(now - fire_at).total_seconds() > late_threshold_s,
            )
        )

    if trust_absence:
        active = {o.occurrence_id: o for o in occurrences if not o.cancelled}
        for old in reminded_upcoming:
            if old.start_utc <= now or old.occurrence_id in active:
                continue
            notice = Reminder(old, 0, "cancelled", new_start_utc=_find_move(old, active.values()))
            if notice.key not in sent_keys:
                result.send.append(notice)
    return result


def _find_move(old: Occurrence, active: Iterable[Occurrence]) -> datetime | None:
    """Same UID, start within 12 h of the old start → treat as moved.

    Strictly < 12 h so a cancelled daily occurrence is not mistaken for a move
    to the next day's occurrence of the same series (24 h apart).
    """
    best = None
    for occ in active:
        if occ.uid != old.uid:
            continue
        delta = abs(occ.start_utc - old.start_utc)
        if delta < timedelta(hours=12) and (best is None or delta < abs(best - old.start_utc)):
            best = occ.start_utc
    return best
