# Execution Plans

Execution plans are implementation playbooks. They are intentionally separate from `specs/`, which describe durable subsystem behavior, and from `docs/TECHNICAL_DEBT.md`, which tracks known gaps.

## Folders

- `active/` — the next selected implementation plan. Keep this folder small: normally zero or one plan at a time.
- `backlog/` — dated, ready-to-promote plans that are valuable but not the current implementation focus.
- `archive/` — completed or superseded plans. Archived plans should keep their original content and add a short status note near the top.

## Promotion rule

1. Start plans in `backlog/` unless they are the immediate next implementation target.
2. Move exactly one selected plan to `active/` when work starts.
3. Include the active execution plan in the same implementation PR as the feature work whenever practical. The plan should describe the intended slice, and the PR should update it with status/proof notes as the implementation lands.
4. Move completed plans from `active/` to `archive/` in the PR that finishes or supersedes them.
5. Keep `.gitkeep` files in empty folders so the structure survives in git.

## Realignment gate

Before promoting the next implementation plan, docs should be realigned in this order:

1. Reconfirm the specs as the source of truth for the mission-control direction.
2. Review all technical debt tickets against those specs and mark/archive anything no longer active.
3. Only then outline or promote execution plans to close the remaining active TD tickets.

This keeps implementation from chasing stale backlog order after the mission model changes.

## Current ordering

1. Active:
   - `active/2026-05-21-tracker-mirror-domain-model.md` — local mirror model and dry-run shape for Linear/GitHub mission representation.
   - `active/2026-05-21-tracker-mirror-domain-model-handoff.md` — worker handoff packets for the active implementation slice.
2. Backlog:
   - `backlog/2026-06-07-react-macos-mission-control.md` — Tauri/React macOS Mission Control mirror plan.
   - `backlog/2026-05-21-tracker-inbox-reconciliation.md` — tracker comments, drift, inbox persistence, and accepted reconciliation.
   - `backlog/2026-05-21-live-tracker-publication-and-enforcement.md` — live Linear/GitHub publication, idempotency, status enforcement, and PR traceability.
3. Archive: Harness debt closure/dogfood, Mission Control TUI hardening/refactor, agent timeout retries / uv validation, rigorous smoke tests, conversation-first mission intake, tracker integration/proof-gated publishing, merge queue landing/conflict repair, real artifact delivery adapters, observability/mission-control CLI, milestone runner/repair orchestration, mission planner/contract compiler, mission-state ledger/discovered-issue persistence, configuration/role-policy cleanup, validation contract/handoff foundation, validator repair loop, behavior QA lane, and behavior artifacts/user delivery remain completed historical plan files. Prompt bundle/provenance and gap-closure controls are completed code/docs slices without dedicated archived plan files.

Before promoting another plan, verify whether it is a new invariant gap or merely a production integration. Production integrations and harness-engineering items should get narrow specs/plans with explicit safety boundaries and proof commands.
