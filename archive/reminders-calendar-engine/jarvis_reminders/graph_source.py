"""Read-only Microsoft 365 calendar via Microsoft Graph (delegated `Calendars.Read`).

- Public-client app registration (no client secret); you sign in once with the
  device-code flow (`cli login`), MSAL refreshes tokens silently afterwards.
- Tokens live in the macOS Keychain (msal-extensions), never in plain files or logs.
- `/me/calendarView` expands recurring meetings server-side, already in UTC.
- Last good response is cached (0600) so reminders survive short outages.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .ics_source import CANCEL_PREFIXES, LINK_RE, FetchResult
from .model import Occurrence

GRAPH = "https://graph.microsoft.com/v1.0"
SCOPES = ["Calendars.Read"]  # read-only; MSAL adds openid/profile/offline_access itself
SELECT = ("id,iCalUId,subject,start,end,isAllDay,isCancelled,responseStatus,"
          "onlineMeeting,onlineMeetingUrl,location,bodyPreview,originalStartTimeZone")
MAX_PAGES = 10


class AuthRequired(Exception):
    """No valid token: run `jarvis_reminders.cli login`."""


def _app(source: dict, state_dir: Path):
    import msal
    from msal_extensions import KeychainPersistence, PersistedTokenCache

    state_dir.mkdir(parents=True, exist_ok=True)
    persistence = KeychainPersistence(
        str(state_dir / f"msal-{source['name']}.signal"),
        service_name="jarvis-reminders-msal",
        account_name=source["name"],
    )
    return msal.PublicClientApplication(
        source["client_id"],
        authority=f"https://login.microsoftonline.com/{source['tenant_id']}",
        token_cache=PersistedTokenCache(persistence),
    )


def login(source: dict, state_dir: Path) -> str:
    """Interactive device-code sign-in. Returns the signed-in username."""
    app = _app(source, state_dir)
    flow = app.initiate_device_flow(scopes=SCOPES)
    if "user_code" not in flow:
        raise AuthRequired(f"device flow could not start: {flow.get('error')}")
    print(flow["message"], flush=True)  # tells you which URL to open and which code to type
    result = app.acquire_token_by_device_flow(flow)
    if "access_token" not in result:
        raise AuthRequired(f"{result.get('error')}: {result.get('error_description', '')[:300]}")
    return (result.get("id_token_claims") or {}).get("preferred_username", "?")


def _token(source: dict, state_dir: Path) -> str:
    app = _app(source, state_dir)
    accounts = app.get_accounts()
    result = app.acquire_token_silent(SCOPES, account=accounts[0]) if accounts else None
    if not result or "access_token" not in result:
        raise AuthRequired("sign-in needed")
    return result["access_token"]


def _get(url: str, token: str) -> dict:
    req = urllib.request.Request(url, headers={
        "Authorization": f"Bearer {token}",
        "Prefer": 'outlook.timezone="UTC"',
        "Accept": "application/json",
    })
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            raise AuthRequired(f"HTTP {exc.code}") from None
        raise RuntimeError(f"HTTP {exc.code}") from None


def read_events(source: dict, state_dir: Path, now: datetime, lookahead_h: int) -> list[dict]:
    token = _token(source, state_dir)
    params = {
        "startDateTime": (now - timedelta(hours=2)).astimezone(timezone.utc).isoformat(),
        "endDateTime": (now + timedelta(hours=lookahead_h)).astimezone(timezone.utc).isoformat(),
        "$select": SELECT,
        "$orderby": "start/dateTime",
        "$top": "100",
    }
    url = f"{GRAPH}/me/calendarView?{urllib.parse.urlencode(params)}"
    items: list[dict] = []
    for _ in range(MAX_PAGES):
        page = _get(url, token)
        items.extend(page.get("value", []))
        url = page.get("@odata.nextLink")
        if not url:
            break
    return items


def fetch(source: dict, state_dir: Path, now: datetime, lookahead_h: int) -> FetchResult:
    cache = state_dir / "cache" / f"{source['name']}.json"
    error, fresh = None, True
    try:
        items = read_events(source, state_dir, now, lookahead_h)
        cache.parent.mkdir(parents=True, exist_ok=True)
        tmp = cache.with_suffix(".tmp")
        tmp.write_text(json.dumps(items), encoding="utf-8")
        os.chmod(tmp, 0o600)
        tmp.replace(cache)
    except Exception as exc:  # noqa: BLE001 - token/URL never included
        error, fresh = (f"AuthRequired ({exc})" if isinstance(exc, AuthRequired) else type(exc).__name__), False
        if not cache.exists():
            return FetchResult([], fresh=False, error=error)
        items = json.loads(cache.read_text(encoding="utf-8"))
    occs = parse_events(items, source["name"])
    return FetchResult(occs, fresh=fresh, error=error, event_count=len(occs))


def _dt(value: dict) -> datetime:
    """Graph returns e.g. {'dateTime': '2026-11-11T09:20:00.0000000', 'timeZone': 'UTC'}."""
    raw = value["dateTime"][:26]  # 7 fractional digits → 6 for fromisoformat
    if value.get("timeZone", "UTC").upper() not in ("UTC", "ETC/UTC"):
        raise ValueError("expected UTC times (Prefer: outlook.timezone header)")
    return datetime.fromisoformat(raw).replace(tzinfo=timezone.utc)


def parse_events(items: list[dict], source_name: str = "") -> list[Occurrence]:
    out: list[Occurrence] = []
    for ev in items:
        if ev.get("isAllDay"):
            continue
        title = (ev.get("subject") or "").strip() or "(başlıksız toplantı)"
        declined = ((ev.get("responseStatus") or {}).get("response") or "").lower() == "declined"
        link = (ev.get("onlineMeeting") or {}).get("joinUrl") or ev.get("onlineMeetingUrl")
        if not link:
            text = f"{(ev.get('location') or {}).get('displayName', '')} {ev.get('bodyPreview', '')}"
            m = LINK_RE.search(text)
            link = m.group(0).rstrip(".,;") if m else None
        out.append(Occurrence(
            uid=ev.get("iCalUId") or ev["id"],
            start_utc=_dt(ev["start"]),
            end_utc=_dt(ev["end"]),
            title=title,
            link=link,
            cancelled=bool(ev.get("isCancelled")) or declined or title.lower().startswith(CANCEL_PREFIXES),
            source=source_name,
        ))
    out.sort(key=lambda o: o.start_utc)
    return out
