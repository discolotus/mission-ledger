from pathlib import Path

from agent_orchestrator.core.models import (
    BehaviorResult,
    Handoff,
    NormalizedIssue,
    RunResult,
    ValidationAssertion,
)
from agent_orchestrator.core.validator_prompt import build_validator_prompt


def _make_run_result(tmp_path: Path, behavior_results: tuple = ()) -> RunResult:
    run_dir = tmp_path / "run"
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "diff.patch").write_text("")
    (run_dir / "agent.log").write_text("")
    (run_dir / "validation.log").write_text("")
    (run_dir / "status.txt").write_text("")
    issue = NormalizedIssue(
        source="local",
        external_id="BV-1",
        title="Behavior validator test",
        body="## Acceptance Criteria\n- [ ] [behavior] export works\n",
        url=None,
        validation_contract=(
            ValidationAssertion(
                id="AC-001",
                statement="export works",
                source="task.md",
                required=True,
                method="behavior",
            ),
        ),
    )
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    return RunResult(
        issue=issue,
        agent="noop",
        status="pass",
        workspace=workspace,
        run_dir=run_dir,
        branch="b",
        base_sha="abc",
        head_sha=None,
        command=("noop",),
        agent_exit_code=0,
        timed_out=False,
        validation={},
        diff_stat="",
        changed_files=(),
        behavior_results=behavior_results,
    )


def test_validator_prompt_includes_behavior_results(tmp_path: Path) -> None:
    log_path = tmp_path / "run" / "behavior" / "export-smoke" / "command.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text("ok\n")
    artifact_path = tmp_path / "run" / "behavior" / "export-smoke" / "report.json"
    artifact_path.write_text("{}")

    result = _make_run_result(
        tmp_path,
        behavior_results=(
            BehaviorResult(
                name="export smoke",
                status="pass",
                command="python3 scripts/export_smoke.py",
                exit_code=0,
                log_path=log_path,
                artifacts=(artifact_path,),
            ),
        ),
    )

    validator_dir = tmp_path / "validator"
    validator_dir.mkdir()
    prompt = build_validator_prompt(result, validator_dir)

    assert "## Behavior QA artifacts" in prompt
    assert "export smoke" in prompt
    assert "report.json" in prompt


def test_validator_prompt_separates_behavior_evidence_from_validator_verdicts(tmp_path: Path) -> None:
    log_path = tmp_path / "run" / "behavior" / "export-smoke" / "command.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text("missing file\n")

    result = _make_run_result(
        tmp_path,
        behavior_results=(
            BehaviorResult(
                name="export smoke",
                status="failed",
                command="python3 scripts/export_smoke.py",
                exit_code=2,
                timed_out=False,
                log_path=log_path,
                missing_artifacts=("out/report.json",),
            ),
        ),
    )

    validator_dir = tmp_path / "validator"
    validator_dir.mkdir()
    prompt = build_validator_prompt(result, validator_dir)

    assert "Behavior QA checks are host-run evidence capture" in prompt
    assert "They are not validator verdicts" in prompt
    assert "status: `failed`, exit: `2`, timed out: `false`" in prompt
    assert "Missing: `out/report.json`" in prompt


def test_validator_prompt_behavior_not_run_when_empty(tmp_path: Path) -> None:
    result = _make_run_result(tmp_path)
    validator_dir = tmp_path / "validator"
    validator_dir.mkdir()
    prompt = build_validator_prompt(result, validator_dir)
    assert "## Behavior QA artifacts" in prompt
    assert "not run" in prompt


def test_validator_prompt_allows_command_browser_and_computer_use_validation(tmp_path: Path) -> None:
    result = _make_run_result(tmp_path)
    validator_dir = tmp_path / "validator"
    validator_dir.mkdir()

    prompt = build_validator_prompt(result, validator_dir)

    assert "command-line checks" in prompt
    assert "browser automation" in prompt
    assert "computer-use inspection" in prompt
    assert "screenshots, videos, traces" in prompt
