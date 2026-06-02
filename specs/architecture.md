# Architecture Specification

## Purpose

`agent-orchestrator` coordinates coding agents across issue sources, isolated workspaces, evidence capture, validators, and merge queues while keeping host-side code responsible for safety-critical decisions.

## Source locations

- `src/agent_orchestrator/cli.py` — command entrypoint
- `src/agent_orchestrator/core/` — tracker-neutral shared models, local runner, evidence, and persistence
- `src/agent_orchestrator/core/mission/` — mission-domain code, including artifacts, state, runner, repair, validation, status, and reports
- `src/agent_orchestrator/core/issues/` — issue/discovered-finding domain code
- `src/agent_orchestrator/agents/` — agent command adapters
- `src/agent_orchestrator/issue_sources/` — GitHub, Linear, local file adapters
- `src/agent_orchestrator/publishers/` — evidence renderers and future remote publishers
- `src/agent_orchestrator/merge/` — merge queue and conflict handling
- `examples/` — dogfood target config
- `specs/` — behavioral subsystem specifications

## Source organization rules

- Prefer deep domain packages over flat `core/` module growth.
- Mission-domain code belongs under `src/agent_orchestrator/core/mission/`; do not add new flat modules such as `core/mission_runner.py`, `core/mission_repair.py`, or `core/missions.py`.
- When a subsystem needs multiple responsibilities, split by domain responsibility inside the package (`mission/runner.py`, `mission/repair.py`, `mission/artifacts.py`) rather than by global flat filenames.
- Compatibility shims should be avoided for new mission modules unless a public API migration explicitly requires them and includes a removal plan.

## Layering rules

1. Tracker adapters normalize external work into core models.
2. Agent adapters only construct/run bounded commands; they do not own orchestration policy.
3. Host-side core code owns validation, evidence, status, and landing decisions.
4. Merge code owns integration branches and conflict repair routing.
5. Specs and docs are durable product knowledge; transient run data belongs under workspace `_runs/` or `_missions/`.
6. Prompts and skills own mission strategy; host-side code owns bookkeeping, validation execution, state persistence, and proof gates.

## Core invariants

- The user's primary checkout must not be mutated by worker agents.
- Agents must not directly push, create PRs, close issues, or merge code unless an explicit future policy grants it for a narrow role.
- Local evidence is canonical even when publishers mirror it elsewhere.
- Tracker completion requires proof gates, not just an agent exit code.
- Merge decisions are host-owned.
- Feature decomposition, failure classification, repair strategy, and escalation policy should be prompt/skill-controlled whenever safe; deterministic code validates and records the result.

## Desired dependency direction

```text
issue_sources / publishers / agents / merge
        \        |        |        /
              core models
                  |
                 cli
```

The CLI composes components. Core models should not import GitHub, Linear, Claude, Codex, or OpenCode-specific modules.

## Failure behavior

- Missing credentials should fail before tracker mutation.
- Missing workspace or clone failures should produce a blocked run, not partial tracker completion.
- Validation failures should preserve evidence and avoid cleanup that destroys debugging context.
- Any side-effecting remote update should be proof-gated and idempotent where possible.

## Open questions

- Whether config should use YAML with PyYAML or TOML/JSON to keep dependencies minimal.
- Whether mission storage should primarily live in SQLite, filesystem manifests, or both.
