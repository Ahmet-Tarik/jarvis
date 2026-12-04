#!/usr/bin/env python3
"""JARVIS ops watcher — run every minute by an OpenClaw automation (command payload, no LLM).

Reads (never writes) job-search logs plus an isolated test fixture, picks out events that
need the user's attention, de-duplicates them, and prints ONE Telegram-ready message to stdout.
OpenClaw announces stdout to the owner; output "NO_REPLY" means "stay silent".

Guarantees
- First run baselines every source at end-of-file: history is never replayed.
- Each event is announced at most once (sha1 of source+line, persisted).
- If the previous announcement was not confirmed delivered by OpenClaw, it is re-sent once.
- job-search files are opened read-only; state lives in ~/.local/state/jarvis/ops-watch/.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

HOME = Path.home()
STATE_DIR = Path(os.environ.get("JARVIS_OPS_STATE", HOME / ".local/state/jarvis/ops-watch"))
STATE = STATE_DIR / "state.json"
FIXTURE = STATE_DIR / "test-events.jsonl"  # tests append here; never to job-search files
MAIL_NOTES = Path(os.environ.get("JARVIS_MAIL_NOTES", HOME / ".local/state/jarvis/mail/notes.jsonl"))  # jarvis-core mailrelay
JS = HOME / "Private/job-search/autopilot"
GATEWAY_LOG = Path(os.environ.get("JARVIS_GATEWAY_LOG", HOME / "Library/Logs/openclaw/gateway.log"))
# Scheduled Claude turns that Kullanıcı expects (JSON map via JARVIS_EXPECTED_JOBS: {"<cron-uuid>": "<label>"}).
def _load_expected_jobs() -> dict[str, str]:
    raw = os.environ.get("JARVIS_EXPECTED_JOBS", "").strip()
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        return {str(k): str(v) for k, v in parsed.items()} if isinstance(parsed, dict) else {}
    except ValueError:
        return {}


EXPECTED_JOBS = _load_expected_jobs()
MISSED_RE = re.compile(r"lane task error: lane=session:agent:main:cron:([0-9a-f-]{36}):run:([0-9a-f-]+).*?"
                       r"error=\"You've hit your [^\"]*?limit · resets ([0-9:apm]+)")
AUTH_RE = re.compile(r"Failed to authenticate: OAuth session expired")
JOB_NAME = "jarvis-ops-watch"
OPENCLAW = os.environ.get("JARVIS_OPENCLAW", "/opt/homebrew/bin/openclaw")
TR = ZoneInfo("Europe/Istanbul")
MAX_ITEMS = 5
# An event read long after it happened (the gateway was frozen, the Mac slept) is history, not news: skip it.
# 0 disables the check. Added 2026-11-22 after a restart replayed six already-resolved job-search blockers.
STALE_HOURS = float(os.environ.get("JARVIS_OPS_STALE_HOURS", "3"))
# job-search reports per-application problems itself (daily report + alerts.py); only system failures come here.
JS_PER_JOB_KEYS = ("slug", "company", "employer")
# Plain-Turkish wording for the job-search failures that actually occur; anything else falls back to type — detail.
JS_WORDING = [
    (re.compile(r"every portal call failed", re.I), "İlan taraması hiçbir siteye ulaşamadı (internet kesik olabilir)"),
    (re.compile(r"ollama not reachable", re.I), "Yerel model (Ollama) kapalı"),
    (re.compile(r"telegram error|URLError", re.I), "Telegram'a ulaşılamadı"),
]

NOTIFY_TYPES = re.compile(r"(blocker|error|fail|crash|exception|unhealthy|stuck)", re.I)
TEXT_ALERT = re.compile(r"(exit=[1-9]\d*|Traceback|\bERROR\b|\bFATAL\b)")


def sources() -> list[dict]:
    srcs = [
        {"id": "mail", "path": MAIL_NOTES, "kind": "mail", "label": "e-posta"},
        {"id": "fixture", "path": FIXTURE, "kind": "jsonl", "label": "TEST"},
        {"id": "js-events", "path": JS / "logs/events.jsonl", "kind": "jsonl", "label": "İş arama"},
        {"id": "gateway", "path": GATEWAY_LOG, "kind": "missed", "label": "JARVIS"},
    ]
    for step in ("morning", "evening", "scrape", "gmail"):
        srcs.append({"id": f"js-{step}", "path": JS / f"logs/launchd-{step}.log", "kind": "text", "label": f"İş arama · {step}"})
    return srcs


def load_state() -> dict:
    try:
        return json.loads(STATE.read_text())
    except Exception:
        return {"offsets": {}, "headers": {}, "seen": [], "outbox": None}


def save_state(st: dict) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    st["seen"] = st["seen"][-5000:]
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, ensure_ascii=False))
    os.chmod(tmp, 0o600)
    tmp.replace(STATE)


def read_new(src: dict, st: dict) -> list[str]:
    p: Path = src["path"]
    if not p.exists():
        return []
    size = p.stat().st_size
    off = st["offsets"].get(src["id"])
    if off is None and src["kind"] == "mail":
        off = 0  # our own outbox: every note is new, never baseline it away
    if off is None or off > size:  # first sight → baseline at EOF; truncated/rotated → restart at 0 next time
        st["offsets"][src["id"]] = size if off is None else 0
        return []
    with p.open("rb") as fh:  # read-only
        fh.seek(off)
        data = fh.read(size - off)
    last_nl = data.rfind(b"\n")
    if last_nl < 0:
        return []  # partial line; wait for the writer to finish it
    st["offsets"][src["id"]] = off + last_nl + 1
    return data[: last_nl + 1].decode("utf-8", "replace").splitlines()


def missed_note(line: str) -> tuple[str, str] | None:
    """A scheduled briefing that died on the Claude usage limit -> (run id, message for Kullanıcı)."""
    if AUTH_RE.search(line):
        # One message per day, not per failed run (added 2026-11-22: briefings had failed silently for a week).
        return f"auth-{datetime.now(TR):%Y-%m-%d}", ("Claude oturumum kapanmış efendim; brifingler ve sohbet bu yüzden "
                                                   "çalışmıyor. Terminalde `claude auth login` yazıp giriş yapmanız yeterli.")
    m = MISSED_RE.search(line)
    if not m or m.group(1) not in EXPECTED_JOBS:
        return None
    reset = m.group(3).replace("pm", " pm").replace("am", " am")
    try:
        t = datetime.strptime(reset, "%I:%M %p" if ":" in reset else "%I %p")
        reset = t.strftime("%H:%M")
    except ValueError:
        pass
    return m.group(2), (f"{EXPECTED_JOBS[m.group(1)]} gönderemedim efendim; Claude kotam dolmuştu. "
                        f"{reset} civarında yeniden açılıyor, isterseniz o zaman \"brifing ver\" demeniz yeterli.")


def notable(src: dict, line: str, st: dict) -> str | None:
    if src["kind"] == "jsonl":
        try:
            ev = json.loads(line)
        except Exception:
            return None
        typ = str(ev.get("type") or ev.get("event") or "")
        sev = str(ev.get("severity") or "").lower()
        if not (NOTIFY_TYPES.search(typ) or sev in ("error", "critical")):
            return None
        if src["id"] == "js-events" and any(ev.get(k) for k in JS_PER_JOB_KEYS):
            return None
        raw_ts = str(ev.get("ts") or "")
        if STALE_HOURS and raw_ts:
            try:
                age = datetime.now(TR) - datetime.fromisoformat(raw_ts).astimezone(TR)
                if age.total_seconds() > STALE_HOURS * 3600:
                    return None
            except ValueError:
                pass
        detail = str(ev.get("detail") or ev.get("message") or ev.get("reason") or ev.get("error") or "")
        ts = raw_ts[11:16]
        plain = next((text for rx, text in JS_WORDING if rx.search(detail)), None) if src["id"] == "js-events" else None
        body = plain or f"{typ}{' — ' + detail[:140] if detail else ''}"
        return f"{body}{' (' + ts + ')' if ts else ''}"
    if line.startswith("==="):
        st["headers"][src["id"]] = line.strip("= ").strip()[:40]
        return None
    if TEXT_ALERT.search(line):
        hdr = st["headers"].get(src["id"], "")
        return f"{line.strip()[:160]}{' (' + hdr + ')' if hdr else ''}"
    return None


def _collapse(items: list[str]) -> list[str]:
    """Same problem several times -> one line: '• [x] Tarama başarısız (3 kez, son 19:31)'."""
    groups: dict[str, list[str]] = {}
    for it in items:
        m = re.match(r"(.*?)(?: \((\d\d:\d\d)\))?$", it)
        groups.setdefault(m.group(1), []).append(m.group(2) or "")
    out = []
    for body, times in groups.items():
        last = next((t for t in reversed(times) if t), "")
        if len(times) > 1:
            out.append(f"{body} ({len(times)} kez{', son ' + last if last else ''})")
        else:
            out.append(f"{body}{' (' + last + ')' if last else ''}")
    return out


def last_delivery_ok() -> bool | None:
    """Was this job's previous non-silent run delivered? None = unknown."""
    try:
        jobs = json.loads(subprocess.run([OPENCLAW, "cron", "list", "--json"], capture_output=True, text=True, timeout=30).stdout or "{}")
        jobs = jobs if isinstance(jobs, list) else jobs.get("jobs", [])
        job = next((j for j in jobs if j.get("name") == JOB_NAME), None)
        if not job:
            return None
        runs = json.loads(subprocess.run([OPENCLAW, "cron", "runs", job["id"], "--json"], capture_output=True, text=True, timeout=30).stdout or "{}")
        entries = [e for e in runs.get("entries", []) if (e.get("summary") or "").strip() not in ("", "NO_REPLY")]
        if not entries:
            return None
        return str(entries[0].get("deliveryStatus")) == "delivered"
    except Exception:
        return None


def main() -> int:
    st = load_state()
    items: list[str] = []
    mails: list[str] = []
    for src in sources():
        for line in read_new(src, st):
            if src["kind"] == "mail":
                try:
                    ev = json.loads(line)
                except Exception:
                    continue
                note = str(ev.get("text") or "").strip()
                key = hashlib.sha1(f"mail|{ev.get('runId') or note}".encode()).hexdigest()
                if note and key not in st["seen"]:
                    st["seen"].append(key)
                    mails.append(note)
                continue
            if src["kind"] == "missed":
                found = missed_note(line)
                if found:
                    key = hashlib.sha1(f"missed|{found[0]}".encode()).hexdigest()
                    if key not in st["seen"]:
                        st["seen"].append(key)
                        mails.append(found[1])      # a standalone message, delivered like a mail note
                continue
            msg = notable(src, line, st)
            if not msg:
                continue
            key = hashlib.sha1(f"{src['id']}|{line.strip()}".encode()).hexdigest()
            if key in st["seen"]:
                continue
            st["seen"].append(key)
            items.append(f"• [{src['label']}] {msg}")

    # Quiet hours (the user's choice; default 00:00–08:00): hold, never drop; deliver together afterwards.
    hour = datetime.now(TR).hour
    qs, qe = int(os.environ.get("JARVIS_QUIET_START", "0")), int(os.environ.get("JARVIS_QUIET_END", "8"))
    quiet = False if qs == qe else ((qs <= hour < qe) if qs < qe else (hour >= qs or hour < qe))
    if quiet:
        st.setdefault("held", []).extend(items)
        st.setdefault("held_mail", []).extend(mails)
        save_state(st)
        print("NO_REPLY")
        return 0
    items = st.pop("held", []) + items
    mails = st.pop("held_mail", []) + mails

    resend = None
    ob = st.get("outbox")
    if ob and time.time() - ob.get("at", 0) > 50:
        ok = last_delivery_ok()
        if ok is False and not ob.get("retried"):
            resend = ob["text"]
            ob["retried"] = True
        elif ok is True or ob.get("retried"):
            st["outbox"] = None

    if not items and not mails and not resend:
        save_state(st)
        print("NO_REPLY")
        return 0

    items = _collapse(items)
    now = datetime.now(TR).strftime("%H:%M")
    parts = list(mails)
    if items:
        head = "Bir sorun var efendim" if len(items) == 1 else f"{len(items)} sorun var efendim"
        shown = items[:MAX_ITEMS] + ([f"• … ve {len(items) - MAX_ITEMS} olay daha"] if len(items) > MAX_ITEMS else [])
        parts.append(f"{head} ({now}):\n" + "\n".join(shown))
    if resend:
        parts.append("Önceki mesajım size ulaşmamış olabilir efendim, tekrar yazıyorum:\n" + resend)
    text = "\n\n".join(parts)
    if items or mails:
        st["outbox"] = {"at": time.time(), "text": "\n\n".join(mails + items[:MAX_ITEMS]), "retried": False}
    save_state(st)
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
