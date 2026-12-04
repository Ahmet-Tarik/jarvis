// Claude subscription limit awareness.
// When the Claude brain hits its usage limit, the gateway logs e.g.
//   2026-11-11T22:56:40.858+03:00 [model-fallback/decision] ... detail=You've hit your 5-hour limit · resets 11pm (Europe/Istanbul)
// On 2026-11-11 the local 9B fallback then answered Kullanıcı with invented restaurants. Instead of letting a weak
// model improvise, JARVIS says plainly that it is out until the reset time. This module only reads the log tail.
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

export const FORCE_FILE = path.join(os.homedir(), ".local/state/jarvis/force-limit");
export const GATEWAY_LOG = path.join(os.homedir(), "Library/Logs/openclaw/gateway.log");
const LINE_RE = /^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?[+-]\d{2}:\d{2}) .*You've hit your [^·]*limit · resets (\d{1,2})(?::(\d{2}))?\s*(am|pm)/i;

/** When the limit named on `line` ends (ms since epoch), or null if the line is not a limit notice. */
export function resetTimeOf(line: string): number | null {
  const m = line.match(LINE_RE);
  if (!m) return null;
  const seen = new Date(m[1]);
  if (Number.isNaN(seen.getTime())) return null;
  let hour = Number(m[2]) % 12;
  if (m[4].toLowerCase() === "pm") hour += 12;
  const minute = Number(m[3] ?? 0);
  // The log timestamp carries the local UTC offset; build the reset on the same wall clock, then roll forward.
  const offset = m[1].slice(-6);
  const day = m[1].slice(0, 10);
  let reset = new Date(`${day}T${String(hour).padStart(2, "0")}:${String(minute).padStart(2, "0")}:00${offset}`);
  if (reset.getTime() <= seen.getTime()) reset = new Date(reset.getTime() + 24 * 3600_000);
  return reset.getTime();
}

/** Latest reset time still in the future according to the log tail, else null. */
export function claudeLimitedUntil(now = Date.now(), file = GATEWAY_LOG, tailBytes = 400_000): number | null {
  // Test switch: a file holding an epoch-ms time makes JARVIS behave as if Claude were limited until then.
  try {
    const forced = Number(fs.readFileSync(FORCE_FILE, "utf8").trim());
    if (file === GATEWAY_LOG && Number.isFinite(forced) && forced > now) return forced;
  } catch { /* no switch set */ }
  let text = "";
  try {
    const size = fs.statSync(file).size;
    const fd = fs.openSync(file, "r");
    try {
      const len = Math.min(size, tailBytes);
      const buf = Buffer.alloc(len);
      fs.readSync(fd, buf, 0, len, size - len);
      text = buf.toString("utf8");
    } finally { fs.closeSync(fd); }
  } catch { return null; }
  const lines = text.split("\n");
  for (let i = lines.length - 1; i >= 0; i--) {
    const t = resetTimeOf(lines[i]);
    if (t !== null) return t > now ? t : null;   // the newest notice decides
  }
  return null;
}

export function limitMessage(until: number): string {
  const hhmm = new Date(until).toLocaleTimeString("tr-TR", { hour: "2-digit", minute: "2-digit", timeZone: "Europe/Istanbul" });
  return `Claude kotam doldu efendim, ${hhmm}'de tam kapasiteye dönüyorum. O zamana kadar kurulu hatırlatmalar ve takipler çalışmaya devam ediyor; "hatırlatmalarım" ve "listele" de cevap verir.`;
}

/** One line telling Kullanıcı that the local brain is covering until the reset. */
export function localNotice(until: number): string {
  const hhmm = new Date(until).toLocaleTimeString("tr-TR", { hour: "2-digit", minute: "2-digit", timeZone: "Europe/Istanbul" });
  return `(Claude kotam dolu efendim; ${hhmm}'e kadar yerel beynimle cevap veriyorum, biraz daha yavaş ve sade olabilirim.)`;
}
