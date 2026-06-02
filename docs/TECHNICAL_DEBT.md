# Technical Debt: Mission-Oriented Orchestrator Gap Closure

Updated: 2026-05-18
Reference notes:
- private design notes
- external harness-design research notes

## Current baseline

The repository now implements the North Star mission-control spine at the local harness level:

1. human/orchestrator discussion packets are canonical mission input;
2. plans produce milestones, feature tasks, and pre-implementation validation contracts;
3. missions require explicit approval before worker execution;
4. worker runs execute serially from clean workspaces by default;
5. workers receive validation contracts, prompt provenance, guardrails, and required handoff instructions;
6. validators run from independent context and write structured assertion-level verdicts;
7. behavior checks capture logs and declared artifacts, including media/traces when configured, into canonical manifests and expose delivery records;
8. handoff/validator/behavior findings normalize into durable discovered issues; merge conflicts are captured as merge attempts/conflict packets with a normalizer available for ledger integration;
9. repair state, repair task packets, and post-repair validation are persisted;
10. host-owned proof gates decide tracker lifecycle and merge progression;
11. GitHub, Linear, Telegram, and CLI surfaces are projections/control surfaces, not canonical mission state;
12. strategy text lives in a versioned prompt bundle with checksums, role mapping, line-budget reporting, and provenance in plans, worker/validator prompts, run/evidence output, and the operator `prompt-bundle-status` surface.

The remaining work is production hardening, not a missing North Star subsystem: live dashboard/TUI, richer hosted artifact storage, live tracker mirror mutation/idempotency, long-running polling daemons, deeper browser/computer-use provider integrations, and real-agent resilience around interrupted agent calls such as max-turn exits. Older draft PRs for a mission-control TUI and interactive behavior QA were closed as deferred queue work; reintroduce those ideas as fresh, narrow production-hardening plans against the current mission spine.

## Gap index

- [TD-001 — Mission-level planner and orchestrator](#td-001-mission-level-planner-and-orchestrator)
- [TD-002 — Validation contracts](#td-002-validation-contracts)
- [TD-003 — Independent validators](#td-003-independent-validators)
- [TD-004 — Structured handoffs](#td-004-structured-handoffs)
- [TD-005 — Milestone repair loop](#td-005-milestone-repair-loop)
- [TD-006 — Shared mission state and broadcast](#td-006-shared-mission-state-and-broadcast)
- [TD-007 — Negotiation and merge queue](#td-007-negotiation-and-merge-queue)
- [TD-008 — Behavior/user-testing QA](#td-008-behavioruser-testing-qa)
- [TD-009 — Model-role specialization](#td-009-model-role-specialization)
- [TD-010 — Mission control/status surfaces](#td-010-mission-controlstatus-surfaces)
- [TD-011 — Repository config](#td-011-repository-config)
- [TD-012 — Tracker projections](#td-012-tracker-projections)
- [TD-013 — Batch landing](#td-013-batch-landing)
- [TD-014 — Behavior artifact delivery](#td-014-behavior-artifact-delivery)
- [TD-015 — Prompt/skill-controlled strategy](#td-015-promptskill-controlled-strategy)
- [TD-016 — Conversation-first intake](#td-016-conversation-first-intake)
- [TD-017 — Harness variant experimentation and ablation](#td-017-harness-variant-experimentation-and-ablation)
- [TD-018 — Command-template linting for prompt-tokenization hazards](#td-018-command-template-linting-for-prompt-tokenization-hazards)
- [TD-019 — Runner seam depth and lifecycle locality](#td-019-runner-seam-depth-and-lifecycle-locality)
- [TD-020 — Validation policy profiles and subtraction audits](#td-020-validation-policy-profiles-and-subtraction-audits)
- [TD-021 — Roadmap and spec status realignment](#td-021-roadmap-and-spec-status-realignment)
- [TD-022 — Live tracker mirror mutation and idempotency](#td-022-live-tracker-mirror-mutation-and-idempotency)
- [TD-023 — Long-running polling and mission scheduling](#td-023-long-running-polling-and-mission-scheduling)
- [TD-024 — Hosted behavior artifact storage and retention](#td-024-hosted-behavior-artifact-storage-and-retention)
- [TD-025 — First-class browser/computer-use behavior providers](#td-025-first-class-browsercomputer-use-behavior-providers)
- [TD-026 — Agent planner mode with bounded approval gates](#td-026-agent-planner-mode-with-bounded-approval-gates)
- [TD-027 — Orchestrator-agent issue-review execution](#td-027-orchestrator-agent-issue-review-execution)
- [TD-028 — Protected-branch push and merge policy](#td-028-protected-branch-push-and-merge-policy)

---

## TD-001 — Mission-level planner and orchestrator

**Status:** closed for current roadmap
**Proof:** `plan-mission`, `approve-mission-plan`, `run-mission`, `mission-summary`, `list-missions`; tests under `tests/test_mission_intake.py`, `tests/test_run_mission_cli.py`, `tests/test_smoke_mission_lifecycle_cli.py`, `tests/test_gap_closure_controls.py`.

The system can start from a discussion packet, persist canonical mission artifacts, require approval, and advance approved missions serially. Agent-authored planning can be layered later, but deterministic planning is now bounded by prompt provenance and canonical artifacts rather than tracker-first automation.

## TD-002 — Validation contracts

**Status:** closed for current roadmap
**Proof:** validation assertions are planned before execution, embedded in worker/validator prompts, parsed into validator verdicts, rendered in evidence, and now written back into `validation_contract.json` with latest assertion status/evidence after milestone aggregation.

Relevant files: `src/agent_orchestrator/core/validation_contracts.py`, `src/agent_orchestrator/core/mission/validation.py`, `src/agent_orchestrator/core/validator_prompt.py`.

## TD-003 — Independent validators

**Status:** closed for current roadmap
**Proof:** `run-local`/`run-mission` support independent validator roles; validator prompts are persisted under `_runs/<run_id>/validator/TASK.md`; `validate-run` can revalidate an existing worker run from a fresh validator context.

Production hardening: make validator-required policy universal per repo/team once real deployments choose their default risk posture.

## TD-004 — Structured handoffs

**Status:** closed for current roadmap
**Proof:** worker prompts require `handoff.json`; host validates and persists it; findings normalize into discovered issues; `validation.require_handoff` and `run-local --strict-handoff` can hard-fail missing/invalid handoffs.

## TD-005 — Milestone repair loop

**Status:** closed for current roadmap
**Proof:** milestone statuses are legal-state controlled; validator/behavior/handoff findings become discovered issues; repair state and repair task markdown are persisted; bounded repair attempts run through validator recheck; mission progression stops on unresolved repair blockers.

Production hardening: live orchestrator-agent repair scheduling can replace deterministic packet generation later without changing canonical ledgers.

## TD-006 — Shared mission state and broadcast

**Status:** closed for current roadmap
**Proof:** `_missions/<mission_id>/mission_state.json`, `timeline.md`, lifecycle/status reports, feature/milestone run refs, discovered issues, repair state, prompt provenance, and regenerated `status.md` provide the durable broadcast surface for later workers and operators.

## TD-007 — Negotiation and merge queue

**Status:** closed for current roadmap
**Proof:** changed-file conflict detection, `merge-status`, one-run `land-run`, conflict packets, repair task generation, and now `land-batch` serial candidate landing with queue indexing exist.

Production hardening: protected-branch push policies and automatic conflict-repair dispatch are deployment policies; the host-owned merge path already prevents agents from direct-merging.

## TD-008 — Behavior/user-testing QA

**Status:** closed for current roadmap
**Proof:** behavior checks are first-class config/CLI inputs, execute after worker validation, capture artifacts into typed manifests, feed validator prompts, and can deliver artifacts through adapter boundaries.

Production hardening: richer browser/computer-use providers can plug into the existing behavior-check/artifact manifest lane. The current system supports Playwright/browser smoke tests as configured commands that produce screenshots, videos, traces, and reports.

## TD-009 — Model-role specialization

**Status:** closed
**Proof:** config resolves worker, validator, repair, planner, behavior, and merge-reviewer roles; run artifacts record effective role/config/provenance.

## TD-010 — Mission control/status surfaces

**Status:** closed for current roadmap
**Proof:** `list-runs`, `show-run`, `show-artifacts`, `deliver-artifacts`, `mission-summary`, `list-missions`, `conflicts`, `merge-status`, `operator-report`, `validate-config`, and `prompt-bundle-status` provide read-only supervision surfaces.

Production hardening: live log tailing and a web/TUI dashboard remain optional UX layers.

## TD-011 — Repository config

**Status:** closed for North Star; production-hardening retry slice implemented
**Proof:** config validates repo paths, security policy, roles, validation, behavior, repair, prompt bundle, and artifact delivery; local and mission flows consume it and record effective summaries.

**Production hardening:** dogfood showed real Claude Code workers can stop at max turns before producing a valid handoff. Bounded worker-interruption retries and `uv run`-preferred validation examples were implemented by `docs/exec-plans/archive/2026-05-17-agent-timeout-retries-and-uv-validation.md`.

## TD-012 — Tracker projections

**Status:** closed for current roadmap
**Proof:** GitHub/Linear/local issue sources are supported, proof gates block unsafe lifecycle changes, tracker imports become draft mission discussions, and approved missions can produce explicit tracker mirror records.

Production hardening: live idempotent issue creation/update can be added behind explicit mutation flags; trackers remain projections, not canonical state.

## TD-013 — Batch landing

**Status:** closed for current roadmap
**Proof:** `land-batch` selects eligible passed runs, skips changed-file conflict groups unless explicitly allowed, applies candidates serially through `land_integration_branch`, validates after each candidate, persists per-run attempts, and writes a queue index under the integration root.

## TD-014 — Behavior artifact delivery

**Status:** closed for current roadmap
**Proof:** behavior artifacts are normalized with kind/media/checksum/size/capture status, preserved locally, referenced in evidence/validator prompts, and delivered through fake/Telegram publisher boundaries with retry/status commands.

Production hardening: hosted URL storage, thumbnails, retention windows, platform-specific attachment APIs, and first-class browser/computer-use behavior providers are tracked by TD-024 and TD-025.

## TD-015 — Prompt/skill-controlled strategy

**Status:** closed for current roadmap
**Proof:** `prompts/mission/` contains the mission strategy bundle; loader validates required files, checksums, role mappings, and line budget; planning artifacts, worker prompts, validator prompts, run/evidence output, and `prompt-bundle-status` record or expose prompt provenance.

The deterministic code remains intentionally thin: it owns state, proof gates, validation execution, persistence, and safety. Strategy is reviewable text.

## TD-016 — Conversation-first intake

**Status:** closed
**Proof:** `MissionDiscussionPacket`, `discussion.json`, `discussion.md`, `plan-mission --discussion-file`, tracker-import draft adaptation, `needs_clarification` drafts, and tracker mirror planning are implemented.

Trackers are explicitly projections/imports. Canonical mission state remains local under `_missions/<mission_id>/`.

## TD-017 — Harness variant experimentation and ablation

**Status:** closed
**Proof:** `harness-experiment` runs the same local task across named config variants and writes `harness-experiment.json` plus `harness-experiment.md`; tests cover durable output and variant comparison in `tests/test_harness_experiment_and_audit.py`.

**Current state:** The harness records rich per-run artifacts and supports configurable roles, prompt bundles, validators, behavior checks, repair, and delivery. `harness-experiment` now makes comparison durable rather than relying on chat summaries.

**Why it matters:** Harness-engineering work should be measured before it accumulates structure. Optional lanes such as validators, behavior checks, repair, search-like retries, and prompt-bundle changes should prove their value against success rate, runtime, command/tool count, evidence quality, and repair rate. Without an ablation surface, the repo can add safety-looking layers that are expensive or even counterproductive.

**Target state:** Implemented for local tasks. Future mission-level ablations can copy an approved mission root per variant and reuse the same result model.

**Candidate implementation:**
- Add a small experiment model under `core/` rather than encoding comparisons in chat summaries.
- Reuse `run-local`/`run-mission` instead of adding a parallel execution path.
- Add a deterministic fixture test that compares at least two variants, for example validator disabled vs enabled, and writes `harness-experiment.json` plus a Markdown summary.
- Keep raw run artifacts intact; summaries should link to `_runs/...`, not replace traces.

**Acceptance criteria:** met for local-task experiments.

## TD-018 — Command-template linting for prompt-tokenization hazards

**Status:** closed
**Proof:** `validate-config` surfaces warnings for unquoted `{prompt}` templates; `examples/sample-project/orchestrator.yaml` now uses a quoted `{prompt_file}`-based Codex command; focused coverage lives in `tests/test_config_loading.py` and `tests/test_config_cli.py`.

**Current state:** First-class agent adapters build safe argv lists, but repository-level `command_template` remains a raw escape hatch. Older sample configs could use `{prompt}` in an unquoted Codex template:

```yaml
command_template: "CODEX_HOME=/path/to/codex-home codex exec --cd {workspace} {prompt}"
```

`shlex.split()` expands that rendered prompt sentence into multiple argv tokens such as `Read`, `and`, `follow`, which can break CLIs that expect a single prompt argument. `validate-config` currently accepts this template without warning.

**Why it matters:** A config can pass validation while failing at runtime in a way that looks like an agent/model issue. This violates the harness principle that adapter boundaries should be explicit, testable, and boring.

**Target state:** Implemented as config warnings so existing configs remain inspectable. Examples prefer `{prompt_file}` or a single quoted prompt string, and built-in adapters remain the default path when no local CLI override is needed.

**Candidate implementation:**
- Add command-template analysis during `validate-config` and role parsing.
- Flag unquoted `{prompt}` when the rendered template would split `AgentCommandContext.prompt_text` into multiple argv tokens.
- Recommend `codex exec --cd {workspace} 'Read and follow this task file exactly: {prompt_file}'` or the built-in adapter default.
- Update example configs and tests to cover the warning/failure mode.

**Acceptance criteria:** met.

## TD-019 — Runner seam depth and lifecycle locality

**Status:** closed for current roadmap
**Proof:** host validation, workspace snapshot capture, and worker-status decisions moved into private runner-step functions behind the stable `run_local` interface; regression coverage includes `tests/test_runner_steps.py`, agent-in-loop smoke tests, and validator repair loop tests.

**Current state:** `core/local_runner.py` and `core/mission/runner.py` are deep in responsibility but not yet deep in interface. They coordinate workspace setup, prompt rendering, worker execution, validation, behavior checks, repair, evidence capture, status mutation, discovered-issue normalization, and timeline/status report updates. The public calls are useful, but much of the lifecycle is still co-located in long modules.

**Why it matters:** The current shape works, but it makes harness ablation and targeted testing harder. Adding one more lane tends to expand the runner modules instead of creating a private seam for a concept with its own invariants. That risks losing locality as the harness grows.

**Target state:** Implemented for the duplicated host-owned validation/snapshot/status decisions. The public interfaces (`run_local`, `run_mission`) remain stable. Further extraction should continue to use the deletion test and avoid shallow pass-through modules.

**Candidate implementation:**
- Split `local_runner` internally into modules such as workspace preparation, worker attempts, validation/repair passes, and artifact finalization while preserving import compatibility.
- Split mission runner status/discovered-issue/repair rendering helpers into mission submodules with a small facade.
- Add source-layout or import-facade tests to prevent accidental public API churn.
- Use the deletion test: do not add a module if deleting it would merely remove complexity rather than relocate it to many callers.

**Acceptance criteria:** met for the current locality hardening slice.

## TD-020 — Validation policy profiles and subtraction audits

**Status:** closed
**Proof:** config supports `policy.profile` values `lean-smoke`, `standard`, and `release-strict`; runs and operator reports surface the active profile; `harness-audit` reports advisory low-signal harness settings from run artifacts.

**Current state:** Validator, behavior, strictness, handoff, repair, and artifact-delivery settings are configurable, and config can name a policy profile so runs and experiments are comparable by intended harness posture.

**Why it matters:** Validators and search/repair loops can improve safety, but they also add cost, latency, and failure modes. The harness should make deliberate policy choices visible so teams can prune obsolete scaffolding instead of treating every layer as always-on goodness.

**Target state:** Implemented with named profiles and an advisory audit command. The audit reports likely removable or misconfigured harness components and never auto-edits config.

**Candidate implementation:**
- Add documented profiles such as `lean-smoke`, `standard`, and `release-strict`.
- Surface profile identity in `effective_config`, `run.json`, evidence, and operator reports.
- Add an audit command that reads recent run artifacts and reports low-signal harness components: validators with no required assertions, behavior checks with no behavior assertions, repair enabled but no repair role, delivery configured but no behavior artifacts, etc.
- Keep the audit advisory; do not auto-delete config.

**Acceptance criteria:** met.

## TD-021 — Roadmap and spec status realignment

**Status:** closed
**Proof:** `specs/planning-system.md`, `specs/mission-system.md`, `specs/merge-queue-system.md`, `specs/operator-control-system.md`, `specs/behavior-validation-system.md`, `specs/behavior-artifact-system.md`, `specs/tracker-integration-system.md`, `specs/README.md`, and `README.md` now reflect implemented planner imports, Mission Control surfaces, batch landing, config/prompt/discovered-issue modules, and the production-hardening TD items that remain.

**Current state:** The technical debt ledger is closed for the local North Star spine, and the specs have been realigned with the implemented local harness. Remaining roadmap work is now tracked as TD-022 through TD-028 production hardening rather than stale North Star gaps.

**Why it matters:** Roadmap drift causes future agents to plan against stale gaps and can reopen already-settled work. The specs should remain the source of truth for current capability, while `docs/TECHNICAL_DEBT.md` should track only active gaps.

**Target state:** Implemented. Roadmap/spec status sections now mark implemented work as implemented, stale “future” module references point at current code, and remaining future work is expressed as narrow production hardening rather than missing North Star architecture.

**Candidate implementation:**
- Realign `specs/planning-system.md`, `specs/mission-system.md`, `specs/merge-queue-system.md`, `specs/operator-control-system.md`, and `specs/README.md`.
- Keep this to documentation/status wording; do not add runtime behavior.
- Add a short archived exec-plan note if the cleanup is substantial enough to be worth preserving.

**Acceptance criteria:** met.

## TD-022 — Live tracker mirror mutation and idempotency

**Status:** open — tracker projection hardening

**Current state:** Approved missions can produce explicit tracker mirror records via `publish-mission-trackers`, and tactical GitHub/Linear issue runs can publish proof-gated evidence. Mission-to-tracker publication is still dry-run/pending-record oriented; it does not idempotently create/update GitHub/Linear mission, milestone, and feature-task items.

**Known current seams:** Tracker imports and proof-gated tracker lifecycle operations already establish the right trust boundary: trackers are projections/imports, not canonical mission state. The missing piece is a write-mode mirror adapter that can safely project approved local mission artifacts into GitHub/Linear, persist external ids/URLs back into local mirror records, and detect drift on repeat publication. This should reuse existing tracker client code and mission artifacts rather than introducing a tracker-owned mission model.

**Why it matters:** Trackers are projections, but operators still need reliable external visibility for teams that work in GitHub Issues or Linear. Without idempotency and drift handling, repeated publication risks duplicate issues, stale titles/bodies, or mismatch between canonical mission state and tracker state.

**Target state:** Add explicit, opt-in live mirror mutation for approved missions. The adapter should create or update external tracker items idempotently, persist external ids/URLs back to mission records, and never treat tracker state as canonical.

**Candidate implementation:**
- Add write-mode adapters for GitHub and Linear mission mirror records behind explicit CLI flags/config.
- Use stable mirror ids to update existing external items rather than duplicating them.
- Record mutation results and drift warnings in local mission artifacts.
- Keep proof gates and human approval requirements before external mutation.
- Make the first write slice narrow: create/update one mission issue plus feature-task child records from an already approved mission, then add milestone grouping and Linear-specific mapping later.
- Treat title/body drift as advisory by default; destructive deletes or renames should require an explicit operator flag.

**Acceptance criteria:**
- Re-running tracker publication against the same approved mission updates the same external items.
- Mission records preserve external tracker ids/URLs and mutation history.
- Failed external mutation preserves local canonical mission state and reports actionable errors.
- Tests cover repeat publication, partial remote failure, and drift reporting without contacting live GitHub/Linear.

## TD-023 — Long-running polling and mission scheduling

**Status:** open — scheduler/daemon hardening

**Current state:** The CLI supports bounded local commands for planning, running, validating, landing, reporting, and auditing. There is no long-running host process that watches trackers, wakes missions, polls run state, schedules next mission work, or retries eligible host-side operations.

**Known current seams:** The host already has the safe primitives a scheduler should call: mission approval state, `run_mission`, tracker import/mirror planning, merge queue commands, run stores, operator reports, and proof gates. What is missing is lease ownership and a durable tick log that says why a unit of work was or was not advanced. The scheduler should be a small host loop over those primitives, not a hidden autonomous agent with a second decision ledger.

**Why it matters:** Manual CLI operation is enough for local dogfood, but a production orchestrator needs a host-owned scheduler that can advance approved missions safely without relying on ad hoc shell loops or agents inventing command strings.

**Target state:** Add a small host-owned scheduler/daemon that polls approved sources, selects eligible mission work, invokes existing CLI/core surfaces, and persists every decision. It must not duplicate canonical mission state or bypass approval/proof gates.

**Candidate implementation:**
- Start with a local daemon command that reads config and mission roots, then performs one bounded tick or continuous polling loop.
- Reuse existing `run_mission`, tracker import/mirror, audit, and merge queue APIs rather than adding a second orchestrator.
- Add lock files or leases to prevent concurrent host schedulers from advancing the same mission.
- Keep broad tracker issue pickup gated by explicit labels/filters.
- Persist a scheduler tick artifact with selected work, skipped work, lease decisions, command outcomes, and next suggested wake time.
- Prefer `scheduler tick` as the first testable command before adding a forever-running daemon mode.

**Acceptance criteria:**
- A scheduler tick can discover approved runnable work and advance it once through existing runner APIs.
- Concurrent scheduler instances cannot corrupt the same mission.
- Every automatic action is visible in mission timeline/status artifacts.
- Tests cover no-op ticks, lease contention, one successful mission advancement, and one blocked/proof-gated candidate.

## TD-024 — Hosted behavior artifact storage and retention

**Status:** open — artifact delivery hardening

**Current state:** Behavior artifacts are normalized locally and delivery records exist. Fake and Telegram publisher boundaries are implemented, but durable hosted URLs, thumbnails/previews, retention windows, redaction, and platform-specific attachment policies are not yet production-grade.

**Known current seams:** The local manifest already records enough metadata to drive a storage adapter: artifact kind, media type, path, size, checksum, capture status, and delivery records. The gap is a storage policy layer that can decide what may leave the machine, transform or redact artifacts, and write hosted references without weakening the local canonical record. Telegram delivery is a useful transport proof, but it is not the same as durable hosted artifact storage.

**Why it matters:** Local artifacts are canonical, but reviewers outside the host machine need stable access to screenshots, videos, traces, and reports. Artifact delivery also needs explicit retention and redaction rules because behavior captures may contain private product data.

**Target state:** Add a hosted artifact storage adapter boundary with retention/redaction policy, durable URLs, preview metadata, and delivery records that remain linked to canonical local manifests.

**Candidate implementation:**
- Add storage target config with max size, allowed media types, retention, and redaction globs.
- Upload captured artifacts to a configured store and write hosted URLs back into delivery records.
- Generate lightweight previews/thumbnails where practical without changing canonical artifact files.
- Keep delivery failures separate from validation failures unless the target is configured as required.
- Add path and symlink escape checks at the storage boundary even when earlier capture already validated artifact paths.
- Record redaction/transform provenance so reviewers can distinguish canonical local files from hosted derivatives.

**Acceptance criteria:**
- Behavior artifact manifests can include durable hosted URLs and retention metadata.
- Required hosted delivery failures are visible and policy-gated.
- Local canonical artifact paths remain present even when hosted upload succeeds.
- Tests cover oversize artifacts, unsupported media types, redaction skips, successful hosted URL recording, and required-upload failure semantics.

## TD-025 — First-class browser/computer-use behavior providers

**Status:** open — behavior QA provider hardening

**Current state:** Command-based behavior checks are first-class. Validator role prompts and Hermes adapter wiring can request browser/computer-use toolsets, but behavior checks do not yet expose dedicated browser/computer-use provider adapters with structured verdict/report contracts.

**Known current seams:** Today a repo can run Playwright or browser smoke tests as shell commands and capture declared screenshots/videos/traces. That proves the artifact lane, but it forces each project to hand-roll provider setup, output schema, timeout semantics, and failure classification. A first-class provider should normalize user-visible evidence while keeping assertion-level verdicts owned by the scrutiny validator rather than treating “browser command exited 0” as full validation.

**Why it matters:** App-level QA should be easy to configure without every repo hand-writing shell scripts. Browser/computer-use providers can capture richer user-visible proof, but they need the same bounded execution, artifact manifest, and validator-context rules as command checks.

**Target state:** Add first-class `browser_use` / `computer_use` behavior providers that run bounded provider commands or tool adapters, capture screenshots/videos/traces/reports, and produce structured behavior results.

**Candidate implementation:**
- Extend behavior config parsing to distinguish provider kind from shell command checks.
- Require provider outputs to include a structured verdict/report plus declared artifacts.
- Preserve workspace/artifact path safety checks.
- Add deterministic provider fakes for tests and a documented Playwright/browser smoke path for real projects.
- Define provider failure categories explicitly: app startup failure, navigation failure, assertion failure, timeout, missing report, missing artifact, and inconclusive provider error.
- Include provider reports and media artifacts in validator prompts without letting provider status replace validator `validator.json` verdicts.

**Acceptance criteria:**
- A repo can configure browser/computer-use behavior QA without custom shell glue.
- Provider artifacts appear in the same typed behavior manifest and validator prompt context as command artifacts.
- Provider failure modes are explicit: app startup failure, provider timeout, missing report, missing artifacts, and assertion uncertainty.
- Tests include a fake provider that emits screenshot/report artifacts and a failing provider that produces structured uncertainty rather than a silent pass.

## TD-026 — Agent planner mode with bounded approval gates

**Status:** open — planner hardening

**Current state:** `plan-mission --mode deterministic` is implemented and records prompt provenance. `--mode agent` intentionally fails with a clear message. Tracker imports can become mission discussion drafts, but an LLM planner role is not wired into plan generation.

**Known current seams:** The deterministic planner already writes the canonical hierarchy and records prompt bundle provenance. Agent planner mode should therefore be a producer of draft mission artifacts under the same schemas, not a privileged bypass around validation or approval. The host should validate the planner output, persist rejected drafts/errors, and keep worker execution blocked until a human approves the resulting plan.

**Why it matters:** Deterministic planning is reliable for tests, but real missions may need an orchestrator/planner agent to decompose richer goals, ask sharper questions, and produce better validation contracts. That agent must remain bounded by local artifacts, schemas, and explicit human approval.

**Target state:** Wire `plan-mission --mode agent` through a planner role that receives the discussion packet, repo/spec context, technical-debt links, and output schema, then writes draft mission artifacts only after host validation. Worker execution must still require approval.

**Candidate implementation:**
- Resolve `planner.default` from config and run it in an isolated planning workspace or controlled prompt-only context.
- Validate planner output against existing mission models before writing artifacts.
- Preserve deterministic planner mode as the default test path.
- Record planner prompt provenance, model/role config, and rejected output errors.
- Provide the planner with discussion packet, relevant specs/technical-debt references, repository summary, and an explicit output schema; avoid giving it tracker mutation privileges.
- Require planner-produced validation assertions to include evidence expectations/methods strong enough for a later validator role to check.

**Acceptance criteria:**
- Agent planner mode can produce a valid draft mission without launching workers.
- Invalid planner output fails closed with actionable schema errors.
- Plans with open questions remain `needs_clarification` and cannot run without approval.
- Tests cover valid output, malformed output, open-question output, and preservation of deterministic mode behavior.

## TD-027 — Orchestrator-agent issue-review execution

**Status:** open — repair/follow-up scheduling hardening

**Current state:** Mission runs write post-task and milestone-boundary orchestrator issue-review packets. Those packets are persisted for humans/agents to inspect, but the host does not automatically invoke an orchestrator-agent role to consume them and propose repair/follow-up actions.

**Known current seams:** Discovered issues, repair state, repair packets, validator verdicts, behavior results, and milestone boundaries are already durable. The gap is not issue detection; it is a bounded review role that can synthesize these records into recommended actions while preserving host validation and human approval for material mission changes. This keeps “orchestrator judgment” in a reviewable role prompt/output schema instead of burying it in mission-runner branches.

**Why it matters:** The mission runner can already normalize discovered issues and create repair packets, but richer follow-up planning still requires manual operator review. A bounded orchestrator-review role would close the loop between discovered issues, repair task generation, and mission plan adjustment recommendations.

**Target state:** Add an explicit orchestrator-review execution path that reads issue-review packets, proposes scoped repair/follow-up actions, and persists host-validated recommendations without directly mutating approved mission structure unless policy allows it.

**Candidate implementation:**
- Add an `orchestrator_review` role or reuse planner/orchestrator role config.
- Run review packets through the role only at deterministic mission boundaries.
- Validate output into a small recommendation schema: repair task, defer/waive request, milestone adjustment proposal, or human escalation.
- Keep severe milestone-plan changes as recommendations requiring human approval.
- Include original validation assertions, latest evidence, unresolved discovered issues, repair attempt history, and milestone objective in the review prompt.
- Persist both accepted and rejected recommendations so future operators can audit why the host advanced, repaired, deferred, or escalated.

**Acceptance criteria:**
- Issue-review packets can be consumed by a bounded role command and produce structured recommendations.
- Host validation rejects unsafe or out-of-scope recommendations.
- Mission timeline records review execution and resulting recommendations.
- Tests cover a repair recommendation, a defer/waive recommendation, an invalid recommendation, and a human-escalation recommendation.

## TD-028 — Protected-branch push and merge policy

**Status:** open — merge deployment hardening

**Current state:** The merge queue can land one or more passed runs into an integration branch in a local integration workspace and persist merge attempts. It does not push integration branches, open/update PRs, enforce remote branch protection policy, or merge protected branches.

**Known current seams:** Local `land-run`/`land-batch` and merge attempts already separate worker output from host-owned integration. The production gap begins after local integration succeeds: deciding whether to push, how to name/update a remote branch, what PR body/evidence to publish, and what branch-protection signals are required before merge. This must remain a host policy layer; worker agents should never gain direct push/merge authority.

**Why it matters:** Local integration proves candidate compatibility, but production teams need a safe path from integration branches to hosted code review and protected branch merge. That path must remain host-owned and proof-gated.

**Target state:** Add explicit push/PR/merge policy for integration branches. The policy should publish integration results to the remote only when configured, preserve local evidence, and never let worker agents push or merge directly.

**Candidate implementation:**
- Add config for remote push target, PR creation/update, required validation commands, and merge mode.
- Reuse existing merge attempt records and tracker proof gates.
- Make push/PR/merge dry-run by default unless explicit write flags are supplied.
- Record external PR URLs and merge outcomes in merge queue indexes and operator reports.
- Distinguish three permissions: push integration branch, create/update PR, and merge protected branch. Enabling one should not imply the others.
- Include merge-attempt evidence excerpts and candidate run links in generated PR bodies/comments.

**Acceptance criteria:**
- A validated integration branch can be pushed and linked to a PR through host-owned commands.
- Failed remote push/PR/merge preserves local integration state and reports errors.
- Protected branch merge remains disabled unless explicit policy and proof gates allow it.
- Tests cover dry-run output, push failure, PR update idempotency with a fake GitHub adapter, and refusal to merge without required proof/check policy.

---

## Debt handling policy

- Treat this document as the North Star closure ledger, not as an infinite wish list.
- New items should be opened only when they identify a missing mission-control invariant, not merely a nicer production integration.
- Production integrations should get separate specs/plans with explicit deployment boundaries, safety policy, and proof commands.
