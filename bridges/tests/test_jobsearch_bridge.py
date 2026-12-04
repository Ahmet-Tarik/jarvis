"""Contract tests for the job-search bridge. Run with job-search's interpreter:

    /opt/anaconda3/bin/python3 -m pytest -q jarvis/bridges/tests

All writes go to a temp dir (--test-state); real job-search state must stay byte-identical.
"""
import hashlib
import json
import subprocess
from pathlib import Path

import pytest

BRIDGE = Path(__file__).resolve().parents[1] / "jobsearch_bridge.py"
REAL_STATE = Path("~/Private/job-search/autopilot/state").expanduser()
PY = "/opt/anaconda3/bin/python3"


def item(n, company):
    return {"n": n, "key": f"synthetic-{n}", "company": company, "title": f"Junior Dev {n} (SYNTHETIC)",
            "url": f"https://example.invalid/{n}", "category": "junior", "score": 70, "prelim": False,
            "location": "Ankara", "remote": "hybrid", "eligibility": "ok", "risks": []}


@pytest.fixture
def state(tmp_path):
    (tmp_path / "shortlists").mkdir()
    for lid, companies in {"L1": ["AcmeA", "AcmeB"], "L2": ["BetaA"]}.items():
        sl = {"list_id": lid, "date": "2026-11-10", "items": [item(i + 1, c) for i, c in enumerate(companies)]}
        (tmp_path / "shortlists" / f"{lid}.json").write_text(json.dumps(sl))
    (tmp_path / "shortlist_index.json").write_text(json.dumps(
        {"lists": ["L1", "L2"], "latest": "L2", "by_message_id": {"111": "L1"}}))
    return tmp_path


def run(state, text, reply_to=""):
    out = subprocess.run([PY, str(BRIDGE), "--text", text, "--reply-to", reply_to, "--test-state", str(state)],
                         capture_output=True, text=True, timeout=60, check=True)
    return json.loads(out.stdout.strip().splitlines()[-1])


def fingerprint():
    h = hashlib.sha256()
    for p in sorted(REAL_STATE.glob("*.json")):
        if p.name in {"selections.json", "shortlist_index.json"}:
            h.update(p.read_bytes())
    return h.hexdigest()


def test_non_job_text_is_not_handled(state):
    assert run(state, "Merhaba JARVIS, bugün ne var?") == {"handled": False}
    assert run(state, "hatırla: kahvem şekersiz") == {"handled": False}


def test_list_renders_latest_shortlist(state):
    r = run(state, "liste")
    assert r["handled"] and "Job shortlist L2" in r["text"] and "BetaA" in r["text"]


def test_apply_uses_reply_binding_and_is_idempotent(state):
    r = run(state, "apply to 2", reply_to="111")  # reply to the L1 message → L1 item 2
    assert "AcmeB" in r["text"] and "list L1" in r["text"]
    again = run(state, "başvur 2", reply_to="111")
    assert "already selected" in again["text"]
    sel = json.loads((state / "selections.json").read_text())
    assert [(s["list_id"], s["company"], s["status"]) for s in sel] == [("L1", "AcmeB", "selected")]
    assert (state / "events.jsonl").exists()


def test_skip_and_unknown_number(state):
    r = run(state, "skip 1")
    assert r["handled"] and "Skipped" in r["text"]
    bad = run(state, "apply 9")
    assert "Not on the list: 9" in bad["text"]


@pytest.mark.parametrize("text", ["listele", "Listele.", "iş ilanlarını göster", "ilanları göster",
                                  "bugünkü ilanlar", "kısa liste", "hangi ilanlar var?", "JARVIS, iş ilanlarını göster"])
def test_turkish_list_variants_render_shortlist_read_only(state, text):
    r = run(state, text)
    assert r["handled"] and "Job shortlist L2" in r["text"]
    assert not (state / "selections.json").exists()  # listing never selects anything


@pytest.mark.parametrize("text", ["iş ilanları hakkında ne düşünüyorsun", "ilan vermek istiyorum", "listelemeyi sonra konuşalım"])
def test_sentences_about_jobs_are_not_commands(state, text):
    assert run(state, text) == {"handled": False}


def test_real_job_search_state_untouched(state):
    before = fingerprint()
    run(state, "apply 1")
    run(state, "skip 1")
    assert fingerprint() == before
