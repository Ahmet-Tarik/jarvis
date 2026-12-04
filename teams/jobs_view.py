#!/usr/bin/env python3
"""Read-only view of the job-search team for JARVIS (tool `jarvis_jobs`, action=overview). Writes nothing.

Reads job-search's own files: the latest published shortlist, selections, the application tracker and the
search config, and prints one JSON object. Applying is NOT done here: that goes through the job-search
bridge (bridges/jobsearch_bridge.py), which reuses job-search's own unchanged command handler and rules.
"""
from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path.home() / "Private/job-search"
AUTO = ROOT / "autopilot"


def _load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


INTERN_WORDS = ("intern", "staj", "working student", "new grad", "yeni mezun", "graduate", "trainee")


def stuck(root: Path = ROOT, applied: set[str] = frozenset(), limit: int = 8) -> list[dict]:
    """Promising jobs the team will never act on by itself: location unclear ('needs_check') or a LinkedIn-only route.
    Read-only. Kullanıcı can apply to these himself; JARVIS can show the link."""
    seen = _load(root / "job_scraper/seen_jobs.json", {})
    jobs = next(iter(seen.values())) if len(seen) == 1 and isinstance(next(iter(seen.values())), dict) else seen
    out = []
    for key, v in jobs.items():
        if not isinstance(v, dict) or v.get("status") != "ranked" or (v.get("company") or "") in applied:
            continue
        title = (v.get("title") or "").lower()
        intern = any(w in title for w in INTERN_WORDS)
        score = v.get("rank_score") or 0
        decision = str(v.get("location_decision"))
        if decision not in ("eligible", "needs_check") or score < (50 if intern else 60):
            continue
        if str(v.get("location") or "").strip().lower() in ("india", "pakistan", "united states", "usa"):
            continue                                   # foreign remote roles that rarely accept Türkiye
        if 'india' in title or 'india' in str(v.get('gaps') or '').lower()[:200]:
            continue
        out.append({"company": v.get("company"), "title": v.get("title"), "score": score, "internship": intern,
                    "location": decision, "why_stuck": str(v.get("location_reason") or "route: LinkedIn only")[:140],
                    "url": v.get("url"), "posted": v.get("posted_date")})
    return sorted(out, key=lambda x: (not x["internship"], -x["score"]))[:limit]


def overview(root: Path = ROOT) -> dict:
    auto = root / "autopilot"
    index = _load(auto / "state/shortlist_index.json", {})
    latest = index.get("latest")
    sl = _load(auto / f"state/shortlists/{latest}.json", {}) if latest else {}
    sel = _load(auto / "state/selections.json", [])
    sel = sel if isinstance(sel, list) else sel.get("selections", [])
    chosen = {s.get("key"): s.get("status") for s in sel if isinstance(s, dict)}
    items = [{"n": i, "company": it.get("company"), "title": it.get("title"), "type": it.get("category"),
              "score": it.get("score"), "where": it.get("remote") or it.get("location"),
              "risk": (it.get("risks") or [""])[0][:160], "state": chosen.get(it.get("key"), "not selected")}
             for i, it in enumerate(sl.get("items") or [], 1)]
    rows = []
    try:
        with (root / "job_search_tracker.csv").open(encoding="utf-8", newline="") as fh:
            rows = list(csv.DictReader(fh))
    except OSError:
        pass
    cfg = _load(auto / "config.json", {})
    queries = (cfg.get("scrape") or {}).get("linkedin") or []
    return {
        "shortlist_id": latest, "shortlist_date": sl.get("date"), "shortlist": items,
        "applications_by_status": dict(Counter((r.get("status") or "?").strip() for r in rows)),
        "applications": [{"date": r.get("date"), "company": r.get("company"), "role": r.get("role"), "status": r.get("status"),
                          "submitted_by": "the team automatically" if "auto" in f"{r.get('channel', '')} {r.get('notes', '')}".lower()
                          else "Kullanıcı himself or with his approval"}
                         for r in rows][-15:],
        "stuck_candidates": stuck(root, {r.get("company") for r in rows if (r.get("status") or "") in ("applied", "withdrawn")}),
        "search": {"linkedin_queries": len(queries),
                   "internship_queries": sum(1 for q in queries if q.get("pipeline") == "internship"
                                             or "intern" in str(q.get("query", "")).lower() or "staj" in str(q.get("query", "")).lower())},
        "rules": ("The team already searches internships and junior roles every day. It submits by itself only when its own "
                  "rules allow (suitable role, eligible location, employer's own form without login/CAPTCHA, all answers known); "
                  "anything else is prepared as a packet and waits for Kullanıcı. stuck_candidates are promising jobs the team will "
                  "never act on alone (location unclear, or applying needs a LinkedIn / Kariyer.net login); Kullanıcı can apply to "
                  "them himself in a minute from the link. 'apply' here selects shortlist numbers for "
                  "preparation, exactly like his Telegram command 'apply 1,3'. Preparation itself (CV, cover letter, "
                  "form, submission) is done by the team's AI run, a scheduled task inside the Claude desktop app at about "
                  "07:48 and 13:55 every day. Nothing outside that app can start it early, so you cannot. If he wants it "
                  "now: Claude desktop app > Scheduled > 'Job search: midday ranking and drafting' > Run now."),
    }


if __name__ == "__main__":
    print(json.dumps(overview(), ensure_ascii=False))
    sys.exit(0)
