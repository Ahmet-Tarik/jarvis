"""Business-team adapter on temp fixtures only (never reads the real ~/Private folder)."""
import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from business_adapter import status  # noqa: E402

TR = ZoneInfo("Europe/Istanbul")
NOW = datetime(2026, 12, 1, 9, 0, tzinfo=TR)


def _write(p: Path, data) -> Path:
    p.write_text(data if isinstance(data, str) else json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return p


def test_missing_file_is_down(tmp_path):
    s = status(NOW, tmp_path / "nope.json")
    assert s.health == "down" and s.problems


def test_corrupt_file_is_down(tmp_path):
    s = status(NOW, _write(tmp_path / "s.json", "{not json"))
    assert s.health == "down"


def test_fresh_status_passes_through(tmp_path):
    p = _write(tmp_path / "s.json", {
        "health": "ok", "last_run": "2026-11-30T20:00:00+03:00",
        "done": ["3 kart"], "waiting_on_user": ["karar A"], "next": ["test"],
        "ideas": [{"title": "A", "score": 20}, {"title": "B", "score": 27}]})
    s = status(NOW, p)
    assert s.health == "ok" and s.waiting_on_user == ["karar A"]
    assert s.metrics == {"ideas": 2, "top_idea": "B"}


def test_stale_run_and_bad_health_flagged(tmp_path):
    p = _write(tmp_path / "s.json", {"health": "great", "last_run": "2026-11-10T20:00:00+03:00"})
    s = status(NOW, p)
    assert s.health == "attention"
    assert any("gündür" in x for x in s.problems)


def test_stale_ok_becomes_attention(tmp_path):
    p = _write(tmp_path / "s.json", {"health": "ok", "last_run": "2026-11-01T20:00:00+03:00"})
    assert status(NOW, p).health == "attention"


def test_schema_v1_fields_reach_jarvis(tmp_path):
    """Business Team 2.0 status.json (fixture) → adapter exposes experiment, funnel, top leads and the Turkish digest."""
    p = _write(tmp_path / "s.json", {
        "health": "attention", "last_run": "2026-12-01T08:00:00+03:00", "schema_version": 1,
        "waiting_on_user": ["Ekibe mesaj at"], "ideas": [{"title": "A", "score": 56}],
        "active_experiment": {"title": "Dil kursu talep testi", "next_review": "2026-12-18"},
        "metrics": {"verified_leads": 8, "contacted": 0},
        "leads": [{"name": f"K{i}", "why": "w", "link": "https://x.tr", "status": "draft_ready"} for i in range(5)],
        "approval_requests": [], "digest_tr": "💼 İş ekibi | 01.12", "digest_changed": True,
        "report_path": "reports/2026-12-01.md"})
    s = status(NOW, p)
    assert s.health == "attention" and s.waiting_on_user == ["Ekibe mesaj at"]
    m = s.metrics
    assert m["active_experiment"] == "Dil kursu talep testi" and m["next_review"] == "2026-12-18"
    assert m["funnel"]["verified_leads"] == 8 and len(m["top_leads"]) == 3
    assert m["digest_tr"].startswith("💼") and m["report_path"].endswith("reports/2026-12-01.md")
