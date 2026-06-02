"""Worker attempt execution for local runner lifecycles."""

from __future__ import annotations

import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from agent_orchestrator.core.handoff import load_and_validate_handoff
from agent_orchestrator.core.run.models import WorkerAttempt


@dataclass(frozen=True)
class WorkerExecution:
    exit_code: int
    timed_out: bool
    retry_count: int
    attempt_logs: tuple[Path, ...]
    attempts: tuple[WorkerAttempt, ...]
    final_log: Path


def run_command(
    args: list[str],
    cwd: Path,
    timeout: float,
    log_file: Path,
    *,
    env: dict[str, str] | None = None,
) -> tuple[int, bool]:
    log_file.parent.mkdir(parents=True, exist_ok=True)
    with log_file.open("w") as log:
        log.write(f"$ {' '.join(args)}\n\n")
        try:
            completed = subprocess.run(
                args,
                cwd=cwd,
                env=env,
                text=True,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                timeout=timeout,
                check=False,
            )
            return completed.returncode, False
        except subprocess.TimeoutExpired as exc:
            log.write(f"\nCOMMAND TIMED OUT after {timeout} seconds\n")
            if exc.stdout:
                log.write(str(exc.stdout))
            if exc.stderr:
                log.write(str(exc.stderr))
            return 124, True


_MAX_TURN_RE = re.compile(
    r"error_max_turns|terminal_reason[^a-z]*max_turns|"
    r"reached maximum number of turns|max[ _-]turns",
    re.IGNORECASE,
)


def is_retryable_agent_interruption(
    exit_code: int,
    timed_out: bool,
    log_text: str,
) -> tuple[bool, str]:
    if timed_out or exit_code == 0:
        return False, "timeout" if timed_out else "success"
    if _MAX_TURN_RE.search(log_text):
        return True, "max_turns"
    return False, "non-retryable failure"


def build_retry_prompt(original_prompt: str, attempt_num: int, prior_log_name: str) -> str:
    return (
        original_prompt
        + f"\n## Retry context (attempt {attempt_num})\n\n"
        "The previous attempt was interrupted before producing a valid handoff because it reached "
        "the maximum number of agent turns (max_turns).\n\n"
        f"Prior attempt log: `{prior_log_name}`\n\n"
        "Continue the same task scope. Complete all remaining work and write "
        "`handoff.json` before finishing.\n"
    )


def execute_worker_attempts(
    *,
    command: list[str],
    workspace: Path,
    run_dir: Path,
    prompt_file: Path,
    original_prompt: str,
    max_attempts: int,
    max_seconds: float,
    require_handoff: bool,
    env: dict[str, str] | None = None,
) -> WorkerExecution:
    """Run worker attempts, retrying bounded max-turn and missing-handoff failures."""

    exit_code = 1
    timed_out = False
    retry_count = 0
    attempt_logs: list[Path] = []
    attempts: list[WorkerAttempt] = []
    retry_context_dir = workspace / ".agent-orchestrator"

    for attempt in range(1, max_attempts + 1):
        # Avoid accepting a stale handoff from an interrupted prior attempt.
        (workspace / "handoff.json").unlink(missing_ok=True)
        current_prompt_path = run_dir / ("TASK.md" if attempt == 1 else f"TASK-retry-{attempt}.md")
        attempt_log = run_dir / f"agent-attempt-{attempt}.log"
        exit_code, timed_out = run_command(
            command,
            cwd=workspace,
            timeout=max_seconds,
            log_file=attempt_log,
            env=env,
        )
        attempt_logs.append(attempt_log)
        handoff_valid: bool | None = None
        if require_handoff:
            candidate_handoff = workspace / "handoff.json"
            handoff_valid = (
                load_and_validate_handoff(candidate_handoff).valid
                if candidate_handoff.exists()
                else False
            )
        retryable, retry_reason = is_retryable_agent_interruption(
            exit_code,
            timed_out,
            attempt_log.read_text(),
        )
        attempts.append(
            WorkerAttempt(
                attempt=attempt,
                exit_code=exit_code,
                timed_out=timed_out,
                retryable=retryable,
                retry_reason=retry_reason,
                log_path=attempt_log,
                prompt_path=current_prompt_path,
                handoff_valid=handoff_valid,
            )
        )
        attempt_succeeded = exit_code == 0 and (not require_handoff or handoff_valid is True)
        if attempt_succeeded:
            break
        should_retry = retryable or (exit_code == 0 and require_handoff and handoff_valid is False)
        if not should_retry or attempt >= max_attempts:
            break
        retry_count += 1
        retry_context_dir.mkdir(exist_ok=True)
        workspace_log = retry_context_dir / attempt_log.name
        shutil.copyfile(attempt_log, workspace_log)
        retry_prompt = build_retry_prompt(
            original_prompt,
            attempt + 1,
            str(workspace_log.relative_to(workspace)),
        )
        prompt_file.write_text(retry_prompt)
        (run_dir / f"TASK-retry-{attempt + 1}.md").write_text(retry_prompt)

    final_log = run_dir / "agent.log"
    if attempt_logs:
        shutil.copyfile(attempt_logs[-1], final_log)

    prompt_file.unlink(missing_ok=True)
    if retry_context_dir.exists():
        shutil.rmtree(retry_context_dir)

    return WorkerExecution(
        exit_code=exit_code,
        timed_out=timed_out,
        retry_count=retry_count,
        attempt_logs=tuple(attempt_logs),
        attempts=tuple(attempts),
        final_log=final_log,
    )
