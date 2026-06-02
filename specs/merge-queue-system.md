# Merge Queue System Specification

## Purpose

The merge queue applies passed candidate runs to an integration branch under host-side control. Agents produce candidate patches; the orchestrator decides what lands.

## Current implementation status

Implemented for local integration-branch landing. Changed-file conflict detection exists. The queue can create/reset an integration branch from a base branch, prepare a clean integration clone/workspace, apply one passed run patch through `land-run`, run validation after the candidate, roll back validation failures, persist `_runs/<run_id>/merge/attempt.json`, capture validation stdout/stderr, and generate conflict packets plus scoped repair-task markdown. `land-batch` selects eligible passed runs, skips changed-file conflict groups unless explicitly allowed, applies candidates serially, validates after each candidate, and writes a queue index under the integration root. Remaining production hardening is automatic repair dispatch and protected-branch push/PR/merge policy, tracked by [TD-027](../docs/TECHNICAL_DEBT.md#td-027-orchestrator-agent-issue-review-execution) and [TD-028](../docs/TECHNICAL_DEBT.md#td-028-protected-branch-push-and-merge-policy).

## Behavioral requirements

- Merge starts from fresh configured base.
- Candidate runs are applied one at a time unless a low-risk batch policy is explicitly configured.
- Validation runs after each candidate or batch.
- Conflicts produce repair packets.
- Failed validation rolls back the candidate and records outcome.
- Direct merge to `main` is disabled by default.

## Conflict prediction

Use changed-file index to identify overlap. High-risk files include:

- lockfiles;
- project config;
- agent instructions;
- workflow files;
- migrations/schema snapshots;
- shared interfaces.

## Merge attempt outcomes

- `landed`
- `conflicted`
- `validation_failed`
- `needs_agent_repair`
- `human_review`
- `skipped`

## Failure behavior

- Never discard conflict context.
- Do not let a failed merge attempt poison the integration branch for later candidates.
- Stop after repair cap and require human review.
