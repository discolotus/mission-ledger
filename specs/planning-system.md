# Planning System Specification

## Purpose

The planning system turns a human/orchestrator mission discussion or explicit imported goal into an approved implementation plan, feature decomposition, milestones, and a validation contract before any worker changes code.

## Current implementation status

Implemented for deterministic local planning. `plan-mission --goal-file`, `--discussion-file`, `--github-issue`, and `--linear-issue` can dry-run or write draft mission artifacts, feature task files, discussion packets, and validation contracts under `_missions/<mission_id>/`; `approve-mission-plan` records explicit approval. Tracker issues are adapted into mission discussion drafts rather than becoming canonical mission state. Agent planner mode remains future work and is tracked by [TD-026](../docs/TECHNICAL_DEBT.md#td-026-agent-planner-mode-with-bounded-approval-gates).

## Inputs

- Mission discussion packet from chat/TUI/CLI mission control.
- Explicitly imported local task file, GitHub issue, Linear issue, or future tracker adapter item.
- Repository specs from `specs/`.
- Relevant project docs such as `AGENTS.md`, `README.md`, and configured reference files.
- Operator constraints: budget, agent roles, max repair attempts, merge policy.
- Human input gathered during goal discussion with the orchestrator: clarifications, examples, non-goals, risk tolerance, preferred acceptance criteria, tracker publication intent, and explicit tradeoffs.
- Prompt orchestration input: active prompt bundle id/version, decomposition policy, failure/escalation policy, and per-mission skills.

## Outputs

- `plan.md` — human-readable plan.
- `validation_contract.json` — machine-readable assertions.
- `feature-tasks.json` — ordered worker tasks.
- `milestones.json` — milestone grouping and validation boundaries.
- `discovered-issues.json` — initially empty issue ledger used once workers/validators find defects, risks, or follow-ups.
- prompt provenance metadata — prompt bundle id/version/checksums and line-budget report for the planning prompts used.

## Behavioral requirements

- Planning must happen before implementation.
- Conversation-authored mission discussion packets are the primary input for new missions; tracker issues are optional context or explicit imports.
- The orchestrator/planner role owns generation of the validation contract.
- Human-provided acceptance criteria are inputs to planning, not the contract itself, until the orchestrator normalizes them into assertions with ids, scope, validation methods, and required/optional status.
- The planner must distinguish requirements, assumptions, non-goals, and open questions.
- The planner must avoid broad vague tasks; each feature task should be independently runnable.
- The planner must assign validation assertions to feature tasks.
- The planner must emit stable ids for missions, milestones, feature tasks, and validation assertions so later worker/validator findings can link back to them.
- The planner should use prompt-controlled decomposition policy rather than hard-coded feature-splitting branches. Host code may reject invalid or unsafe plans.
- Planning evidence must record which prompt bundle controlled decomposition and validation-contract generation.
- Non-interactive runs require an explicit `--approve-plan` or equivalent pre-approval gate.
- After approval, the planner/orchestrator may mirror milestones, feature tasks, and validation assertions to trackers, but local mission artifacts remain canonical.

## Failure behavior

- Ambiguous goals or thin imported tracker issues should produce a `needs_clarification` plan state unless non-interactive defaults are configured.
- Missing acceptance criteria should generate draft criteria and mark them as assumptions.
- A plan with zero validation assertions is invalid.
