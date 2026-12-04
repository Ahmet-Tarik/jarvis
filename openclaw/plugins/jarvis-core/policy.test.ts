// node --test openclaw/plugins/jarvis-core/policy.test.ts
import { test } from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { decide, isInside } from "./policy.ts";

const WS = "/tmp/jarvis-policy-test/workspace";

test("writes inside the workspace are allowed", () => {
  assert.equal(decide("edit", { path: "MEMORY.md" }, WS).kind, "allow");
  assert.equal(decide("write", { file_path: `${WS}/memory/2026-11-10.md` }, WS).kind, "allow");
});

test("writes outside the workspace are blocked (absolute, ~, traversal)", () => {
  for (const p of ["/etc/hosts", "~/Desktop/x.txt", "../openclaw.json", `${WS}/../openclaw.json`, "/tmp/jarvis-policy-test/private/authorization.md"]) {
    assert.equal(decide("write", { path: p }, WS).kind, "block", p);
    assert.equal(decide("edit", { file_path: p }, WS).kind, "block", p);
  }
});

test("external-effect tools always require approval", () => {
  for (const t of ["message", "exec", "web_fetch", "browser", "gateway", "automations", "sessions_send", "computer"]) {
    const d = decide(t, { to: "someone", text: "hi" }, WS);
    assert.equal(d.kind, "approve", t);
  }
});

test("read-only and memory tools pass", () => {
  for (const t of ["read", "memory_search", "memory_get", "jarvis_remember", "jarvis_pending", "session_status"]) {
    assert.equal(decide(t, {}, WS).kind, "allow", t);
  }
});

test("isInside handles prefix tricks", () => {
  assert.equal(isInside(WS, "/tmp/jarvis-policy-test/workspace-evil/a"), false);
  assert.equal(isInside(WS, `${WS}/a/b`), true);
});

test("screen control: begin and screenshot need approval, steps inside session do not", () => {
  assert.equal(decide("jarvis_screen", { action: "begin", goal: "örnek aboneliği iptal et" }, WS).kind, "approve");
  assert.equal(decide("jarvis_screen", { action: "screenshot" }, WS).kind, "approve");
  for (const a of ["look", "click", "type", "key", "scroll", "end", "status"]) assert.equal(decide("jarvis_screen", { action: a }, WS).kind, "allow", a);
  assert.equal(decide("jarvis_jobs", { action: "apply", numbers: [1] }, WS).kind, "approve");
  assert.equal(decide("jarvis_jobs", { action: "overview" }, WS).kind, "allow");
});

test("jarvis_mac requires approval for open_url, open_app, open_path, clipboard and blocks executable extensions", () => {
  assert.equal(decide("jarvis_mac", { action: "open_url", url: "https://example.invalid" }, WS).kind, "approve");
  assert.equal(decide("jarvis_mac", { action: "open_app", name: "Spotify" }, WS).kind, "approve");
  assert.equal(decide("jarvis_mac", { action: "open_path", path: "~/Downloads/report.pdf" }, WS).kind, "approve");
  assert.equal(decide("jarvis_mac", { action: "clipboard", text: "hello" }, WS).kind, "approve");
  for (const a of ["notify", "volume", "music"]) {
    assert.equal(decide("jarvis_mac", { action: a }, WS).kind, "allow", a);
  }
  for (const ext of [".app", ".command", ".sh", ".scpt", ".workflow", ".pkg", ".dmg"]) {
    assert.equal(decide("jarvis_mac", { action: "open_path", path: `~/Downloads/evil${ext}` }, WS).kind, "block", ext);
  }
});

test("WRITE_FS_TOOLS fail-closed when path is missing and parse apply_patch targets", () => {
  assert.equal(decide("apply_patch", {}, WS).kind, "block");
  assert.equal(decide("write", {}, WS).kind, "block");
  assert.equal(decide("apply_patch", { input: "*** Begin Patch\n*** Update File: MEMORY.md\n@@\n+ok\n*** End Patch" }, WS).kind, "allow");
  assert.equal(decide("apply_patch", { input: "*** Begin Patch\n*** Update File: /etc/hosts\n@@\n+bad\n*** End Patch" }, WS).kind, "block");
  assert.equal(decide("apply_patch", { patch: "--- a/../openclaw.json\n+++ b/../openclaw.json\n" }, WS).kind, "block");
});

test("isInside blocks symlink escapes outside workspace", () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "jarvis-symlink-"));
  const ws = path.join(tmp, "ws");
  const outside = path.join(tmp, "outside");
  fs.mkdirSync(ws);
  fs.mkdirSync(outside);
  fs.writeFileSync(path.join(outside, "secret.txt"), "x");
  fs.symlinkSync(outside, path.join(ws, "escape-dir"));
  fs.symlinkSync(path.join(outside, "secret.txt"), path.join(ws, "escape-file.txt"));
  try {
    assert.equal(isInside(ws, path.join(ws, "escape-file.txt")), false);
    assert.equal(isInside(ws, path.join(ws, "escape-dir", "new-file.txt")), false);
    assert.equal(decide("write", { path: path.join(ws, "escape-dir", "pwn.txt") }, ws).kind, "block");
    assert.equal(isInside(ws, path.join(ws, "safe.txt")), true);
  } finally {
    fs.rmSync(tmp, { recursive: true, force: true });
  }
});
