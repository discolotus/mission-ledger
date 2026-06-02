from pathlib import Path

from agent_orchestrator.core.models import BehaviorCheck, BehaviorResult, RunResult


def test_behavior_check_to_json() -> None:
    check = BehaviorCheck(
        name="export smoke",
        command="python3 scripts/export_smoke.py",
        expected_artifacts=("out/export.json", "out/export.png"),
        timeout_seconds=30,
    )

    assert check.to_json() == {
        "name": "export smoke",
        "command": "python3 scripts/export_smoke.py",
        "expected_artifacts": ["out/export.json", "out/export.png"],
        "timeout_seconds": 30,
    }


def test_behavior_result_to_json() -> None:
    result = BehaviorResult(
        name="export smoke",
        status="pass",
        command="python3 scripts/export_smoke.py",
        exit_code=0,
        timed_out=False,
        log_path=Path("/tmp/run/behavior/export-smoke.log"),
        artifacts=(Path("/tmp/run/behavior/export.json"),),
        missing_artifacts=(),
        notes="captured export artifact",
    )

    assert result.to_json() == {
        "name": "export smoke",
        "status": "pass",
        "command": "python3 scripts/export_smoke.py",
        "exit_code": 0,
        "timed_out": False,
        "log_path": "/tmp/run/behavior/export-smoke.log",
        "artifacts": ["/tmp/run/behavior/export.json"],
        "missing_artifacts": [],
        "notes": "captured export artifact",
    }


def test_run_result_behavior_results_in_to_json(tmp_path: Path) -> None:
    from agent_orchestrator.core.models import (
        Handoff,
        NormalizedIssue,
        RunResult,
    )

    issue = NormalizedIssue(source="local", external_id="T-1", title="t", body="b", url=None)
    result = RunResult(
        issue=issue,
        agent="noop",
        status="pass",
        workspace=tmp_path,
        run_dir=tmp_path,
        branch="b",
        base_sha="abc",
        head_sha=None,
        command=("noop",),
        agent_exit_code=0,
        timed_out=False,
        validation={},
        diff_stat="",
        changed_files=(),
        behavior_results=(
            BehaviorResult(
                name="smoke",
                status="pass",
                command="echo ok",
                exit_code=0,
            ),
        ),
    )
    data = result.to_json()
    assert data["behavior_results"][0]["name"] == "smoke"
    assert data["behavior_results"][0]["status"] == "pass"
