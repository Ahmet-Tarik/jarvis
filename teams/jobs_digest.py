#!/usr/bin/env python3
"""Read-only Turkish digest of the job-search team (Business Team 2.0 brief, Phase D). Writes nothing.

Builds on jobs_view.overview() (same read-only files) and renders: top shortlist items, ready-to-apply-yourself links,
application counts, and the one action that matters. Not wired into any scheduled message: JARVIS can call it later;
job-search search/apply behaviour is untouched.
Usage: python3 teams/jobs_digest.py [--json]
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import jobs_view  # noqa: E402

SAFE = re.compile(r"^https://[^\s<>\"']+$")


def _c(t, n=70) -> str:
    t = re.sub(r"[*_`\[\]<>\x00-\x1f]", "", str(t or "")).strip()
    return t if len(t) <= n else t[: n - 1] + "…"


def render(ov: dict, limit: int = 3) -> str:
    lines = [f"🧭 İş arama | kısa liste {ov.get('shortlist_date') or '—'}"]
    top = [i for i in ov.get("shortlist") or [] if i.get("state") == "not selected"][:limit]
    if top:
        lines.append("Öne çıkan ilanlar:")
        lines += [f"{i['n']}. {_c(i.get('company'), 40)} — {_c(i.get('title'), 50)} ({i.get('score')} puan, {_c(i.get('where'), 25)})" for i in top]
    stuck = [s for s in ov.get("stuck_candidates") or [] if SAFE.match(str(s.get("url") or ""))][:limit]
    if stuck:
        lines.append("Kendin başvurabileceklerin:")
        lines += [f"• {_c(s.get('company'), 40)} — {_c(s.get('title'), 50)} {s['url']}" for s in stuck]
    counts = ov.get("applications_by_status") or {}
    if counts:
        lines.append("Başvurular: " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))
    if top:
        lines.append(f"🎯 Senden beklenen: hazırlamamı istediklerini Telegram'da 'apply {','.join(str(i['n']) for i in top[:2])}' gibi yaz.")
    elif stuck:
        lines.append("🎯 Senden beklenen: yukarıdaki bağlantılardan birine kendin başvur.")
    else:
        lines.append("Yeni bir şey yok.")
    return "\n".join(lines)


if __name__ == "__main__":
    ov = jobs_view.overview()
    print(json.dumps({"digest_tr": render(ov)}, ensure_ascii=False) if "--json" in sys.argv else render(ov))
