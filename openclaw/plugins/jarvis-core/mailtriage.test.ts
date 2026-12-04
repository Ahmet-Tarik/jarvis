// node --test openclaw/plugins/jarvis-core/mailtriage.test.ts
import { test } from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { isStale, loadState, pickNew, triageOnce, verdictToNote, type Mail } from "./mailtriage.ts";

const tmp = () => path.join(fs.mkdtempSync(path.join(os.tmpdir(), "triage-")), "state.json");
const sum = (uid: number) => ({ uid, from: "a@b.c", subject: "s", date: "" });
const mail = (uid: number, date = new Date().toUTCString()): Mail => ({ uid, from: "Servis <sender@example.com>", subject: "Aracınız", date, body: "..." });

test("first run only baselines, never replays the inbox", () => {
  assert.deepEqual(pickNew([sum(5), sum(9)], { lastUid: null }), { uids: [], nextLast: 9 });
});

test("picks only newer uids, oldest first, capped", () => {
  const items = [10, 11, 12, 13, 14, 15, 16, 17].map(sum);
  assert.deepEqual(pickNew(items, { lastUid: 11 }, 3), { uids: [15, 16, 17], nextLast: 17 });
});

test("verdicts: silence, notes, rambling and thinking blocks", () => {
  assert.equal(verdictToNote("NO_REPLY"), null);
  assert.equal(verdictToNote(""), null);
  assert.equal(verdictToNote("bence önemli değil"), null);
  assert.equal(verdictToNote("<think>hmm</think>\n📧 Servisten mail var efendim.\nAraçta bir sorun mu var?"),
    "📧 Servisten mail var efendim.\nAraçta bir sorun mu var?");
  assert.ok(verdictToNote("⚠️ Şüpheli: kod istiyor")!.startsWith("⚠️"));
});

test("stale mail is skipped", () => {
  assert.equal(isStale(new Date(Date.now() - 13 * 3600_000).toUTCString()), true);
  assert.equal(isStale(new Date().toUTCString()), false);
  assert.equal(isStale("garbage"), false);
});

test("cycle notes worthwhile mail and advances the cursor", async () => {
  const f = tmp();
  fs.writeFileSync(f, JSON.stringify({ lastUid: 100 }));
  const notes: string[] = [];
  const r = await triageOnce({
    stateFile: f,
    recent: async () => [sum(100), sum(101), sum(102)],
    read: async (u) => mail(u),
    judge: async (m) => (m.uid === 101 ? "📧 Servisten mail var efendim. Bir sorun mu var?" : "NO_REPLY"),
    note: (t) => notes.push(t),
  });
  assert.deepEqual(r, { judged: 2, noted: 1 });
  assert.equal(notes.length, 1);
  assert.equal(loadState(f).lastUid, 102);
});

test("model outage keeps the cursor so the mail is retried", async () => {
  const f = tmp();
  fs.writeFileSync(f, JSON.stringify({ lastUid: 100 }));
  await triageOnce({
    stateFile: f,
    recent: async () => [sum(101), sum(102)],
    read: async (u) => mail(u),
    judge: async () => { throw new Error("down"); },
    note: () => assert.fail("no note"),
  });
  assert.equal(loadState(f).lastUid, 100);
});
