#!/usr/bin/env python3
"""JARVIS desk app data — writes hud/state.json every 2 minutes (OpenClaw command automation). Read-only: it
only collects what JARVIS already knows; hud/index.html (the app's page) renders it. Prints NO_REPLY.

Sources: watchers/activity.py (presence), followups/cli.py list, teams/ceo_report.py --json, `openclaw cron list`
(reminders + next scheduled turns), TASKS.md, tool-calls.jsonl (last tool uses). No secrets, no mail contents.
"""
from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime
from email.utils import parseaddr, parsedate_to_datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "watchers"))
import activity  # noqa: E402

TR = ZoneInfo("Europe/Istanbul")
PY = str(ROOT / ".venv/bin/python")
HOME = Path.home()
SCHEDULED = {"jarvis-morning-brief": "Sabah brifingi", "jarvis-evening-wrap": "Akşam kapanışı", "jarvis-presence": "Yoklama"}
TOOL_TR = {"jarvis_mail": "Maillere baktı", "web_search": "İnternette aradı", "web_fetch": "Sayfa açtı",
           "jarvis_reminders": "Hatırlatma", "jarvis_followups": "Takip", "jarvis_presence": "Sana göz attı",
           "jarvis_team_report": "Ekipleri yokladı", "jarvis_remember": "Hafızaya yazdı", "jarvis_pending": "Bekleyenler",
           "memory_search": "Hafızada aradı", "memory_get": "Hafızayı okudu", "read": "Dosya okudu",
           "write": "Dosya yazdı", "edit": "Dosya düzenledi", "session_status": "Saate baktı"}


def _json(argv: list[str], timeout: int = 25):
    try:
        out = subprocess.run(argv, capture_output=True, text=True, timeout=timeout).stdout
        i = min([x for x in (out.find("{"), out.find("[")) if x >= 0], default=-1)
        return json.loads(out[i:]) if i >= 0 else None
    except Exception:
        return None


def collect(now: datetime) -> dict:
    samples = activity._read(activity._day_file(now))
    presence = activity.summarize(now, samples, activity._read(activity.STATE / "spoke.jsonl"),
                                  activity.front_app(), activity.idle_seconds())
    follow = (_json([PY, str(ROOT / "followups/cli.py"), "list"]) or {}).get("items", [])
    teams = _json([PY, str(ROOT / "teams/ceo_report.py"), "--json"]) or []
    cron = _json([activity.OPENCLAW, "cron", "list", "--json"], 40) or {}
    jobs = cron if isinstance(cron, list) else cron.get("jobs", [])
    reminders, upcoming = [], []
    for j in jobs:
        name = str(j.get("name", ""))
        if name.startswith("jarvis-reminder") and j.get("enabled") is not False and j.get("schedule", {}).get("at"):
            at = datetime.fromisoformat(j["schedule"]["at"].replace("Z", "+00:00")).astimezone(TR)
            reminders.append((at, j.get("description") or ""))
        elif name in SCHEDULED and (j.get("state") or {}).get("nextRunAtMs"):
            upcoming.append((datetime.fromtimestamp(j["state"]["nextRunAtMs"] / 1000, TR), SCHEDULED[name]))
    tasks = []
    try:
        tasks = [ln[5:].strip() for ln in (HOME / ".openclaw/workspace/TASKS.md").read_text().splitlines() if ln.startswith("- [ ]")]
    except OSError:
        pass
    calls = []
    try:
        for ln in (HOME / ".local/state/jarvis/tool-calls.jsonl").read_text().splitlines()[-40:]:
            c = json.loads(ln)
            calls.append((datetime.fromisoformat(c["ts"].replace("Z", "+00:00")).astimezone(TR), str(c.get("tool", "")), c.get("decision")))
    except (OSError, ValueError):
        pass
    return {"presence": presence, "follow": follow, "teams": teams, "reminders": sorted(reminders),
            "upcoming": sorted(upcoming), "tasks": tasks, "calls": calls[-7:][::-1]}


def _when(at: datetime, now: datetime) -> str:
    day = "" if at.date() == now.date() else ("yarın " if (at.date() - now.date()).days == 1 else at.strftime("%d.%m "))
    return f"{day}{at.strftime('%H:%M')}"


def _mails(now: datetime) -> dict:
    """Header-only inbox snapshot written by the jarvis-core plugin (sender, subject, date, unread)."""
    try:
        snap = json.loads((HOME / ".local/state/jarvis/mail/inbox.json").read_text())
    except (OSError, ValueError):
        return {"at": None, "items": []}
    items = []
    for m in reversed(snap.get("messages") or []):
        try:
            at = parsedate_to_datetime(m.get("date") or "").astimezone(TR)
            when = _when(at, now)
        except (TypeError, ValueError):
            when = ""
        name, addr = parseaddr(m.get("from") or "")
        items.append({"from": (name or addr)[:60], "subject": (m.get("subject") or "(konu yok)")[:140],
                      "when": when, "unread": bool(m.get("unread"))})
    at = snap.get("at")
    return {"at": datetime.fromisoformat(at.replace("Z", "+00:00")).astimezone(TR).strftime("%H:%M") if at else None,
            "items": items}


def _brains(now: datetime) -> dict:
    """How many messages each brain answered today (localbrain/triage.py keeps the log)."""
    out = {"claude": 0, "local": 0}
    start = now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    try:
        for ln in (HOME / ".local/state/jarvis/routes.jsonl").read_text().splitlines():
            r = json.loads(ln)
            if r.get("ts", 0) >= start and r.get("brain") in out:
                out[r["brain"]] += 1
    except (OSError, ValueError):
        pass
    return out


def state(now: datetime) -> dict:
    """Everything the desk app shows, as plain JSON (hud/state.json)."""
    d = collect(now)
    p = d["presence"]
    health = [t.get("health", "ok") for t in d["teams"]]
    return {
        "updated": now.strftime("%H:%M:%S"),
        "date": now.strftime("%d.%m.%Y"),
        "health": "down" if "down" in health else "attention" if "attention" in health else "ok",
        "here": p["idle_minutes"] is not None and p["idle_minutes"] < 5 and p["front_app"] != "loginwindow",
        "presence": {"active": p["active_minutes_today"], "streak": p["unbroken_minutes_at_keyboard"],
                     "app": "Kilit ekranı" if p["front_app"] == "loginwindow" else p["front_app"],
                     "apps": [[a, m] for a, m in p["minutes_by_app_today"].items() if a != "loginwindow"][:6],
                     "spoke": len(p["unprompted_today"]), "spoke_max": activity.MAX_PER_DAY},
        "upcoming": [[_when(at, now), t] for at, t in d["upcoming"][:4]],
        "reminders": [[_when(at, now), t] for at, t in d["reminders"][:6]],
        "followups": [[c["check"][-5:], c["text"]] for c in d["follow"][:6]],
        "decisions": [x for t in d["teams"] for x in (t.get("waiting_on_user") or [])][:5],
        "teams": [{"label": t.get("label", "?"), "health": t.get("health", "ok"),
                   "note": _short("; ".join(t.get("problems") or []) or (t.get("done") or ["Sakin."])[0])} for t in d["teams"]],
        "tasks": d["tasks"][:6],
        "calls": [[at.strftime("%H:%M"), TOOL_TR.get(t, t), dec == "approve"] for at, t, dec in d["calls"]],
        "mail": _mails(now),
        "brains": _brains(now),
    }


def _short(t: str, n: int = 110) -> str:
    return t if len(t) <= n else t[: n - 1].rstrip() + "…"


def sync_local_memory() -> None:
    """The local brain's workspace gets real copies of MEMORY.md / USER.md (OpenClaw refuses symlinked bootstrap files)."""
    src, dst = HOME / ".openclaw/workspace", HOME / ".openclaw/workspace-local"
    for name in ("MEMORY.md", "USER.md"):
        try:
            a, b = src / name, dst / name
            if not b.exists() or a.read_bytes() != b.read_bytes():
                b.write_bytes(a.read_bytes())
        except OSError:
            pass


def main() -> int:
    now = datetime.now(TR)
    sync_local_memory()
    out = Path(__file__).resolve().parent / "state.json"
    tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps(state(now), ensure_ascii=False))
    tmp.replace(out)
    print("NO_REPLY")
    return 0


if __name__ == "__main__":
    sys.exit(main())
