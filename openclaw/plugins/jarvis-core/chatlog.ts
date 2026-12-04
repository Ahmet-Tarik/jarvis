// One shared conversation log for every surface (Telegram, desk app): ~/.local/state/jarvis/chat.jsonl
//   {"ts": 1794480000, "who": "t"|"j", "text": "...", "brain": "claude"|"local"|"kod"|null, "channel": "telegram"|"app"}
// The desk app shows this log, so what Kullanıcı writes on Telegram appears there too, and the popover and the
// window always show the same thing. app/ask.py writes the app's side with the same shape.
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

export const CHAT_LOG = path.join(os.homedir(), ".local/state/jarvis/chat.jsonl");
export const APP_TURN = path.join(os.homedir(), ".local/state/jarvis/app-turn"); // exists while the desk app waits for an answer

export type ChatLine = { ts: number; who: "t" | "j"; text: string; brain: string | null; channel: string };

export function appendChat(line: Omit<ChatLine, "ts">, file = CHAT_LOG, now = Date.now()): void {
  const text = String(line.text ?? "").trim();
  if (!text || /^NO_REPLY\b/.test(text)) return;
  try {
    fs.mkdirSync(path.dirname(file), { recursive: true });
    fs.appendFileSync(file, JSON.stringify({ ts: Math.round(now / 1000), ...line, text: text.slice(0, 6000) }) + "\n", { mode: 0o600 });
  } catch { /* the log is a convenience, never a reason to fail a turn */ }
}

/** True while app/ask.py is waiting for the main agent, so its answer is tagged "app" instead of "telegram". */
export function appTurnInFlight(file = APP_TURN, now = Date.now()): boolean {
  try { return now - fs.statSync(file).mtimeMs < 8 * 60_000; } catch { return false; }
}

/** Last assistant text of a finished run, whatever shape the runtime uses for content. */
export function finalText(messages: unknown): string {
  const list = Array.isArray(messages) ? messages : [];
  for (let i = list.length - 1; i >= 0; i--) {
    const m: any = list[i];
    if (!m || m.role !== "assistant") continue;
    const c = m.content;
    const text = typeof c === "string" ? c
      : Array.isArray(c) ? c.filter((p: any) => p?.type === "text" && typeof p.text === "string").map((p: any) => p.text).join("\n") : "";
    if (text.trim()) return text.trim();
  }
  return "";
}
