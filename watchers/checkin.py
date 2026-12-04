#!/usr/bin/env python3
"""JARVIS check-in — "uzun süre yoksanız merak eder". Run every 30 min by an OpenClaw automation
(command payload, no LLM). Prints ONE Telegram line, or NO_REPLY.

Rules (deliberately conservative so it never becomes noise):
- only between 10:00 and 21:00 Türkiye time,
- only if the Mac has had no keyboard/mouse input for IDLE_HOURS (default 4),
- at most once per calendar day,
- weekdays and weekends alike; Kullanıcı can silence it with JARVIS_CHECKIN=off.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

TR = ZoneInfo("Europe/Istanbul")
STATE = Path(os.environ.get("JARVIS_CHECKIN_STATE", Path.home() / ".local/state/jarvis/checkin/state.json"))
IDLE_HOURS = float(os.environ.get("JARVIS_CHECKIN_IDLE_HOURS", "4"))


def idle_seconds() -> float | None:
    try:
        out = subprocess.run(["/usr/sbin/ioreg", "-c", "IOHIDSystem"], capture_output=True, text=True, timeout=10).stdout
        m = re.search(r'"HIDIdleTime"\s*=\s*(\d+)', out)
        return int(m.group(1)) / 1e9 if m else None
    except Exception:
        return None


def decide(now: datetime, idle: float | None, last_day: str | None) -> str | None:
    if os.environ.get("JARVIS_CHECKIN", "on").lower() == "off" or idle is None:
        return None
    if not 10 <= now.hour < 21 or idle < IDLE_HOURS * 3600 or last_day == now.strftime("%Y-%m-%d"):
        return None
    hours = int(idle // 3600)
    return f"{hours} saattir ortalıkta yoksunuz efendim. Her şey yolunda mı?"


def main() -> int:
    now = datetime.now(TR)
    try:
        st = json.loads(STATE.read_text())
    except Exception:
        st = {}
    msg = decide(now, idle_seconds(), st.get("last_asked_day"))
    if not msg:
        print("NO_REPLY")
        return 0
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps({"last_asked_day": now.strftime("%Y-%m-%d")}))
    print(msg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
