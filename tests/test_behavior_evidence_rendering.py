from pathlib import Path

from agent_orchestrator.core.evidence import generate_evidence
from agent_orchestrator.core.models import (
    BehaviorResult,
    Handoff,
    NormalizedIssue,
    RunResult,
)


def _make_result(tmp_path: Path, behavior_results: tuple = ()) -> RunResult:
    run_dir = tmp_path / "run_dir"
    run_dir.mkdir()
    issue = NormalizedIssue(source="local", external_id="T-1", title="Test", body="b", url=None)
    return RunResult(
        issue=issue,
        agent="noop",
        status="pass",
        workspace=tmp_path / "workspace",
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


def test_behavior_section_not_run_when_empty(tmp_path: Path) -> None:
    result = _make_result(tmp_path)
    evidence = generate_evidence(result)
    assert "## Behavior QA" in evidence
    assert "not run" in evidence


def test_behavior_section_shows_pass_result(tmp_path: Path) -> None:
    log_path = tmp_path / "command.log"
    log_path.write_text("ok\n")
    artifact_path = tmp_path / "report.json"
    artifact_path.write_text("{}")

    result = _make_result(
        tmp_path,
        behavior_results=(
            BehaviorResult(
                name="export smoke",
                status="pass",
                command="python3 check.py",
                exit_code=0,
                log_path=log_path,
                artifacts=(artifact_path,),
            ),
        ),
    )
    evidence = generate_evidence(result)
    assert "## Behavior QA" in evidence
    assert "export smoke" in evidence
    assert "pass" in evidence
    assert str(log_path) in evidence
    assert str(artifact_path) in evidence


def test_behavior_section_shows_missing_artifacts(tmp_path: Path) -> None:
    result = _make_result(
        tmp_path,
        behavior_results=(
            BehaviorResult(
                name="missing-check",
                status="failed",
                command="python3 check.py",
                exit_code=0,
                missing_artifacts=("out/report.png",),
            ),
        ),
    )
    evidence = generate_evidence(result)
    assert "## Behavior QA" in evidence
    assert "missing-check" in evidence
    assert "out/report.png" in evidence
