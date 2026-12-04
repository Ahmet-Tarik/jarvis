"""jarvis-reminders CLI.

  run-once  [--now ISO] [--notifier telegram|file] [--state-dir DIR] [--config FILE]
  status    [--state-dir DIR]
  test-send [--notifier telegram|file]   # one clearly-labelled test message

launchd runs `run-once` every 60 s. Each run is short, holds an exclusive lock
(no duplicate instances), and never calls an LLM.
"""
from __future__ import annotations

import argparse
import fcntl
import logging
import os
import sys
import tomllib
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import graph_source, ics_source
from .notify import DeliveryError, FileNotifier, TelegramNotifier, format_message
from .scheduler import plan
from .store import Store

HERE = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = HERE / "config.toml"
SECRETS_DIR = Path.home() / ".config" / "jarvis"
FETCH_ALERT_AFTER = timedelta(minutes=30)
FETCH_ALERT_EVERY = timedelta(hours=6)

log = logging.getLogger("jarvis_reminders")


def read_env_file(path: Path) -> dict[str, str]:
    """Parse KEY=VALUE lines. Read-only; values are never logged or printed."""
    env: dict[str, str] = {}
    if not path.exists():
        return env
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip().strip("'\"")
    return env


def load_env_file(path: Path) -> None:
    """KEY=VALUE lines into os.environ (without overriding)."""
    for k, v in read_env_file(path).items():
        os.environ.setdefault(k, v)


def load_config(path: Path) -> dict:
    with path.open("rb") as fh:
        cfg = tomllib.load(fh)
    cfg.setdefault("timezone", "Europe/Istanbul")
    cfg.setdefault("offsets_minutes", [30, 10, 5])
    cfg.setdefault("lookahead_hours", 36)
    cfg.setdefault("grace_after_start_minutes", 5)
    cfg.setdefault("state_dir", "~/.local/state/jarvis/reminders")
    cfg.setdefault("sources", [])
    tg = cfg.setdefault("telegram", {})
    # Shared bot (docs/03-telegram-shared-bot.md): read job-search's secret file read-only,
    # so there is exactly one copy of the token. Sending never conflicts with its listener.
    tg.setdefault("env_file", "~/.config/job-search/telegram.env")
    tg.setdefault("token_var", "TELEGRAM_BOT_TOKEN")
    tg.setdefault("chat_var", "TELEGRAM_CHAT_ID")
    return cfg


def make_notifier(kind: str, state_dir: Path, cfg: dict):
    if kind == "file":
        return FileNotifier(state_dir / "outbox.jsonl")
    tg = cfg["telegram"]
    env = read_env_file(Path(os.path.expanduser(tg["env_file"])))
    return TelegramNotifier(env.get(tg["token_var"], ""), env.get(tg["chat_var"], ""))


def run_once(cfg: dict, state_dir: Path, notifier, now: datetime) -> dict:
    store = Store(state_dir / "reminders.sqlite")
    summary = {"sources": 0, "occurrences": 0, "sent": 0, "skipped": 0, "failed": 0, "errors": []}
    try:
        occurrences, all_fresh = [], True
        for src in cfg["sources"]:
            if not src.get("enabled", True):
                continue
            summary["sources"] += 1
            res = _fetch(src, state_dir, now, cfg)
            occurrences.extend(res.occurrences)
            prev_count = int(store.get(f"count:{src['name']}", "0"))
            if res.error:
                all_fresh = False
                summary["errors"].append(f"{src['name']}: {res.error}")
                _track_fetch_failure(store, notifier, src["name"], res.error, now, cfg)
            else:
                store.delete(f"fail_since:{src['name']}")
                # An empty calendar right after a non-empty one is suspicious (bad export, auth page):
                # don't infer cancellations from it.
                if res.event_count == 0 and prev_count > 0:
                    all_fresh = False
                store.put(f"count:{src['name']}", str(res.event_count))
        summary["occurrences"] = len(occurrences)

        decision = plan(
            occurrences, now, cfg["offsets_minutes"], store.done_keys(),
            grace_min=cfg["grace_after_start_minutes"],
            reminded_upcoming=store.reminded_upcoming(now),
            trust_absence=all_fresh,
        )
        for rem in decision.skip:
            store.record(rem, "skipped")
            summary["skipped"] += 1
        for rem in decision.send:
            text = format_message(rem, cfg["timezone"], now)
            try:
                msg_id = notifier.send(text)
                store.record(rem, "sent", channel=notifier.channel, message_id=msg_id)
                summary["sent"] += 1
                log.info("sent %s offset=%s kind=%s msg=%s", rem.occurrence.title, rem.offset_min, rem.kind, msg_id)
            except DeliveryError as exc:
                store.record(rem, "failed", channel=notifier.channel, error=str(exc))
                summary["failed"] += 1
                log.error("delivery failed for %s: %s", rem.occurrence.title, exc)
        store.put("last_run", now.isoformat())
        store.put("last_summary", str(summary))
    finally:
        store.close()
    return summary


def _fetch(src: dict, state_dir: Path, now: datetime, cfg: dict):
    if src["type"] == "graph":
        return graph_source.fetch(src, state_dir, now, cfg["lookahead_hours"])
    return ics_source.fetch(src, state_dir / "cache", now, cfg["lookahead_hours"], cfg["timezone"])


def _pick_source(cfg: dict, name: str | None) -> dict:
    graph = [s for s in cfg["sources"] if s["type"] == "graph" and (name is None or s["name"] == name)]
    if not graph:
        raise SystemExit("no matching graph source in config.toml")
    src = graph[0]
    if not src.get("client_id") or not src.get("tenant_id") or "PASTE" in src["client_id"] + src["tenant_id"]:
        raise SystemExit("set client_id and tenant_id for this source in config.toml first")
    return src


def _track_fetch_failure(store: Store, notifier, name: str, error: str, now: datetime, cfg: dict) -> None:
    since = store.get(f"fail_since:{name}")
    if since is None:
        store.put(f"fail_since:{name}", now.isoformat())
        return
    if now - datetime.fromisoformat(since) < FETCH_ALERT_AFTER:
        return
    last_alert = store.get(f"fail_alert:{name}")
    if last_alert and now - datetime.fromisoformat(last_alert) < FETCH_ALERT_EVERY:
        return
    try:
        notifier.send(f"⚠️ JARVIS: '{name}' takvimi {since[:16]} UTC'den beri okunamıyor ({error}). "
                      "Son başarılı kopyadan hatırlatmaya devam ediliyor; yeni/değişen toplantılar görünmeyebilir.")
        store.put(f"fail_alert:{name}", now.isoformat())
    except DeliveryError as exc:
        log.error("could not send fetch-failure alert: %s", exc)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="jarvis-reminders")
    ap.add_argument("command", choices=["run-once", "status", "test-send", "login", "preview"])
    ap.add_argument("--source", help="graph source name for login/preview (default: first graph source)")
    ap.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    ap.add_argument("--state-dir", type=Path)
    ap.add_argument("--notifier", choices=["telegram", "file"], default="telegram")
    ap.add_argument("--now", help="ISO timestamp with offset, for simulations only")
    args = ap.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cfg = load_config(args.config)
    load_env_file(SECRETS_DIR / "calendar.env")
    state_dir = (args.state_dir or Path(os.path.expanduser(cfg["state_dir"]))).expanduser()
    state_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(state_dir, 0o700)

    if args.command == "login":
        src = _pick_source(cfg, args.source)
        user = graph_source.login(src, state_dir)
        print(f"Signed in as {user}. Token stored in macOS Keychain (service 'jarvis-reminders-msal').")
        return 0

    if args.command == "preview":
        from zoneinfo import ZoneInfo
        src = _pick_source(cfg, args.source)
        now = datetime.now(timezone.utc)
        res = graph_source.fetch(src, state_dir, now, 72)
        if res.error:
            print(f"error: {res.error}")
            return 1
        tz = ZoneInfo(cfg["timezone"])
        print(f"{len(res.occurrences)} meetings in the next 72 h (read-only, nothing sent):")
        for o in res.occurrences:
            flag = " [İPTAL/REDDEDİLDİ]" if o.cancelled else ""
            print(f"  {o.start_utc.astimezone(tz):%a %d.%m %H:%M} TR  {o.title}{flag}  link={'yes' if o.link else 'no'}")
        return 0

    if args.command == "status":
        store = Store(state_dir / "reminders.sqlite")
        last = store.get("last_run")
        age = (datetime.now(timezone.utc) - datetime.fromisoformat(last)).total_seconds() if last else None
        print(f"last_run: {last}  ({'never' if age is None else f'{int(age)}s ago'})")
        print(f"last_summary: {store.get('last_summary')}")
        for row in store.recent():
            print(" | ".join("" if c is None else str(c) for c in row))
        store.close()
        return 0 if age is not None and age < 300 else 1

    lock_fh = (state_dir / "run.lock").open("w")
    try:
        fcntl.flock(lock_fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        log.warning("another run is in progress; exiting")
        return 0

    try:
        notifier = make_notifier(args.notifier, state_dir, cfg)
    except DeliveryError as exc:
        log.error("%s", exc)
        return 2

    if args.command == "test-send":
        msg_id = notifier.send("✅ JARVIS toplantı hatırlatıcısı — test mesajı.\n"
                               "Bu bot artık toplantı hatırlatmalarını da gönderecek (⏰). "
                               "Bu bir testtir, toplantı değildir; cevap vermene gerek yok.")
        print(f"delivered via {notifier.channel}, message_id={msg_id}")
        return 0

    now = datetime.fromisoformat(args.now) if args.now else datetime.now(timezone.utc)
    if now.tzinfo is None:
        ap.error("--now needs a UTC offset, e.g. 2026-11-11T09:00:00+00:00")
    summary = run_once(cfg, state_dir, notifier, now)
    log.info("run summary %s", summary)
    return 1 if summary["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
