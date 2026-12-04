"""Presence summary: streaks, per-app minutes and the speak gate (no real system calls)."""
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import activity  # noqa: E402

TR = ZoneInfo("Europe/Istanbul")
NOW = datetime(2026, 11, 11, 15, 0, tzinfo=TR)


def _s(minutes_ago, app="Code", idle=10):
    return {"ts": (NOW - timedelta(minutes=minutes_ago)).isoformat(timespec="seconds"), "app": app, "idle": idle}


def test_streak_and_app_minutes():
    samples = [_s(40, "Safari"), _s(35, idle=900), _s(30), _s(25), _s(20), _s(15), _s(10), _s(5)]
    r = activity.summarize(NOW, samples, [], "Code", 20)
    assert r["unbroken_minutes_at_keyboard"] == 30            # broken by the idle sample 35 min ago
    assert r["minutes_by_app_today"] == {"Code": 30, "Safari": 5}
    assert r["may_speak"] is True and r["why_not"] == []


def test_gate_blocks_when_spoke_recently_or_too_often_or_away_or_late():
    recent = [{"ts": (NOW - timedelta(minutes=30)).isoformat(timespec="seconds"), "topic": "mola"}]
    assert activity.summarize(NOW, [_s(5)], recent, "Code", 5)["may_speak"] is False
    many = [{"ts": (NOW - timedelta(hours=h)).isoformat(timespec="seconds"), "topic": str(h)} for h in (5, 4, 3, 2)]
    r = activity.summarize(NOW, [_s(5)], many, "Code", 5)
    assert r["may_speak"] is False and any("4 times" in w for w in r["why_not"])
    assert activity.summarize(NOW, [_s(5)], [], "Code", 3600)["may_speak"] is False        # away from the Mac
    assert activity.summarize(NOW.replace(hour=23), [], [], "Code", 5)["may_speak"] is False  # late


def test_sample_and_spoke_write_files(tmp_path, monkeypatch):
    monkeypatch.setattr(activity, "STATE", tmp_path)
    activity.sample(NOW, "Code", 12.4)
    activity.spoke(NOW, "mola önerisi")
    assert activity._read(activity._day_file(NOW))[0] == {"ts": NOW.isoformat(timespec="seconds"), "app": "Code", "idle": 12}
    assert activity._read(tmp_path / "spoke.jsonl")[0]["topic"] == "mola önerisi"


def test_return_after_absence_detected_for_idle_stretch_and_for_sleep_gap():
    idle_stretch = [_s(200), _s(195)] + [_s(m, idle=3000) for m in range(190, 5, -5)] + [_s(5)]
    r = activity.summarize(NOW, idle_stretch, [], "Code", 10)
    assert r["just_returned_after_minutes"] == 190 and r["unbroken_minutes_at_keyboard"] == 5
    asleep = [_s(300), _s(295), _s(5)]                       # Mac slept: no samples in between
    assert activity.summarize(NOW, asleep, [], "Code", 10)["just_returned_after_minutes"] == 290
    working = [_s(m) for m in range(60, 0, -5)]
    assert activity.summarize(NOW, working, [], "Code", 10)["just_returned_after_minutes"] is None
    short_break = [_s(40), _s(35, idle=900), _s(30, idle=1200), _s(5)]
    assert activity.summarize(NOW, short_break, [], "Code", 10)["just_returned_after_minutes"] is None


def test_weekly_review_counts_and_reads_only(tmp_path):
    import sqlite3
    import weekly
    now = datetime(2026, 11, 15, 20, 30, tzinfo=TR)
    pres = tmp_path / "presence"; pres.mkdir()
    (pres / "activity-2026-11-13.jsonl").write_text(
        '{"ts":"x","app":"Code","idle":10}\n{"ts":"x","app":"Code","idle":900}\n{"ts":"x","app":"loginwindow","idle":5}\n')
    days = [now.replace(hour=0, minute=0) - timedelta(days=i) for i in range(6, -1, -1)]
    c = weekly.computer(days, pres)
    assert c["total_minutes"] == 5 and c["top_apps"] == {"Code": 5} and c["days_with_data"] == 1
    db = tmp_path / "c.db"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE commitments (text, created_at, status, decision_at, origin)")
    con.executemany("INSERT INTO commitments VALUES (?,?,?,?,?)", [
        ("yürüyüş", "2026-11-12T05:00:00+00:00", "done", "2026-11-12T09:00:00+00:00", "brain"),
        ("cv bitir", "2026-11-13T05:00:00+00:00", "asked", None, "brain"),
        ("çamaşır", "2026-11-13T05:00:00+00:00", "done", "2026-11-13T06:00:00+00:00", "nag"),
        ("eski", "2026-11-01T05:00:00+00:00", "expired", "2026-11-02T05:00:00+00:00", "brain")])
    con.commit(); con.close()
    before = db.read_bytes()
    pr = weekly.promises(days[0], db)
    assert pr["created"] == 2 and pr["done"] == ["yürüyüş"] and pr["still_open"] == ["cv bitir"] and pr["unanswered"] == []
    assert db.read_bytes() == before
