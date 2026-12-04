# Copyright 2025 The OpenJarvis Authors (original AgentScheduler / parse_approval_response)
# Copyright 2026 the user's JARVIS (modifications and new code)
# SPDX-License-Identifier: Apache-2.0
#
# Parts adapted from OpenJarvis (https://github.com/open-jarvis/OpenJarvis
# @ 68d4290663984508db94a6a59ade45c2b17859ed), Apache License 2.0 (third_party/openjarvis/LICENSE):
#   - tick():  adapted from src/openjarvis/agents/scheduler.py  AgentScheduler._check_due_agents
#              (select due items, skip inactive statuses) and AgentScheduler._reconcile
#              (no activity past timeout → retry counter++, exhausted → terminal status).
#              MODIFIED: agents → commitments; "stall" = asked but unanswered; terminal
#              status "expired" instead of "error"; quiet hours; Turkish message rendering.
#   - parse_reply(): adapted from src/openjarvis/tools/proactive_tools.py parse_approval_response
#              (strip id brackets, regex-match decision + optional target id / "all", update store).
#              MODIFIED: yes/no/approve/deny → Turkish done / not-yet / postpone / drop; default
#              target = most recently asked commitment; short-message guard.
#   - The tick lifecycle (recall state → decide → persist) follows agents/operative.py OperativeAgent.run.
# New (not from OpenJarvis): Turkish commitment detection and time parsing (capture()).
"""Commitment follow-ups: capture → ask later → resolve. No LLM in this path."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from .store import (STATUS_ASKED, STATUS_DONE, STATUS_DROPPED, STATUS_EXPIRED, Commitment,
                    CommitmentStore, utcnow)

TR = ZoneInfo("Europe/Istanbul")
FOLLOW_UP_AFTER_DUE = timedelta(minutes=15)   # ask shortly after the promised time
DEFAULT_CHECK = timedelta(hours=3)            # no time mentioned
RETRY_BACKOFF = [timedelta(hours=2), timedelta(hours=12)]  # unanswered → ask again (cf. stall retries)
NAG_AFTER_DUE = timedelta(minutes=5)           # origin="nag": reminder that waits for an acknowledgement
NAG_BACKOFF = [timedelta(minutes=10)]
NAG_MAX_ASKS = 2   # a "hatırlat" reminder is asked at most twice, then dropped silently (candidate 2026-11-22: too naggy)

# ---------------------------------------------------------------- capture (new code)
COMMIT_RE = re.compile(
    r"(\w+(acağım|eceğim|ıcağım|icağım|ucağım|üceğim|yacağım|yeceğim)\b|"
    r"\w{2,}(?:[ıiuü])?c[ae]m\b|"  # spoken forms: yapcam, gidicem, edicem, alıcam (stem ≥2 so the name "Ecem" is not a promise)
    r"\blazım\b|\bgerek(iyor|ecek)\b|"
    r"söz veriyorum|unutmamam lazım)", re.I)
NOT_COMMIT_RE = re.compile(
    r"(\?|(?:^|\s)m[ıiuü](?:sın|sınız|yım|yız)?(?=\s|$)|bilmiyorum|ne yapacağım|nasıl yapacağım|hatırlat|hatırla\s*:|"
    r"dışarıdayım|sonra konuşalım|bilgisayara geç)", re.I)
NUM = {"yarım": 0.5, "bir": 1, "iki": 2, "üç": 3, "dört": 4, "beş": 5, "on": 10, "yirmi": 20, "otuz": 30}


def _tr(now: datetime) -> datetime:
    return now.astimezone(TR)


def parse_when(text: str, now: datetime) -> datetime | None:
    """Turkish time phrase → aware datetime (Istanbul). None if no time is mentioned."""
    t = text.lower()
    m = re.search(r"(\d+|yarım|bir|iki|üç|dört|beş|on|yirmi|otuz)\s*(saat|dakika|dk)\s*sonra", t)
    if m:
        n = float(m.group(1)) if m.group(1).isdigit() else NUM[m.group(1)]
        return now + (timedelta(hours=n) if m.group(2) == "saat" else timedelta(minutes=n))
    local = _tr(now)
    # After midnight but before 05:00, "yarın" colloquially means "after I wake up" = today's date.
    tomorrow = "yarın" in t and local.hour >= 5
    part = next((p for p in ("öğleden sonra", "akşam", "gece", "sabah", "öğlen") if p in t), None)
    h = mi = None
    if (m := re.search(r"\b(\d{1,2})[:.](\d{2})\b", t)):
        h, mi = int(m.group(1)), int(m.group(2))
    elif (m := re.search(r"\b(\d{1,2})\s*buçuk", t)):
        h, mi = int(m.group(1)), 30
    elif (m := re.search(r"saat\s*(\d{1,2})\b", t)) or (m := re.search(r"\b(\d{1,2})'?\s*(?:de|da|te|ta)\b", t)):
        h, mi = int(m.group(1)), 0
    if h is None:
        if not (tomorrow or part or "yarın" in t):
            return None
        h, mi = {"sabah": 9, "öğlen": 13, "öğleden sonra": 15, "akşam": 20, "gece": 22}.get(part, 10), 0
    if part in ("akşam", "öğleden sonra") and h < 12:
        h += 12
    if part == "gece" and 6 <= h < 12:
        h += 12
    if h > 23 or mi > 59:
        return None
    base = local.replace(hour=h, minute=mi, second=0, microsecond=0)
    if tomorrow:
        return base + timedelta(days=1)
    if part or h > 12 or h == 0:
        return base if base > local else base + timedelta(days=1)
    cands = [base, base + timedelta(hours=12), base + timedelta(days=1)]  # 12h ambiguity → next upcoming
    return min(c for c in cands if c > local)


@dataclass
class Captured:
    commitment: Commitment
    due: datetime | None
    duplicate: bool


def is_commitment(text: str) -> bool:
    t = text.strip()
    return 4 <= len(t) <= 300 and bool(COMMIT_RE.search(t)) and not NOT_COMMIT_RE.search(t)


def capture(store: CommitmentStore, text: str, now: datetime | None = None, origin: str = "telegram") -> Captured | None:
    if not is_commitment(text):
        return None
    now = now or utcnow()
    clean = re.sub(r"^\s*jarvis[,\s]+", "", text.strip(), flags=re.I).rstrip(" .!")
    dup = store.find_active_duplicate(clean)
    if dup:
        return Captured(dup, None, True)
    due = parse_when(clean, now)
    check = (due + FOLLOW_UP_AFTER_DUE) if due else now + DEFAULT_CHECK
    check = _outside_quiet(check)
    return Captured(store.add(clean, text.strip(), check, due, origin=origin, created_at=now), due, False)


def add_explicit(store: CommitmentStore, text: str, when_iso: str | None = None, now: datetime | None = None,
                 origin: str = "brain") -> Captured:
    """The model decided this is a commitment (any phrasing, typos included); no regex gate.

    `when_iso` is the due time the model worked out (ISO; naive = Istanbul). Falls back to parse_when(text).
    """
    now = now or utcnow()
    clean = text.strip().rstrip(" .!")
    if not 2 <= len(clean) <= 300:
        raise ValueError("text must be 2–300 characters")
    dup = store.find_active_duplicate(clean)
    if dup:
        return Captured(dup, None, True)
    due = None
    if when_iso:
        due = datetime.fromisoformat(when_iso)
        if due.tzinfo is None:
            due = due.replace(tzinfo=TR)
    due = due or parse_when(clean, now)
    after = NAG_AFTER_DUE if origin == "nag" else FOLLOW_UP_AFTER_DUE
    check = _outside_quiet((due + after) if due and due > now else now + DEFAULT_CHECK)
    return Captured(store.add(clean, clean, check, due, origin=origin, created_at=now), due, False)


def set_status(store: CommitmentStore, cid: str, action: str, now: datetime | None = None) -> Commitment | None:
    """Explicit resolution by id (model-driven): done | drop | postpone | not_yet."""
    now = now or utcnow()
    c = store.get(cid)
    if c is None or c.status not in ("open", "asked"):
        return None
    if action == "done":
        store.resolve(cid, STATUS_DONE)
    elif action == "drop":
        store.resolve(cid, STATUS_DROPPED)
    elif action == "postpone":
        store.snooze(cid, _outside_quiet(_tr(now).replace(hour=10, minute=0, second=0, microsecond=0) + timedelta(days=1)))
    elif action == "not_yet":
        store.snooze(cid, _outside_quiet(now + timedelta(hours=2)))
    else:
        raise ValueError("action must be done|drop|postpone|not_yet")
    return store.get(cid)


# ---------------------------------------------------------------- tick (adapted from AgentScheduler)
def _quiet_bounds() -> tuple[int, int]:
    import os
    return int(os.environ.get("JARVIS_QUIET_START", "0")), int(os.environ.get("JARVIS_QUIET_END", "8"))


def in_quiet(dt: datetime) -> bool:
    qs, qe = _quiet_bounds()
    h = _tr(dt).hour
    return False if qs == qe else ((qs <= h < qe) if qs < qe else (h >= qs or h < qe))


def _outside_quiet(dt: datetime) -> datetime:
    if not in_quiet(dt):
        return dt
    _, qe = _quiet_bounds()
    local = _tr(dt)
    nxt = local.replace(hour=qe, minute=0, second=0, microsecond=0)
    return nxt if nxt > local else nxt + timedelta(days=1)


def _ago(iso_ts: str, now: datetime) -> str:
    d = datetime.fromisoformat(iso_ts)
    lt, ln = _tr(d), _tr(now)
    if lt.date() == ln.date():
        return f"bugün {lt:%H:%M}'de"
    if (ln.date() - lt.date()).days == 1:
        return f"dün {lt:%H:%M}'de"
    return f"{lt:%d.%m %H:%M}'de"


def tick(store: CommitmentStore, now: datetime | None = None) -> str:
    """One operative-style tick: recall due items → decide → persist → render. Returns text or NO_REPLY."""
    now = now or utcnow()
    if in_quiet(now):
        return "NO_REPLY"  # nothing is lost: items stay due until the quiet window ends
    asks, expired = [], []
    for c in store.list_due(now):  # cf. _check_due_agents
        limit = min(c.max_attempts, NAG_MAX_ASKS) if c.origin == "nag" else c.max_attempts
        if c.status == STATUS_ASKED and c.attempts >= limit:  # cf. _reconcile: retries exhausted
            store.resolve(c.id, STATUS_EXPIRED)
            expired.append(c)
            continue
        ladder = NAG_BACKOFF if c.origin == "nag" else RETRY_BACKOFF
        backoff = ladder[min(c.attempts, len(ladder) - 1)]
        store.mark_asked(c.id, now, _outside_quiet(now + backoff))  # cf. _reconcile: stall_retries + 1
        asks.append(c)
    if not asks:
        return "NO_REPLY"  # expiry is silent: an unanswered reminder is simply dropped, no "giving up" message
    lines = []
    if asks:
        if len(asks) == 1:
            c = asks[0]
            again = "Tekrar soruyorum: " if c.attempts >= 1 else ""
            if c.origin == "nag":
                lines.append(f"{again}{c.text} — halledebildiniz mi{'' if again else ' efendim'}?")
            else:
                lines.append(f"{again}«{c.text}» demiştiniz ({_ago(c.created_at, now)}). Yapabildiniz mi{'' if again else ' efendim'}?")
        else:
            lines.append("Açık kalan birkaç konu var efendim, hangileri bitti?")
            lines += [f"[{c.id}] «{c.text}» ({_ago(c.created_at, now)})" for c in asks]
        if len(asks) > 1:
            lines.append("Kodu yazıp «yaptım» ya da «vazgeç» demeniz yeterli.")
    return "\n".join(lines)


# ---------------------------------------------------------------- reply parsing (adapted from parse_approval_response)
_DONE = r"(yaptım|yaptim|baktım|aldım|tamamdır|tamam|hallettim|tamamladım|bitirdim|bitti|halloldu|oldu|konuştuk|aradım|gönderdim|ettim|done|evet)"
_NOT_YET = r"(henüz değil|daha değil|yapamadım|olmadı|hayır|unuttum|yapmadım)"
_POSTPONE = r"(ertele|yarın sor|sonra sor|yarına)"
_DROP = r"(vazgeç|vazgeçtim|iptal|gerek yok|gerek kalmadı|boşver|boş ver|sil|silebilirsin|kaldır|unut gitsin)"


def _fold(s: str) -> str:
    """Lowercase and strip Turkish diacritics so phone typing ('yaptim', 'vazgec', 'gerek kalmadi') matches."""
    return s.replace("İ", "i").replace("I", "ı").lower().translate(str.maketrans("ışçğöü", "iscgou"))


_DONE, _NOT_YET, _POSTPONE, _DROP = (_fold(x) for x in (_DONE, _NOT_YET, _POSTPONE, _DROP))
_REPLY_RE = re.compile(rf"^\s*(?:\b(?P<id>[a-f0-9]{{6}})\b\s*)?(?P<d>{_DONE}|{_NOT_YET}|{_POSTPONE}|{_DROP})\b", re.I)
# Unambiguous phrases may sit anywhere in a short reply ("sil onu ya gerek kalmadi", "ya boşver onu").
_ANYWHERE = {
    "drop": r"gerek kalmadi|gerek yok|vazgectim|vazgec|bosver|bos ver|iptal et|sil onu|onu sil|silebilirsin|unut gitsin",
    "postpone": r"yarin sor|sonra sor|ertele",
    "not_yet": r"henuz degil|yapamadim|yapmadim",
    "done": r"hallettim|tamamladim|bitirdim|yaptim",
}
_ANYWHERE_RE = re.compile(r"\b(?P<d>" + "|".join(_ANYWHERE.values()) + r")\b")


def _category(word: str) -> str:
    for cat, pat in (("drop", _DROP), ("postpone", _POSTPONE), ("not_yet", _NOT_YET), ("done", _DONE)):
        if re.fullmatch(pat, word) or re.fullmatch(_ANYWHERE[cat], word):
            return cat
    return "done"


@dataclass
class Resolution:
    commitment: Commitment
    action: str  # done | not_yet | postpone | drop


def parse_reply(store: CommitmentStore, text: str, now: datetime | None = None) -> Resolution | None:
    now = now or utcnow()
    t = _fold(re.sub(r"[\[\]\{\}\(\)]", " ", text).strip())  # same bracket stripping as upstream
    if len(t) > 80:
        return None  # long messages are conversation, not a follow-up answer
    m = _REPLY_RE.match(t)
    if not m and len(t) <= 60 and "?" not in t:
        m = _ANYWHERE_RE.search(t)
    if not m:
        return None
    cat = _category(m.group("d"))
    rid = m.groupdict().get("id")
    target = store.get(rid) if rid else store.latest_asked(now - timedelta(hours=12))
    if target is None and not rid and cat in ("drop", "done"):
        target = store.latest_created(now - timedelta(minutes=15))  # undo / close a just-captured item
    if target is None or target.status not in ("open", "asked"):
        return None
    if cat == "drop":
        store.resolve(target.id, STATUS_DROPPED); action = "drop"
    elif cat == "postpone":
        store.snooze(target.id, _outside_quiet(_tr(now).replace(hour=10, minute=0, second=0, microsecond=0) + timedelta(days=1))); action = "postpone"
    elif cat == "not_yet":
        store.snooze(target.id, _outside_quiet(now + timedelta(hours=2))); action = "not_yet"
    else:
        store.resolve(target.id, STATUS_DONE); action = "done"
    return Resolution(store.get(target.id), action)


def fmt_local(iso_ts: str | None) -> str:
    return _tr(datetime.fromisoformat(iso_ts)).strftime("%d.%m %H:%M") if iso_ts else "-"
