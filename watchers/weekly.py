#!/usr/bin/env python3
"""Weekly review data for JARVIS (tool `jarvis_week`). Read-only: opens every source for reading, writes nothing.

Prints one JSON object covering the last 7 days (Europe/Istanbul):
  computer   minutes at the keyboard per day and per app (watchers/activity.py samples)
  promises   follow-ups created, done, dropped, unanswered (followups commitments.db)
  jobs       applications by status in the tracker, and rows dated this week
  brains     how many messages Claude vs the local brain answered (localbrain/triage.py log)
The Claude brain turns this into a short, personal Sunday-evening message; this script only counts.
"""
from __future__ import annotations

import csv
import json
import sqlite3
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

TR = ZoneInfo("Europe/Istanbul")
HOME = Path.home()
PRESENCE = HOME / ".local/state/jarvis/presence"
FOLLOWUPS_DB = HOME / ".local/state/jarvis/followups/commitments.db"
TRACKER = HOME / "Private/job-search/job_search_tracker.csv"
ROUTES = HOME / ".local/state/jarvis/routes.jsonl"
SAMPLE_MIN, ACTIVE_IDLE_S = 5, 300
DAYS_TR = ["Pzt", "Sal", "Çar", "Per", "Cum", "Cmt", "Paz"]


def _active(s: dict) -> bool:
    return s.get("idle") is not None and s["idle"] < ACTIVE_IDLE_S and s.get("app") != "loginwindow"


def computer(days: list[datetime], presence_dir: Path = PRESENCE) -> dict:
    per_day, per_app = {}, Counter()
    for d in days:
        minutes = 0
        try:
            for line in (presence_dir / f"activity-{d:%Y-%m-%d}.jsonl").read_text().splitlines():
                try:
                    s = json.loads(line)
                except ValueError:
                    continue
                if _active(s):
                    minutes += SAMPLE_MIN
                    per_app[s.get("app") or "?"] += SAMPLE_MIN
        except OSError:
            pass
        per_day[f"{DAYS_TR[d.weekday()]} {d:%d.%m}"] = minutes
    tracked = [m for m in per_day.values() if m]
    return {"minutes_per_day": per_day, "total_minutes": sum(per_day.values()),
            "days_with_data": len(tracked), "top_apps": dict(per_app.most_common(6)),
            "note": "Only days with samples count; tracking started 2026-11-11."}


def promises(since: datetime, db: Path = FOLLOWUPS_DB) -> dict:
    out = {"created": 0, "done": [], "dropped": [], "unanswered": [], "still_open": []}
    if not db.exists():
        return out
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        rows = con.execute("SELECT text, created_at, status, decision_at, origin FROM commitments").fetchall()
    finally:
        con.close()
    for text, created, status, decided, origin in rows:
        if origin == "nag":            # reminders that waited for "done" are not promises
            continue
        c = datetime.fromisoformat(created)
        d = datetime.fromisoformat(decided) if decided else None
        if c >= since:
            out["created"] += 1
        if d and d >= since:
            key = {"done": "done", "dropped": "dropped", "expired": "unanswered"}.get(status)
            if key:
                out[key].append(text[:120])
        if status in ("open", "asked", "snoozed"):
            out["still_open"].append(text[:120])
    return out


def jobs(since: datetime, tracker: Path = TRACKER) -> dict:
    try:
        with tracker.open(encoding="utf-8", newline="") as fh:
            rows = list(csv.DictReader(fh))
    except OSError:
        return {"by_status": {}, "this_week": []}
    week = [{"date": r.get("date"), "company": r.get("company"), "role": r.get("role"), "status": r.get("status")}
            for r in rows if (r.get("date") or "") >= since.strftime("%Y-%m-%d")]
    return {"by_status": dict(Counter((r.get("status") or "?").strip() for r in rows)), "this_week": week}


def brains(since: datetime, log: Path = ROUTES) -> dict:
    out: dict[str, int] = defaultdict(int)
    try:
        for line in log.read_text().splitlines():
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("ts", 0) >= since.timestamp():
                out[r.get("brain", "?")] += 1
    except OSError:
        pass
    return dict(out)


def review(now: datetime | None = None) -> dict:
    now = now or datetime.now(TR)
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    days = [today - timedelta(days=i) for i in range(6, -1, -1)]
    since = days[0]
    return {"week": f"{days[0]:%d.%m} – {days[-1]:%d.%m.%Y}", "computer": computer(days), "promises": promises(since),
            "jobs": jobs(since), "brains": brains(since)}


if __name__ == "__main__":
    print(json.dumps(review(), ensure_ascii=False))
    sys.exit(0)
