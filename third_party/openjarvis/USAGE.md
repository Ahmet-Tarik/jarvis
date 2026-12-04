# OpenJarvis code used in JARVIS

Source: https://github.com/open-jarvis/OpenJarvis — commit `68d4290663984508db94a6a59ade45c2b17859ed`
(2026-11-10), Copyright 2025 The OpenJarvis Authors, Apache License 2.0 (copy: `LICENSE` in this folder).
No NOTICE file exists upstream. OpenJarvis is NOT installed or run; only selected code was adapted.
"OpenJarvis" names/marks are not used for branding.

| Upstream file | What was taken | Adapted into | Modifications |
|---|---|---|---|
| `src/openjarvis/tools/approval_store.py` (`ApprovalStore`, `PendingAction`, status constants, `queue_action`, `get_action`, `list_pending`, `update_status`, `expire_stale` pattern) | SQLite-backed persistent item store with status lifecycle and id generation | `followups/store.py` (`CommitmentStore`, `Commitment`) | Pending action → commitment; statuses open/asked/done/dropped/expired; fields due_at, next_check_at, attempts, max_attempts, last_asked_at; removed permission_memory/tiers; added list_due/list_active/latest_asked/latest_created/snooze |
| `src/openjarvis/agents/scheduler.py` (`AgentScheduler._check_due_agents`, `_reconcile`) | "Select due items, skip inactive statuses" and "no activity past timeout → retry counter + 1, exhausted → terminal status" | `followups/engine.py › tick()` | Agents → commitments; "stall" = asked but unanswered; terminal status `expired`; backoff list; quiet hours; Turkish rendering; runs as an OpenClaw automation instead of a thread |
| `src/openjarvis/tools/proactive_tools.py` (`parse_approval_response`, `_APPROVAL_RE`) | Bracket stripping, regex decision + optional target id / bulk target, store update | `followups/engine.py › parse_reply()` | yes/no/approve/deny → Turkish done / not-yet / postpone / drop; default target = most recently asked (or just-captured within 15 min); 80-char guard so normal conversation is not hijacked |
| `src/openjarvis/agents/operative.py` (`OperativeAgent.run`) | Tick lifecycle: recall state → decide → persist | `followups/engine.py › tick()` structure | No LLM; state is the SQLite store |

Not used (evaluated): `monitor_operative.py` (LLM-driven long-horizon loop; our 9B model is unreliable at tool calls — kept deterministic), `orchestrator.py` (OpenClaw already runs the tool loop; its fail-closed `before_tool_call` idea already exists in `jarvis-core/policy.ts`), `loop_guard.py` (candidate for later), persona `_apply_persona` (OpenClaw workspace files already do this).

New code (not from OpenJarvis): Turkish commitment detection and time parsing (`engine.capture`, `parse_when`), CLI, OpenClaw hook wiring, tests.
