// Email → Kullanıcı relay (Package B).
// The imap plugin dispatches each admitted email to the sandboxed `mail_reader` agent with
// delivery channel "last", which has no Telegram target for that agent. So imap runs with
// deliver:false and this module captures the reader's final note on `agent_end` and appends it
// to a local outbox. The ops watcher (watchers/ops_watch.py) then delivers it with its proven
// quiet-hours hold, dedup and resend logic. Nothing here sends anything by itself.
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

export const MAIL_NOTES = path.join(os.homedir(), ".local/state/jarvis/mail/notes.jsonl");
const MAX_CHARS = 1200;

function textOf(m: any): string {
  if (!m || m.role !== "assistant") return "";
  const c = m.content;
  if (typeof c === "string") return c;
  if (Array.isArray(c)) return c.filter((p: any) => p?.type === "text" && typeof p.text === "string").map((p: any) => p.text).join("\n");
  return "";
}

/** The reader's final note, cleaned; null when it chose silence or produced nothing usable. */
export function extractNote(messages: unknown[] | undefined): string | null {
  const list = Array.isArray(messages) ? messages : [];
  let raw = "";
  for (let i = list.length - 1; i >= 0; i--) {
    raw = textOf(list[i]).trim();
    if (raw) break;
  }
  if (!raw || /^NO_REPLY\b/.test(raw) || /\bNO_REPLY\s*$/.test(raw)) return null;
  const start = raw.search(/📧|⚠️/u); // drop any "thinking out loud" preamble
  let note = (start > 0 ? raw.slice(start) : raw).replace(/\n{3,}/g, "\n\n").trim();
  if (start < 0) note = `📧 Sir, yeni bir e-posta var:\n${note}`;
  if (note.length > MAX_CHARS) note = note.slice(0, MAX_CHARS - 1).trimEnd() + "…";
  return note;
}

/** True only for real imap-dispatched reader runs (not manual/explicit test sessions). */
export function isReaderEmailRun(ctx: any): boolean {
  return ctx?.agentId === "mail_reader" && typeof ctx?.sessionKey === "string" && ctx.sessionKey.includes(":cron:");
}

export function appendNote(note: string, runId: string | undefined, file = MAIL_NOTES): void {
  fs.mkdirSync(path.dirname(file), { recursive: true, mode: 0o700 });
  const line = JSON.stringify({ type: "mail", ts: new Date().toISOString(), runId: runId ?? null, text: note }) + "\n";
  fs.appendFileSync(file, line, { mode: 0o600 });
}
