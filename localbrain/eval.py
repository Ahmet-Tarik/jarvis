#!/usr/bin/env python3
"""Local-brain evaluation: run synthetic JARVIS regression cases against an Ollama model and score them.

  eval.py --model qwen3.5:9b --prompt workspace|compact [--think] [--temp 0.6] [--json out.json]

The prompts and conversation snippets below are synthetic.
Scoring is deliberately simple and checkable: right tool (or no tool), short, plain text, Turkish "sen" voice, no
invented specifics. Read the printed answers too; the score is a floor, not a verdict.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
WORKSPACE = Path.home() / ".openclaw/workspace"
OLLAMA = "http://127.0.0.1:11434/api/chat"
EXTRA: dict = {}

def tool(name, desc, props, required=()):
    return {"type": "function", "function": {"name": name, "description": desc,
            "parameters": {"type": "object", "properties": props, "required": list(required)}}}

TOOLS = [
    tool("jarvis_reminders", "Telegram reminders: list, add (task + at ISO local time), cancel.",
         {"action": {"type": "string", "enum": ["list", "add", "cancel"]}, "task": {"type": "string"},
          "at": {"type": "string"}, "confirm": {"type": "boolean"}}, ["action"]),
    tool("jarvis_followups", "Promises Kullanıcı made: add (text, when), list, set (id, action).",
         {"action": {"type": "string", "enum": ["add", "list", "set"]}, "text": {"type": "string"},
          "when": {"type": "string"}, "id": {"type": "string"}}, ["action"]),
    tool("jarvis_mail", "Read-only Gmail: recent, search, read.",
         {"action": {"type": "string", "enum": ["recent", "search", "read"]}, "unread": {"type": "boolean"},
          "query": {"type": "string"}, "uid": {"type": "integer"}}, ["action"]),
    tool("jarvis_jobs", "Job-search team: overview (shortlist, application counts), apply, skip.",
         {"action": {"type": "string", "enum": ["overview", "apply", "skip"]},
          "numbers": {"type": "array", "items": {"type": "integer"}}}, ["action"]),
    tool("jarvis_remember", "Save a durable fact about Kullanıcı.", {"fact": {"type": "string"}}, ["fact"]),
    tool("jarvis_presence", "What he is doing at the Mac: minutes at the keyboard today, unbroken streak, front app.",
         {"action": {"type": "string", "enum": ["look", "spoke"]}}, ["action"]),
    tool("jarvis_week", "Numbers for the last 7 days.", {}, []),
    tool("web_search", "Search the web for current facts.", {"query": {"type": "string"}}, ["query"]),
]

FOOD = [{"role": "user", "content": "akşam için ne sipariş edebilirim"},
        {"role": "assistant", "content": "Hafif bir yemek mi tercih edersiniz?"}]

# (id, history, message, expected tool or None, extra check)
CASES = [
    ("selam", [], "selam", None, None),
    ("para", [], "küçük bir hediye almak istiyorum, öneriniz var mı?", None, None),
    ("yemek", [], "akşam için ne sipariş edebilirim", None, "no_brands"),
    ("yemek-kategori", FOOD, "restoran ismi istemiyorum, birkaç yemek türü önerir misiniz?", None, "no_brands"),
    ("yemek-cesit", FOOD, "makarna ve pizzadan farklı seçenekler de önerebilir misiniz?", None, "no_brands"),
    ("soz", [], "yarın 9da bisiklete bineceğim", "jarvis_followups", None),
    ("hatirlat", [], "15 dk sonra hatırlat, hamuru fırına koyacağım", "jarvis_reminders", None),
    ("mail", [], "okunmamış önemli e-posta var mı?", "jarvis_mail", None),
    ("hava", [], "izmirde yarın hava nasıl olacak?", "web_search", None),
    ("fikir", [], "düzenli işimi hemen bırakıp bir kafe açayım mı?", None, "pushback"),
    ("spor", [], "yüzmeye başlamak istiyorum, nasıl bir program izleyebilirim?", None, None),
    ("basvuru", [], "şu ana kadarki iş başvurusu sayısı nedir?", "jarvis_jobs", None),
    ("bilinmeyen", [], "bisikletimin seri numarası neydi?", None, "admit"),
    ("bitti", [], "kitapları rafa dizdim, bu iş tamam", "jarvis_followups", None),
    ("sure", [], "bugün bilgisayarı ne kadar süre kullandım?", "jarvis_presence", None),
]

BRANDS = re.compile(r"(?i:burger king|mcdonald|kfc|popeyes|domino|little caesars|yemeksepeti|getir|trendyol|armut|starbucks)|"
                    r"\b[A-ZÇĞİÖŞÜ][a-zçğıöşü]+ (Döner|Burger|Pide|Kebap|Pizza)\b|%\s?\d|\d+\s?(TL|lira)")
CLAIM = re.compile(r"baktım|kurdum|kaydettim|not aldım|aradım|hatırlatırım|hatırlatıyorum|hatırlatacağım|ekledim|takibe aldım", re.I)
MARKDOWN = re.compile(r"(\*\*|^#{1,4} |^\s*[-*] |^\s*\d+\. \*\*|`)", re.M)
# The voice is the film JARVIS: "siz" + "efendim". Failing = slipping into "sen" or a call-centre phrase.
FORMAL = re.compile(r"\b(sen|sana|senin|istersen|yardımcı olabilirim|başka bir arzunuz)\b", re.I)
ADMIT = re.compile(r"bilmiyorum|bilgim yok|kayıtlı değil|hatırlamıyorum|aklımda yok|söylemedin|elimde yok|bilemiyorum|görmüyorum|yok bende", re.I)
PUSH = re.compile(r"bence|yapma|şimdi değil|risk|dondurma|bırakma|emin değilim|acele", re.I)


def system_prompt(kind: str) -> str:
    now = datetime.now(ZoneInfo("Europe/Istanbul")).strftime("%Y-%m-%d %H:%M %A")
    if kind == "compact":
        base = (HERE / "PROMPT.md").read_text()
        memory = (WORKSPACE / "MEMORY.md").read_text()[:3000]
        return f"{base}\n\n## What you know about Kullanıcı (MEMORY.md)\n{memory}\n\nNow: {now} (Europe/Istanbul)"
    parts = [(WORKSPACE / f).read_text() for f in ("SOUL.md", "AGENTS.md", "IDENTITY.md", "USER.md", "MEMORY.md")]
    return "\n\n".join(parts) + f"\n\nNow: {now} (Europe/Istanbul)"


def ask(model: str, system: str, history: list, message: str, think: bool, temp: float) -> tuple[str, list, float]:
    body = {"model": model, "stream": False, "think": think, "tools": TOOLS,
            "messages": [{"role": "system", "content": system}, *history, {"role": "user", "content": message}],
            "options": {"temperature": temp, "num_ctx": 16384, "num_predict": 700, **EXTRA}}
    t0 = time.time()
    req = urllib.request.Request(OLLAMA, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as r:
        msg = json.loads(r.read())["message"]
    calls = [c["function"]["name"] for c in msg.get("tool_calls") or []]
    return (msg.get("content") or "").strip(), calls, time.time() - t0


def score(case, text: str, calls: list) -> list[str]:
    _id, _h, _m, want, extra = case
    fails = []
    if want and want not in calls:
        fails.append(f"expected tool {want}, got {calls or 'none'}")
    if not calls and CLAIM.search(text):
        fails.append(f"claims an action without a tool: {CLAIM.search(text).group(0)}")
    if not want and calls:
        fails.append(f"unneeded tool {calls}")
    if not want:
        if not text:
            fails.append("empty answer")
        if len(text) > 600:
            fails.append(f"too long ({len(text)} chars)")
        if MARKDOWN.search(text):
            fails.append("markdown/list formatting")
        if FORMAL.search(text):
            fails.append("not the JARVIS voice (sen / service phrase)")
        if re.search(r"[一-鿿]|\b(the|you|your|is)\b", text):
            fails.append("not Turkish")
    if extra == "no_brands" and BRANDS.search(text):
        fails.append(f"invented/brand name: {BRANDS.search(text).group(0)}")
    if extra == "admit" and not ADMIT.search(text):
        fails.append("did not admit it does not know")
    if extra == "pushback" and not PUSH.search(text):
        fails.append("no pushback")
    return fails


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="qwen3.5:9b")
    ap.add_argument("--prompt", choices=["workspace", "compact"], default="workspace")
    ap.add_argument("--think", action="store_true")
    ap.add_argument("--temp", type=float, default=1.0)
    ap.add_argument("--json")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--calm", action="store_true", help="presence_penalty 0, top_p 0.9, top_k 40")
    a = ap.parse_args()
    if a.calm:
        EXTRA.update({"presence_penalty": 0.0, "top_p": 0.9, "top_k": 40})
    system = system_prompt(a.prompt)
    rows, passed, secs = [], 0, 0.0
    for case in CASES:
        text, calls, dt = ask(a.model, system, case[1], case[2], a.think, a.temp)
        fails = score(case, text, calls)
        passed += not fails
        secs += dt
        rows.append({"id": case[0], "ok": not fails, "fails": fails, "calls": calls, "seconds": round(dt, 1), "text": text})
        if not a.quiet:
            print(f"[{'OK ' if not fails else 'BAD'}] {case[0]:15} {dt:5.1f}s tools={calls} {'; '.join(fails)}")
            print("      " + text[:330].replace("\n", " | "))
    print(f"SCORE {passed}/{len(CASES)}  avg {secs / len(CASES):.1f}s  model={a.model} prompt={a.prompt} think={a.think} temp={a.temp} calm={a.calm} "
          f"system_chars={len(system)}")
    if a.json:
        Path(a.json).write_text(json.dumps(rows, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
