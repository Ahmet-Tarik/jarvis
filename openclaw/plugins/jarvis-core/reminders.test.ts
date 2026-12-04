// node --test openclaw/plugins/jarvis-core/reminders.test.ts
import { test } from "node:test";
import assert from "node:assert/strict";
import { CANCEL_REMINDER_RE, LIST_REMINDERS_RE, parseReminder } from "./reminders.ts";

// 2026-11-10 21:57 Istanbul (UTC+3) = 18:57Z
const NOW = new Date("2026-11-10T18:57:00Z");
const tr = (iso: string) => new Date(iso).toISOString();

test("ambiguous '11 buçukta' at 21:57 means 23:30 today", () => {
  const r = parseReminder("saat 11 buçukta bana hatırlatsana fırını kapatmam lazım", NOW)!;
  assert.equal(r.at.toISOString(), tr("2026-11-10T20:30:00Z"));
  assert.equal(r.when, "23:30");
  assert.equal(r.task, "fırını kapatmam lazım");
});

test("explicit 24h time, past → tomorrow", () => {
  assert.equal(parseReminder("23:30'da hatırlat: ilaç", NOW)!.at.toISOString(), tr("2026-11-10T20:30:00Z"));
  const r = parseReminder("08.15'te hatırlat otobüs", NOW)!;
  assert.equal(r.at.toISOString(), tr("2026-11-11T05:15:00Z"));
  assert.equal(r.when, "yarın 08:15");
});

test("relative times", () => {
  assert.equal(parseReminder("20 dakika sonra hatırlat çamaşır", NOW)!.at.toISOString(), tr("2026-11-10T19:17:00Z"));
  assert.equal(parseReminder("1 saat sonra bana hatırlat", NOW)!.at.toISOString(), tr("2026-11-10T19:57:00Z"));
  assert.equal(parseReminder("yarım saat sonra hatırlat su iç", NOW)!.task, "su iç");
});

test("day parts and tomorrow", () => {
  assert.equal(parseReminder("yarın 9'da hatırlat toplantı", NOW)!.at.toISOString(), tr("2026-11-11T06:00:00Z"));
  assert.equal(parseReminder("akşam 8'de beni uyar spor", NOW)!.at.toISOString(), tr("2026-11-11T17:00:00Z")); // 20:00 passed
  assert.equal(parseReminder("yarın sabah 7 buçukta hatırlat", NOW)!.at.toISOString(), tr("2026-11-11T04:30:00Z"));
});

test("no time or no trigger → null (falls through to JARVIS)", () => {
  assert.equal(parseReminder("bana bir şey hatırlatır mısın", NOW), null);
  assert.equal(parseReminder("saat 11 buçukta toplantı var", NOW), null);
  assert.equal(parseReminder("hatırla: kahvem şekersiz", NOW), null);
});

test("list / cancel commands", () => {
  for (const t of ["hatırlatmalarım", "hatırlatmalarım neler", "hatırlatmalar", "kurulu hatırlatmalar", "hatırlatmalarımı göster"]) {
    assert.ok(LIST_REMINDERS_RE.test(t), t);
  }
  assert.ok(!LIST_REMINDERS_RE.test("saat 9'da hatırlatma kur"));
  assert.equal(CANCEL_REMINDER_RE.exec("hatırlatmayı iptal et sevgili")?.[5], "sevgili");
  assert.equal(CANCEL_REMINDER_RE.exec("2. hatırlatmayı iptal et")?.[2], "2");
  assert.equal(CANCEL_REMINDER_RE.exec("hatırlatma 1'i sil")?.[3], "1");
});

// Regression: Kullanıcı at 22:09 wrote "11:30" meaning tonight → got tomorrow 11:30 (bug, 2026-11-10)
const NOW2 = new Date("2026-11-10T19:09:00Z"); // 22:09 TR
test("'11:30' at 22:09 means tonight 23:30, not tomorrow morning", () => {
  const r = parseReminder("11:30'da hatırlat sevgilimi uyandırmam lazım", NOW2)!;
  assert.equal(r.at.toISOString(), tr("2026-11-10T20:30:00Z"));
  assert.equal(r.when, "23:30");
});
test("'bu akşam 11:30 pm' and '11:30 pm' → 23:30", () => {
  assert.equal(parseReminder("bu akşam 11:30 pm hatırlat sevgilimi ara", NOW2)!.at.toISOString(), tr("2026-11-10T20:30:00Z"));
  assert.equal(parseReminder("11:30 pm hatırlat", NOW2)!.at.toISOString(), tr("2026-11-10T20:30:00Z"));
  assert.equal(parseReminder("sabah 11:30'da hatırlat", NOW2)!.at.toISOString(), tr("2026-11-11T08:30:00Z"));
  assert.equal(parseReminder("14:00'te hatırlat", NOW2)!.when, "yarın 14:00");
});
