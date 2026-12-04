"""Job-search team → TeamStatus. Strictly read-only: opens events.jsonl for reading, writes nothing."""
from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from contract import TeamStatus

TR = ZoneInfo("Europe/Istanbul")
EVENTS = Path.home() / "Private/job-search/autopilot/logs/events.jsonl"
STALE_AFTER = timedelta(hours=36)  # no scrape/daily run for this long → attention


def _ts(ev: dict) -> datetime | None:
    try:
        return datetime.fromisoformat(str(ev.get("ts")))
    except Exception:
        return None


def status(now: datetime | None = None, events_path: Path = EVENTS, window: timedelta = timedelta(hours=24)) -> TeamStatus:
    now = now or datetime.now(TR)
    since = now - window
    st = TeamStatus(team="job-search", label="İş arama", as_of=now.isoformat(timespec="minutes"))
    if not events_path.exists():
        st.health, st.problems = "down", ["Olay kaydı bulunamadı (events.jsonl yok)."]
        return st

    recent: list[dict] = []
    last_any = last_run = None
    with events_path.open("r", encoding="utf-8", errors="replace") as fh:  # read-only
        for line in fh:
            try:
                ev = json.loads(line)
            except Exception:
                continue
            t = _ts(ev)
            if not t:
                continue
            last_any = max(last_any, t) if last_any else t
            if ev.get("type") in ("scrape_run", "daily_run_complete"):
                last_run = max(last_run, t) if last_run else t
            if t >= since:
                recent.append(ev)

    c = Counter(ev.get("type") for ev in recent)
    st.last_activity = last_any.isoformat(timespec="minutes") if last_any else None
    st.metrics = {k: c[k] for k in ("job_discovered", "job_ranked", "shortlist_built", "packet_ready", "blocker", "scrape_run") if c[k]}

    if c["job_discovered"]:
        st.done.append(f"{c['job_discovered']} yeni ilan buldu, {c['job_ranked']} tanesini puanladı.")
    if c["shortlist_built"]:
        st.done.append("Kısa listeyi hazırladı.")
    if c["drive_backup"]:
        st.done.append("Yedeği aldı.")
    for ev in recent:
        if ev.get("type") == "packet_ready":
            st.waiting_on_user.append(f"Başvuru paketi hazır: {ev.get('company')} — {ev.get('role')} (puan {ev.get('score')}).")
        elif ev.get("type") == "blocker":
            st.waiting_on_user.append(f"Kararınız gerekiyor: {ev.get('company')} — {ev.get('role')}.")
        elif ev.get("type") == "scrape_run" and ev.get("errors"):
            st.problems.append(f"Tarama hatası: {', '.join(map(str, ev['errors']))[:120]}.")

    st.problems = list(dict.fromkeys(st.problems))  # same error repeated by several runs → once
    st.waiting_on_user = list(dict.fromkeys(st.waiting_on_user))
    if not last_run or now - last_run > STALE_AFTER:
        st.health = "attention"
        st.problems.append("Son 36 saatte tarama/günlük çalışma görünmüyor.")
    elif st.problems:
        st.health = "attention"
    st.next.append("Planlı taramalarına ve 09:00 brifingine devam edecek.")
    if events_path == EVENTS:                       # real run only; fixtures keep their own data
        try:                                        # read-only Turkish digest; never breaks the status
            import jobs_digest
            import jobs_view
            st.metrics["digest_tr"] = jobs_digest.render(jobs_view.overview())
        except Exception as e:                      # noqa: BLE001
            st.metrics["digest_error"] = type(e).__name__
    return st
