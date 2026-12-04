#!/usr/bin/env python3
"""Follow-up CLI used by the jarvis-core OpenClaw plugin and the follow-up automation.

  capture --text T   → JSON {captured, id, text, due, check, duplicate}
  resolve --text T   → JSON {resolved, id, text, action}
  list               → JSON {items:[...]}
  tick               → Telegram text or NO_REPLY (OpenClaw automation announces stdout)
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from followups.engine import add_explicit, capture, fmt_local, parse_reply, set_status, tick  # noqa: E402
from followups.store import CommitmentStore, iso  # noqa: E402

DB = Path(os.environ.get("JARVIS_FOLLOWUPS_DB", Path.home() / ".local/state/jarvis/followups/commitments.db"))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["capture", "resolve", "list", "tick", "add", "set"])
    ap.add_argument("--text", default="")
    ap.add_argument("--when", default="")     # add: ISO due time decided by the model (naive = Istanbul)
    ap.add_argument("--id", default="")       # set: commitment id
    ap.add_argument("--action", default="")   # set: done|drop|postpone|not_yet
    ap.add_argument("--origin", default="brain")  # add: brain | nag (reminder awaiting acknowledgement)
    a = ap.parse_args(argv)
    store = CommitmentStore(DB)
    os.chmod(DB, 0o600)
    try:
        if a.cmd == "add":  # model-driven capture: no regex gate
            try:
                r = add_explicit(store, a.text, a.when or None, origin=a.origin)
                print(json.dumps({"ok": True, "duplicate": r.duplicate, "id": r.commitment.id, "text": r.commitment.text,
                                  "due": fmt_local(iso(r.due)) if r.due else None,
                                  "check": fmt_local(r.commitment.next_check_at)}, ensure_ascii=False))
            except ValueError as e:
                print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False))
        elif a.cmd == "set":
            try:
                c = set_status(store, a.id, a.action)
                print(json.dumps({"ok": False, "error": "no active commitment with that id"} if c is None else
                                 {"ok": True, "id": c.id, "text": c.text, "status": c.status,
                                  "check": fmt_local(c.next_check_at)}, ensure_ascii=False))
            except ValueError as e:
                print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False))
        elif a.cmd == "capture":
            r = capture(store, a.text)
            out = {"captured": False} if r is None else {
                "captured": True, "duplicate": r.duplicate, "id": r.commitment.id, "text": r.commitment.text,
                "due": fmt_local(iso(r.due)) if r.due else None, "check": fmt_local(r.commitment.next_check_at)}
            print(json.dumps(out, ensure_ascii=False))
        elif a.cmd == "resolve":
            r = parse_reply(store, a.text)
            print(json.dumps({"resolved": False} if r is None else
                             {"resolved": True, "id": r.commitment.id, "text": r.commitment.text, "action": r.action,
                              "next": fmt_local(r.commitment.next_check_at)}, ensure_ascii=False))
        elif a.cmd == "list":
            print(json.dumps({"items": [{"id": c.id, "text": c.text, "status": c.status, "attempts": c.attempts,
                                         "check": fmt_local(c.next_check_at)} for c in store.list_active()]},
                             ensure_ascii=False))
        else:
            print(tick(store))
    finally:
        store.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
