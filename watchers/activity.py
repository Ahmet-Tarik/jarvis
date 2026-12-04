#!/usr/bin/env python3
"""JARVIS presence — what Kullanıcı is doing at the Mac, so the brain can speak up like a person would.

  sample   → append one line {ts, app, idle} (run every 5 min by an OpenClaw command automation; prints NO_REPLY)
  summary  → JSON for the `jarvis_presence` tool: frontmost app, idle time, per-app minutes today, unbroken
             work streak, how often JARVIS already spoke unprompted today, and whether it may speak now
  spoke    → record that JARVIS sent an unprompted message (--topic), so it does not repeat itself

Only the frontmost app NAME is recorded (no window titles, no screen content, no keystrokes). Local files only,
pruned after 14 days. Silence it with JARVIS_PRESENCE=off.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

TR = ZoneInfo("Europe/Istanbul")
STATE = Path(os.environ.get("JARVIS_PRESENCE_DIR", Path.home() / ".local/state/jarvis/presence"))
SAMPLE_MIN = 5            # sampling interval the automation uses
ACTIVE_IDLE_S = 300       # a sample counts as "at the keyboard" below this idle time
MAX_PER_DAY = 4           # unprompted messages per day (briefings are separate)
MIN_GAP_MIN = 90          # minutes between two unprompted messages
HOURS = (10, 22)          # may speak between 10:00 and 22:00
KEEP_DAYS = 14
RETURN_MIN = 120          # away this long, then back → "welcome back" glance
LONG_STREAKS = (120, 240)  # unbroken minutes at the keyboard that earn a glance from the brain
OPENCLAW = os.environ.get("JARVIS_OPENCLAW") or os.environ.get("JARVIS_OPENCLAW_BIN", "/opt/homebrew/bin/openclaw")
PRESENCE_JOB = os.environ.get("JARVIS_PRESENCE_JOB", "")  # cron job UUID for "jarvis-presence"


def _run(argv: list[str]) -> str:
    try:
        return subprocess.run(argv, capture_output=True, text=True, timeout=10).stdout
    except Exception:
        return ""


def idle_seconds() -> float | None:
    m = re.search(r'"HIDIdleTime"\s*=\s*(\d+)', _run(["/usr/sbin/ioreg", "-c", "IOHIDSystem"]))
    return int(m.group(1)) / 1e9 if m else None


def front_app() -> str | None:
    asn = _run(["/usr/bin/lsappinfo", "front"]).strip()
    m = re.search(r'"([^"]+)"', _run(["/usr/bin/lsappinfo", "info", "-only", "name", asn])) if asn else None
    return re.sub(r"[‎‏]", "", m.group(1)).strip()[:60] if m else None


def _day_file(d: datetime) -> Path:
    return STATE / f"activity-{d.strftime('%Y-%m-%d')}.jsonl"


def _read(p: Path) -> list[dict]:
    out = []
    try:
        for line in p.read_text().splitlines():
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
    except OSError:
        pass
    return out


def sample(now: datetime, app: str | None, idle: float | None) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    with _day_file(now).open("a") as f:
        f.write(json.dumps({"ts": now.isoformat(timespec="seconds"), "app": app, "idle": None if idle is None else round(idle)},
                           ensure_ascii=False) + "\n")
    cutoff = (now - timedelta(days=KEEP_DAYS)).strftime("%Y-%m-%d")
    for p in STATE.glob("activity-*.jsonl"):
        if p.stem.removeprefix("activity-") < cutoff:
            p.unlink(missing_ok=True)


def spoke(now: datetime, topic: str) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    with (STATE / "spoke.jsonl").open("a") as f:
        f.write(json.dumps({"ts": now.isoformat(timespec="seconds"), "topic": topic[:120]}, ensure_ascii=False) + "\n")


def _active(s: dict) -> bool:
    """At the keyboard: recent input and not sitting on the lock screen."""
    return s.get("idle") is not None and s["idle"] < ACTIVE_IDLE_S and s.get("app") != "loginwindow"


def away_before_streak(samples: list[dict], now: datetime) -> int:
    """Minutes he was away right before the current unbroken streak (0 if he was not away, or nothing to compare)."""
    def ts(s: dict) -> datetime:
        return datetime.fromisoformat(s["ts"])

    if not samples or not _active(samples[-1]):
        return 0
    i = len(samples) - 1            # walk back over the current streak (a sleeping Mac leaves a time gap, no samples)
    while i > 0 and _active(samples[i - 1]) and ts(samples[i]) - ts(samples[i - 1]) <= timedelta(minutes=SAMPLE_MIN * 2 + 1):
        i -= 1
    j = i - 1                       # last sample where he was at the keyboard before that
    while j >= 0 and not _active(samples[j]):
        j -= 1
    return 0 if j < 0 else int((ts(samples[i]) - ts(samples[j])).total_seconds() // 60)


def summarize(now: datetime, samples: list[dict], spoken: list[dict], app: str | None, idle: float | None) -> dict:
    active = [s for s in samples if _active(s)]
    per_app: dict[str, int] = {}
    for s in active:
        per_app[s.get("app") or "?"] = per_app.get(s.get("app") or "?", 0) + SAMPLE_MIN
    streak, prev = 0, now
    for s in reversed(samples):  # unbroken run of active samples ending now
        ts = datetime.fromisoformat(s["ts"])
        if not _active(s) or (prev - ts) > timedelta(minutes=SAMPLE_MIN * 2 + 1):
            break
        streak, prev = streak + SAMPLE_MIN, ts
    away = away_before_streak(samples, now)
    today = [x for x in spoken if x.get("ts", "").startswith(now.strftime("%Y-%m-%d"))]
    last = datetime.fromisoformat(spoken[-1]["ts"]) if spoken else None
    gap = None if last is None else int((now - last).total_seconds() // 60)
    reasons = []
    if os.environ.get("JARVIS_PRESENCE", "on").lower() == "off":
        reasons.append("presence is switched off")
    if not HOURS[0] <= now.hour < HOURS[1]:
        reasons.append("outside 10:00-22:00")
    if len(today) >= MAX_PER_DAY:
        reasons.append(f"already spoke {len(today)} times today")
    if gap is not None and gap < MIN_GAP_MIN:
        reasons.append(f"last unprompted message was {gap} min ago")
    if idle is None or idle >= 1800:
        reasons.append("he is not at the Mac right now")
    return {
        "now": now.strftime("%Y-%m-%d %H:%M %A"),
        "front_app": app,
        "idle_minutes": None if idle is None else int(idle // 60),
        "unbroken_minutes_at_keyboard": streak,
        "just_returned_after_minutes": away if streak <= SAMPLE_MIN * 2 and away >= RETURN_MIN else None,
        "active_minutes_today": len(active) * SAMPLE_MIN,
        "minutes_by_app_today": dict(sorted(per_app.items(), key=lambda kv: -kv[1])[:8]),
        "first_seen_today": samples[0]["ts"][11:16] if samples else None,
        "unprompted_today": [{"at": x["ts"][11:16], "topic": x.get("topic", "")} for x in today],
        "may_speak": not reasons,
        "why_not": reasons,
    }


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    cmd = argv[0] if argv else "summary"
    now = datetime.now(TR)
    if cmd == "sample":
        if os.environ.get("JARVIS_PRESENCE", "on").lower() != "off":
            sample(now, front_app(), idle_seconds())
            samples = _read(_day_file(now))
            s = summarize(now, samples, _read(STATE / "spoke.jsonl"), None, samples[-1].get("idle"))
            # First sample after a long absence: let the brain glance up now instead of waiting for the next slot.
            returned = s["just_returned_after_minutes"] and s["unbroken_minutes_at_keyboard"] == SAMPLE_MIN
            long_stretch = s["unbroken_minutes_at_keyboard"] in LONG_STREAKS   # exactly at 2 h and 4 h without a break
            if PRESENCE_JOB and (returned or long_stretch) and s["may_speak"]:
                subprocess.Popen([OPENCLAW, "cron", "run", PRESENCE_JOB], stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, start_new_session=True)
        print("NO_REPLY")
    elif cmd == "spoke":
        spoke(now, argv[argv.index("--topic") + 1] if "--topic" in argv else "")
        print(json.dumps({"ok": True}))
    else:
        print(json.dumps(summarize(now, _read(_day_file(now)), _read(STATE / "spoke.jsonl"), front_app(), idle_seconds()),
                         ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
