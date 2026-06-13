"""Local isolated runner."""

from __future__ import annotations

import inspect
import os
import shutil
import subprocess
import time
from pathlib import Path

from agent_orchestrator.agents.adapters import build_agent_command
from agent_orchestrator.core.behavior import run_behavior_checks
from agent_orchestrator.core.evidence import write_evidence_packet
from agent_orchestrator.core.handoff import load_and_validate_handoff
from agent_orchestrator.core.models import ValidatorRun
from agent_orchestrator.core.prompt_bundle import render_prompt_provenance
from agent_orchestrator.core.run.models import (
    MAX_WORKER_RETRY_ATTEMPTS,
    Artifact,
    Handoff,
    RunConfig,
    RunResult,
    RunStarted,
)
from agent_orchestrator.core.runner_steps import capture_workspace_snapshot, run_validation_commands, worker_status as compute_worker_status
from agent_orchestrator.core.runner_worker import (
    build_retry_prompt as build_retry_prompt,
    execute_worker_attempts,
    is_retryable_agent_interruption as is_retryable_agent_interruption,
    run_command as run_command,
)
from agent_orchestrator.core.validator import parse_validator_output
from agent_orchestrator.core.validator_prompt import build_validator_prompt
from agent_orchestrator.publishers.artifact_delivery import deliver_artifacts, load_manifest


def safe_slug(text: str) -> str:
    return "".join(ch.lower() if ch.isalnum() else "-" for ch in text).strip("-")[:80] or "run"


def _is_relative_to(path: Path, parent: Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def enforce_run_config_security(config: RunConfig) -> None:
    """Fail before workspace creation when resolved paths violate path policy."""
    paths = {
        "repo": config.repo,
        "workspace_root": config.workspace_root,
        "task_file": config.task_file,
    }
    for field, path in paths.items():
        if path is None:
            continue
        resolved = path.resolve()
        for forbidden in config.security_forbidden_paths:
            if _is_relative_to(resolved, forbidden):
                raise ValueError(f"{field} violates security.forbidden_paths policy")
        if field == "workspace_root" and config.security_allowed_workspace_roots:
            if not any(_is_relative_to(resolved, root) for root in config.security_allowed_workspace_roots):
                raise ValueError("workspace_root is not under security.allowed_workspace_roots")


def run_capture(args: list[str], cwd: Path) -> str:
    completed = subprocess.run(args, cwd=cwd, text=True, capture_output=True, check=False)
    return completed.stdout + completed.stderr


def _build_agent_command_compat(
    agent: str,
    workspace: Path,
    prompt_file: Path,
    *,
    max_turns: int,
    command_template: str | None = None,
    toolsets: tuple[str, ...] = ("terminal", "file"),
) -> list[str]:
    """Call the adapter while preserving old monkeypatched test doubles."""
    kwargs: dict[str, object] = {"max_turns": max_turns}
    signature = inspect.signature(build_agent_command)
    if "command_template" in signature.parameters:
        kwargs["command_template"] = command_template
    if "toolsets" in signature.parameters:
        kwargs["toolsets"] = toolsets
    return build_agent_command(agent, workspace, prompt_file, **kwargs)


def render_validation_contract(config: RunConfig) -> str:
    assertions = config.issue.validation_contract
    if not assertions:
        return "- AC-001: Complete the requested work."
    return "\n".join(
        f"- {item.id} ({'required' if item.required else 'optional'}): {item.statement}"
        for item in assertions
    )


def handoff_schema_text() -> str:
    return '''Write a JSON file named `handoff.json` at the workspace root before finishing.
It must use this shape:

```json
{
  "schema_version": "1",
  "completed": ["short description of completed work"],
  "not_completed": [],
  "commands_run": [{"command": "pytest", "exit_code": 0}],
  "files_changed": ["relative/path.py"],
  "acceptance_criteria_status": [{"id": "AC-001", "status": "pass", "evidence": "what proves it"}],
  "risks": [],
  "followups": [],
  "procedure_compliance": {"stayed_in_workspace": true, "no_secret_access": true}
}
```
'''


COMMAND_POLICY_TEXT = """## Command policy

Use `uv run` by default for Python, test, lint, and repo-local automation commands.

Allowed shell commands without additional operator approval:

- `git status --short`
- `git diff --stat`
- `git diff --check`
- `git diff`
- `uv run *`

If Python commands fail because the environment or dependencies are missing, set up a workspace-local `.venv` with `uv` before continuing. Do not install Python packages globally or into the host/user environment.

Recommended dependency setup sequence, adjusted to the repo files that exist:

1. `uv venv`
2. `uv pip install -e .`
3. `uv pip install -r requirements.txt`
4. `uv pip install -r requirements-dev.txt`

After setup, return to `uv run ...` for tests, lint, scripts, and repo automation.

Fallbacks are allowed only when the repository is not configured for `uv` or the task explicitly requires them:

- `python *`
- `python3 *`
- `pytest *`

Ask for operator approval before running networked commands, destructive filesystem commands, force pushes, tracker mutations, commands outside the workspace, or package installs that are not workspace-local `uv venv` / `uv pip install ...` setup. Record every command you ran in `handoff.json.commands_run`.
"""


def build_task_prompt(config: RunConfig, workspace: Path) -> str:
    task = config.issue.body
    if config.task_file:
        task = config.task_file.read_text()
    prompt_provenance = render_prompt_provenance(
        config.prompt_provenance,
        role=config.run_role or "worker",
        agent=config.agent,
        source_refs=(config.issue.source, *(config.issue.attachments or ())),
    )
    return f"""# Agent Orchestrator Task: {config.issue.external_id}

You are running inside an isolated local workspace:

`{workspace}`

Issue title: {config.issue.title}
Issue source: {config.issue.source}
Issue URL: {config.issue.url or 'n/a'}

Task:

{task.strip()}

{prompt_provenance}## Validation contract

{render_validation_contract(config)}

## Required handoff

{handoff_schema_text()}

{COMMAND_POLICY_TEXT}

## Hard guardrails

- Work only inside the workspace above.
- Do not push, open pull requests, merge, or update Linear/GitHub directly.
- Do not read or write secrets, private keys, broker credentials, or `.env` files.
- Keep the change as small as possible.
- Before finishing, run `git status --short`, `git diff --stat`, and `git diff --check` when possible.
- If UI behavior changed and the repo has evidence scripts, run/capture screenshots or videos as instructed by the task.
- Leave a concise final summary listing changed files, validation, and any artifact paths.
"""


def build_repair_prompt(config: RunConfig, validator_run: ValidatorRun, workspace: Path) -> str:
    """Build a repair TASK.md that injects validator findings into the original task."""
    base = build_task_prompt(config, workspace)
    verdict_lines = "\n".join(
        f"- `{v.assertion_id}` [{v.status}] (required={v.required}): {v.reason}"
        for v in validator_run.verdicts
    )
    return (
        base
        + f"""
## Validator feedback — repair required

**Summary:** {validator_run.summary}

### Assertion verdicts

{verdict_lines or '- (no specific verdicts)'}

### Repair instructions

{validator_run.repair_instructions or '(see verdict details above)'}

**This is a repair attempt. Address the validator feedback above before submitting your handoff.**
"""
    )


def collect_handoff(workspace: Path, run_dir: Path) -> Handoff:
    source = workspace / "handoff.json"
    target = run_dir / "handoff.json"
    if not source.exists():
        return Handoff(path=target, present=False, valid=False, errors=("handoff.json missing",))

    run_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)
    validation = load_and_validate_handoff(target)
    return Handoff(
        path=target,
        present=validation.present,
        valid=validation.valid,
        data=validation.data,
        errors=validation.errors,
    )


def prepare_workspace(config: RunConfig, run_id: str) -> tuple[Path, str, str]:
    workspace = config.workspace_root / f"{safe_slug(config.issue.external_id)}-{config.agent}-{run_id}"
    if workspace.exists():
        raise FileExistsError(f"workspace already exists: {workspace}")
    workspace.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["git", "clone", "--quiet", str(config.repo), str(workspace)],
        check=True,
        text=True,
        capture_output=True,
    )
    base_sha = run_capture(["git", "rev-parse", "HEAD"], cwd=workspace).strip()
    branch = f"runner/{safe_slug(config.issue.external_id)}-{config.agent}"
    subprocess.run(
        ["git", "checkout", "-b", branch],
        cwd=workspace,
        check=True,
        capture_output=True,
    )
    return workspace, branch, base_sha


def _run_validator(
    config: RunConfig,
    result: RunResult,
    workspace: Path,
    validator_subdir: Path,
) -> ValidatorRun:
    """Run the validator agent and return a parsed ValidatorRun."""
    validator_subdir.mkdir(parents=True, exist_ok=True)
    prompt = build_validator_prompt(result, validator_subdir)
    validator_task_path = workspace / "VALIDATOR_TASK.md"
    validator_task_path.write_text(prompt)
    (validator_subdir / "TASK.md").write_text(prompt)

    command = _build_agent_command_compat(
        config.validator_agent,  # type: ignore[arg-type]
        workspace,
        validator_task_path,
        max_turns=config.validator_max_turns,
        command_template=config.validator_command_template,
        toolsets=("terminal", "file", "browser", "computer_use"),
    )
    env = os.environ.copy()
    env.setdefault("NO_COLOR", "1")
    run_command(
        command,
        cwd=workspace,
        timeout=config.validator_max_seconds,
        log_file=validator_subdir / "agent.log",
        env=env,
    )
    validator_task_path.unlink(missing_ok=True)

    src = workspace / "validator.json"
    dest = validator_subdir / "validator.json"
    if src.exists():
        shutil.copyfile(src, dest)

    return parse_validator_output(dest, config.issue.validation_contract)


def _compute_run_status_with_validator(
    worker_status: str,
    validator_run: ValidatorRun,
    strict: bool,
) -> str:
    """Return the effective run status after applying validator gating."""
    if worker_status in ("timeout", "blocked"):
        return worker_status
    for verdict in validator_run.verdicts:
        if not verdict.required:
            continue
        if verdict.status == "fail":
            return "failed"
        if verdict.status == "unknown" and strict:
            return "failed"
    # Validator-level errors (e.g. missing output) should be warnings unless strict
    if validator_run.errors and strict:
        return "failed"
    return worker_status


def run_local(config: RunConfig) -> RunResult:
    enforce_run_config_security(config)
    if config.worker_retry_attempts < 0 or config.worker_retry_attempts > MAX_WORKER_RETRY_ATTEMPTS:
        raise ValueError(f"worker_retry_attempts must be between 0 and {MAX_WORKER_RETRY_ATTEMPTS}")
    now = time.time()
    run_id = f"{time.strftime('%Y%m%d-%H%M%S', time.localtime(now))}-{int((now % 1) * 1000):03d}"
    run_dir = config.workspace_root / "_runs" / f"{safe_slug(config.issue.external_id)}-{config.agent}-{run_id}"
    run_dir.mkdir(parents=True, exist_ok=True)
    workspace, branch, base_sha = prepare_workspace(config, run_id)

    original_prompt = build_task_prompt(config, workspace)
    prompt_file = workspace / "TASK.md"
    prompt_file.write_text(original_prompt)
    (run_dir / "TASK.md").write_text(original_prompt)

    command = _build_agent_command_compat(
        config.agent,
        workspace,
        prompt_file,
        max_turns=config.agent_max_turns,
        command_template=config.agent_command_template,
    )
    env = os.environ.copy()
    env.setdefault("NO_COLOR", "1")
    (run_dir / "status.txt").write_text(
        f"Worker command starting for {config.issue.external_id}\n",
        encoding="utf-8",
    )
    if config.run_started_recorder is not None:
        config.run_started_recorder(
            RunStarted(
                issue=config.issue,
                agent=config.agent,
                workspace=workspace,
                run_dir=run_dir,
                branch=branch,
                base_sha=base_sha,
                command=tuple(command),
                mission_id=config.mission_id,
                milestone_id=config.milestone_id,
                feature_task_id=config.feature_task_id,
                run_role=config.run_role or "worker",
            )
        )

    worker_execution = execute_worker_attempts(
        command=command,
        workspace=workspace,
        run_dir=run_dir,
        prompt_file=prompt_file,
        original_prompt=original_prompt,
        max_attempts=1 + config.worker_retry_attempts,
        max_seconds=config.max_seconds,
        require_handoff=config.require_handoff,
        env=env,
    )
    validation = run_validation_commands(
        config.validation_commands,
        workspace=workspace,
        log_file=run_dir / "validation.log",
    )
    snapshot = capture_workspace_snapshot(workspace=workspace, run_dir=run_dir, base_ref=base_sha)

    handoff = collect_handoff(workspace, run_dir)
    worker_status = compute_worker_status(
        exit_code=worker_execution.exit_code,
        timed_out=worker_execution.timed_out,
        validation=validation,
        require_handoff=config.require_handoff,
        handoff_valid=handoff.valid,
    )

    attempt_log_artifacts: tuple[Artifact, ...] = ()
    if len(worker_execution.attempt_logs) > 1:
        attempt_log_artifacts = tuple(
            Artifact("log", f"Agent attempt {i + 1} log", log_path, mime_type="text/plain")
            for i, log_path in enumerate(worker_execution.attempt_logs)
        )
    artifacts = (
        Artifact("log", "Agent log", worker_execution.final_log, mime_type="text/plain"),
        *attempt_log_artifacts,
        Artifact("log", "Validation log", run_dir / "validation.log", mime_type="text/plain"),
        Artifact("diff", "Workspace diff", snapshot.diff_path, mime_type="text/x-diff"),
        Artifact("log", "Git status", snapshot.status_path, mime_type="text/plain"),
    )
    if handoff.present:
        artifacts = (*artifacts, Artifact("json", "Worker handoff", handoff.path, mime_type="application/json"))

    # --- Optional behavior QA lane ---
    behavior_results = ()
    behavior_manifest_path = None
    artifact_delivery_records = ()
    artifact_delivery_required_failed = False
    if config.behavior_checks:
        behavior_results, behavior_artifacts, behavior_manifest_path = run_behavior_checks(
            checks=config.behavior_checks,
            workspace=workspace,
            run_dir=run_dir,
        )
        artifacts = (*artifacts, *behavior_artifacts)
        if behavior_manifest_path and behavior_manifest_path.exists():
            artifacts = (
                *artifacts,
                Artifact("json", "Behavior artifact manifest", behavior_manifest_path, mime_type="application/json"),
            )
        if worker_status not in ("timeout", "blocked"):
            for br in behavior_results:
                if br.status in ("failed", "timeout"):
                    worker_status = "failed"
                    break
        if behavior_manifest_path and config.artifact_delivery_targets:
            manifest = load_manifest(behavior_manifest_path)
            _, artifact_delivery_records, artifact_delivery_required_failed = deliver_artifacts(
                manifest,
                config.artifact_delivery_targets,
                manifest_path=behavior_manifest_path,
            )
            if artifact_delivery_required_failed and worker_status not in ("timeout", "blocked"):
                worker_status = "blocked"

    result = RunResult(
        issue=config.issue,
        agent=config.agent,
        status=worker_status,  # type: ignore[arg-type]
        workspace=workspace,
        run_dir=run_dir,
        branch=branch,
        base_sha=base_sha,
        head_sha=snapshot.head_sha,
        command=tuple(command),
        agent_exit_code=worker_execution.exit_code,
        timed_out=worker_execution.timed_out,
        validation=validation,
        diff_stat=snapshot.diff_stat,
        changed_files=snapshot.changed_files,
        artifacts=artifacts,
        notes=(
            "Agent completed; host-side validation passed."
            if worker_status == "pass"
            else ("Required handoff missing or invalid: " + "; ".join(handoff.errors) if config.require_handoff and not handoff.valid else "See logs.")
        ),
        handoff=handoff,
        behavior_results=behavior_results,
        behavior_artifact_manifest_path=behavior_manifest_path,
        config_path=config.config_path,
        effective_config=config.effective_config,
        security_policy_summary=config.security_policy_summary,
        mission_id=config.mission_id,
        mission_title=config.mission_title,
        milestone_id=config.milestone_id,
        milestone_title=config.milestone_title,
        feature_task_id=config.feature_task_id,
        feature_task_title=config.feature_task_title,
        run_role=config.run_role or "worker",
        artifact_delivery=artifact_delivery_records,
        prompt_provenance=config.prompt_provenance,
        worker_retry_count=worker_execution.retry_count,
        worker_attempts=worker_execution.attempts,
    )

    # --- Optional validator lane ---
    if config.validator_agent:
        validator_run = _run_validator(config, result, workspace, run_dir / "validator")
        gated_status = _compute_run_status_with_validator(worker_status, validator_run, config.strict_validator)

        if validator_run.present if hasattr(validator_run, "present") else True:
            artifacts = (
                *artifacts,
                Artifact("json", "Validator output", run_dir / "validator" / "validator.json", mime_type="application/json"),
                Artifact("log", "Validator log", run_dir / "validator" / "agent.log", mime_type="text/plain"),
            )

        result = RunResult(
            **{
                **result.__dict__,
                "status": gated_status,
                "validator_run": validator_run,
                "artifacts": artifacts,
            }
        )

        # --- One bounded repair attempt ---
        if (
            config.repair_on_validator_fail
            and validator_run.repair_required
            and gated_status == "failed"
        ):
            repair_dir = run_dir / "repair"
            repair_dir.mkdir(parents=True, exist_ok=True)

            repair_prompt = build_repair_prompt(config, validator_run, workspace)
            repair_task_path = workspace / "TASK.md"
            repair_task_path.write_text(repair_prompt)
            (repair_dir / "TASK.md").write_text(repair_prompt)

            repair_command = _build_agent_command_compat(
                config.repair_agent or config.agent,
                workspace,
                repair_task_path,
                max_turns=config.agent_max_turns,
                command_template=config.repair_command_template or config.agent_command_template,
            )
            repair_exit_code, repair_timed_out = run_command(
                repair_command,
                cwd=workspace,
                timeout=config.max_seconds,
                log_file=repair_dir / "agent.log",
                env=env,
            )
            repair_task_path.unlink(missing_ok=True)
            repair_validation = run_validation_commands(
                config.validation_commands,
                workspace=workspace,
                log_file=repair_dir / "validation.log",
            )
            repair_snapshot = capture_workspace_snapshot(workspace=workspace, run_dir=repair_dir, base_ref=base_sha)

            repair_handoff = collect_handoff(workspace, repair_dir)
            repair_worker_status = compute_worker_status(
                exit_code=repair_exit_code,
                timed_out=repair_timed_out,
                validation=repair_validation,
                require_handoff=False,
                handoff_valid=repair_handoff.valid,
            )

            # Re-run validator after repair
            post_repair_validator_run = _run_validator(
                config,
                RunResult(**{**result.__dict__, "status": repair_worker_status, "handoff": repair_handoff}),
                workspace,
                run_dir / "validator-post-repair",
            )
            repair_gated_status = _compute_run_status_with_validator(
                repair_worker_status, post_repair_validator_run, config.strict_validator
            )

            repair_artifacts = (
                *artifacts,
                Artifact("log", "Repair agent log", repair_dir / "agent.log", mime_type="text/plain"),
                Artifact("log", "Repair validation log", repair_dir / "validation.log", mime_type="text/plain"),
                Artifact("diff", "Repair diff", repair_dir / "diff.patch", mime_type="text/x-diff"),
                Artifact("json", "Post-repair validator output", run_dir / "validator-post-repair" / "validator.json", mime_type="application/json"),
            )
            if repair_handoff.present:
                repair_artifacts = (
                    *repair_artifacts,
                    Artifact("json", "Repair handoff", repair_handoff.path, mime_type="application/json"),
                )

            result = RunResult(
                issue=config.issue,
                agent=config.agent,
                status=repair_gated_status,  # type: ignore[arg-type]
                workspace=workspace,
                run_dir=run_dir,
                branch=branch,
                base_sha=base_sha,
                head_sha=repair_snapshot.head_sha,
                command=tuple(repair_command),
                agent_exit_code=repair_exit_code,
                timed_out=repair_timed_out,
                validation=repair_validation,
                diff_stat=repair_snapshot.diff_stat,
                changed_files=repair_snapshot.changed_files,
                artifacts=repair_artifacts,
                notes="Repair completed." if repair_gated_status == "pass" else "Repair attempted; see validator logs.",
                handoff=repair_handoff,
                validator_run=post_repair_validator_run,
                repair_run_id=run_dir.name,
                repair_attempt=1,
                behavior_results=behavior_results,
                behavior_artifact_manifest_path=behavior_manifest_path,
                config_path=config.config_path,
                effective_config=config.effective_config,
                security_policy_summary=config.security_policy_summary,
                mission_id=config.mission_id,
                mission_title=config.mission_title,
                milestone_id=config.milestone_id,
                milestone_title=config.milestone_title,
                feature_task_id=config.feature_task_id,
                feature_task_title=config.feature_task_title,
                run_role="repair_worker",
                prompt_provenance=config.prompt_provenance,
                worker_retry_count=worker_execution.retry_count,
                worker_attempts=worker_execution.attempts,
            )

    final_artifacts = write_evidence_packet(result)
    return RunResult(**{**result.__dict__, "artifacts": final_artifacts})
