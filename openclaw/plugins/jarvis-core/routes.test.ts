// node --test openclaw/plugins/jarvis-core/routes.test.ts
import { test } from "node:test";
import assert from "node:assert/strict";
import { AWAY_RE, isJobCommand, LIST_ALIAS_RE, PENDING_RE, REMEMBER_RE } from "./routes.ts";

test("natural list requests are routed to the job bridge", () => {
  for (const t of ["listele", "Listele.", "iş ilanlarını göster", "ilanları göster", "bugünkü ilanlar", "kısa liste", "hangi ilanlar var?", "JARVIS, iş ilanlarını göster", "liste", "apply to 1, 3", "skip 2"]) {
    assert.ok(isJobCommand(t), t);
  }
});

test("ordinary sentences about jobs are NOT job commands (go to JARVIS)", () => {
  for (const t of ["iş ilanları hakkında ne düşünüyorsun", "listelemeyi sonra konuşalım mı", "ilan vermek istiyorum ama nasıl", "Merhaba JARVIS"]) {
    assert.ok(!isJobCommand(t), t);
  }
});

test("list aliases never look like apply/skip (authorization unchanged)", () => {
  for (const t of ["listele", "iş ilanlarını göster"]) {
    assert.ok(LIST_ALIAS_RE.test(t));
    assert.ok(!/^\s*(apply|başvur|basvur|select|seç|sec|skip|geç|gec)\b/i.test(t));
  }
});

test("memory and pending shortcuts", () => {
  assert.equal(REMEMBER_RE.exec("hatırla: perşembe sınav")?.[2], "perşembe sınav");
  assert.ok(PENDING_RE.test("anlat") && PENDING_RE.test("JARVIS, bekleyenler?"));
  assert.ok(!PENDING_RE.test("bana bir hikaye anlat"));
  assert.ok(AWAY_RE.test("Dışarıdayım, sonra konuşalım"));
});

test("ordinary sentences that start like a job verb are not job commands", () => {
  for (const s of [
    "hayir sana 2 tane dedim ya 20 dakika sonra hayirlar dedim birtane de 1 saat 40 dakika sonra hatırlat demiştim",
    "hayır 3 gün sonra olsun", "no 2 is fine", "seç 1 tanesini sen", "başvur 3 numaraya ama önce cv'yi göster",
    "geç 5 dakika sonra arayacağım",
  ]) assert.ok(!isJobCommand(s), s);
  for (const s of ["apply to 1, 3, 5", "apply 1 3", "başvur 1,3", "skip 2", "hayır 2", "seç 1 ve 4", "liste", "Skip 2."]) assert.ok(isJobCommand(s), s);
});
