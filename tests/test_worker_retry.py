"""Tests for worker retry-on-max-turns behavior."""

from __future__ import annotations

import json
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from agent_orchestrator.core import local_runner
from agent_orchestrator.core.local_runner import is_retryable_agent_interruption
from agent_orchestrator.core.models import NormalizedIssue, RunConfig


def _init_repo(repo: Path) -> None:
    repo.mkdir()
    subprocess.run(["git", "init", "--quiet"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=repo, check=True)
    (repo / "README.md").write_text("# repo\n")
    subprocess.run(["git", "add", "README.md"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "--quiet", "-m", "init"], cwd=repo, check=True)


def _issue() -> NormalizedIssue:
    return NormalizedIssue(
        source="local",
        external_id="RETRY-1",
        title="Retry test task",
        body="Do the thing.",
    )


# ---------------------------------------------------------------------------
# Unit tests for is_retryable_agent_interruption
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "log_text,expected",
    [
        ('{"subtype":"error_max_turns"}', True),
        ('{"terminal_reason":"max_turns"}', True),
        ('{"terminal_reason": "max_turns"}', True),
        ("terminal_reason: max_turns", True),
        ("Reached maximum number of turns (40)", True),
        ("max turns reached", True),
        ("MAX_TURNS", True),
        ("error_max_turns encountered", True),
        ("Command not found", False),
        ("Traceback (most recent call last):", False),
        ("", False),
    ],
)
def test_is_retryable_detection(log_text: str, expected: bool) -> None:
    retryable, _ = is_retryable_agent_interruption(1, False, log_text)
    assert retryable is expected


def test_success_not_retryable() -> None:
    retryable, reason = is_retryable_agent_interruption(0, False, "error_max_turns")
    assert not retryable
    assert reason == "success"


def test_timeout_not_retryable() -> None:
    retryable, reason = is_retryable_agent_interruption(124, True, "error_max_turns")
    assert not retryable
    assert reason == "timeout"


def test_generic_nonzero_not_retryable() -> None:
    retryable, _ = is_retryable_agent_interruption(1, False, "some other error")
    assert not retryable


# ---------------------------------------------------------------------------
# Integration tests via run_local with scripted workers
# ---------------------------------------------------------------------------


def _config(
    repo: Path,
    workspace_root: Path,
    task_file: Path,
    *,
    worker_retry_attempts: int = 0,
    require_handoff: bool = False,
) -> RunConfig:
    return RunConfig(
        issue=_issue(),
        agent="scripted",
        repo=repo,
        workspace_root=workspace_root,
        task_file=task_file,
        max_seconds=30,
        validation_commands=("git diff --check",),
        require_handoff=require_handoff,
        worker_retry_attempts=worker_retry_attempts,
    )


def _write_two_attempt_worker(tmp_path: Path, state_file: Path) -> Path:
    """Worker that emits max-turn output on attempt 1, succeeds on attempt 2."""
    script = tmp_path / "two_attempt_worker.py"
    script.write_text(
        textwrap.dedent(
            f"""
            import json, sys
            from pathlib import Path

            state = Path({str(state_file)!r})
            attempt = int(state.read_text().strip()) if state.exists() else 1
            state.write_text(str(attempt + 1))

            if attempt == 1:
                # Simulate max-turn interruption
                print('{{"subtype": "error_max_turns", "terminal_reason": "max_turns"}}')
                sys.exit(1)

            # Attempt 2: succeed with handoff after reading retry context.
            assert Path(".agent-orchestrator/agent-attempt-1.log").exists()
            Path("handoff.json").write_text(json.dumps({{
                "schema_version": "1",
                "completed": ["done on retry"],
                "not_completed": [],
                "commands_run": [],
                "files_changed": [],
                "acceptance_criteria_status": [],
                "risks": [],
                "followups": [],
                "procedure_compliance": {{"stayed_in_workspace": True, "no_secret_access": True}},
            }}))
            sys.exit(0)
            """
        ).strip()
    )
    return script


def test_retry_on_max_turns_succeeds(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = tmp_path / "repo"
    workspace_root = tmp_path / "ws"
    task_file = tmp_path / "TASK.md"
    task_file.write_text("Do the thing.")
    _init_repo(repo)

    state_file = tmp_path / "attempt.txt"
    worker = _write_two_attempt_worker(tmp_path, state_file)

    def fake_cmd(agent: str, workspace: Path, prompt_file: Path, *, max_turns: int, **_: object) -> list[str]:
        return [sys.executable, str(worker)]

    monkeypatch.setattr(local_runner, "build_agent_command", fake_cmd)

    config = _config(repo, workspace_root, task_file, worker_retry_attempts=1)
    result = local_runner.run_local(config)

    assert result.status == "pass"
    assert result.worker_retry_count == 1
    # Both attempt logs exist
    assert (result.run_dir / "agent-attempt-1.log").exists()
    assert (result.run_dir / "agent-attempt-2.log").exists()
    # agent.log is a copy of the final attempt
    assert (result.run_dir / "agent.log").exists()
    assert "error_max_turns" in (result.run_dir / "agent-attempt-1.log").read_text()
    # Retry TASK.md saved in run_dir
    assert (result.run_dir / "TASK-retry-2.md").exists()
    retry_prompt = (result.run_dir / "TASK-retry-2.md").read_text()
    assert "Retry context" in retry_prompt
    assert ".agent-orchestrator/agent-attempt-1.log" in retry_prompt
    # run.json and evidence carry retry proof for operators.
    run_data = json.loads((result.run_dir / "run.json").read_text())
    assert run_data["worker_retry_count"] == 1
    assert [attempt["attempt"] for attempt in run_data["worker_attempts"]] == [1, 2]
    assert run_data["worker_attempts"][0]["retryable"] is True
    assert run_data["worker_attempts"][0]["retry_reason"] == "max_turns"
    evidence = (result.run_dir / "evidence.md").read_text()
    assert "**Worker retries:** 1" in evidence


def test_retry_disabled_does_not_retry(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = tmp_path / "repo"
    workspace_root = tmp_path / "ws"
    task_file = tmp_path / "TASK.md"
    task_file.write_text("Do the thing.")
    _init_repo(repo)

    state_file = tmp_path / "attempt.txt"
    worker = _write_two_attempt_worker(tmp_path, state_file)

    calls: list[int] = []

    def fake_cmd(agent: str, workspace: Path, prompt_file: Path, *, max_turns: int, **_: object) -> list[str]:
        calls.append(1)
        return [sys.executable, str(worker)]

    monkeypatch.setattr(local_runner, "build_agent_command", fake_cmd)

    config = _config(repo, workspace_root, task_file, worker_retry_attempts=0)
    result = local_runner.run_local(config)

    assert result.status == "failed"
    assert result.worker_retry_count == 0
    assert len(calls) == 1
    assert not (result.run_dir / "agent-attempt-2.log").exists()


def test_generic_nonzero_does_not_retry(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = tmp_path / "repo"
    workspace_root = tmp_path / "ws"
    task_file = tmp_path / "TASK.md"
    task_file.write_text("Do the thing.")
    _init_repo(repo)

    script = tmp_path / "bad_worker.py"
    script.write_text("import sys\nprint('some unrelated error')\nsys.exit(1)\n")

    calls: list[int] = []

    def fake_cmd(agent: str, workspace: Path, prompt_file: Path, *, max_turns: int, **_: object) -> list[str]:
        calls.append(1)
        return [sys.executable, str(script)]

    monkeypatch.setattr(local_runner, "build_agent_command", fake_cmd)

    config = _config(repo, workspace_root, task_file, worker_retry_attempts=2)
    result = local_runner.run_local(config)

    assert result.status == "failed"
    assert result.worker_retry_count == 0
    assert len(calls) == 1


def test_zero_exit_missing_required_handoff_uses_retry_budget(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = tmp_path / "repo"
    workspace_root = tmp_path / "ws"
    task_file = tmp_path / "TASK.md"
    task_file.write_text("Do the thing.")
    _init_repo(repo)

    script = tmp_path / "missing_handoff_then_success.py"
    state_file = tmp_path / "attempt.txt"
    script.write_text(
        textwrap.dedent(
            f"""
            import json, sys
            from pathlib import Path

            state = Path({str(state_file)!r})
            attempt = int(state.read_text().strip()) if state.exists() else 1
            state.write_text(str(attempt + 1))

            if attempt == 1:
                print('completed but did not write handoff')
                sys.exit(0)

            Path("handoff.json").write_text(json.dumps({{
                "schema_version": "1",
                "completed": ["handoff produced on retry"],
                "not_completed": [],
                "commands_run": [],
                "files_changed": [],
                "acceptance_criteria_status": [],
                "risks": [],
                "followups": [],
                "procedure_compliance": {{"stayed_in_workspace": True, "no_secret_access": True}},
            }}))
            sys.exit(0)
            """
        ).strip()
    )

    def fake_cmd(agent: str, workspace: Path, prompt_file: Path, *, max_turns: int, **_: object) -> list[str]:
        return [sys.executable, str(script)]

    monkeypatch.setattr(local_runner, "build_agent_command", fake_cmd)

    config = _config(repo, workspace_root, task_file, worker_retry_attempts=1, require_handoff=True)
    result = local_runner.run_local(config)

    assert result.status == "pass"
    assert result.worker_retry_count == 1
    run_data = json.loads((result.run_dir / "run.json").read_text())
    assert run_data["worker_attempts"][0]["exit_code"] == 0
    assert run_data["worker_attempts"][0]["handoff_valid"] is False
    assert run_data["worker_attempts"][1]["handoff_valid"] is True


def test_worker_retry_attempts_programmatic_cap_rejected(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    workspace_root = tmp_path / "ws"
    task_file = tmp_path / "TASK.md"
    task_file.write_text("Do the thing.")
    _init_repo(repo)

    config = _config(repo, workspace_root, task_file, worker_retry_attempts=4)
    with pytest.raises(ValueError, match="worker_retry_attempts"):
        local_runner.run_local(config)
