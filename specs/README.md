# Agent Orchestrator Specifications

Design specifications for `agent-orchestrator`.

This folder follows the same broad philosophy as Geoffrey Huntley's [`ghuntley/loom/specs`](https://github.com/ghuntley/loom/tree/trunk/specs): keep subsystem specifications in a top-level `specs/` folder, maintain an index that maps **spec → code → purpose**, and let specs describe durable behavior and boundaries rather than transient implementation chores.

Execution plans live separately under `docs/exec-plans/`. Technical debt lives in `docs/TECHNICAL_DEBT.md`.

## Core terminology

### Run

A **run** is one durable, host-owned execution attempt for a single orchestration role. A run has a stable `run_id`, a role such as `worker`, `validator`, `behavior_validator`, `repair`, or `merge`, an execution boundary, status, canonical local artifacts, and links back to the mission context that caused it.

Runs are the atomic evidence-producing events in the system. They are **not** missions, milestones, feature tasks, validation assertions, discovered issues, or merge attempts, but they connect all of those concepts:

- a mission contains many runs across planning, worker, validator, repair, behavior, and merge boundaries;
- a milestone references the runs that implemented, validated, repaired, or attempted to land its feature tasks;
- a feature task references its latest worker run, validator run, behavior artifacts, and repair runs;
- validation assertions are checked by host validation, behavior validation, and validator runs;
- handoffs, behavior artifacts, logs, diffs, status files, and `run.json` belong to a run evidence packet;
- discovered issues are normalized from run outputs before mission state advances;
- merge tooling consumes passed candidate runs and records merge-attempt outcomes against them.

In the current implementation, `RunStore` persists completed local worker-style runs and exposes read-only query surfaces. Validator, behavior, repair, and merge outputs are also represented in run artifacts, while the term remains broad enough to cover future first-class rows for each role without inventing parallel lifecycle concepts.

## Specification index

### Core orchestration

| Spec | Code | Purpose |
|---|---|---|
| [`architecture.md`](architecture.md) | `src/agent_orchestrator/` | Layering, package boundaries, and control-plane rules |
| [`mission-system.md`](mission-system.md) | `core/mission/` | Multi-run goal, feature, milestone, and repair-loop model |
| [`mission-intake-system.md`](mission-intake-system.md) | `core/mission/`, `cli.py`, `agent_orchestrator_tui/` | Conversation-first mission entrypoint and tracker mirror/import boundaries |
| [`planning-system.md`](planning-system.md) | `core/planning.py`, `core/mission/artifacts.py` | Goal intake, plan generation, approval, and validation-contract creation |
| [`prompt-orchestration-system.md`](prompt-orchestration-system.md) | `core/prompt_bundle.py`, `prompts/mission/` | Versioned prompt/skill control surfaces for decomposition, failure handling, and escalation |
| [`mission-state-system.md`](mission-state-system.md) | `_missions/`, `core/mission/state.py` | Durable shared state and broadcast summaries for long-running work |
| [`discovered-issue-system.md`](discovered-issue-system.md) | `core/issues/discovered.py`, `core/discovered_issues.py` | Durable ledger for worker/validator/behavior/merge findings and repair follow-up |

### Worker, validation, and evidence

| Spec | Code | Purpose |
|---|---|---|
| [`worker-runner-system.md`](worker-runner-system.md) | `core/local_runner.py`, `agents/adapters.py` | Isolated workspace worker execution |
| [`validation-contract-system.md`](validation-contract-system.md) | `core/models.py`, `core/validation_contracts.py`, `core/mission/validation.py` | Acceptance criteria and pre-implementation correctness assertions |
| [`validator-system.md`](validator-system.md) | `core/validator.py`, `core/validator_prompt.py`, `core/mission/validation.py` | Fresh-context scrutiny and behavior validators |
| [`behavior-validation-system.md`](behavior-validation-system.md) | `core/behavior.py`, `core/artifact_capture.py`, config hooks | App-level QA checks that produce behavior evidence |
| [`behavior-artifact-system.md`](behavior-artifact-system.md) | `core/artifact_capture.py`, `publishers/artifact_delivery.py`, publisher hooks | First-class screenshots, videos, traces, previews, and user delivery |
| [`evidence-and-handoff-system.md`](evidence-and-handoff-system.md) | `core/evidence.py`, `core/handoff.py` | Evidence packets and structured worker handoffs |

### Integrations and operations

| Spec | Code | Purpose |
|---|---|---|
| [`tracker-integration-system.md`](tracker-integration-system.md) | `issue_sources/`, `publishers/` | GitHub/Linear/local issue intake and proof-gated tracker mutation |
| [`merge-queue-system.md`](merge-queue-system.md) | `merge/queue.py` | Integration branches, conflict detection, and host-owned landing |
| [`configuration-system.md`](configuration-system.md) | `core/config.py`, `examples/*` | Repo config loading, security policy, and role-specific commands |
| [`agent-role-system.md`](agent-role-system.md) | `agents/adapters.py`, `core/config.py` | Planner/worker/validator/repair role separation |
| [`operator-control-system.md`](operator-control-system.md) | `cli.py`, `agent_orchestrator_tui/`, `core/operator/report.py` | Status commands, budget visibility, and mission control surface |

## Spec writing rules

- Specs define externally observable behavior, invariants, and failure handling.
- Specs may name expected modules, but they should not become step-by-step implementation plans.
- Specs should prefer behavioral outcomes over implementation trivia.
- Every major subsystem should have one spec and at least one test file once implemented.
- When behavior changes, update the spec in the same PR as the code.
