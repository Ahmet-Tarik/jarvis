"""Team contract, job-search adapter (on a temp fixture only), CEO report rendering."""
import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ceo_report import render  # noqa: E402
from contract import TeamStatus  # noqa: E402
from jobsearch_adapter import status  # noqa: E402

TR = ZoneInfo("Europe/Istanbul")
NOW = datetime(2026, 11, 11, 9, 0, tzinfo=TR)


def _write(p: Path, events: list[dict]) -> Path:
    p.write_text("".join(json.dumps(e) + "\n" for e in events) + "not json\n")
    return p


def test_health_must_be_valid():
    with pytest.raises(ValueError):
        TeamStatus(team="x", label="X", as_of="now", health="great")


def test_adapter_summarizes_window_and_flags_decisions(tmp_path):
    ev = _write(tmp_path / "e.jsonl", [
        {"ts": "2026-11-09T01:00:00+03:00", "type": "job_discovered"},  # outside the 24h window
        {"ts": "2026-11-10T17:00:00+03:00", "type": "scrape_run", "errors": ["lever:x: TimeoutError"]},
        {"ts": "2026-11-10T17:01:00+03:00", "type": "job_discovered"},
        {"ts": "2026-11-10T17:02:00+03:00", "type": "job_ranked"},
        {"ts": "2026-11-10T18:00:00+03:00", "type": "packet_ready", "company": "Acme", "role": "Dev", "score": 80},
    ])
    s = status(NOW, ev)
    assert s.metrics["job_discovered"] == 1
    assert any("Acme" in d for d in s.waiting_on_user)
    assert s.health == "attention" and any("TimeoutError" in p for p in s.problems)


def test_stale_team_needs_attention_and_missing_log_is_down(tmp_path):
    ev = _write(tmp_path / "e.jsonl", [{"ts": "2026-11-08T09:00:00+03:00", "type": "scrape_run"}])
    assert status(NOW, ev).health == "attention"
    assert status(NOW, tmp_path / "missing.jsonl").health == "down"


def test_render_lists_decisions_once_with_overall_headline():
    a = TeamStatus(team="a", label="İş arama", as_of="x", done=["3 ilan"], waiting_on_user=["Karar 1"])
    b = TeamStatus(team="b", label="Yeni iş", as_of="x", health="attention", problems=["durdu"])
    out = render([a, b], NOW)
    assert out.startswith("📋 Sir, ekip raporu") and "dikkat isteyen" in out
    assert out.count("Karar 1") == 1 and "🟡 Yeni iş" in out
