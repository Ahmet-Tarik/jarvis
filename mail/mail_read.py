#!/usr/bin/env python3
"""On-demand, strictly READ-ONLY mailbox access for JARVIS (called by the jarvis_mail tool).

  recent [--n N] [--unread]   → {"items":[{uid, from, subject, date, unread}]}
  search --query Q [--n N]    → same shape (Gmail search syntax via X-GM-RAW)
  read --uid UID              → {uid, from, subject, date, body}   (plain text, truncated)

Credentials arrive as JSON on stdin: {"host","port","user","password"}; nothing is written to disk
and nothing is printed except the JSON result. The mailbox is opened with EXAMINE (readonly) and
bodies are fetched with BODY.PEEK, so no message is marked read, moved, or changed.
"""
from __future__ import annotations

import argparse
import email
import email.header
import email.utils
import html
import imaplib
import json
import re
import sys

MAX_BODY = 6000


def _dec(v: str | None) -> str:
    if not v:
        return ""
    try:
        return str(email.header.make_header(email.header.decode_header(v)))
    except Exception:
        return v


def _text(msg: email.message.Message) -> str:
    plain, rich = [], []
    for part in msg.walk():
        if part.get_content_maintype() == "multipart" or part.get_filename():
            continue
        ctype = part.get_content_type()
        if ctype not in ("text/plain", "text/html"):
            continue
        try:
            payload = part.get_payload(decode=True) or b""
            s = payload.decode(part.get_content_charset() or "utf-8", "replace")
        except Exception:
            continue
        (plain if ctype == "text/plain" else rich).append(s)
    body = "\n".join(plain).strip()
    if not body and rich:
        body = re.sub(r"(?is)<(script|style).*?</\1>", " ", "\n".join(rich))
        body = html.unescape(re.sub(r"(?s)<[^>]+>", " ", body))
    body = re.sub(r"[ \t\r\f\v]+", " ", body)
    body = re.sub(r"\n\s*\n+", "\n\n", body).strip()
    return body[:MAX_BODY] + ("\n…[kısaltıldı]" if len(body) > MAX_BODY else "")


def _summaries(imap: imaplib.IMAP4_SSL, uids: list[bytes]) -> list[dict]:
    if not uids:
        return []
    typ, data = imap.uid("FETCH", b",".join(uids), "(FLAGS BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])")
    out = []
    for item in data or []:
        if not isinstance(item, tuple):
            continue
        meta = item[0].decode("ascii", "replace")
        m = re.search(r"UID (\d+)", meta)
        hdr = email.message_from_bytes(item[1])
        out.append({"uid": int(m.group(1)) if m else None, "from": _dec(hdr.get("From"))[:120],
                    "subject": _dec(hdr.get("Subject"))[:200], "date": (hdr.get("Date") or "")[:40],
                    "unread": "\\Seen" not in meta})
    return sorted(out, key=lambda x: x["uid"] or 0, reverse=True)


def run(args: argparse.Namespace, cred: dict) -> dict:
    imap = imaplib.IMAP4_SSL(cred["host"], int(cred.get("port", 993)), timeout=25)
    try:
        imap.login(cred["user"], cred["password"])
        imap.select("INBOX", readonly=True)
        if args.cmd == "read":
            typ, data = imap.uid("FETCH", str(int(args.uid)), "(BODY.PEEK[])")
            raw = next((d[1] for d in data or [] if isinstance(d, tuple)), None)
            if not raw:
                return {"error": "message not found"}
            msg = email.message_from_bytes(raw)
            return {"uid": int(args.uid), "from": _dec(msg.get("From"))[:160], "subject": _dec(msg.get("Subject"))[:300],
                    "date": (msg.get("Date") or "")[:40], "body": _text(msg)}
        if args.cmd == "search":
            imap.literal = args.query.encode("utf-8")
            typ, data = imap.uid("SEARCH", "CHARSET", "UTF-8", "X-GM-RAW")
        else:
            typ, data = imap.uid("SEARCH", None, "UNSEEN" if args.unread else "ALL")
        uids = (data[0] or b"").split()[-max(1, min(args.n, 25)):]
        return {"items": _summaries(imap, uids)}
    finally:
        try:
            imap.logout()
        except Exception:
            pass


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["recent", "search", "read"])
    ap.add_argument("--n", type=int, default=10)
    ap.add_argument("--unread", action="store_true")
    ap.add_argument("--query", default="")
    ap.add_argument("--uid", default="0")
    a = ap.parse_args(argv)
    try:
        cred = json.loads(sys.stdin.read() or "{}")
        if not all(cred.get(k) for k in ("host", "user", "password")):
            raise ValueError("mail credentials not configured")
        print(json.dumps(run(a, cred), ensure_ascii=False))
    except Exception as e:  # never echo credentials
        print(json.dumps({"error": f"{type(e).__name__}: {str(e)[:160]}"}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
