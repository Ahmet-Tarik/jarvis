"""Business team (System B) → TeamStatus. Strictly read-only: reads status.json, writes nothing."""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from contract import HEALTH, TeamStatus

TR = ZoneInfo("Europe/Istanbul")
STATUS = Path.home() / "Private/business-team/status.json"
STALE_AFTER = timedelta(days=8)  # weekly team: no run for 8 days → attention


def status(now: datetime | None = None, status_path: Path = STATUS) -> TeamStatus:
    now = now or datetime.now(TR)
    st = TeamStatus(team="business", label="İş fikri ekibi", as_of=now.isoformat(timespec="minutes"))
    if not status_path.exists():
        st.health, st.problems = "down", ["Durum dosyası bulunamadı (status.json yok)."]
        return st
    try:
        data = json.loads(status_path.read_text(encoding="utf-8"))
    except Exception as e:
        st.health, st.problems = "down", [f"Durum dosyası okunamadı: {e}"]
        return st

    st.label = data.get("label") or st.label
    st.health = data.get("health") if data.get("health") in HEALTH else "attention"
    st.last_activity = data.get("last_run")
    for key in ("done", "waiting_on_user", "problems", "next"):
        val = data.get(key) or []
        setattr(st, key, [str(x) for x in val] if isinstance(val, list) else [str(val)])
    ideas = data.get("ideas") or []
    st.metrics = {"ideas": len(ideas),
                  "top_idea": max(ideas, key=lambda i: i.get("score", 0)).get("title") if ideas else None}
    if data.get("schema_version") == 1:              # Business Team 2.0 (2026-12-04): richer, still read-only
        exp = data.get("active_experiment") or {}
        st.metrics.update({
            "active_experiment": exp.get("title"), "next_review": exp.get("next_review"),
            "funnel": data.get("metrics") or {},
            "top_leads": [{"name": l.get("name"), "why": l.get("why"), "link": l.get("link"), "status": l.get("status")}
                          for l in (data.get("leads") or [])[:3]],
            "approval_requests": len(data.get("approval_requests") or []),
            "digest_tr": data.get("digest_tr"), "digest_changed": data.get("digest_changed"),
            "report_path": str(status_path.parent / data["report_path"]) if data.get("report_path") else None,
        })

    try:
        last = datetime.fromisoformat(str(data.get("last_run")))
        if now - last > STALE_AFTER:
            st.problems.append(f"Ekip {(now - last).days} gündür çalışmadı.")
            if st.health == "ok":
                st.health = "attention"
    except Exception:
        st.problems.append("Son çalışma zamanı bilinmiyor.")
        if st.health == "ok":
            st.health = "attention"
    return st
