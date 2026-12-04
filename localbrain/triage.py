#!/usr/bin/env python3
"""Which brain answers this message? Local Qwen takes the everyday load; Claude keeps what needs real thinking.

  triage.py --text "..."     -> {"brain": "local"|"claude", "why": "..."}
  triage.py --eval           -> accuracy on the labelled set below (run after any change)
  triage.py --mode [auto|claude|local]  -> read or set who answers (shared by Telegram and the desk app)

Kullanıcı can also pick the brain himself: a mode set in the app's selector or by a short command ("claude ile
konuş", "yerel", "otomatik", "/claude" ...), or for one message with a prefix ("claude: ...", "qwen: ...").

The decision itself is made by the local model (a one-word classification, thinking off, ~1 s), not by keyword
rules. Two safety nets around it: anything the model does not answer cleanly goes to Claude, and a short
follow-up right after a Claude answer stays with Claude so the conversation does not lose its thread.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

OLLAMA = "http://127.0.0.1:11434/api/chat"
MODEL = "jarvis-local"
STATE = Path.home() / ".local/state/jarvis/route-state.json"
LOG = Path.home() / ".local/state/jarvis/routes.jsonl"
MODE_FILE = Path.home() / ".local/state/jarvis/brain-mode"
STICKY_SECONDS = 600
MODES = ("auto", "claude", "local")
MODE_NAMES = {"auto": "otomatik mod", "claude": "Claude", "local": "yerel beyin"}

SYSTEM = """You sort messages that Kullanıcı sends to his assistant JARVIS. Two workers can answer:

LOCAL = a small, fast model. Good at: greetings and small talk, quick everyday suggestions (food, what to watch),
setting or listing reminders, noting something he promises to do, checking mail, job-application numbers and lists,
simple factual lookups (weather, exchange rate, a price), short questions about his own day, reminders or memory,
opening an app or a web page, turning volume up or down, thanks and acknowledgements.

CLAUDE = a strong, slower, limited model. Needed for: judging an idea, plan or life decision; advice that needs
weighing trade-offs (career, school, money, relationships, health); writing or rewriting text (emails, CV, messages,
essays); explaining or teaching something; code and technical problems; summarising or analysing a document or a
long email; looking back on his week or month; a briefing or day summary (brifing, akşam kapanışı, gün özeti); multi-step tasks; operating the screen (clicking through a site, cancelling a subscription, filling a
form); anything emotional or sensitive; anything long, vague or unusual.

Reply with one word: LOCAL or CLAUDE. If you are not sure, reply CLAUDE."""

SHOTS = [
    ("naber", "LOCAL"), ("20 dk sonra hatırlat çamaşır", "LOCAL"), ("önemli mailim var mı", "LOCAL"),
    ("bence okulu bırakıp şirket kurayım", "CLAUDE"), ("şu maile cevap yazar mısın", "CLAUDE"),
    ("otter aboneliğimi iptal et sitesine girip", "CLAUDE"), ("yemek ne söylesem", "LOCAL"),
    ("pointer ile referans farkı ne", "CLAUDE"),
]

# Labelled synthetic messages. Used only by --eval.
EVAL = [
    ("naber", "local"), ("günaydın jarvis", "local"), ("tamamdır sağol", "local"), ("iyi geceler", "local"),
    ("yemek ne sipariş verem", "local"), ("akşam ne izlesem", "local"),
    ("yarın sabah 8de yürüyüşe çıkcam", "local"), ("20 dakika sonra hatırlat kirlilerim birikti", "local"),
    ("10:30 da hatırlatsana arkadaşımı arıcam", "local"), ("hatırlatmalarımı söyle", "local"),
    ("önemli mailim var mı", "local"), ("kargodan mail gelmiş mi", "local"), ("maillerime bak", "local"),
    ("kaç işe başvurduk", "local"), ("bugünkü listede staj var mı", "local"),
    ("dolar kaç lira", "local"), ("izmirde yarın hava nasıl", "local"),
    ("spotifyı aç", "local"), ("sesi kıs biraz", "local"), ("kaç saattir bilgisayar başındayım", "local"),
    ("bence okulu dondurup tam zamanlı freelance yapayım", "claude"),
    ("yeni bir kulaklık almak istiyorum ne önerirsin bütçem 5 bin", "claude"),
    ("danışmana teşekkür maili yaz belgeleri aldım diye", "claude"),
    ("cv mi bi gözden geçir nereleri zayıf", "claude"),
    ("örnek abonelik servisimi iptal et sitesine girip", "claude"),
    ("tarayıcıda şu formu doldur benim yerime", "claude"),
    ("dijkstra algoritmasını anlat sınavım var", "claude"),
    ("bu python kodu neden hata veriyo list index out of range", "claude"),
    ("arkadaşımla tartıştık nasıl toparlamalıyım", "claude"),
    ("yurt dışında yüksek lisans mı yapsam yoksa hemen işe mi girsem", "claude"),
    ("proje güncelleme mailini özetle ve ne cevap vermeliyim söyle", "claude"),
    ("bu haftaki ders programıma göre bana çalışma planı çıkar", "claude"),
    ("neden hiç motivasyonum yok bu aralar", "claude"),
    ("jarvis projesinin mimarisini nasıl geliştiririz", "claude"),
    ("bu hafta nasıl geçti sence", "claude"),
    ("brifing ver", "claude"), ("akşam kapanışını yap", "claude"),
]


def classify(text: str) -> tuple[str, str]:
    msgs = [{"role": "system", "content": SYSTEM}]
    for q, a in SHOTS:
        msgs += [{"role": "user", "content": q}, {"role": "assistant", "content": a}]
    msgs.append({"role": "user", "content": text[:1200]})
    body = {"model": MODEL, "stream": False, "think": False, "messages": msgs,
            "options": {"temperature": 0, "num_predict": 6}}
    try:
        req = urllib.request.Request(OLLAMA, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=25) as r:
            out = (json.loads(r.read())["message"].get("content") or "").strip().upper()
    except Exception as e:  # local model unavailable: Claude answers
        return "claude", f"triage unavailable: {type(e).__name__}"
    if out.startswith("LOCAL"):
        return "local", "everyday"
    return "claude", "needs thinking" if out.startswith("CLAUDE") else f"unclear triage answer: {out[:20]}"


def get_mode(mode_file: Path | None = None) -> str:
    try:
        m = (mode_file or MODE_FILE).read_text().strip()
    except OSError:
        return "auto"
    return m if m in MODES else "auto"


def set_mode(mode: str, mode_file: Path | None = None) -> str:
    mode = mode if mode in MODES else "auto"
    mode_file = mode_file or MODE_FILE
    mode_file.parent.mkdir(parents=True, exist_ok=True)
    mode_file.write_text(mode)
    return mode


def _norm(text: str) -> str:
    t = text.strip().replace("İ", "i").replace("I", "ı").lower()
    t = t.translate(str.maketrans("çğıöşü", "cgiosu")).replace("'", "").replace("’", "")
    return " ".join(re.sub(r"[^a-z0-9/ ]+", " ", t).split())


_WHO = {"claude": "claude", "claudea": "claude", "klod": "claude", "yerel": "local", "yerel beyin": "local", "yerel beyine": "local",
        "yerele": "local", "qwen": "local", "qwene": "local", "kuven": "local", "otomatik": "auto", "otomatige": "auto",
        "oto": "auto", "auto": "auto"}
_MODE_RE = re.compile(r"^/?(claudea|claude|klod|yerel beyine?|yerele?|qwene?|kuven|otomatik|otomatige|oto|auto)"
                      r"( mod(a|u)?| moda gec| moduna gec| ile konus(alim|ayim|mak istiyorum)?| ile devam(| et| edelim)"
                      r"| gec| ac| sec| cevap versin| konussun)?$")
_STATUS_RE = re.compile(r"^(/beyin|/mod|hangi beyin(deyim|desin| acik)?|kiminle konusuyorum|su an kim cevap veriyor|hangi mod(dayiz|dasin)?)$")
_PREFIX_RE = re.compile(r"^\s*(claude|qwen|yerel)\s*[:>]\s*(.+)$", re.I | re.S)


def mode_command(text: str) -> dict | None:
    """A message that only switches or asks the brain mode. Returns {"mode", "reply"} or None."""
    n = _norm(text or "")
    if not n or len(n) > 40:
        return None
    if _STATUS_RE.match(n):
        m = get_mode()
        reply = ("Otomatik moddayım efendim; her mesajı uygun beyne ben yönlendiriyorum." if m == "auto"
                 else f"Şu an size {MODE_NAMES[m]} cevap veriyor efendim. Otomatiğe dönmek için \"otomatik\" yazmanız yeterli.")
        return {"mode": m, "reply": reply}
    hit = _MODE_RE.match(n)
    if not hit:
        return None
    m = set_mode(_WHO[hit.group(1)])
    replies = {
        "claude": "Bundan sonra size Claude cevap verecek efendim. Otomatiğe dönmek için \"otomatik\" yazmanız yeterli.",
        "local": "Bundan sonra yerel beynim cevap verecek efendim. Ağır konularda zorlanabilirim; otomatiğe dönmek için \"otomatik\" yazmanız yeterli.",
        "auto": "Otomatiğe döndüm efendim; her mesajı uygun beyne ben yönlendireceğim.",
    }
    return {"mode": m, "reply": replies[m]}


def route(text: str, channel: str = "chat", now: float | None = None, state_file: Path = STATE) -> dict:
    """{"brain": "local"|"claude"|"kod", "why", "forced"?, "reply"? (kod), "text"? (prefix stripped)}"""
    now = now or time.time()
    text = (text or "").strip()
    cmd = mode_command(text)
    if cmd:
        return {"brain": "kod", "why": "mode command", "reply": cmd["reply"], "mode": cmd["mode"]}
    pre = _PREFIX_RE.match(text)
    if pre:
        brain = "claude" if pre.group(1).lower() == "claude" else "local"
        return {"brain": brain, "why": "chosen for this message", "forced": True, "text": pre.group(2).strip()}
    mode = get_mode()
    if mode != "auto":
        return {"brain": mode, "why": "chosen by Kullanıcı", "forced": True}
    if len(text) > 500:
        return {"brain": "claude", "why": "long message"}
    brain, why = classify(text)
    try:
        last = json.loads(state_file.read_text()).get(channel, {})
    except (OSError, ValueError, AttributeError):
        last = {}
    # A one- or two-word follow-up ("evet", "neden?", "tamam yap") only makes sense to whoever spoke last here.
    tiny = len(text.split()) <= 2 and len(text) <= 16
    if brain == "local" and tiny and last.get("brain") == "claude" and now - last.get("ts", 0) < STICKY_SECONDS:
        brain, why = "claude", "follow-up to a Claude answer"
    return {"brain": brain, "why": why}


def record(brain: str, channel: str, now: float | None = None, state_file: Path = STATE, log_file: Path = LOG) -> None:
    """Remember who answered (for follow-ups) and keep a small tally for the HUD."""
    now = now or time.time()
    state_file.parent.mkdir(parents=True, exist_ok=True)
    try:
        state = json.loads(state_file.read_text())
        state = state if isinstance(state, dict) and "brain" not in state else {}
    except (OSError, ValueError):
        state = {}
    state[channel] = {"brain": brain, "ts": now}
    state_file.write_text(json.dumps(state))
    with log_file.open("a") as f:
        f.write(json.dumps({"ts": int(now), "brain": brain, "channel": channel}) + "\n")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--text", default="")
    ap.add_argument("--record", choices=["local", "claude"])
    ap.add_argument("--channel", default="chat")
    ap.add_argument("--eval", action="store_true")
    ap.add_argument("--mode", nargs="?", const="", choices=["", *MODES])
    a = ap.parse_args()
    if a.mode is not None:
        print(json.dumps({"mode": set_mode(a.mode) if a.mode else get_mode()}))
        return 0
    if a.eval:
        wrong, t0 = [], time.time()
        for text, want in EVAL:
            got, _ = classify(text)
            if got != want:
                wrong.append((text, want, got))
        for text, want, got in wrong:
            print(f"WRONG want={want} got={got}: {text}")
        costly = sum(1 for _, want, got in wrong if want == "claude" and got == "local")
        print(f"ACCURACY {len(EVAL) - len(wrong)}/{len(EVAL)}  hard-sent-to-local={costly}  avg {(time.time() - t0) / len(EVAL):.1f}s")
        return 0
    if a.record:
        record(a.record, a.channel)
        print(json.dumps({"ok": True}))
        return 0
    print(json.dumps(route(a.text, a.channel), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
