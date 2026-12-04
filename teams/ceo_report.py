#!/usr/bin/env python3
"""JARVIS chief-of-staff report: one Turkish brief across all teams (deterministic, no LLM).

Usage: python teams/ceo_report.py [--json]
Adding a team: write <team>_adapter.status() → TeamStatus and add it to ADAPTERS.
Not scheduled yet (job-search already sends its own 09:00 brief; avoid duplicates).
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
import business_adapter  # noqa: E402
import jobsearch_adapter  # noqa: E402
from contract import TeamStatus  # noqa: E402

TR = ZoneInfo("Europe/Istanbul")
ADAPTERS = [jobsearch_adapter.status, business_adapter.status]
ICON = {"ok": "🟢", "attention": "🟡", "down": "🔴"}


def render(statuses: list[TeamStatus], now: datetime) -> str:
    worst = "down" if any(s.health == "down" for s in statuses) else "attention" if any(s.health == "attention" for s in statuses) else "ok"
    head = {"ok": "her şey yolunda", "attention": "dikkat isteyen konular var", "down": "bir ekip çalışmıyor"}[worst]
    lines = [f"📋 Sir, ekip raporu ({now.strftime('%d.%m %H:%M')}): {head}."]
    decisions = [d for s in statuses for d in s.waiting_on_user]
    for s in statuses:
        lines.append(f"\n{ICON[s.health]} {s.label}")
        lines += [f"  • {d}" for d in s.done] or ["  • Son 24 saatte kayda değer bir iş yok."]
        lines += [f"  ⚠️ {p}" for p in s.problems]
    if decisions:
        lines.append(f"\n👉 Sizin kararınızı bekleyen {len(decisions)} konu:")
        lines += [f"  • {d}" for d in decisions[:5]] + ([f"  • … ve {len(decisions) - 5} konu daha"] if len(decisions) > 5 else [])
    return "\n".join(lines)


def main() -> int:
    now = datetime.now(TR)
    statuses = []
    for adapter in ADAPTERS:
        try:
            statuses.append(adapter(now))
        except Exception as e:  # one broken team must not hide the others
            statuses.append(TeamStatus(team=getattr(adapter, "__module__", "?"), label=str(getattr(adapter, "__module__", "?")),
                                       as_of=now.isoformat(), health="down", problems=[f"Rapor okunamadı: {e}"]))
    if "--json" in sys.argv:
        print(json.dumps([s.to_dict() for s in statuses], ensure_ascii=False, indent=2))
    else:
        print(render(statuses, now))
    return 0


if __name__ == "__main__":
    sys.exit(main())
