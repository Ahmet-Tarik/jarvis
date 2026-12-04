"""ICS parsing: time zones, DST, recurrence, exceptions, cancellations, links."""
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from jarvis_reminders.ics_source import parse

DATA = (Path(__file__).parent / "fixtures" / "outlook_synthetic.ics").read_bytes()
TR = ZoneInfo("Europe/Istanbul")
UTC = timezone.utc


def occs(now, hours=36):
    return parse(DATA, now, hours, "Europe/Istanbul", source_name="test")[0]


def by_title(items, prefix):
    return [o for o in items if o.title.startswith(prefix)]


def test_daily_sync_is_1220_turkey_time_in_winter():
    # 2026-11-11 (Wed): Europe is on CET (UTC+1) → 10:20 CET = 09:20 UTC = 12:20 TR
    sync = by_title(occs(datetime(2026, 11, 11, 6, 0, tzinfo=UTC)), "Daily Sync")
    first = sync[0]
    assert first.start_utc == datetime(2026, 11, 11, 9, 20, tzinfo=UTC)
    assert first.start_utc.astimezone(TR).strftime("%H:%M") == "12:20"


def test_daily_sync_shifts_to_1120_turkey_time_after_european_dst():
    # Europe switches to CEST on 2027-03-28; Türkiye has no DST.
    # 2027-03-29 (Mon): 10:20 CEST = 08:20 UTC = 11:20 TR
    sync = by_title(occs(datetime(2027, 3, 29, 5, 0, tzinfo=UTC)), "Daily Sync")
    assert sync[0].start_utc == datetime(2027, 3, 29, 8, 20, tzinfo=UTC)
    assert sync[0].start_utc.astimezone(TR).strftime("%H:%M") == "11:20"


def test_exdate_removes_friday_13th():
    days = {o.start_utc.date().isoformat() for o in by_title(occs(datetime(2026, 11, 13, 0, 0, tzinfo=UTC), 24), "Daily Sync")}
    assert "2026-11-13" not in days


def test_moved_single_occurrence_uses_override_time():
    sync = by_title(occs(datetime(2026, 11, 12, 0, 0, tzinfo=UTC), 20), "Daily Sync")
    assert [o.start_utc for o in sync] == [datetime(2026, 11, 12, 10, 0, tzinfo=UTC)]  # 11:00 CET


def test_cancelled_flagged_all_day_skipped_links_extracted():
    items = occs(datetime(2026, 11, 11, 0, 0, tzinfo=UTC), 20)
    cancelled = by_title(items, "Canceled")
    assert cancelled and all(o.cancelled for o in cancelled)
    assert not by_title(items, "Company holiday")
    assert by_title(items, "Daily Sync")[0].link.startswith("https://teams.microsoft.com/l/meetup-join/")
    zoom = by_title(items, "1:1")[0]
    assert zoom.link == "https://us02web.zoom.us/j/123456789?pwd=abc"
    assert not zoom.cancelled


def test_weekend_has_no_daily_sync():
    # 2026-11-14/15 is a weekend
    sync = by_title(occs(datetime(2026, 11, 14, 0, 0, tzinfo=UTC), 47), "Daily Sync")
    assert sync == []
