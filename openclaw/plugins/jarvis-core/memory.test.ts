// node --test openclaw/plugins/jarvis-core/memory.test.ts  (temp files only)
import { test } from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { addBullet, listBullets, removeBullet } from "./memory.ts";

function tmpMemory(): string {
  const d = fs.mkdtempSync(path.join(os.tmpdir(), "jarvis-mem-"));
  const f = path.join(d, "MEMORY.md");
  fs.writeFileSync(f, "# MEMORY.md\n\n## Decisions log\n- 2026-11-10: old decision\n\n## Bekleyen konular\n- (yok)\n");
  return f;
}

test("adds a new section and verifies the line on disk", () => {
  const f = tmpMemory();
  const r = addBullet("Hatırlananlar", "- Türk kahvesini şekersiz içer (2026-11-10)", f);
  assert.equal(r.status, "saved");
  assert.ok(fs.readFileSync(f, "utf-8").includes("## Hatırlananlar\n- Türk kahvesini şekersiz içer (2026-11-10)"));
});

test("duplicate (ignoring date suffix and case) is not written twice", () => {
  const f = tmpMemory();
  addBullet("Hatırlananlar", "- Türk kahvesini şekersiz içer (2026-11-10)", f);
  const r = addBullet("Hatırlananlar", "- türk kahvesini  şekersiz içer (2026-11-11)", f);
  assert.equal(r.status, "duplicate");
  assert.equal(listBullets("Hatırlananlar", f).length, 1);
});

test("pending: placeholder replaced, listed, resolved, placeholder restored", () => {
  const f = tmpMemory();
  addBullet("Bekleyen konular", "- [2026-11-10] Telegram geçişi — Mac'te konuş", f);
  assert.deepEqual(listBullets("Bekleyen konular", f), ["- [2026-11-10] Telegram geçişi — Mac'te konuş"]);
  assert.ok(!fs.readFileSync(f, "utf-8").includes("- (yok)"));
  const removed = removeBullet("Bekleyen konular", "telegram", f);
  assert.ok(removed?.includes("Telegram geçişi"));
  assert.deepEqual(listBullets("Bekleyen konular", f), []);
  assert.ok(fs.readFileSync(f, "utf-8").includes("## Bekleyen konular\n- (yok)"));
});

test("other sections are preserved byte-for-byte", () => {
  const f = tmpMemory();
  addBullet("Bekleyen konular", "- [2026-11-10] X — Y", f);
  assert.ok(fs.readFileSync(f, "utf-8").includes("## Decisions log\n- 2026-11-10: old decision\n"));
});

test("refuses secrets and identity numbers", () => {
  const f = tmpMemory();
  assert.throws(() => addBullet("Hatırlananlar", "- şifrem abc123", f));
  assert.throws(() => addBullet("Hatırlananlar", "- TC 12345678901", f));
  const syntheticBotToken = [123456789, "x".repeat(35)].join(":");
  assert.throws(() => addBullet("Hatırlananlar", `- bot ${syntheticBotToken}`, f));
  assert.equal(listBullets("Hatırlananlar", f).length, 0);
});
