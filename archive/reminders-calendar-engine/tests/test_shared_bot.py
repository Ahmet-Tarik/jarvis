"""Shared-bot guarantees (docs/03-telegram-shared-bot.md): read the job-search secret file
read-only, and never become a second Telegram receiver."""
import os
import stat
from pathlib import Path

from jarvis_reminders import cli
from jarvis_reminders.notify import TelegramNotifier

PKG = Path(cli.__file__).resolve().parent


def test_notifier_uses_shared_env_file_keys(tmp_path):
    env = tmp_path / "telegram.env"
    env.write_text("TELEGRAM_BOT_TOKEN='111:abc'\nTELEGRAM_CHAT_ID=42\n# comment\n")
    os.chmod(env, 0o600)
    before = env.stat()
    cfg = cli.load_config(Path(cli.DEFAULT_CONFIG))
    cfg["telegram"]["env_file"] = str(env)
    n = cli.make_notifier("telegram", tmp_path, cfg)
    assert isinstance(n, TelegramNotifier)
    assert (n._token, n._chat_id) == ("111:abc", "42")
    after = env.stat()
    assert (after.st_mtime_ns, stat.S_IMODE(after.st_mode)) == (before.st_mtime_ns, 0o600)  # untouched


def test_default_config_points_at_job_search_bot():
    tg = cli.load_config(Path(cli.DEFAULT_CONFIG))["telegram"]
    assert tg["env_file"] == "~/.config/job-search/telegram.env"
    assert (tg["token_var"], tg["chat_var"]) == ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID")


def test_reminders_never_receive_updates():
    for name in ("getUpdates", "setWebhook", "deleteWebhook"):
        for py in PKG.glob("*.py"):
            assert name not in py.read_text(), f"{py.name} must not call {name} (job-search owns receiving)"
