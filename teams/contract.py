"""Team status contract v1 — how every specialist team reports to JARVIS (chief of staff).

A team is anything that works for Kullanıcı on its own (job-search today; a business, a research
agent, etc. later). JARVIS never does the team's work; it reads each team's status, judges
whether things are on track, and briefs Kullanıcı. Adding a team = writing one adapter that returns
a TeamStatus. Adapters must be READ-ONLY toward the team's files.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

HEALTH = ("ok", "attention", "down")


@dataclass
class TeamStatus:
    team: str                       # stable id, e.g. "job-search"
    label: str                      # Turkish display name
    as_of: str                      # ISO time the status was computed
    health: str = "ok"              # ok | attention | down
    last_activity: str | None = None
    done: list[str] = field(default_factory=list)          # what the team accomplished in the window
    waiting_on_user: list[str] = field(default_factory=list)  # decisions only Kullanıcı can make
    problems: list[str] = field(default_factory=list)      # errors, stalls, risks
    next: list[str] = field(default_factory=list)          # what the team will do next
    metrics: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.health not in HEALTH:
            raise ValueError(f"health must be one of {HEALTH}")

    def to_dict(self) -> dict:
        return asdict(self)
