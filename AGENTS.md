# Agent Orchestrator Guide

This file is the map, not the manual. Keep durable detail in `docs/`.

## Purpose

`agent-orchestrator` coordinates coding agents across issue trackers, isolated workspaces, evidence capture, and merge queues.

## Start here

1. `docs/architecture.md` — package layout and component responsibilities.
2. `docs/issue-lifecycle.md` — issue states from intake to done.
3. `docs/evidence-model.md` — artifact manifest and publisher contract.
4. `docs/merge-queue.md` — integration branch and conflict handling.
5. `docs/codex-local-environment.md` — Codex App setup/cleanup scripts and actions.
6. `examples/sample-project/orchestrator.yaml` — sample target config.

## Work rules

- Keep tracker adapters thin; normalize issues into core models.
- Keep agent adapters thin; they run one bounded command in one workspace.
- Host-side code owns validation, publishing, and merging.
- Agents may repair conflicts, but the merge queue owns merge decisions.
- Never store Linear/GitHub/Telegram tokens in repo config.
- Do not touch a user's dirty primary checkout; use isolated workspaces/integration clones.

## Validation

```bash
uv run pytest -q
uv run python -m compileall -q src tests
```
