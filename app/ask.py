#!/usr/bin/env python3
"""One chat turn for the desk app: pick the brain, ask it, print {"text", "ok", "brain"} as JSON.

Kept outside the app binary on purpose: routing can change here without rebuilding JARVIS.app (a rebuild resets
its macOS Accessibility permission).

  local  -> OpenClaw agent "local"  (tuned Qwen: everyday messages)
  claude -> OpenClaw agent "main"   (Claude Sonnet: thinking, writing, screen control)
If Claude is out of quota, the local brain covers and says so once.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "localbrain"))
import triage  # noqa: E402

OPENCLAW = os.environ.get("JARVIS_OPENCLAW", "/opt/homebrew/bin/openclaw")
HISTORY = Path.home() / ".local/state/jarvis/desk-history.json"
# Same sessions as Telegram, so both surfaces are one conversation for each brain.
MAIN_SESSION = ["--session-key", "agent:main:main"]
LOCAL_SESSION = ["--session-id", "jarvis-local"]
CHAT_LOG = Path.home() / ".local/state/jarvis/chat.jsonl"
APP_TURN = Path.home() / ".local/state/jarvis/app-turn"
ENV = {**os.environ, "PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"}


def run_agent(agent: str, session: list[str], message: str) -> tuple[str, bool]:
    try:
        p = subprocess.run([OPENCLAW, "agent", "--agent", agent, *session, "--message", message],
                           capture_output=True, text=True, timeout=420, env=ENV, cwd=str(Path.home()))
    except Exception as e:
        return f"JARVIS'e ulaşamadım: {type(e).__name__}", False
    lines = [l for l in p.stdout.splitlines()
             if not l.startswith("[") and "DeprecationWarning" not in l and "--trace-deprecation" not in l]
    answer = "\n".join(lines).strip()
    return answer, p.returncode == 0 and bool(answer)


def log_chat(who: str, text: str, brain: str | None) -> None:
    """Shared conversation log (same shape as the plugin's chatlog.ts)."""
    text = (text or "").strip()
    if not text:
        return
    CHAT_LOG.parent.mkdir(parents=True, exist_ok=True)
    with CHAT_LOG.open("a") as f:
        f.write(json.dumps({"ts": int(time.time()), "who": who, "text": text[:6000], "brain": brain, "channel": "app"}, ensure_ascii=False) + "\n")
    CHAT_LOG.chmod(0o600)


def load_history() -> list[dict]:
    try:
        return json.loads(HISTORY.read_text())[-6:]
    except (OSError, ValueError):
        return []


def with_context(message: str, brain: str, history: list[dict]) -> str:
    """When the other brain spoke last, hand over the last few lines so the thread is not lost."""
    recent = [h for h in history if time.time() - h.get("ts", 0) < 1800][-3:]
    if not recent or recent[-1].get("brain") == brain:
        return message
    lines = [f"Kullanıcı: {h['in'][:300]}\nJARVIS: {h['out'][:500]}" for h in recent]
    return ("[Bağlam: bu konuşmanın son kısmını diğer beynin yürüttü. Sadece bilgi; buna cevap verme.]\n"
            + "\n".join(lines) + "\n[kullanıcının şimdiki mesajı]\n" + message)


def main() -> int:
    text = (sys.argv[1] if len(sys.argv) > 1 else "").strip()[:4000]
    if not text:
        print(json.dumps({"text": "Boş mesaj.", "ok": False, "brain": "claude"}))
        return 0
    history = load_history()
    log_chat("t", text, None)
    APP_TURN.parent.mkdir(parents=True, exist_ok=True)
    APP_TURN.write_text(str(time.time()))   # tells the plugin that the main agent's next answer belongs to the app
    picked = triage.route(text, "app")
    brain, forced = picked["brain"], bool(picked.get("forced"))
    if brain == "kod":                      # "claude ile konuş", "otomatik", "hangi beyin" ...
        APP_TURN.unlink(missing_ok=True)
        log_chat("j", picked["reply"], "kod")
        print(json.dumps({"text": picked["reply"], "ok": True, "brain": "kod", "mode": picked.get("mode")}, ensure_ascii=False))
        return 0
    text = picked.get("text") or text       # "claude: ..." prefix removed
    note = ""
    if brain == "claude":
        answer, ok = run_agent("main", MAIN_SESSION, with_context(text, "claude", history))
        if "You've hit your" in answer and "limit" in answer:
            when = answer.split("resets ")[-1].split(" (")[0] if "resets " in answer else ""
            note = f"(Claude kotam dolu efendim{', ' + when + ' sıfırlanıyor' if when else ''}; yerel beynimle cevap veriyorum.)\n\n"
            brain = "local"
    if brain == "local":
        answer, ok = run_agent("local", LOCAL_SESSION, with_context(text, "local", history))
        if not ok and not note and forced:   # he chose the local brain: say so instead of switching silently
            answer = "Yerel beynim şu an cevap veremedi efendim. Tekrar deneyin ya da \"claude: ...\" diye sorun."
        elif not ok and not note:    # local brain failed on an everyday message: let Claude answer instead
            brain = "claude"
            answer, ok = run_agent("main", MAIN_SESSION, with_context(text, "claude", history))
    if answer == "NO_REPLY":
        answer = "Söyleyecek bir şeyim yok."
    if not ok:
        answer = answer or "Şu an cevap veremedim. Birazdan tekrar dener misiniz efendim?"
    else:
        triage.record(brain, "app")
        history.append({"ts": time.time(), "brain": brain, "in": text, "out": answer})
        HISTORY.parent.mkdir(parents=True, exist_ok=True)
        HISTORY.write_text(json.dumps(history[-6:], ensure_ascii=False))
        HISTORY.chmod(0o600)
    APP_TURN.unlink(missing_ok=True)
    if ok and brain != "claude":        # Claude's answers are logged by the plugin (agent_end); avoid doubles
        log_chat("j", note + answer, brain)
    print(json.dumps({"text": note + answer, "ok": ok, "brain": brain}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
