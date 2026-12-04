// One-shot reminders via OpenClaw's own automation scheduler (cron "at" jobs).
// Each reminder = command payload (/bin/echo, no shell, no LLM) announced to the user's Telegram chat,
// deleted after it runs. Only jobs named "jarvis-reminder-*" are touched here.
import { execFile } from "node:child_process";
import { fmtTR } from "./reminders.ts";

const OPENCLAW = process.env.JARVIS_OPENCLAW || "/opt/homebrew/bin/openclaw";
export const PREFIX = "jarvis-reminder-";

function run(args: string[], timeoutMs = 30_000): Promise<string> {
  return new Promise((resolve, reject) => {
    execFile(OPENCLAW, args, { timeout: timeoutMs, maxBuffer: 4 * 1024 * 1024 }, (err, stdout, stderr) => {
      if (err) return reject(new Error((stderr || err.message).toString().split("\n").slice(-3).join(" ").slice(0, 300)));
      resolve(stdout.toString());
    });
  });
}
const lastJson = (out: string) => JSON.parse(out.slice(out.indexOf("{")));

export async function addReminder(at: Date, task: string, chatId: string): Promise<{ id: string }> {
  const text = `Hatırlatma efendim: ${task.slice(0, 300)}`;
  const out = await run([
    "cron", "add",
    "--name", `${PREFIX}${at.getTime()}`,
    "--display-name", `Hatırlatma ${fmtTR(at)} — ${task.slice(0, 40)}`,
    "--description", task.slice(0, 300),
    "--at", at.toISOString(),
    "--command-argv", JSON.stringify(["/bin/echo", text]),
    "--announce", "--channel", "telegram", "--to", chatId,
    "--delete-after-run", "--no-output-timeout-seconds", "30", "--json",
  ]);
  const j = lastJson(out);
  const job = j.job ?? j;
  if (!job?.id) throw new Error("zamanlayıcı görev kimliği döndürmedi");
  return { id: job.id };
}

export type ReminderJob = { id: string; at: Date; task: string };

export async function listReminders(): Promise<ReminderJob[]> {
  const j = lastJson(await run(["cron", "list", "--json"]));
  const jobs: any[] = Array.isArray(j) ? j : j.jobs ?? [];
  return jobs
    .filter((x) => String(x.name ?? "").startsWith(PREFIX) && x.enabled !== false && x.schedule?.kind === "at")
    .map((x) => ({ id: x.id, at: new Date(x.schedule.at), task: x.description ?? "" }))
    .sort((a, b) => a.at.getTime() - b.at.getTime());
}

export async function cancelReminderAt(position: number): Promise<ReminderJob | null> {
  const hit = (await listReminders())[position - 1];
  if (!hit) return null;
  await run(["cron", "rm", hit.id]);
  return hit;
}

export async function cancelReminder(match: string): Promise<ReminderJob | null> {
  const all = await listReminders();
  const hit = match.trim() ? all.find((r) => r.task.toLowerCase().includes(match.trim().toLowerCase())) : all[0];
  if (!hit) return null;
  await run(["cron", "rm", hit.id]);
  return hit;
}
