# Mission Intake System Specification

## Purpose

Mission intake is the conversation-first layer where a human and the orchestrator turn an ambiguous goal into an approved mission draft. It is the stable primary entrypoint for mission work. GitHub, Linear, local files, a TUI, or other UIs may participate, but they should project or supplement the mission unless an explicit import flow is chosen.

## Current implementation status

Implemented for the conversation-first/draft planning boundary. `plan-mission --discussion-file` accepts a compact `MissionDiscussionPacket`, plans deterministically from that packet, and writes `discussion.json` / `discussion.md` beside canonical mission artifacts. Goal-file planning remains supported. `publish-mission-trackers` can build dry-run GitHub/Linear/local/noop mirror records for approved missions and optionally persist pending mirror records back into `mission.json`. Explicit tracker import is now a secondary adaptation path: GitHub/Linear issues become `MissionDiscussionPacket` drafts with `github_import` / `linear_import` provenance, and thin imports enter `needs_clarification` without approving or running workers. Real tracker mutation remains a later tracker-integration hardening concern, not the source of truth for mission intake.

## Source-of-truth rule

Canonical mission structure lives in local mission artifacts under `_missions/<mission_id>/` and/or a local durable database that mirrors those artifacts. External tools are projections by default:

- chat/discussion with the orchestrator captures intent and unresolved ambiguity;
- local mission files store the approved structure;
- GitHub/Linear issues mirror milestones, feature tasks, validation assertions, status, and evidence when configured;
- TUI/web/CLI surfaces read and mutate mission state through host-owned APIs;
- tracker-originated mission creation is an explicit import/adaptation path, not the default.

## Intake flow

1. Human states an overarching goal in a chat, TUI, CLI, or other mission-control surface.
2. Orchestrator asks clarifying questions when the goal lacks scope, examples, constraints, non-goals, acceptance criteria, or risk tolerance.
3. Orchestrator summarizes the agreed intent into a compact goal packet.
4. Planner proposes milestones, feature tasks, and validation contract assertions.
5. Human approves, edits, defers, or rejects the plan.
6. Host code persists the approved mission artifacts locally.
7. If configured, host code mirrors the approved structure to GitHub/Linear and records external references on the mission records.
8. Worker/validator/repair/merge execution begins only after the approval gate, unless an explicit non-interactive policy is configured.

## Mission discussion packet

A mission discussion packet should contain:

- `mission_goal`;
- `user_context_summary`;
- constraints and non-goals;
- acceptance criteria candidates;
- examples/counterexamples;
- risk tolerance and budget hints;
- open questions;
- assumptions;
- desired tracker publication behavior;
- provenance of the interaction surface, e.g. chat, TUI, CLI, GitHub import, Linear import.

Raw chat transcripts may be stored as optional evidence, but workers should normally receive the compact packet, not the whole conversation.

## Tracker mirror behavior

When a mission is approved, tracker publishing should be a mirror operation:

- create/update a parent mission epic/project when the target supports it;
- create/update milestone or feature-task issues;
- include validation assertion ids and evidence expectations in issue bodies;
- write external ids/URLs back into mission records;
- never treat a tracker edit as canonical until reconciled through host-owned mission state;
- preserve local mission files as the portable source of truth.

## Tracker import behavior

A tracker issue may be imported into a mission only through an explicit import/adaptation flow. Imported tracker content should be treated as a draft goal packet. If it lacks mission-level context, the mission enters `needs_clarification` rather than silently decomposing a thin ticket into a milestone plan.

## Behavioral requirements

- Chat/discussion with the orchestrator is the most stable default entrypoint for new missions.
- The mission planner must distinguish user intent from tracker formatting artifacts.
- External tracker references must be attached to mission/milestone/feature records after publication or import.
- Tracker mirrors must be idempotent: rerunning publication updates existing external items when possible.
- Mission control surfaces may vary, but they all operate on the same local mission state.
- The approval step must show the milestone/feature-task/validation-contract structure before workers run.

## Failure behavior

- If discussion context is ambiguous, create a `needs_clarification` draft and do not run workers.
- If tracker publication fails, preserve the approved local mission and mark mirror status failed/pending; do not invalidate the mission.
- If a tracker is edited externally, record drift and require reconciliation before treating the edit as mission state.
