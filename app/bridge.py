#!/usr/bin/env python3
"""Small read-only helpers the desk app page can call through the app (no rebuild needed to add one).

  bridge.py history   -> {"items": [{ts, who, text, brain, channel}, ...]}   last 80 lines of the shared chat log
  bridge.py mode      -> {"mode": "auto"|"claude"|"local"}   who answers (shared with Telegram)
  bridge.py mode_auto | mode_claude | mode_local -> set it (the selector above the message box)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

CHAT_LOG = Path.home() / ".local/state/jarvis/chat.jsonl"


def history(limit: int = 80) -> dict:
    items: list[dict] = []
    try:
        lines = CHAT_LOG.read_text().splitlines()[-400:]
    except OSError:
        lines = []
    for ln in lines:
        try:
            r = json.loads(ln)
        except ValueError:
            continue
        if r.get("who") not in ("t", "j") or not str(r.get("text", "")).strip():
            continue
        # the same answer can be logged by two writers (plugin + app): keep the first within two minutes
        dup = next((p for p in items[-6:] if p["who"] == r["who"] and p["text"] == r["text"] and abs(p["ts"] - r.get("ts", 0)) < 120), None)
        if dup:
            continue
        items.append({"ts": int(r.get("ts", 0)), "who": r["who"], "text": r["text"], "brain": r.get("brain"), "channel": r.get("channel") or "app"})
    return {"items": items[-limit:]}


def main() -> int:
    name = sys.argv[1] if len(sys.argv) > 1 else ""
    if name == "history":
        out = history()
    elif name == "mode" or name in ("mode_auto", "mode_claude", "mode_local"):
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "localbrain"))
        import triage
        out = {"mode": triage.set_mode(name[5:]) if name != "mode" else triage.get_mode()}
    else:
        out = {"error": "unknown command"}
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
