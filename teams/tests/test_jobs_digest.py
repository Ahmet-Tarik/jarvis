"""jobs_digest renders a concise Turkish summary from fixture data only (never the real job-search folder)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from jobs_digest import render  # noqa: E402

OV = {"shortlist_date": "2026-12-03",
      "shortlist": [{"n": 1, "company": "Acme", "title": "Junior Backend Developer", "score": 78, "where": "Ankara", "state": "not selected"},
                    {"n": 2, "company": "Beta", "title": "Python Intern", "score": 70, "where": "Remote", "state": "prepared"},
                    {"n": 3, "company": "Gamma", "title": "*Evil* `cmd`", "score": 65, "where": "Remote", "state": "not selected"}],
      "stuck_candidates": [{"company": "Delta", "title": "Intern", "url": "https://jobs.example/1"},
                           {"company": "Bad", "title": "x", "url": "javascript:alert(1)"}],
      "applications_by_status": {"applied": 4, "drafted": 2}}


def test_digest_is_short_safe_and_actionable():
    t = render(OV)
    assert "Acme" in t and "Beta" not in t.split("Kendin")[0]        # already-prepared items skipped
    assert "javascript:" not in t and "`" not in t and "*" not in t
    assert "https://jobs.example/1" in t and "apply 1,3" in t
    assert len(t.split()) < 120


def test_empty_overview():
    assert "Yeni bir şey yok" in render({})


def test_jobsearch_adapter_attaches_digest_and_never_breaks(monkeypatch, tmp_path):
    import jobs_digest
    import jobsearch_adapter as ja
    ev = tmp_path / "events.jsonl"
    ev.write_text("", "utf-8")
    monkeypatch.setattr(ja, "EVENTS", ev)
    monkeypatch.setattr(jobs_digest.jobs_view, "overview", lambda: {"shortlist": [], "stuck_candidates": []})
    assert "Yeni bir şey yok" in ja.status(events_path=ev).metrics["digest_tr"]
    def boom():
        raise RuntimeError("x")
    monkeypatch.setattr(jobs_digest.jobs_view, "overview", boom)
    st = ja.status(events_path=ev)
    assert st.metrics["digest_error"] == "RuntimeError" and "digest_tr" not in st.metrics
