"""Render the task packet given to an independent validator agent."""

from __future__ import annotations

from pathlib import Path

from agent_orchestrator.core.models import BehaviorResult, ValidationAssertion
from agent_orchestrator.core.run.models import RunResult
from agent_orchestrator.core.prompt_bundle import render_prompt_provenance


def build_validator_prompt(result: RunResult, validator_dir: Path) -> str:
    """Return the full text of the validator TASK.md.

    Paths in the prompt are absolute so the validator can read them regardless
    of its working directory.
    """
    run_dir = result.run_dir
    assertions = result.issue.validation_contract
    contract_lines = _render_assertions(assertions)
    handoff_section = _render_handoff_ref(result)

    behavior_refs = _render_behavior_refs(result)
    run_context = _render_run_context(result)
    prompt_provenance = render_prompt_provenance(
        result.prompt_provenance,
        role="scrutiny_validator",
        source_refs=(result.issue.source, *(result.issue.attachments or ())),
    )
    return f"""# Validator Task: {result.issue.external_id}

You are an independent validator.  Do NOT reuse or continue prior agent context.

{run_context}{prompt_provenance}## Issue

**Title:** {result.issue.title}
**Source:** {result.issue.source}
**URL:** {result.issue.url or 'n/a'}

## Issue body

{result.issue.body.strip()}

## Validation contract

Each assertion below must be independently verified. Inspect the diff, logs, behavior artifacts, and other concrete evidence before deciding. Do not pass an assertion based only on the worker handoff; the handoff is a claim to verify, not proof.

{contract_lines}

## Mission review checklist

- Start from the mission, milestone, and feature-task context above; validate this run only against its scoped assertions.
- For `behavior` assertions, inspect behavior QA artifacts or run/log evidence that demonstrates the user-visible flow.
- For `static` assertions, prefer automated validation output such as tests, lint, type checks, or deterministic command logs.
- For `scrutiny` assertions, inspect the relevant diff, docs, configuration, or architecture changes directly.
- Mark `unknown` when concrete artifact evidence is insufficient.
- Treat worker handoff claims as leads, not proof. A passing handoff with missing diff/log evidence should not pass required assertions.

## Validator and behavior QA boundary

Behavior QA checks are host-run evidence capture for user-visible flows. They are not validator verdicts and do not replace assertion-level review. Use behavior status, exit codes, logs, captured artifacts, and missing artifact records as evidence when assigning each validation-contract verdict.

## Behavior validation modes

You may use command-line checks, browser automation, or computer-use inspection when they are available in your runtime environment.

- Use command-line checks for deterministic CLI, test, lint, build, and scriptable product behavior.
- Use browser automation for web UI flows, DOM state, screenshots, videos, traces, and console/network evidence.
- Use computer-use inspection for desktop/app flows that need visual verification or interaction outside a browser automation API.
- Prefer durable evidence: screenshots, videos, traces, terminal transcripts, logs, and JSON reports. Reference exact artifact paths in `validator.json.evidence`.
- If a required behavior needs browser or computer-use tools but the tools are unavailable or the artifact evidence is missing, mark the assertion `unknown` or `fail`; do not pass based on narrative claims.

## Worker artifacts

| Artifact | Path |
|----------|------|
| Git diff | `{run_dir / "diff.patch"}` |
| Agent log | `{run_dir / "agent.log"}` |
| Validation log | `{run_dir / "validation.log"}` |
| Git status | `{run_dir / "status.txt"}` |
{handoff_section}

## Behavior QA artifacts

{behavior_refs}

## Environment setup

This repository is Python-first and uses `uv` for local automation. Do not use `npm`, `npx`, or Node package installation unless this specific workspace contains a `package.json` for the feature under review.

If validation commands cannot run because Python dependencies or the environment are missing, create/use a workspace-local `.venv` with `uv` before continuing. Do not install Python packages globally or into the host/user environment.

Recommended dependency setup sequence, adjusted to the repo files that exist:

1. `uv venv`
2. `uv pip install -e .`
3. If present: `uv pip install -r requirements.txt`
4. If present: `uv pip install -r requirements-dev.txt`

For this repo, prefer `uv run pytest -q`, targeted `uv run pytest tests/<file>.py -q`, and `uv run python -m compileall -q src tests` for verification. Only install dependencies needed to validate this run, and record relevant setup commands in validator evidence.

## Output format

Write a file named `validator.json` at the workspace root with this exact shape:

```json
{{
  "summary": "one sentence describing overall findings",
  "verdicts": [
    {{
      "assertion_id": "AC-001",
      "status": "pass",
      "reason": "what you checked",
      "evidence": "specific evidence"
    }}
  ],
  "repair_required": false,
  "repair_instructions": ""
}}
```

- `status` must be one of: `"pass"`, `"fail"`, `"unknown"`.
- Include one verdict object per assertion listed above.
- Set `repair_required` to `true` and populate `repair_instructions` if any required assertion fails.
- Do NOT emit any other fields at the top level.
- Do NOT emit any text outside the JSON file — your only output is `validator.json`.

## Hard guardrails

- Do not modify source files.
- Work only inside the workspace.
- Do not push, open PRs, or touch any issue tracker.
"""


def _render_run_context(result: RunResult) -> str:
    """Render mission hierarchy context when the run came from mission control."""
    lines: list[str] = []
    if result.mission_id:
        lines.append(_context_line("Mission", result.mission_id, result.mission_title))
    if result.milestone_id:
        lines.append(_context_line("Milestone", result.milestone_id, result.milestone_title))
    if result.feature_task_id:
        lines.append(_context_line("Feature task", result.feature_task_id, result.feature_task_title))
    if not lines:
        return ""
    return "## Mission context\n\n" + "\n".join(lines) + "\n\n"


def _context_line(label: str, item_id: str, title: str | None) -> str:
    suffix = f" — {title}" if title else ""
    return f"- {label}: `{item_id}`{suffix}"


def _render_behavior_refs(result: RunResult) -> str:
    if not result.behavior_results:
        return "- not run"
    lines: list[str] = []

    if result.behavior_artifact_manifest_path:
        lines.append(f"**Behavior artifact manifest:** `{result.behavior_artifact_manifest_path}`")
        lines.append("")

    for br in result.behavior_results:
        exit_code = str(br.exit_code) if br.exit_code is not None else "n/a"
        timed_out = str(br.timed_out).lower()
        lines.append(
            f"**{br.name}** — status: `{br.status}`, exit: `{exit_code}`, timed out: `{timed_out}`, command: `{br.command}`"
        )
        if br.log_path:
            lines.append(f"- Log: `{br.log_path}`")
        if br.artifacts:
            for p in br.artifacts:
                lines.append(f"- Artifact: `{p}`")
        if br.missing_artifacts:
            for m in br.missing_artifacts:
                lines.append(f"- Missing: `{m}`")
        if br.notes:
            lines.append(f"- Notes: {br.notes}")
    return "\n".join(lines)


def _render_assertions(assertions: tuple[ValidationAssertion, ...]) -> str:
    if not assertions:
        return "- AC-001 (required, method: scrutiny): Complete the requested work."
    return "\n".join(
        _render_assertion_line(i + 1, a)
        for i, a in enumerate(assertions)
    )


def _render_assertion_line(index: int, assertion: ValidationAssertion) -> str:
    required = "required" if assertion.required else "optional"
    line = f"{index}. `{assertion.id}` ({required}, method: {assertion.method}): {assertion.statement}"
    details: list[str] = []
    if assertion.applicable_feature_task_ids:
        details.append("feature tasks: " + ", ".join(f"`{task_id}`" for task_id in assertion.applicable_feature_task_ids))
    if assertion.evidence:
        details.append("expected evidence: " + "; ".join(assertion.evidence))
    if details:
        line += "\n   - " + "\n   - ".join(details)
    return line


def _render_handoff_ref(result: RunResult) -> str:
    handoff_path = result.handoff.path if result.handoff and result.handoff.present else result.run_dir / "handoff.json"
    if handoff_path.exists():
        return f"| Worker handoff | `{handoff_path}` |"
    return "| Worker handoff | *(not present)* |"
