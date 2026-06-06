"""Agent-in-the-loop smoke tests against a standardized toy project."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from agent_orchestrator.cli import main
from agent_orchestrator.core.local_runner import run_local
from agent_orchestrator.core.models import NormalizedIssue, RunConfig, ValidationAssertion

PROJECT_ROOT = Path(__file__).parent.parent
STANDARD_PROJECT = PROJECT_ROOT / "tests" / "fixtures" / "standard_python_project"
SCRIPT_DIR = PROJECT_ROOT / "tests" / "fixtures" / "agent_scripts"

pytestmark = [pytest.mark.host_cli, pytest.mark.dogfood]


def _materialize_standard_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "standard-python-project"
    shutil.copytree(STANDARD_PROJECT, repo)
    subprocess.run(["git", "init", "--quiet"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=repo, check=True)
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(["git", "commit", "--quiet", "-m", "fixture"], cwd=repo, check=True)
    return repo


def _issue(body: str, *, assertion: str = "Requested behavior is implemented.") -> NormalizedIssue:
    return NormalizedIssue(
        source="local",
        external_id="AIL-001",
        title="Agent-in-loop fixture task",
        body=body,
        validation_contract=(
            ValidationAssertion(id="AC-001", statement=assertion, source="test", required=True),
        ),
    )


def _command(script_name: str) -> str:
    return f"{sys.executable} {SCRIPT_DIR / script_name} {{prompt_file}}"


def test_agent_loop_worker_fixes_standard_project_and_writes_handoff(tmp_path: Path) -> None:
    repo = _materialize_standard_repo(tmp_path)

    result = run_local(
        RunConfig(
            issue=_issue(
                "Fix the subtract implementation in src/sample_app/calculator.py. "
                "Run the project tests and record the result in handoff.json.",
                assertion="subtract(7, 3) returns 4 and the pytest suite passes.",
            ),
            agent="scripted-worker",
            repo=repo,
            workspace_root=tmp_path / "workspaces",
            max_seconds=30,
            validation_commands=("python3 -m pytest -q", "git diff --check"),
            agent_command_template=_command("standard_worker.py"),
        )
    )

    assert result.status == "pass"
    assert "src/sample_app/calculator.py" in result.changed_files
    assert result.handoff.present is True
    assert result.handoff.valid is True
    assert result.handoff.data is not None
    assert result.handoff.data["acceptance_criteria_status"][0]["status"] == "pass"
    calculator_path = result.workspace / "src" / "sample_app" / "calculator.py"
    assert "return left - right" in calculator_path.read_text()


def test_agent_loop_strict_validator_can_pass_standard_project_result(tmp_path: Path) -> None:
    repo = _materialize_standard_repo(tmp_path)

    result = run_local(
        RunConfig(
            issue=_issue(
                "Fix the subtract implementation in src/sample_app/calculator.py. "
                "Run the project tests and record the result in handoff.json.",
                assertion="subtract is fixed and validated by tests.",
            ),
            agent="scripted-worker",
            repo=repo,
            workspace_root=tmp_path / "workspaces",
            max_seconds=30,
            validation_commands=("python3 -m pytest -q", "git diff --check"),
            agent_command_template=_command("standard_worker.py"),
            validator_agent="scripted-validator",
            validator_command_template=_command("standard_validator.py"),
            validator_max_seconds=30,
            strict_validator=True,
        )
    )

    assert result.status == "pass"
    assert result.validator_run is not None
    assert result.validator_run.status == "pass"
    assert result.validator_run.verdicts[0].assertion_id == "AC-001"
    assert result.validator_run.verdicts[0].status == "pass"
    assert (result.run_dir / "validator" / "validator.json").exists()


def test_agent_loop_validator_repair_round_trip_on_standard_project(tmp_path: Path) -> None:
    repo = _materialize_standard_repo(tmp_path)

    result = run_local(
        RunConfig(
            issue=_issue(
                "Fix the subtract implementation in src/sample_app/calculator.py. "
                "Run the project tests and record the result in handoff.json.",
                assertion="subtract is fixed and validated by tests.",
            ),
            agent="scripted-worker-incomplete",
            repo=repo,
            workspace_root=tmp_path / "workspaces",
            max_seconds=30,
            validation_commands=("git diff --check",),
            agent_command_template=_command("incomplete_worker.py"),
            validator_agent="scripted-validator",
            validator_command_template=_command("standard_validator.py"),
            validator_max_seconds=30,
            strict_validator=True,
            repair_on_validator_fail=True,
            repair_agent="scripted-repair-worker",
            repair_command_template=_command("standard_worker.py"),
        )
    )

    assert result.status == "pass"
    assert result.repair_attempt == 1
    assert result.run_role == "repair_worker"
    assert result.validator_run is not None
    assert result.validator_run.status == "pass"
    assert "src/sample_app/calculator.py" in result.changed_files
    assert (result.run_dir / "repair" / "agent.log").exists()
    assert (result.run_dir / "validator-post-repair" / "validator.json").exists()


def test_pomodoro_feature_task_run_persists_validator_prompt_with_mission_context(
    tmp_path: Path,
    capsys,
) -> None:
    repo = _materialize_standard_repo(tmp_path)
    mission_root = tmp_path / "_missions"
    code = main([
        "plan-mission",
        "--discussion-file",
        str(PROJECT_ROOT / "examples/mission-intake/terminal-pomodoro-v1.discussion.json"),
        "--mission-id",
        "terminal-pomodoro-v1",
        "--mission-root",
        str(mission_root),
        "--write",
    ])
    assert code == 0
    capsys.readouterr()

    mission_dir = mission_root / "terminal-pomodoro-v1"
    task_file = next((mission_dir / "feature-tasks").glob("F001-*.md"))
    contract = json.loads((mission_dir / "validation_contract.json").read_text())
    assertion = contract["assertions"][0]
    feature_title = (
        "CLI exposes a pomodoro command with configurable work minutes, break minutes, "
        "and cycle count"
    )

    result = run_local(
        RunConfig(
            issue=NormalizedIssue(
                source="local",
                external_id="F001",
                title="Pomodoro feature task F001",
                body=task_file.read_text(),
                validation_contract=(
                    ValidationAssertion(
                        id=assertion["id"],
                        statement=assertion["statement"],
                        source=assertion["source"],
                        required=assertion["required"],
                        method=assertion["method"],
                        evidence=tuple(assertion.get("evidence", ())),
                        applicable_feature_task_ids=tuple(assertion["applicable_feature_task_ids"]),
                    ),
                ),
            ),
            agent="scripted-prompt-context-worker",
            repo=repo,
            workspace_root=tmp_path / "workspaces",
            task_file=task_file,
            max_seconds=30,
            validation_commands=("git diff --check",),
            agent_command_template=_command("prompt_context_worker.py"),
            validator_agent="scripted-context-validator",
            validator_command_template=_command("context_asserting_validator.py"),
            validator_max_seconds=30,
            strict_validator=True,
            mission_id="terminal-pomodoro-v1",
            mission_title="Build a terminal-based Pomodoro timer MVP",
            milestone_id="M001",
            milestone_title="Timer CLI foundation",
            feature_task_id="F001",
            feature_task_title=feature_title,
        )
    )

    assert result.status == "pass"
    assert result.validator_run is not None
    assert result.validator_run.status == "pass"
    assert result.validator_run.verdicts[0].assertion_id == "A001"
    validator_task = (result.run_dir / "validator" / "TASK.md").read_text()
    assert (
        "Mission: `terminal-pomodoro-v1` — Build a terminal-based Pomodoro timer MVP"
        in validator_task
    )
    assert "Milestone: `M001` — Timer CLI foundation" in validator_task
    assert f"Feature task: `F001` — {feature_title}" in validator_task
    assert "`A001` (required, method: behavior): CLI exposes a pomodoro command" in validator_task
    assert (
        "expected evidence: CLI smoke transcript or behavior-check log showing the "
        "command works."
        in validator_task
    )
    assert "## Mission review checklist" in validator_task
    assert (
        "For `behavior` assertions, inspect behavior QA artifacts or run/log evidence"
        in validator_task
    )
    assert "For `static` assertions, prefer automated validation output" in validator_task
    assert "For `scrutiny` assertions, inspect the relevant diff" in validator_task
    assert (
        "Inspect the diff, logs, behavior artifacts, and other concrete evidence"
        in validator_task
    )
    assert "Do not pass an assertion based only on the worker handoff" in validator_task
    assert str(result.run_dir / "diff.patch") in validator_task
    assert str(result.run_dir / "agent.log") in validator_task
    assert str(result.run_dir / "validation.log") in validator_task
    assert str(result.run_dir / "handoff.json") in validator_task
    assert '"assertion_id": "AC-001"' in validator_task
    assert '"repair_required": false' in validator_task
    assert "human_review" not in validator_task
    assert (result.run_dir / "validator" / "validator.json").exists()
