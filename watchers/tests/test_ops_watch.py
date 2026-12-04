"""ops_watch: baseline, notable filter, dedup, routine silence, rotation. Temp state only."""
import importlib
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture
def ow(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("JARVIS_OPS_STATE", str(tmp_path))
    monkeypatch.setenv("JARVIS_QUIET_START", "0")
    monkeypatch.setenv("JARVIS_QUIET_END", "0")  # quiet hours off unless a test turns them on
    monkeypatch.setenv("JARVIS_MAIL_NOTES", str(tmp_path / "mail-notes.jsonl"))  # never the real outbox
    monkeypatch.setenv("JARVIS_GATEWAY_LOG", str(tmp_path / "gateway.log"))   # never the real gateway log
    monkeypatch.setenv("JARVIS_OPS_STALE_HOURS", "0")  # fixed 2026-11 timestamps; staleness has its own test
    import ops_watch
    importlib.reload(ops_watch)
    monkeypatch.setattr(ops_watch, "JS", tmp_path / "no-job-search")  # never touch real job-search here

    def run():
        ops_watch.main()
        return capsys.readouterr().out.strip()

    def emit(**ev):
        with ops_watch.FIXTURE.open("a") as fh:
            fh.write(json.dumps(ev) + "\n")

    return ops_watch, run, emit


def test_first_run_baselines_and_never_replays_history(ow):
    m, run, emit = ow
    emit(type="scrape_failed", detail="old failure before watcher started")
    assert run() == "NO_REPLY"          # baseline at EOF
    assert run() == "NO_REPLY"


def test_new_error_event_is_announced_once(ow):
    m, run, emit = ow
    m.FIXTURE.parent.mkdir(parents=True, exist_ok=True); m.FIXTURE.touch()
    run()
    emit(type="scrape_failed", detail="lever: TimeoutError", ts="2026-11-10T23:10:00+03:00")
    out = run()
    assert out.startswith("Bir sorun var efendim") and "scrape_failed — lever: TimeoutError (23:10)" in out
    assert run() == "NO_REPLY"


def test_identical_duplicate_line_is_suppressed(ow):
    m, run, emit = ow
    m.FIXTURE.parent.mkdir(parents=True, exist_ok=True); m.FIXTURE.touch()
    run()
    emit(type="blocker", detail="same", ts="2026-11-10T23:11:00+03:00")
    assert "blocker" in run()
    emit(type="blocker", detail="same", ts="2026-11-10T23:11:00+03:00")  # exact same event again
    assert run() == "NO_REPLY"


def test_routine_events_stay_silent(ow):
    m, run, emit = ow
    m.FIXTURE.parent.mkdir(parents=True, exist_ok=True); m.FIXTURE.touch()
    run()
    for t in ("job_discovered", "job_ranked", "gmail_check", "shortlist_sent"):
        emit(type=t)
    assert run() == "NO_REPLY"


def test_severity_and_batching(ow):
    m, run, emit = ow
    m.FIXTURE.parent.mkdir(parents=True, exist_ok=True); m.FIXTURE.touch()
    run()
    for i in range(7):
        emit(type="note", severity="error", detail=f"e{i}")
    out = run()
    assert "7 sorun" in out and "… ve 2 olay daha" in out


def test_stale_event_read_late_is_skipped(ow, monkeypatch):
    m, run, emit = ow
    m.FIXTURE.parent.mkdir(parents=True, exist_ok=True); m.FIXTURE.touch()
    run()
    monkeypatch.setattr(m, "STALE_HOURS", 3.0)
    emit(type="blocker", detail="from last week", ts="2026-11-01T08:17:02+03:00")
    assert run() == "NO_REPLY"


def test_job_search_per_job_blockers_skipped_and_system_ones_collapsed(ow, tmp_path):
    m, run, emit = ow
    log = tmp_path / "no-job-search" / "logs" / "events.jsonl"
    log.parent.mkdir(parents=True); log.touch()
    run()
    with log.open("a") as fh:
        fh.write(json.dumps({"type": "blocker", "company": "Sezzle", "slug": "s", "detail": "answers missing"}) + "\n")
        for t in ("08:17", "13:29", "19:31"):
            fh.write(json.dumps({"type": "blocker", "area": "scrape", "detail": "every portal call failed",
                                 "ts": f"2026-11-20T{t}:02+03:00"}) + "\n")
    out = run()
    assert "Sezzle" not in out and out.startswith("Bir sorun var efendim")
    assert "[İş arama] İlan taraması hiçbir siteye ulaşamadı (internet kesik olabilir) (3 kez, son 19:31)" in out


def test_quiet_hours_hold_then_deliver(ow, monkeypatch):
    m, run, emit = ow
    m.FIXTURE.parent.mkdir(parents=True, exist_ok=True); m.FIXTURE.touch()
    run()
    monkeypatch.setenv("JARVIS_QUIET_START", "0"); monkeypatch.setenv("JARVIS_QUIET_END", "24")  # always quiet
    emit(type="night_failure", detail="n1")
    assert run() == "NO_REPLY"                       # held, not dropped
    monkeypatch.setenv("JARVIS_QUIET_END", "0")      # quiet over
    assert "night_failure" in run()


def test_truncated_file_restarts_safely(ow):
    m, run, emit = ow
    m.FIXTURE.parent.mkdir(parents=True, exist_ok=True); m.FIXTURE.touch()
    run()
    emit(type="x_failed", detail="a")
    run()
    m.FIXTURE.write_text("")  # rotated
    assert run() == "NO_REPLY"
    emit(type="y_failed", detail="b")
    assert "y_failed" in run()


def _note(m, text, run_id):
    with m.MAIL_NOTES.open("a") as fh:
        fh.write(json.dumps({"type": "mail", "runId": run_id, "text": text}) + "\n")


def test_mail_note_is_delivered_verbatim_once_even_on_first_sight(ow):
    m, run, emit = ow
    _note(m, "📧 Sir, X'ten e-posta: Rapor\nÖzet.\n👉 cuma 17:00", "r1")  # written before watcher ever saw the file
    out = run()
    assert out.startswith("📧 Sir, X'ten e-posta: Rapor") and "sorun fark ettim" not in out
    assert run() == "NO_REPLY"
    _note(m, "📧 Sir, X'ten e-posta: Rapor\nÖzet.\n👉 cuma 17:00", "r1")  # same run id again → dedup
    assert run() == "NO_REPLY"


def test_mail_note_is_held_in_quiet_hours_and_delivered_after(ow, monkeypatch):
    m, run, emit = ow
    monkeypatch.setenv("JARVIS_QUIET_START", "0")
    monkeypatch.setenv("JARVIS_QUIET_END", "24")  # always quiet
    _note(m, "📧 Sir, gece gelen e-posta", "r2")
    assert run() == "NO_REPLY"
    monkeypatch.setenv("JARVIS_QUIET_END", "0")  # quiet off
    assert "gece gelen e-posta" in run()


def test_checkin_only_when_long_idle_in_daytime_once_a_day():
    from datetime import datetime
    from zoneinfo import ZoneInfo
    import checkin
    tr = ZoneInfo("Europe/Istanbul")
    noon = datetime(2026, 11, 12, 15, 0, tzinfo=tr)
    assert checkin.decide(noon, 5 * 3600, None).startswith("5 saattir ortalıkta yoksunuz")
    assert checkin.decide(noon, 2 * 3600, None) is None                      # not idle long enough
    assert checkin.decide(noon, 5 * 3600, "2026-11-12") is None              # already asked today
    assert checkin.decide(datetime(2026, 11, 12, 23, 0, tzinfo=tr), 9 * 3600, None) is None  # night
    assert checkin.decide(noon, None, None) is None                          # idle time unknown



def test_missed_briefing_on_usage_limit_is_reported_once(ow, monkeypatch):
    m, run, emit = ow
    briefing_id = "00000000-0000-4000-8000-000000000001"
    other_id = "00000000-0000-4000-8000-000000000002"
    monkeypatch.setitem(m.EXPECTED_JOBS, briefing_id, "Akşam kapanışını")
    m.GATEWAY_LOG.write_text("old line\n")
    assert run() == "NO_REPLY"                              # first run baselines at EOF
    line = ('2026-11-12T21:30:03.319+03:00 [diagnostic] lane task error: lane=session:agent:main:cron:'
            f'{briefing_id}:run:e39916a4-91e7-4de3-be4c-10ea9731c862 durationMs=3084 '
            'error="You\'ve hit your 5-hour limit · resets 11:40pm (Europe/Istanbul)" errorName=FailoverError\n')
    presence = line.replace(briefing_id, other_id)
    with m.GATEWAY_LOG.open("a") as f:
        f.write(presence + line + line)                      # presence glances stay silent; same run only once
    out = run()
    assert "Akşam kapanışını gönderemedim efendim" in out and "23:40" in out and out.count("gönderemedim") == 1
    assert run() == "NO_REPLY"


def test_expired_claude_login_is_reported_once_a_day(ow):
    m, run, emit = ow
    m.GATEWAY_LOG.parent.mkdir(parents=True, exist_ok=True); m.GATEWAY_LOG.touch()
    run()
    line = 'error diagnostic lane task error: lane=subagent error="Failed to authenticate: OAuth session expired and could not be refreshed"\n'
    with m.GATEWAY_LOG.open("a") as fh:
        fh.write(line * 3)
    out = run()
    assert out.count("claude auth login") == 1
    with m.GATEWAY_LOG.open("a") as fh:
        fh.write(line)
    assert run() == "NO_REPLY"
