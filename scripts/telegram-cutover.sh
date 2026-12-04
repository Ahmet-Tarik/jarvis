#!/bin/bash
# Move the single Telegram receiver between job-search's inbox job and OpenClaw.
#   status   — who is receiving right now
#   apply    — stop job-search inbox job, enable OpenClaw Telegram channel (one receiver)
#   rollback — disable OpenClaw Telegram channel, restart job-search inbox job
# job-search's plist file and schedule are never edited; only loaded/unloaded.
set -u
UID_=$(id -u)
INBOX_LABEL=com.jobsearch.autopilot.inbox
INBOX_PLIST="$HOME/Library/LaunchAgents/$INBOX_LABEL.plist"
LOG="$HOME/Library/Logs/jarvis/telegram-cutover.log"
mkdir -p "$(dirname "$LOG")"
say() { echo "$(date '+%F %T') $*" | tee -a "$LOG"; }

inbox_loaded() { launchctl print "gui/$UID_/$INBOX_LABEL" >/dev/null 2>&1; }
oc_enabled() { [ "$(openclaw config get channels.telegram.enabled 2>/dev/null)" = "true" ]; }

status() {
  inbox_loaded && echo "job-search inbox: LOADED (receiving)" || echo "job-search inbox: not loaded"
  oc_enabled && echo "OpenClaw telegram: ENABLED (receiving)" || echo "OpenClaw telegram: disabled"
  if inbox_loaded && oc_enabled; then echo "!! BOTH receivers active — run rollback or apply"; return 2; fi
}

case "${1:-status}" in
  status) status ;;
  apply)
    say "apply: unloading $INBOX_LABEL"
    launchctl bootout "gui/$UID_/$INBOX_LABEL" 2>/dev/null
    for _ in $(seq 1 30); do pgrep -f "telegram_inbox.py" >/dev/null || break; sleep 1; done  # let a running poll finish
    inbox_loaded && { say "ERROR: inbox still loaded; aborting"; exit 1; }
    say "apply: enabling OpenClaw telegram channel"
    openclaw config set channels.telegram.enabled true >/dev/null
    sleep 8
    openclaw channels status --probe 2>&1 | grep -iE "telegram|error" | tee -a "$LOG"
    status ;;
  rollback)
    say "rollback: disabling OpenClaw telegram channel"
    openclaw config set channels.telegram.enabled false >/dev/null
    sleep 5
    say "rollback: loading $INBOX_LABEL"
    launchctl bootstrap "gui/$UID_" "$INBOX_PLIST" 2>/dev/null || true
    status ;;
  *) echo "usage: $0 status|apply|rollback"; exit 2 ;;
esac
