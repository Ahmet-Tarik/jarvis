// Code-enforced tool policy for JARVIS (defense in depth on top of OpenClaw tool profiles).
//  * External / side-effect tools always require the user's explicit approval (OpenClaw approval flow).
//  * File writes outside the workspace are blocked outright (including symlink escapes and unverified patches).
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

export const WORKSPACE = process.env.JARVIS_WORKSPACE ?? path.join(os.homedir(), ".openclaw", "workspace");

// Anything that can reach outside this Mac, run code, change the system, or act for Kullanıcı.
export const EXTERNAL_TOOLS = new Set([
  "message", "sessions_send", "conversations_send", "conversations_turn", "sessions_spawn", "subagents",
  "exec", "bash", "process", "code_execution",
  // web_search is deliberately NOT here: read-only search, and asking on every lookup made it unusable (2026-11-11).
  "web_fetch", "x_search", "browser", "computer", "screen", "nodes", "terminal",
  "automations", "cron", "gateway", "plugins", "openclaw", "file-transfer", "image_generate",
  // Harmless local tool used only to prove the phone approval flow end to end.
  "jarvis_approval_test",
]);
const WRITE_FS_TOOLS = new Set(["write", "edit", "apply_patch"]);
export const BLOCKED_OPEN_EXTS = new Set([".app", ".command", ".sh", ".scpt", ".workflow", ".pkg", ".dmg"]);
const JARVIS_MAC_APPROVE_ACTIONS = new Set(["open_url", "open_app", "open_path", "clipboard"]);

export type Decision =
  | { kind: "allow" }
  | { kind: "block"; reason: string }
  | { kind: "approve"; title: string; description: string };

export function resolveReal(p: string): string {
  const abs = path.resolve(p);
  const tail: string[] = [];
  let cur = abs;
  while (true) {
    try {
      return path.join(fs.realpathSync(cur), ...tail);
    } catch {
      const parent = path.dirname(cur);
      if (parent === cur) return abs;
      tail.unshift(path.basename(cur));
      cur = parent;
    }
  }
}

export function isInside(base: string, p: string): boolean {
  const realBase = resolveReal(base);
  const expanded = p.startsWith("~") ? p.replace(/^~/, os.homedir()) : p;
  const rawTarget = path.isAbsolute(expanded) ? expanded : path.resolve(realBase, expanded);
  const realTarget = resolveReal(rawTarget);
  const rel = path.relative(realBase, realTarget);
  return rel === "" || (!rel.startsWith("..") && !path.isAbsolute(rel));
}

function pathParams(params: Record<string, unknown>): string[] {
  const keys = ["path", "file_path", "filePath", "file", "target", "destination"];
  return keys.map((k) => params?.[k]).filter((v): v is string => typeof v === "string" && v.length > 0);
}

export function patchPaths(params: Record<string, unknown>): string[] {
  const found: string[] = [];
  for (const k of ["patch", "input", "diff"]) {
    const raw = params?.[k];
    if (typeof raw !== "string" || !raw) continue;
    for (const line of raw.split(/\r?\n/)) {
      const m1 = line.match(/^\*\*\*\s+(?:Add|Update|Delete)\s+File:\s*(.+)$/)
        ?? line.match(/^\*\*\*\s+Move\s+to:\s*(.+)$/);
      if (m1?.[1]) {
        const p = m1[1].trim();
        if (p) found.push(p);
        continue;
      }
      const m2 = line.match(/^(?:\+\+\+|---)\s+(?:[ab]\/)?([^\t\r\n]+)$/);
      if (m2?.[1]) {
        const p = m2[1].trim();
        if (p && p !== "/dev/null") found.push(p);
      }
    }
  }
  return found;
}

export function isBlockedOpenPath(p: string): boolean {
  const expanded = p.replace(/^~(?=\/|$)/, os.homedir());
  const candidates = [expanded, resolveReal(expanded)];
  return candidates.some((c) => BLOCKED_OPEN_EXTS.has(path.extname(c).toLowerCase()));
}

function summarize(params: Record<string, unknown>): string {
  const s = JSON.stringify(params ?? {});
  return s.length > 400 ? `${s.slice(0, 400)}…` : s;
}

export function decide(toolName: string, params: Record<string, unknown>, workspace = WORKSPACE): Decision {
  if (WRITE_FS_TOOLS.has(toolName)) {
    const paths = [...pathParams(params), ...patchPaths(params)];
    if (!paths.length) {
      return { kind: "block", reason: `JARVIS blocked "${toolName}" because no target path could be verified inside its workspace.` };
    }
    const outside = paths.filter((p) => !isInside(workspace, p));
    if (outside.length) return { kind: "block", reason: `JARVIS may only write inside its workspace; refused: ${outside.join(", ")}` };
    return { kind: "allow" };
  }
  if (toolName === "jarvis_mac") {
    const act = String(params?.action ?? "");
    if (act === "open_path") {
      const p = String(params?.path ?? "");
      if (isBlockedOpenPath(p)) {
        return { kind: "block", reason: `JARVIS refused to open executable file type: ${p}` };
      }
    }
    if (JARVIS_MAC_APPROVE_ACTIONS.has(act)) {
      return {
        kind: "approve",
        title: `JARVIS Mac üzerinde "${act}" çalıştırmak istiyor`,
        description: `Parametreler: ${summarize(params)}`,
      };
    }
    return { kind: "allow" };
  }
  // Starting job applications acts for Kullanıcı towards employers: he confirms every call.
  if (toolName === "jarvis_jobs" && params?.action === "apply") {
    return {
      kind: "approve",
      title: "JARVIS başvuru başlatmak istiyor",
      description: `Kısa listedeki şu numaralar için başvuru hazırlığı başlatılacak (iş arama sisteminin kendi kurallarıyla): ${summarize({ numbers: params?.numbers })}`,
    };
  }
  // Screen control: every session and screenshot needs the user's explicit OK; the app enforces the rest (Esc, timeout, blocklist).
  if (toolName === "jarvis_screen" && params?.action === "begin") {
    return {
      kind: "approve",
      title: "JARVIS ekranı kontrol etmek istiyor",
      description: `5 dakikalık bir oturum açılacak; imleci göreceksin, Esc durdurur. Amaç: ${summarize({ goal: params?.goal })}`,
    };
  }
  if (toolName === "jarvis_screen" && params?.action === "screenshot") {
    return {
      kind: "approve",
      title: "JARVIS ekran görüntüsü almak istiyor",
      description: "Ana ekranın anlık görüntüsü alınıp modele iletilecek.",
    };
  }
  if (EXTERNAL_TOOLS.has(toolName)) {
    return {
      kind: "approve",
      title: `JARVIS wants to use "${toolName}"`,
      description: `This action can affect things outside JARVIS's memory (messages, system, network). Parameters: ${summarize(params)}`,
    };
  }
  return { kind: "allow" };
}
