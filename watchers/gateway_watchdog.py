#!/usr/bin/env python3
"""Restart the OpenClaw gateway when it stops answering.

Run every 3 minutes by launchd (local.jarvis.gateway-watchdog). It runs outside the gateway
on purpose: when the gateway hangs, its own cron jobs hang with it.

The gateway has hung with its port still open (2026-11-22 and 2026-11-23): `openclaw gateway
status` then reports a timeout instead of "Connectivity check: ok". Two failed checks in a row
trigger `openclaw gateway restart`, at most MAX_RESTARTS_PER_HOUR times an hour, so a gateway
that cannot come up is not restarted in a loop. Nothing is sent to Telegram; each restart is
one line in the log.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

OPENCLAW = os.environ.get("JARVIS_OPENCLAW", "/opt/homebrew/bin/openclaw")
STATE_DIR = Path(os.environ.get("JARVIS_WATCHDOG_STATE", Path.home() / ".local/state/jarvis/gateway-watchdog"))
STATE = STATE_DIR / "state.json"
LOG = STATE_DIR / "watchdog.log"
FAILS_BEFORE_RESTART = 2
MAX_RESTARTS_PER_HOUR = 3
CHECK_TIMEOUT = 60
HEALTHY_MARK = "Connectivity check: ok"


def load_state() -> dict:
    try:
        return json.loads(STATE.read_text())
    except (OSError, ValueError):
        return {"fails": 0, "restarts": []}


def save_state(state: dict) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state))
    tmp.replace(STATE)


def log(msg: str) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    with LOG.open("a") as f:
        f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} {msg}\n")


def run(args: list[str]) -> tuple[bool, str]:
    try:
        p = subprocess.run([OPENCLAW, *args], capture_output=True, text=True, timeout=CHECK_TIMEOUT)
        return True, (p.stdout or "") + (p.stderr or "")
    except subprocess.TimeoutExpired:
        return False, "timed out"
    except OSError as e:
        return False, str(e)


def is_healthy() -> bool:
    ok, out = run(["gateway", "status"])
    return ok and HEALTHY_MARK in out


def decide(state: dict, healthy: bool, now: float) -> str:
    """Update state in place and return 'ok', 'wait', 'restart' or 'capped'."""
    state["restarts"] = [t for t in state.get("restarts", []) if now - t < 3600]
    if healthy:
        state["fails"] = 0
        return "ok"
    state["fails"] = state.get("fails", 0) + 1
    if state["fails"] < FAILS_BEFORE_RESTART:
        return "wait"
    if len(state["restarts"]) >= MAX_RESTARTS_PER_HOUR:
        return "capped"
    state["restarts"].append(now)
    state["fails"] = 0
    return "restart"


def main() -> int:
    state = load_state()
    action = decide(state, is_healthy(), time.time())
    if action == "restart":
        ok, out = run(["gateway", "restart"])
        log(f"gateway unresponsive twice in a row; restarted ({'ok' if ok else out.strip()[:120]})")
    elif action == "capped":
        if state.get("fails") == FAILS_BEFORE_RESTART:  # log once per streak, not every 3 minutes
            log(f"gateway still unresponsive; {MAX_RESTARTS_PER_HOUR} restarts this hour, waiting")
    save_state(state)
    return 0


if __name__ == "__main__":
    sys.exit(main())
