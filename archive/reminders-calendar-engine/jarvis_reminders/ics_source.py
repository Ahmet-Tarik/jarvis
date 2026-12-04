"""Read-only iCalendar source (Outlook/M365 published calendar URL or a local file).

- Expands recurring series (RRULE/EXDATE/overrides) into concrete occurrences.
- Resolves Windows time-zone names (Outlook) and IANA names to UTC.
- Caches the last good download so reminders keep working through short
  network outages; the URL itself is a secret and is never logged.
"""
from __future__ import annotations

import os
import re
import urllib.request
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import icalendar
import recurring_ical_events

from .model import Occurrence

LINK_RE = re.compile(
    r"https://(?:teams\.microsoft\.com|teams\.live\.com|[\w.-]*zoom\.us|meet\.google\.com)/[^\s<>\"')\]]+",
    re.IGNORECASE,
)
CANCEL_PREFIXES = ("canceled:", "cancelled:", "iptal edildi:", "iptal:")
LINK_FIELDS = ("X-MICROSOFT-SKYPETEAMSMEETINGURL", "URL", "LOCATION", "DESCRIPTION", "X-ALT-DESC")


@dataclass
class FetchResult:
    occurrences: list[Occurrence]
    fresh: bool  # True = downloaded/read just now; False = served from cache
    error: str | None = None
    event_count: int = 0


def fetch(source: dict, cache_dir: Path, now: datetime, lookahead_h: int, default_tz: str) -> FetchResult:
    name = source["name"]
    cache = cache_dir / f"{name}.ics"
    error = None
    fresh = True
    try:
        data = _read(source)
        cache_dir.mkdir(parents=True, exist_ok=True)
        tmp = cache.with_suffix(".tmp")
        tmp.write_bytes(data)
        os.chmod(tmp, 0o600)
        tmp.replace(cache)
    except Exception as exc:  # noqa: BLE001 - never include the URL (secret) in the message
        error = f"{type(exc).__name__}"
        fresh = False
        if not cache.exists():
            return FetchResult([], fresh=False, error=error)
        data = cache.read_bytes()
    occs, count = parse(data, now, lookahead_h, default_tz, source_name=name)
    return FetchResult(occs, fresh=fresh, error=error, event_count=count)


def _read(source: dict) -> bytes:
    if source["type"] == "ics_file":
        return Path(os.path.expanduser(source["path"])).read_bytes()
    if source["type"] == "ics_url":
        url = os.environ.get(source["env"], "").strip()
        if not url.startswith("https://"):
            raise RuntimeError("missing or non-https calendar URL")
        req = urllib.request.Request(url, headers={"User-Agent": "jarvis-reminders/1.0"})
        with urllib.request.urlopen(req, timeout=25) as resp:
            return resp.read()
    raise ValueError(f"unknown source type {source['type']!r}")


def parse(data: bytes, now: datetime, lookahead_h: int, default_tz: str, source_name: str = "") -> tuple[list[Occurrence], int]:
    cal = icalendar.Calendar.from_ical(data)
    tz = ZoneInfo(default_tz)
    window_start = now - timedelta(hours=2)
    window_end = now + timedelta(hours=lookahead_h)
    events = recurring_ical_events.of(cal, skip_bad_series=True).between(window_start, window_end)
    out: list[Occurrence] = []
    for ev in events:
        start = ev.get("DTSTART").dt
        if isinstance(start, date) and not isinstance(start, datetime):
            continue  # all-day events are not meetings
        origin_tz = getattr(start.tzinfo, "key", None) if start.tzinfo else None
        if start.tzinfo is None:
            start = start.replace(tzinfo=tz)
        end = _end(ev, start)
        title = str(ev.get("SUMMARY", "")).strip() or "(başlıksız toplantı)"
        cancelled = str(ev.get("STATUS", "")).upper() == "CANCELLED" or title.lower().startswith(CANCEL_PREFIXES)
        out.append(
            Occurrence(
                uid=str(ev.get("UID", title)),
                start_utc=start.astimezone(timezone.utc),
                end_utc=end.astimezone(timezone.utc),
                title=title,
                link=_link(ev),
                origin_tz=origin_tz,
                cancelled=cancelled,
                source=source_name,
            )
        )
    out.sort(key=lambda o: o.start_utc)
    return out, len(out)


def _end(ev, start: datetime) -> datetime:
    if ev.get("DTEND") is not None:
        end = ev.get("DTEND").dt
        if isinstance(end, datetime):
            return end if end.tzinfo else end.replace(tzinfo=start.tzinfo)
    if ev.get("DURATION") is not None:
        return start + ev.get("DURATION").dt
    return start + timedelta(minutes=30)


def _link(ev) -> str | None:
    for field in LINK_FIELDS:
        value = ev.get(field)
        if value is None:
            continue
        match = LINK_RE.search(str(value))
        if match:
            return match.group(0).rstrip(".,;")
    return None
