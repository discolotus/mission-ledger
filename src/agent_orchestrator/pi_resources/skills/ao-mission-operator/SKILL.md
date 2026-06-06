---
description: Operate agent-orchestrator mission intake, planning, approval, execution, repair, and status review from Pi chat.
---

# Agent Orchestrator Mission Operator

Use this skill when operating `agent-orchestrator` from Pi chat, especially for mission intake, planning, approval, execution, repair, or status review.

## Workflow

1. Confirm the repository root and orchestrator config path. Prefer `.orchestrator/orchestrator.yaml`.
2. Run `agent-orchestrator validate-config --config <config>` before trusting the setup.
3. For new work, start with mission intake: goal, context summary, constraints, non-goals, actionable acceptance criteria, validation evidence, and external side-effect boundaries.
4. Run a clarification pass before writing artifacts. Ask the human to confirm or correct assumptions and answer blocking questions about stack, persistence, background runtime, platform scope, notifications, packaging, validation evidence, and external side effects.
5. Persist intake as a structured `discussion.json` packet, then create or update mission artifacts with `agent-orchestrator plan-mission --discussion-file <discussion.json>`; do not run workers until the human approves the plan.
6. After approval, advance the mission with `agent-orchestrator run-mission`; by default it runs until completion or a stop condition. Use `--max-feature-runs N` only for an intentionally bounded slice, `--tui` to monitor live Mission Control in the same command, and `--dry-run` only to preview selection without executing.
7. Use `mission-summary`, `mission-control --snapshot`, `list-runs`, and `show-run` for status and evidence.

## Clarification pass

Ask concise grouped questions before artifact writing when an answer changes implementation shape:

- Stack/runtime: language, package manager, target OS versions, terminal framework, macOS companion technology.
- Timer lifecycle: foreground-only, background daemon/service, launch-on-login expectations, behavior when terminal exits.
- State and persistence: config location, state file/socket/service, multiple profiles, migration expectations.
- UX requirements: menu bar controls versus display-only, notifications, sounds, keyboard controls, error/help style.
- Validation: automated tests required, manual macOS checks accepted, evidence files/transcripts expected.
- Delivery boundaries: packaging, signing, notarization, PR creation, tracker publishing, merge policy.

Convert answered questions into constraints or assumptions. Keep unanswered blocking questions in `open_questions`; do not silently treat them as settled.

## Guardrails

- Do not mutate a dirty primary checkout for worker implementation. Workers must use orchestrator-managed isolated workspaces.
- Do not publish tracker updates, create PRs, merge, or land batches unless the human explicitly approves that side effect.
- Treat validator failures and discovered issues as mission state, not conversational loose ends.
- Prefer repair tasks for scoped defects over broad replanning unless the issue invalidates the mission structure.
- Prefer at least three scoped milestones for multi-feature work; each feature task should have narrow scope and linked validation assertions.
