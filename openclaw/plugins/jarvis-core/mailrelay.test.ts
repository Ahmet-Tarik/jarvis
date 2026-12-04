// node --test openclaw/plugins/jarvis-core/mailrelay.test.ts
import { test } from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { appendNote, extractNote, isReaderEmailRun } from "./mailrelay.ts";

const a = (text: string) => ({ role: "assistant", content: [{ type: "text", text }] });

test("takes the last assistant text and drops preamble", () => {
  const msgs = [{ role: "user", content: "email" }, a("Şu an gece, kurala göre yazmalıyım.\n\n📧 Sir, X'ten e-posta: Konu\nÖzet.\n👉 işlem gerekmiyor")];
  assert.equal(extractNote(msgs), "📧 Sir, X'ten e-posta: Konu\nÖzet.\n👉 işlem gerekmiyor");
});

test("NO_REPLY and empty runs stay silent", () => {
  assert.equal(extractNote([a("NO_REPLY")]), null);
  assert.equal(extractNote([a("  ")]), null);
  assert.equal(extractNote([]), null);
  assert.equal(extractNote(undefined), null);
});

test("warning notes are kept; unformatted text gets a header; long text is capped", () => {
  assert.ok(extractNote([a("⚠️ Şüpheli olabilir: kod istiyor")])!.startsWith("⚠️"));
  assert.ok(extractNote([a("düz metin")])!.startsWith("📧 Sir, yeni bir e-posta var:"));
  assert.ok(extractNote([a("📧 " + "x".repeat(5000))])!.length <= 1200);
});

test("tool-call-only final message falls back to the previous assistant text", () => {
  const msgs = [a("📧 Sir, A: B\nC\n👉 D"), { role: "assistant", content: [{ type: "toolCall", name: "x" }] }];
  assert.equal(extractNote(msgs), "📧 Sir, A: B\nC\n👉 D");
});

test("only imap-dispatched reader runs are relayed", () => {
  assert.ok(isReaderEmailRun({ agentId: "mail_reader", sessionKey: "agent:mail_reader:cron:abc:run:def" }));
  assert.ok(!isReaderEmailRun({ agentId: "mail_reader", sessionKey: "agent:mail_reader:explicit:test" }));
  assert.ok(!isReaderEmailRun({ agentId: "main", sessionKey: "agent:main:cron:x" }));
});

test("appendNote writes one JSON line", () => {
  const f = path.join(fs.mkdtempSync(path.join(os.tmpdir(), "relay-")), "n.jsonl");
  appendNote("📧 hi", "r1", f);
  const ev = JSON.parse(fs.readFileSync(f, "utf-8").trim());
  assert.equal(ev.type, "mail");
  assert.equal(ev.text, "📧 hi");
  assert.equal(ev.runId, "r1");
});
