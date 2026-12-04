"""Message formatting and delivery. Plain text only (no parse_mode), so meeting
titles from external calendars cannot inject formatting or fake links."""
from __future__ import annotations

import json
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from .model import Reminder

WEEKDAYS_TR = ["Pzt", "Sal", "Çar", "Per", "Cum", "Cmt", "Paz"]


class DeliveryError(Exception):
    """Raised with a token-free description of what went wrong."""


def _fmt_time(dt: datetime, tz: ZoneInfo, now: datetime) -> str:
    local = dt.astimezone(tz)
    if local.date() == now.astimezone(tz).date():
        return local.strftime("%H:%M")
    return f"{WEEKDAYS_TR[local.weekday()]} {local.strftime('%d.%m %H:%M')}"


def format_message(rem: Reminder, user_tz: str, now: datetime) -> str:
    tz = ZoneInfo(user_tz)
    o = rem.occurrence
    when = f"{_fmt_time(o.start_utc, tz, now)} (Türkiye)"
    if o.origin_tz and o.origin_tz != user_tz:
        try:
            when += f" · {o.start_utc.astimezone(ZoneInfo(o.origin_tz)).strftime('%H:%M')} {o.origin_tz}"
        except Exception:  # noqa: BLE001 - unknown zone name: just omit the second clock
            pass

    if rem.kind == "cancelled":
        if rem.new_start_utc:
            lines = [f"🔁 Toplantı saati değişti: {o.title}",
                     f"Eski: {when}",
                     f"Yeni: {_fmt_time(rem.new_start_utc, tz, now)} (Türkiye)"]
        else:
            lines = [f"❌ Toplantı iptal edildi / takvimden kalktı: {o.title}", f"Saat: {when}"]
        return "\n".join(lines)

    if rem.kind == "started":
        minutes = int((now - o.start_utc).total_seconds() // 60)
        head = f"🔴 Toplantı BAŞLADI ({minutes} dk önce): {o.title}" if minutes > 0 else f"🔴 Toplantı ŞİMDİ: {o.title}"
    else:
        head = f"⏰ {rem.offset_min} dk sonra toplantı: {o.title}"
    lines = [head, f"🕐 {when}"]
    if o.link:
        lines.append(f"🔗 {o.link}")
    if rem.late:
        lines.append("(Gecikmeli hatırlatma — Mac uykudaydı veya servis kapalıydı.)")
    return "\n".join(lines)


class TelegramNotifier:
    channel = "telegram"

    def __init__(self, token: str, chat_id: str):
        if not token or not chat_id:
            raise DeliveryError("Telegram token/chat id not configured")
        self._token, self._chat_id = token, chat_id

    def send(self, text: str) -> str:
        body = json.dumps({
            "chat_id": self._chat_id,
            "text": text,
            "link_preview_options": {"is_disabled": True},
        }).encode()
        req = urllib.request.Request(
            f"https://api.telegram.org/bot{self._token}/sendMessage",
            data=body, headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                payload = json.load(resp)
        except urllib.error.HTTPError as exc:
            raise DeliveryError(f"HTTP {exc.code}") from None  # URL (token) deliberately dropped
        except Exception as exc:  # noqa: BLE001
            raise DeliveryError(type(exc).__name__) from None
        if not payload.get("ok"):
            raise DeliveryError(f"API not ok: {payload.get('error_code')}")
        return str(payload["result"]["message_id"])


class FileNotifier:
    """Test/dry-run sink: appends JSON lines to a file instead of messaging anyone."""

    channel = "file"

    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)

    def send(self, text: str) -> str:
        msg_id = f"file-{uuid.uuid4().hex[:8]}"
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"at": datetime.now(timezone.utc).isoformat(), "id": msg_id, "text": text},
                                ensure_ascii=False) + "\n")
        return msg_id
