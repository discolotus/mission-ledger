# Evidence and Handoff System Specification

## Purpose

Evidence packets are canonical local proof of what an agent run did. Handoffs are worker-authored structured summaries that allow validators, repair workers, and humans to understand state without replaying the whole agent log.

## Current implementation status

Evidence packets are implemented. Structured handoffs are collected, schema-validated, rendered into evidence, and stored as run artifacts when present. Missing or invalid handoffs are visible warnings for now rather than hard run failures. Tracker lifecycle mutation results are represented in `run.json` and rendered in evidence so blocked/skipped/published/review/done transitions are auditable.

## Evidence packet contents

A run evidence packet is the canonical local record for one run. Mission state, operator reports, tracker comments, validator prompts, repair tasks, and merge-queue decisions should link to these files rather than duplicating or paraphrasing the whole run history.

Each run should write:

```text
_runs/<run_id>/
  TASK.md
  agent.log
  validation.log
  status.txt
  diff.patch
  evidence.md
  run.json              # includes tracker_mutations when lifecycle actions run
  artifacts.json
  handoff.json          # when worker supplied it
  behavior/             # when behavior checks run
    behavior-results.json
    behavior-artifacts.json
    artifacts/
    previews/
```

Future additions:

```text
validator.log
validator-verdict.json
behavior-validation.log
```

## Handoff schema

Worker-authored `handoff.json` must use schema version `1` and contain:

- `schema_version`: string, currently `"1"`;
- `completed`: array of strings describing completed work;
- `not_completed`: array of strings describing known incomplete work;
- `commands_run`: array of objects with non-empty `command` and optional integer/null `exit_code`;
- `files_changed`: optional array of relative path strings;
- `acceptance_criteria_status`: array of objects with non-empty `id` and status in `pass`, `fail`, `unknown`, `waived`, or `untested`;
- `risks`: array of strings;
- `followups`: array of strings;
- `procedure_compliance`: optional object for guardrail self-reporting.

Invalid JSON, non-object roots, missing required fields, or malformed typed fields make the handoff invalid. Invalid handoffs are still copied into the run directory so humans and validators can inspect the bad artifact.

## Behavioral requirements

- Evidence generation must happen even on failure.
- Local artifact paths are canonical.
- Publishers may mirror artifacts but must not be the only copy.
- Evidence should include tracker lifecycle mutations, including skipped actions and proof-gate block reasons.
- Missing handoffs should be visible in evidence and eventually fail real-agent runs.
- Handoff `not_completed`, `risks`, `followups`, and failed/unknown acceptance criteria claims should be eligible for discovered issue normalization.
- Mission progress must not rely on free-form handoff text alone. The host must normalize handoff problems into discovered issues before deciding whether the feature task or milestone may advance.
- Blocking handoff-derived issues stop progress at the current mission boundary until they are addressed through resolution, scoped repair work, human waiver, or explicit deferral out of mission scope.

## Failure behavior

- If evidence writing fails, do not close tracker items.
- If artifact paths are missing, render them as missing rather than silently omitting them.
- If handoff issue normalization fails, do not advance the mission boundary; preserve the raw handoff and surface the normalization failure as a blocking discovered issue.
- Images and videos captured by behavior validation should be rendered from the behavior artifact manifest with local canonical paths plus any external delivery URLs/handles.
- Publisher delivery failures should be visible in evidence without erasing the canonical local artifact record.
