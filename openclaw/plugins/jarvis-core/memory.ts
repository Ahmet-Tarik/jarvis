// Deterministic, verified edits to MEMORY.md sections. No LLM involved.
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

export const WORKSPACE = process.env.JARVIS_WORKSPACE ?? path.join(os.homedir(), ".openclaw", "workspace");
export const MEMORY_FILE = () => path.join(WORKSPACE, "MEMORY.md");

// Refuse obvious secrets / identity numbers (AGENTS.md: never store them).
const SECRET_RE = /(\b\d{11}\b|\bTR\d{24}\b|\b\d{8,10}:[A-Za-z0-9_-]{30,}\b|password|parola|şifre|sifre|api[ _-]?key|token|iban)/i;

export function todayTR(): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Europe/Istanbul" }).format(new Date());
}

const norm = (s: string) => s.toLowerCase().replace(/\(updated [^)]*\)|\(\d{4}-\d{2}-\d{2}\)|\[\d{4}-\d{2}-\d{2}\]|^- (\d{4}-\d{2}-\d{2}: )?/g, "").replace(/\s+/g, " ").trim();

function sectionBounds(text: string, section: string): [number, number] | null {
  const header = `## ${section}`;
  const start = text.split("\n").findIndex((l) => l.trim() === header);
  if (start < 0) return null;
  const lines = text.split("\n");
  let end = lines.length;
  for (let i = start + 1; i < lines.length; i++) if (lines[i].startsWith("## ")) { end = i; break; }
  return [start, end];
}

function writeAtomic(file: string, text: string) {
  const tmp = `${file}.jarvis-tmp`;
  fs.writeFileSync(tmp, text, { encoding: "utf-8", mode: 0o644 });
  fs.renameSync(tmp, file);
}

export type SaveResult = { status: "saved" | "duplicate"; line: string; section: string };

export function addBullet(section: string, line: string, file = MEMORY_FILE()): SaveResult {
  if (SECRET_RE.test(line)) throw new Error("Bu bilgi şifre/token/kimlik numarası gibi görünüyor; güvenlik kuralı gereği kaydetmiyorum.");
  if (!line.startsWith("- ")) line = `- ${line}`;
  line = line.replace(/\s*\n\s*/g, " ").trim();
  let text = fs.existsSync(file) ? fs.readFileSync(file, "utf-8") : "# MEMORY.md\n";
  let bounds = sectionBounds(text, section);
  if (!bounds) {
    text = `${text.replace(/\s*$/, "")}\n\n## ${section}\n`;
    bounds = sectionBounds(text, section)!;
  }
  const lines = text.split("\n");
  const body = lines.slice(bounds[0] + 1, bounds[1]);
  const dup = body.find((l) => l.startsWith("- ") && norm(l) === norm(line));
  if (dup) return { status: "duplicate", line: dup, section };
  const kept = body.filter((l) => l.trim() !== "- (yok)");
  while (kept.length && kept[kept.length - 1].trim() === "") kept.pop();
  const rebuilt = [...lines.slice(0, bounds[0] + 1), ...kept, line, "", ...lines.slice(bounds[1])];
  writeAtomic(file, rebuilt.join("\n").replace(/\n{3,}/g, "\n\n"));
  // Verify: read back from disk.
  if (!fs.readFileSync(file, "utf-8").split("\n").includes(line)) throw new Error("Yazma doğrulanamadı (dosyada satır bulunamadı).");
  return { status: "saved", line, section };
}

export function listBullets(section: string, file = MEMORY_FILE()): string[] {
  if (!fs.existsSync(file)) return [];
  const text = fs.readFileSync(file, "utf-8");
  const b = sectionBounds(text, section);
  if (!b) return [];
  return text.split("\n").slice(b[0] + 1, b[1]).filter((l) => l.startsWith("- ") && l.trim() !== "- (yok)");
}

export function removeBullet(section: string, match: string, file = MEMORY_FILE()): string | null {
  const text = fs.readFileSync(file, "utf-8");
  const b = sectionBounds(text, section);
  if (!b) return null;
  const lines = text.split("\n");
  const idx = lines.findIndex((l, i) => i > b[0] && i < b[1] && l.startsWith("- ") && l.toLowerCase().includes(match.toLowerCase()));
  if (idx < 0) return null;
  const [removed] = lines.splice(idx, 1);
  if (!lines.slice(b[0] + 1, b[1] - 1).some((l) => l.startsWith("- "))) lines.splice(b[0] + 1, 0, "- (yok)");
  writeAtomic(file, lines.join("\n"));
  if (fs.readFileSync(file, "utf-8").split("\n").includes(removed)) throw new Error("Silme doğrulanamadı.");
  return removed;
}
