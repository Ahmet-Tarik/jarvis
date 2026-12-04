// Turkish natural-language reminder parsing (deterministic, no LLM).
// Examples: "saat 11 buçukta bana hatırlatsana sevgilimi aramam lazım", "23:30'da hatırlat: ilaç",
// "20 dakika sonra hatırlat çamaşır", "yarın 9'da hatırlat toplantı", "akşam 8'de beni uyar spor".
// Times are Europe/Istanbul (UTC+3, no DST).

export const REMIND_TRIGGER_RE = /(hatırlat|hatirlat|beni uyar|uyarır mısın)/i;
export const LIST_REMINDERS_RE = /^\s*(jarvis[,\s]*)?(kurulu |aktif |bekleyen )?hatırlatma(lar|larım|larımı|ları)?( neler| ne var| var mı| göster| listele| hangileri)*\s*[.!?]*\s*$/i;
// "hatırlatmayı iptal et sevgili", "2. hatırlatmayı iptal et", "hatırlatma 2'yi sil"
export const CANCEL_REMINDER_RE = /^\s*(jarvis[,\s]*)?(?:(\d+)\.?\s*)?hatırlatma(?:yı|ları|\s*(\d+)'?(?:i|ı|yi|yı|u|ü)?)?\s+(iptal|sil)(?: et)?\s*:?\s*(.*)$/i;

const TZ_OFFSET_MIN = 180; // Europe/Istanbul is UTC+3 all year

export type ParsedReminder = { at: Date; task: string; when: string };

function trParts(d: Date) {
  const t = new Date(d.getTime() + TZ_OFFSET_MIN * 60_000);
  return { y: t.getUTCFullYear(), m: t.getUTCMonth(), day: t.getUTCDate(), h: t.getUTCHours(), min: t.getUTCMinutes() };
}
function fromTR(y: number, m: number, day: number, h: number, min: number): Date {
  return new Date(Date.UTC(y, m, day, h, min) - TZ_OFFSET_MIN * 60_000);
}
export function fmtTR(d: Date): string {
  const p = trParts(d);
  return `${String(p.h).padStart(2, "0")}:${String(p.min).padStart(2, "0")}`;
}

const NUM: Record<string, number> = { yarım: 0.5, bir: 1, iki: 2, üç: 3, dört: 4, beş: 5, on: 10, yirmi: 20, otuz: 30 };
const toNum = (s: string) => (/^\d+$/.test(s) ? Number(s) : NUM[s] ?? NaN);

export function parseReminder(text: string, now: Date = new Date()): ParsedReminder | null {
  const t = text.toLowerCase().replace(/\s+/g, " ").trim();
  if (!REMIND_TRIGGER_RE.test(t)) return null;
  let at: Date | null = null;
  const consumed: string[] = [];

  // 1) Relative: "20 dakika sonra", "1 saat sonra", "yarım saat sonra", "2 saat 15 dakika sonra"
  const rel = t.match(/(\d+|yarım|bir|iki|üç|dört|beş|on|yirmi|otuz)\s*(saat|dakika|dk)(?:\s*(\d+)\s*(?:dakika|dk))?\s*sonra/);
  if (rel) {
    const n = toNum(rel[1]);
    let mins = rel[2] === "saat" ? n * 60 : n;
    if (rel[3]) mins += Number(rel[3]);
    if (mins > 0) { at = new Date(now.getTime() + mins * 60_000); consumed.push(rel[0]); }
  }

  // 2) Absolute clock time
  if (!at) {
    const tomorrow = /\byarın\b/.test(t);
    let part = (t.match(/\b(sabah|öğleden sonra|öğlen|akşam|gece)\b/) ?? [])[1];
    if (/\b\d{1,2}(?:[:.]\d{2})?\s*pm\b/.test(t)) part = "akşam";
    if (/\b\d{1,2}(?:[:.]\d{2})?\s*am\b/.test(t)) part = "sabah";
    let h = NaN, min = 0, explicit24 = false, m: RegExpMatchArray | null;
    if ((m = t.match(/\b(\d{1,2})[:.](\d{2})\b(?:\s*(?:am|pm))?(?:'?\s*(?:da|de|ta|te))?/))) {
      h = +m[1]; min = +m[2];
      explicit24 = h === 0 || h > 12; // "11:30" is ambiguous in Turkish speech → resolve to next upcoming
    }
    else if ((m = t.match(/(?:saat\s*)?\b(\d{1,2})\s*buçuk\w*/))) { h = +m[1]; min = 30; }
    else if ((m = t.match(/saat\s*(\d{1,2})\b(?:'?\s*(?:da|de|ta|te))?/))) { h = +m[1]; }
    else if ((m = t.match(/\b(\d{1,2})'?\s*(?:de|da|te|ta)\b/))) { h = +m[1]; }
    if (m && h >= 0 && h <= 23 && min < 60) {
      consumed.push(m[0]);
      if (part) consumed.push(part);
      if (tomorrow) consumed.push("yarın");
      consumed.push("bu akşam", "bu gece", " pm", " am");
      const p = trParts(now);
      if ((part === "akşam" || part === "öğleden sonra") && h < 12) h += 12;
      if (part === "gece" && h >= 6 && h < 12) h += 12;
      const mk = (hh: number, dayOff: number) => fromTR(p.y, p.m, p.day + dayOff, hh, min);
      if (tomorrow) at = mk(h, 1);
      else if (part || explicit24 || h > 12 || h === 0) {
        at = mk(h, 0);
        if (at.getTime() <= now.getTime()) at = mk(h, 1);
      } else {
        // 12-hour ambiguity: "11 buçukta" said at 21:57 → 23:30 (next upcoming of h, h+12, tomorrow h)
        at = [mk(h, 0), mk(h + 12, 0), mk(h, 1)].filter((d) => d.getTime() > now.getTime())
          .sort((a, b) => a.getTime() - b.getTime())[0];
      }
    }
  }
  if (!at) return null;

  let task = t;
  for (const c of consumed) task = task.replace(c, " ");
  task = task
    .replace(/(hatırlatır mısın|hatırlatsana|hatırlatabilir misin|hatırlatırsın|hatırlat(ma)?|hatirlat|uyarır mısın|uyar)\w*/g, " ")
    .replace(/\b(jarvis|lütfen|bana|beni|saat)\b/g, " ")
    .replace(/[,:;!?]+/g, " ").replace(/\s+/g, " ").trim();
  if (!task) task = "hatırlatma";
  const sameDay = trParts(at).day === trParts(now).day;
  return { at, task, when: `${sameDay ? "" : "yarın "}${fmtTR(at)}` };
}
