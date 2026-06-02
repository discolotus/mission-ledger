# Prompt Orchestration System Specification

## Purpose

Prompt orchestration keeps mission strategy model-improvable instead of burying it inside hard-coded Python state machines. The system should use deterministic host code for bookkeeping, validation execution, evidence persistence, proof gates, and safety boundaries, while using versioned prompts/skills to control how agents decompose features, handle failures, generate repair strategy, and decide when to escalate.

This spec is directly motivated by the Factory Droid talk's "bitter lesson" section:

- **14:35** — concern that the next model release can make brittle multi-agent architecture obsolete;
- **14:50-15:03** — missions are designed to get better with model improvements by keeping orchestration logic in prompts and skills rather than hard-coded state machines;
- **15:04-15:16** — feature decomposition and failure handling live in roughly **700 lines of text**, where small text changes can alter execution strategy;
- **15:17-15:24** — worker behavior is driven by orchestrator-defined per-mission skills;
- **15:24-15:37** — deterministic code stays thin and focused on bookkeeping such as validation and blocking progress when handoff issues remain unresolved.

## Current implementation status

Implemented as a first-class prompt/provenance subsystem for the current roadmap. The repo now has a versioned `prompts/mission/` bundle, required role-specific prompt files, checksum and line-budget reporting, prompt provenance in mission planning artifacts, worker prompts, validator prompts, run/evidence output, and `prompt-bundle-status` for operator inspection. Deterministic code remains responsible for persistence, proof gates, validation execution, and safety boundaries; strategy text remains reviewable and replaceable.

## Design principle

The mission system should become more useful as models improve:

- prompts and skills define agent strategy;
- host code enforces safety, persistence, and proof gates;
- model/provider choices remain role-specific and replaceable;
- prompts are versioned and reviewable like code;
- prompt changes can improve behavior without rewriting orchestration code.

The target is **thin deterministic code plus strong textual control surfaces**, not a sprawling hard-coded mission state machine.

## Prompt bundle

A mission should resolve a prompt bundle before planning or execution. The bundle should include:

```text
prompts/mission/
  README.md
  orchestrator.md
  decomposition.md
  validation-contract.md
  worker-procedure.md
  handoff-procedure.md
  validator-scrutiny.md
  validator-behavior.md
  repair-strategy.md
  escalation-policy.md
  mission-control-summary.md
```

The exact file layout may vary, but the bundle must expose separate text surfaces for:

- orchestrator goal discussion and ambiguity resolution;
- feature/milestone decomposition;
- validation contract generation;
- worker procedure and per-mission skills;
- structured handoff requirements;
- scrutiny validation behavior;
- behavior/user-testing validation behavior;
- failure classification;
- repair task generation;
- escalation and human review policy;
- mission control/status summary generation.

## 700-line target

The core mission strategy prompt bundle should target **700 lines or fewer** of human-authored orchestration text.

Counting rules:

- Count files that control strategy: orchestrator, decomposition, validation contract generation, worker procedure, validator behavior, repair strategy, escalation policy, and mission-control summaries.
- Exclude machine schemas, generated examples, long code snippets, external specs, and per-repo reference docs from the 700-line target.
- Count non-empty, non-comment lines when reporting the budget.
- A bundle may exceed 700 lines temporarily, but evidence should warn when it does and the plan should explain why.

The point is not a magic number. The point is that mission behavior should remain reviewable. If it takes thousands of prompt lines to understand why the mission decomposes or escalates the way it does, the interface has failed.

## Prompt-controlled behavior

The following behavior should be primarily controlled by prompts/skills, not hard-coded branching:

### Feature decomposition

Prompts should define how the orchestrator:

- asks strategic clarification questions;
- distinguishes requirements, assumptions, non-goals, and risks;
- splits work into milestones and feature tasks;
- decides whether a feature is too broad;
- assigns validation assertions to features;
- marks dependencies and read-only parallelizable research;
- chooses when to produce follow-up features instead of patching an existing task.

### Failure handling

Prompts should define how agents classify and explain failures:

- implementation defect;
- missing requirement;
- scope drift;
- flaky test/infrastructure issue;
- behavior QA failure;
- merge conflict;
- insufficient evidence;
- malformed handoff or validator output;
- blocked by external/human input.

Host code should still own durable status transitions and proof gates. Agents classify; host code records, validates, and blocks.

### Repair and follow-up strategy

Prompts should define when to:

- generate a narrow repair task;
- create a new feature task;
- rescope a milestone;
- defer a non-blocking issue;
- ask the human to waive or clarify;
- stop after repair caps are reached.

### Escalation policy

Prompts should define human escalation recommendations, including:

- when ambiguity is too high to proceed;
- when validator findings conflict;
- when repair loops repeat;
- when cost/budget burn exceeds thresholds;
- when required evidence is unavailable;
- when a safety/security policy might be implicated.

Host code should enforce configured hard caps and safety stops regardless of prompt output.

## Interface requirements

A standard chat transcript is not enough for multi-day mission supervision. Prompt-controlled orchestration needs an operator interface that makes text control surfaces visible and editable.

The mission control interface, CLI first and UI later, should show:

- active prompt bundle id/version/checksum;
- role-to-prompt mapping;
- line-budget report against the 700-line target;
- current decomposition strategy summary;
- current failure/escalation policy summary;
- which prompt/skill produced the current plan, repair task, or escalation;
- changed prompt bundle version between mission runs;
- active worker/validator status, budget burn, handoff summary, discovered issues, and planned course corrections.

Operators should be able to inspect the prompts that caused a decision without digging through raw run logs.

## Prompt provenance

Every generated mission plan, worker task, validator packet, repair task, and mission summary should record:

- prompt bundle id;
- prompt bundle version or git commit when available;
- checksums for prompt files used;
- role name and model/provider used;
- source specs/reference docs included;
- line-budget count;
- whether the prompt bundle exceeded the target budget.

Evidence should include a compact prompt provenance section so reviewers know which textual policy controlled the run.

## Deterministic host responsibilities

The following should remain host-owned deterministic code:

- loading and validating prompt bundles;
- counting lines and checksums;
- resolving role-to-prompt mappings;
- writing mission state and lifecycle events;
- running validation commands;
- collecting behavior artifacts;
- validating handoff and validator JSON;
- normalizing discovered issues;
- enforcing repair caps, proof gates, and safety stops;
- preventing tracker completion/merge when blockers remain.

Prompts may recommend state transitions. Host code decides whether the recommendation is valid.

## Failure behavior

- Missing prompt bundle fails before mission planning unless an explicit safe default bundle is configured.
- Unknown prompt bundle version is recorded as a warning and blocks non-interactive execution unless allowed by config.
- Prompt bundle over the 700-line target emits a warning in evidence and mission control.
- Prompt output that requests an illegal transition is rejected and becomes a discovered issue or blocked state.
- Prompt bundle changes during a mission require an event in `timeline.md` and a visible mission status note.
