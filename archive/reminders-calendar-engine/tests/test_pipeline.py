"""End-to-end: fixture calendar → run_once → file outbox + SQLite delivery records."""
import json
import shutil
import urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from jarvis_reminders import cli
from jarvis_reminders.notify import DeliveryError, FileNotifier, TelegramNotifier
from jarvis_reminders.store import Store

FIXTURE = Path(__file__).parent / "fixtures" / "outlook_synthetic.ics"
UTC = timezone.utc
SYNC = datetime(2026, 11, 11, 9, 20, tzinfo=UTC)  # 12:20 TR


def cfg_for(ics: Path) -> dict:
    return {"timezone": "Europe/Istanbul", "offsets_minutes": [30, 10, 5], "lookahead_hours": 36,
            "grace_after_start_minutes": 5,
            "sources": [{"name": "fixture", "type": "ics_file", "path": str(ics), "enabled": True}]}


def outbox(state: Path):
    p = state / "outbox.jsonl"
    return [json.loads(line) for line in p.read_text().splitlines()] if p.exists() else []


def test_full_day_simulation_messages_and_delivery_records(tmp_path):
    ics = tmp_path / "cal.ics"
    shutil.copy(FIXTURE, ics)
    cfg, notifier = cfg_for(ics), FileNotifier(tmp_path / "outbox.jsonl")
    now = SYNC - timedelta(minutes=40)
    while now <= SYNC + timedelta(minutes=10):
        cli.run_once(cfg, tmp_path, notifier, now)
        now += timedelta(minutes=1)
    texts = [m["text"] for m in outbox(tmp_path) if "Daily Sync" in m["text"]]
    assert len(texts) == 3
    assert texts[0].startswith("⏰ 30 dk sonra toplantı: Daily Sync (SYNTHETIC TEST)")
    assert "12:20 (Türkiye)" in texts[0]
    assert "https://teams.microsoft.com/l/meetup-join/" in texts[0]
    assert texts[1].startswith("⏰ 10 dk sonra") and texts[2].startswith("⏰ 5 dk sonra")
    assert not any("Sprint Review" in m["text"] for m in outbox(tmp_path))  # cancelled

    store = Store(tmp_path / "reminders.sqlite")
    rows = [r for r in store.recent(50) if r[4].startswith("Daily Sync")]
    assert {r[1] for r in rows} == {"sent"} and all(r[7] for r in rows)  # message_id recorded
    store.close()


def test_fetch_failure_uses_cache_and_does_not_invent_cancellations(tmp_path):
    ics = tmp_path / "cal.ics"
    shutil.copy(FIXTURE, ics)
    cfg, notifier = cfg_for(ics), FileNotifier(tmp_path / "outbox.jsonl")
    cli.run_once(cfg, tmp_path, notifier, SYNC - timedelta(minutes=30))
    ics.unlink()  # source disappears (network down)
    summary = cli.run_once(cfg, tmp_path, notifier, SYNC - timedelta(minutes=10))
    assert summary["errors"] and summary["sent"] == 1  # 10-min reminder still sent from cache
    assert not any("iptal" in m["text"] for m in outbox(tmp_path))


def test_reschedule_in_source_file(tmp_path):
    ics = tmp_path / "cal.ics"
    shutil.copy(FIXTURE, ics)
    cfg, notifier = cfg_for(ics), FileNotifier(tmp_path / "outbox.jsonl")
    cli.run_once(cfg, tmp_path, notifier, SYNC - timedelta(minutes=30))
    # organizer moves only today's occurrence from 10:20 to 11:20 CET (override)
    moved = FIXTURE.read_text().replace(
        "BEGIN:VEVENT\nUID:SYNTHETIC-CANCELLED-0002",
        "BEGIN:VEVENT\nUID:SYNTHETIC-DAILY-SYNC-0001\nRECURRENCE-ID;TZID=W. Europe Standard Time:20261111T102000\n"
        "SUMMARY:Daily Sync (SYNTHETIC TEST)\nDTSTART;TZID=W. Europe Standard Time:20261111T112000\n"
        "DTEND;TZID=W. Europe Standard Time:20261111T113500\nEND:VEVENT\nBEGIN:VEVENT\nUID:SYNTHETIC-CANCELLED-0002",
    )
    ics.write_text(moved)
    cli.run_once(cfg, tmp_path, notifier, SYNC - timedelta(minutes=25))
    last = outbox(tmp_path)[-1]["text"]
    assert last.startswith("🔁 Toplantı saati değişti") and "Yeni: 13:20 (Türkiye)" in last


def test_telegram_errors_never_leak_token(monkeypatch):
    secret = "123456:SECRET-TOKEN-VALUE"

    def boom(req, timeout):
        raise urllib.error.HTTPError(req.full_url, 401, "Unauthorized", {}, None)

    monkeypatch.setattr("urllib.request.urlopen", boom)
    with pytest.raises(DeliveryError) as exc:
        TelegramNotifier(secret, "42").send("hi")
    assert secret not in str(exc.value) and exc.value.__cause__ is None
