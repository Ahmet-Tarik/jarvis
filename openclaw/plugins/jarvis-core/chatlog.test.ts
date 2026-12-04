import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { test } from "node:test";
import { appendChat, appTurnInFlight, finalText } from "./chatlog.ts";

test("chat lines are appended; silence and empties are skipped", () => {
  const f = path.join(fs.mkdtempSync(path.join(os.tmpdir(), "jv-chat-")), "chat.jsonl");
  appendChat({ who: "t", text: " naber ", brain: null, channel: "telegram" }, f, 1794480000_000);
  appendChat({ who: "j", text: "NO_REPLY", brain: "claude", channel: "telegram" }, f);
  appendChat({ who: "j", text: "  ", brain: "claude", channel: "telegram" }, f);
  const lines = fs.readFileSync(f, "utf8").trim().split("\n").map((l) => JSON.parse(l));
  assert.deepEqual(lines, [{ ts: 1794480000, who: "t", text: "naber", brain: null, channel: "telegram" }]);
});

test("final text handles string and block content; app marker expires", () => {
  assert.equal(finalText([{ role: "user", content: "x" }, { role: "assistant", content: [{ type: "text", text: "Selam" }] }]), "Selam");
  assert.equal(finalText([{ role: "assistant", content: "ilk" }, { role: "assistant", content: [{ type: "toolCall" }] }]), "ilk");
  assert.equal(finalText(undefined), "");
  const m = path.join(fs.mkdtempSync(path.join(os.tmpdir(), "jv-turn-")), "app-turn");
  assert.equal(appTurnInFlight(m), false);
  fs.writeFileSync(m, "1");
  assert.equal(appTurnInFlight(m), true);
  assert.equal(appTurnInFlight(m, Date.now() + 9 * 60_000), false);
});
