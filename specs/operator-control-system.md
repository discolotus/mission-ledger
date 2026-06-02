# Operator Control System Specification

## Purpose

Operator control gives humans the mission-control interaction layer: goal discussion, approval of milestones/feature tasks/validation contracts, plus visibility into active runs, missions, budgets, blockers, validation findings, and merge status.

## Current implementation status

Implemented for local harness supervision. The repo exposes read-only CLI status surfaces for run history (`list-runs`), one run plus artifacts (`show-run`), behavior artifact manifests (`show-artifacts`), mission summaries (`mission-summary`), mission listing (`list-missions`), changed-file conflict groups (`conflicts`), deterministic markdown snapshots (`operator-report`), prompt bundle status (`prompt-bundle-status`), harness variant comparisons (`harness-experiment`), advisory subtraction audits (`harness-audit`), and a Mission Control TUI/snapshot interface. Remaining work is production UX hardening such as hosted dashboards, live log tailing beyond the local TUI, and remote merge/tracker status integration.

## Mission-control interaction

Mission control is not just a dashboard. It is the primary human/orchestrator interface for new missions. A chat, TUI, CLI, web UI, GitHub surface, or Linear surface may all exist, but they must converge on the same local mission artifacts and approval gates.

Mission-control surfaces should let the human:

- discuss the overarching goal and constraints with the orchestrator;
- answer clarifying questions;
- inspect the proposed milestones, feature tasks, and validation contract before work starts;
- approve, edit, defer, or reject the plan;
- choose whether and where to mirror the structure to GitHub/Linear;
- watch status, evidence, blockers, and repair loops after execution begins.

## Run visibility

Operator control treats runs as the atomic status/evidence rows behind mission progress. Run-oriented views should make the relationship explicit: each displayed run should show its role, status, active harness policy profile, source issue, mission/milestone/feature refs when present, validation status, behavior status, evidence path, run directory, and changed-file count.

Mission-oriented views should aggregate those same run records rather than inventing a separate status vocabulary. A mission summary answers how runs advanced or blocked the mission; `show-run` answers what happened in one execution attempt; `conflicts` answers which passed runs touched the same files; `operator-report` stitches those views into a human-review snapshot.

## CLI status commands

Initial commands include:

- `list-runs --runs-db <path> [--status <status>] [--json]`
- `show-run --run-id <id> --runs-db <path> [--json]`
- `show-artifacts --run-dir <path>` or `--run-id <id> --runs-db <path>`
- `mission-summary --mission-id <id> --mission-root <path> [--json]`
- `conflicts --runs-db <path> [--json]`
- `operator-report --runs-db <path> [--output <path>]`
- `harness-experiment --variant <name=config> --variant <name=config> --issue-id <id> --task-file <path> --output-dir <path> [--runs-db <path>]`
- `harness-audit --runs-db <path> [--limit <n>] [--output <path>] [--json]`

Future commands may add `tail-run`, budget inspection, and deeper prompt provenance details.


## Behavioral requirements

- Status commands must be read-only.
- Output should support human markdown and JSON modes.
- Active/failed/blocked states should be obvious.
- Token/budget counters should be shown when available.
- Mission control should show the active prompt bundle id/version/checksum, role-to-prompt mapping, and prompt line-budget status.
- Mission control should distinguish canonical local mission state from external tracker mirrors/imports.
- Operators should be able to inspect which prompt/skill controlled a plan, repair task, escalation, or course correction.
- Harness experiments should keep raw run artifacts intact and link summaries back to each run directory.
- Subtraction audits are advisory only; they report low-signal harness settings and never rewrite repository config.

## Production UI

A hosted dashboard may later show mission progress, current worker, validator findings, prompt bundle provenance, and retry queue. It should consume the same persisted state used by CLI commands and the local Mission Control TUI. Chat remains the most stable default entrypoint; richer UIs should enhance, not replace, the local mission-state model.
