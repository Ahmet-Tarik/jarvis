"""Microsoft Graph source: parsing calendarView JSON, cache fallback, auth errors (no network)."""
import json
from datetime import datetime, timedelta, timezone

from jarvis_reminders import cli, graph_source
from jarvis_reminders.notify import FileNotifier

UTC = timezone.utc

SYNC = {
    "id": "AAMk-occ-1", "iCalUId": "040000008200E-SERIES",
    "subject": "Daily Sync",
    "start": {"dateTime": "2026-11-11T09:20:00.0000000", "timeZone": "UTC"},
    "end": {"dateTime": "2026-11-11T09:35:00.0000000", "timeZone": "UTC"},
    "isAllDay": False, "isCancelled": False,
    "responseStatus": {"response": "accepted"},
    "onlineMeeting": {"joinUrl": "https://teams.microsoft.com/l/meetup-join/19%3aSYNTH"},
    "originalStartTimeZone": "W. Europe Standard Time",
}


def ev(**over):
    d = json.loads(json.dumps(SYNC))
    d.update(over)
    return d


def test_parses_teams_meeting_in_utc_with_join_link():
    [o] = graph_source.parse_events([SYNC], "work")
    assert o.start_utc == datetime(2026, 11, 11, 9, 20, tzinfo=UTC)
    assert o.title == "Daily Sync" and not o.cancelled
    assert o.link.startswith("https://teams.microsoft.com/l/meetup-join/")
    assert o.uid == "040000008200E-SERIES"


def test_cancelled_declined_and_all_day():
    items = [ev(id="c", isCancelled=True), ev(id="d", responseStatus={"response": "declined"}),
             ev(id="a", isAllDay=True), ev(id="x", subject="Canceled: Retro")]
    out = graph_source.parse_events(items)
    assert len(out) == 3 and all(o.cancelled for o in out)


def test_link_fallback_from_body_preview():
    item = ev(onlineMeeting=None, bodyPreview="Join: https://us02web.zoom.us/j/999?pwd=x. Bye")
    assert graph_source.parse_events([item])[0].link == "https://us02web.zoom.us/j/999?pwd=x"


def test_non_utc_response_is_rejected():
    bad = ev(start={"dateTime": "2026-11-11T10:20:00", "timeZone": "W. Europe Standard Time"})
    try:
        graph_source.parse_events([bad])
    except ValueError:
        return
    raise AssertionError("must refuse non-UTC times rather than guess")


def test_auth_failure_uses_cache_and_reports_error(tmp_path, monkeypatch):
    src = {"name": "work", "type": "graph", "client_id": "c", "tenant_id": "t"}
    monkeypatch.setattr(graph_source, "read_events", lambda *a: [SYNC])
    ok = graph_source.fetch(src, tmp_path, datetime(2026, 11, 11, 8, 0, tzinfo=UTC), 36)
    assert ok.fresh and ok.error is None and len(ok.occurrences) == 1

    def expired(*a):
        raise graph_source.AuthRequired("sign-in needed")
    monkeypatch.setattr(graph_source, "read_events", expired)
    stale = graph_source.fetch(src, tmp_path, datetime(2026, 11, 11, 8, 30, tzinfo=UTC), 36)
    assert not stale.fresh and stale.error.startswith("AuthRequired") and len(stale.occurrences) == 1


def test_run_once_with_graph_source_sends_30_10_5(tmp_path, monkeypatch):
    monkeypatch.setattr(graph_source, "read_events", lambda *a: [SYNC])
    cfg = {"timezone": "Europe/Istanbul", "offsets_minutes": [30, 10, 5], "lookahead_hours": 36,
           "grace_after_start_minutes": 5,
           "sources": [{"name": "work", "type": "graph", "client_id": "c", "tenant_id": "t"}]}
    notifier = FileNotifier(tmp_path / "outbox.jsonl")
    start = datetime(2026, 11, 11, 9, 20, tzinfo=UTC)
    now = start - timedelta(minutes=35)
    while now <= start + timedelta(minutes=10):
        cli.run_once(cfg, tmp_path, notifier, now)
        now += timedelta(minutes=1)
    texts = [json.loads(l)["text"] for l in (tmp_path / "outbox.jsonl").read_text().splitlines()]
    assert [t.split(" toplantı")[0] for t in texts] == ["⏰ 30 dk sonra", "⏰ 10 dk sonra", "⏰ 5 dk sonra"]
    assert "12:20 (Türkiye)" in texts[0]
