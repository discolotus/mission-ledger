import type { StatusTone } from "./types";

const GOOD = new Set(["pass", "passed", "captured", "available", "resolved", "ok", "uploaded"]);
const ACTIVE = new Set(["running", "active", "validating", "repairing"]);
const PENDING = new Set(["pending", "planned", "triaged", "waived", "skipped", "deferred"]);
const BAD = new Set(["failed", "fail", "timeout", "timed_out", "missing", "blocked", "blocking", "needs_repair", "new", "critical", "high"]);

export function statusTone(status: string | null | undefined): StatusTone {
  const normalized = (status || "").toLowerCase();
  if (GOOD.has(normalized)) return "good";
  if (ACTIVE.has(normalized)) return "active";
  if (PENDING.has(normalized)) return "pending";
  if (BAD.has(normalized)) return "bad";
  return "muted";
}
