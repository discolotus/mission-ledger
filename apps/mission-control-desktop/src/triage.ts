import type { MissionControlPayload } from "./types";
import type { RelatedResolver, RelatedTarget } from "./recordLinks";

export type TriageCategory = "blocker" | "assertion" | "run";

export interface TriageItem {
  key: string;
  category: TriageCategory;
  rank: number;
  refId: string;
  tone: string;
  badgeLabel: string;
  title: string;
  detail: string;
  target: RelatedTarget | null;
}

const RESOLVED_ISSUE_STATUSES = new Set(["resolved", "closed", "done", "fixed", "waived"]);
const MET_ASSERTION_STATUSES = new Set(["pass", "passed", "met", "ok", "waived"]);
const FAILED_STATUSES = new Set(["fail", "failed", "error", "blocked", "timeout", "timed_out"]);

function severityWeight(severity: string): number {
  switch (severity.toLowerCase()) {
    case "critical":
    case "high":
      return 0;
    case "medium":
      return 100;
    case "low":
      return 200;
    default:
      return 150;
  }
}

function firstTarget(
  resolve: RelatedResolver,
  tokens: Array<string | null | undefined>,
): RelatedTarget | null {
  for (const token of tokens) {
    if (!token) continue;
    const target = resolve(token);
    if (target) return target;
  }
  return null;
}

/**
 * Collects the operator's "what needs me now" set — open blockers, unmet required
 * assertions, and stalled/failed runs — ranked most-urgent first. Each item carries a
 * navigation target (resolved via the related-id resolver) so the triage row can jump to
 * the owning record.
 */
export function buildTriage(payload: MissionControlPayload, resolve: RelatedResolver): TriageItem[] {
  const items: TriageItem[] = [];

  // 1. Blockers — open discovered issues, deduped by issue id.
  const seenIssues = new Set<string>();
  const issues = [
    ...payload.tasks.flatMap((task) => task.discoveredIssues || []),
    ...payload.chat.context.blockers,
  ];
  for (const issue of issues) {
    if (seenIssues.has(issue.issue_id)) continue;
    seenIssues.add(issue.issue_id);
    if (RESOLVED_ISSUE_STATUSES.has((issue.status || "").toLowerCase())) continue;
    items.push({
      key: `blocker:${issue.issue_id}`,
      category: "blocker",
      rank: severityWeight(issue.severity || "") + (issue.blocking ? 0 : 50),
      refId: issue.issue_id,
      tone: issue.severity || issue.status || "blocking",
      badgeLabel: issue.severity || issue.status || "blocker",
      title: issue.title,
      detail: [issue.blocking ? "Blocking" : null, issue.feature_task_id, issue.run_id]
        .filter(Boolean)
        .join(" · "),
      target: firstTarget(resolve, [issue.feature_task_id, issue.run_id, issue.issue_id]),
    });
  }

  // 2. Required assertions not yet met.
  for (const assertion of payload.validation) {
    if (!assertion.required) continue;
    const status = (assertion.status || "").toLowerCase();
    if (MET_ASSERTION_STATUSES.has(status)) continue;
    const failed = FAILED_STATUSES.has(status);
    items.push({
      key: `assertion:${assertion.id}`,
      category: "assertion",
      rank: 1000 + (failed ? 0 : 50),
      refId: assertion.id,
      tone: failed ? "failed" : assertion.status || "pending",
      badgeLabel: assertion.status || "unmet",
      title: assertion.statement,
      detail: ["Required", assertion.method, ...assertion.applicable_feature_task_ids]
        .filter(Boolean)
        .join(" · "),
      target: firstTarget(resolve, [assertion.id, ...assertion.applicable_feature_task_ids]),
    });
  }

  // 3. Runs needing attention.
  for (const run of payload.runs) {
    const status = (run.status || "").toLowerCase();
    const validator = (run.validator_status || "").toLowerCase();
    const behavior = (run.behavior_status || "").toLowerCase();
    let tone: string | null = null;
    let badgeLabel = "";
    let detail = "";
    let rank = 2000;
    if (FAILED_STATUSES.has(status)) {
      tone = "failed";
      badgeLabel = run.status;
      detail = "Run failed";
      rank = 2000;
    } else if (FAILED_STATUSES.has(validator)) {
      tone = "failed";
      badgeLabel = "validator fail";
      detail = "Validator failed";
      rank = 2010;
    } else if (behavior === "missing" || FAILED_STATUSES.has(behavior)) {
      tone = "missing";
      badgeLabel = `behavior ${behavior}`;
      detail = `Behavior evidence ${behavior}`;
      rank = 2020;
    } else if (validator === "not_run") {
      tone = "pending";
      badgeLabel = "validator pending";
      detail = "Validator not run";
      rank = 2060;
    } else {
      continue;
    }
    items.push({
      key: `run:${run.run_id}`,
      category: "run",
      rank,
      refId: run.run_id,
      tone,
      badgeLabel,
      title: run.issue_title || run.run_id,
      detail: [detail, run.feature_task_id].filter(Boolean).join(" · "),
      target: firstTarget(resolve, [run.run_id, run.feature_task_id]),
    });
  }

  return items.sort((a, b) => a.rank - b.rank);
}
