import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { test } from "node:test";
import { claudeLimitedUntil, limitMessage, resetTimeOf } from "./limit.ts";

const LINE = "2026-11-11T22:56:40.858+03:00 [model-fallback/decision] model fallback decision: decision=candidate_failed detail=You've hit your 5-hour limit · resets 11pm (Europe/Istanbul)";

test("reset time is parsed on the log line's own clock", () => {
  assert.equal(new Date(resetTimeOf(LINE)!).toISOString(), "2026-11-11T20:00:00.000Z"); // 23:00 +03:00
  assert.equal(resetTimeOf("2026-11-11T22:56:40+03:00 nothing here"), null);
});

test("a reset hour earlier than the notice means tomorrow", () => {
  const l = LINE.replace("resets 11pm", "resets 2:30am");
  assert.equal(new Date(resetTimeOf(l)!).toISOString(), "2026-11-11T23:30:00.000Z"); // 02:30 +03:00 next day
});

test("limited only until the reset; newest notice decides", () => {
  const f = path.join(fs.mkdtempSync(path.join(os.tmpdir(), "jv-limit-")), "gateway.log");
  fs.writeFileSync(f, `old line\n${LINE}\nlater unrelated line\n`);
  const reset = Date.parse("2026-11-11T20:00:00Z");
  assert.equal(claudeLimitedUntil(reset - 60_000, f), reset);
  assert.equal(claudeLimitedUntil(reset + 60_000, f), null);
  assert.equal(claudeLimitedUntil(Date.now(), path.join(os.tmpdir(), "does-not-exist.log")), null);
  assert.match(limitMessage(reset), /23:00/);
});
