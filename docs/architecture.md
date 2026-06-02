# Architecture

`agent-orchestrator` is split into narrow adapters around a small core.

## Components

- `core.models` — tracker-neutral issues, run configs, run results, artifacts.
- `core.local_runner` — isolated workspace runner; one agent command per run.
- `core.run_store` — SQLite persistence for issues, runs, artifacts, and changed-file indexes.
- `core.evidence` — durable evidence packet generation.
- `agents.*` — command adapters for Claude Code, OpenCode, Codex, noop.
- `issue_sources.*` — local task files, Linear GraphQL, GitHub Issues.
- `publishers.*` — tracker/comment/notification renderers and future API publishers.
- `merge.*` — conflict indexes and integration-branch merge queue primitives.

## Packages

- `agent_orchestrator` — orchestration harness, adapters, stores, validators, and CLI entrypoint.
- `agent_orchestrator_tui` — Textual terminal operator interfaces built on harness read models.

Interfaces should consume public harness models/stores instead of owning mission execution. New surfaces
such as a native mobile app should live outside the harness package and share the same mission state,
artifact manifests, and run logs.

## Control-plane rule

Issue trackers are adapters. The core should not care whether work came from Linear, GitHub Issues, local task files, or a future Kanban board.

## Agent rule

Agents implement inside isolated workspaces. Host-side code owns validation, evidence, tracker updates, PR creation, and merge decisions.

## Artifact rule

Local artifacts are canonical. Publishers can attach, link, or upload them elsewhere, but evidence is first written under `_runs/<run_id>/`.
