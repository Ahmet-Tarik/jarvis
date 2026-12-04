#!/usr/bin/env python3
"""Job-search command bridge: handle ONE Telegram message with job-search's own code.

Called by the OpenClaw `jarvis-core` plugin (before_dispatch hook) when OpenClaw is
the single Telegram receiver. It reuses job-search's unchanged `telegram_inbox.parse`
and `telegram_inbox.handle`, holds the same `telegram_inbox` lock the old poller
used, and prints one JSON line:

    {"handled": false}                       not a job command → JARVIS answers
    {"handled": true, "text": "..."}         job-search's own reply text

Must run with job-search's interpreter (/opt/anaconda3/bin/python3).

--test-state DIR redirects every job-search write (selections, shortlist index,
events log) into DIR so tests never touch real application history.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

AUTOPILOT = Path(os.environ.get("JOBSEARCH_AUTOPILOT", "~/Private/job-search/autopilot")).expanduser()

# Natural Turkish ways to ask for the shortlist. They map ONLY to the read-only
# "list" command; apply/skip keep job-search's own verbs and number rules, so the
# authorization semantics (AUTHORIZATION.md) are unchanged.
LIST_ALIASES = re.compile(
    r"^\s*(jarvis[,\s]+)?("
    r"listele|listeyi göster|liste göster|listeyi at|kısa liste(yi)?( göster)?|shortlisti? göster|"
    r"(bugünkü |yeni |son )?(iş )?ilan(lar|ları)?(ı|ını|ları|larını)?( göster| listele| neler| ne var)?|"
    r"(bugün )?hangi ilanlar var|iş listesi(ni)?( göster)?"
    r")\s*[.!?]*\s*$",
    re.IGNORECASE,
)


STRICT = re.compile(
    r"^\s*(?:(?:apply|başvur|basvur|select|seç|sec|skip|geç|gec|no|hayır|hayir)(?:\s+to)?\s+\d{1,2}(?:\s*(?:,|ve|and)?\s*\d{1,2})*"
    r"|list|liste|shortlist)\s*[.!]*\s*$", re.IGNORECASE)


def normalize(text: str) -> str:
    """Map natural list requests to job-search's canonical 'liste'; everything else unchanged."""
    return "liste" if LIST_ALIASES.match(text or "") else text


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--text", required=True)
    ap.add_argument("--reply-to", default="")
    ap.add_argument("--test-state", help="redirect all job-search writes here (tests only)")
    args = ap.parse_args(argv)

    sys.path.insert(0, str(AUTOPILOT))
    import telegram_inbox as ti  # job-search's own module, unchanged
    import shortlist

    # Only strict command shapes reach job-search's parser: verb + nothing but numbers, or a list verb.
    # (2026-11-11: an ordinary sentence starting with "hayır" and containing digits skipped two shortlist items.)
    if not STRICT.match(normalize(args.text)):
        print(json.dumps({"handled": False}))
        return 0
    parsed = ti.parse(normalize(args.text))
    if not parsed:
        print(json.dumps({"handled": False}))
        return 0

    if args.test_state:
        d = Path(args.test_state)
        ti.SELECTIONS = d / "selections.json"
        shortlist.INDEX = d / "shortlist_index.json"
        shortlist.PUBLISHED_DIR = d / "shortlists"
        events = d / "events.jsonl"

        def _log(kind, **fields):
            with events.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps({"event": kind, **fields}, ensure_ascii=False) + "\n")
        ti.log_event = _log

    reply_to = int(args.reply_to) if str(args.reply_to).strip().isdigit() else None
    for _ in range(20):  # wait up to ~10 s if the legacy poller is mid-run
        with ti.single_instance("telegram_inbox") as ok:
            if ok:
                text = ti.handle(*parsed, reply_to=reply_to)
                print(json.dumps({"handled": True, "text": text}, ensure_ascii=False))
                return 0
        time.sleep(0.5)
    print(json.dumps({"handled": True, "text": "İş arama sistemi şu an meşgul; komutu 1 dakika sonra tekrar gönder."},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
