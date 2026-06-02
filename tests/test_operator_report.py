from pathlib import Path

from agent_orchestrator.cli import main
from agent_orchestrator.core.mission.state import MissionStateStore
from agent_orchestrator.core.models import RunResult
from agent_orchestrator.core.operator.report import render_operator_report
from agent_orchestrator.core.run_store import RunStore
from agent_orchestrator.issue_sources.local_files import issue_from_task_file


def test_operator_report_contains_runs_conflicts_and_next_commands() -> None:
    report = render_operator_report(
        runs=(
            {
                "run_id": "run-1",
                "status": "pass",
                "issue_id": "ISSUE-1",
                "validator_status": "pass",
                "changed_file_count": 2,
                "evidence_path": "/tmp/evidence.md",
                "run_dir": "/tmp/run-1",
            },
        ),
        conflicts={"shared.py": ["run-1", "run-2"]},
    )

    assert "# Operator Report" in report
    assert "`run-1` `pass` issue `ISSUE-1`" in report
    assert "`shared.py` touched by `run-1`, `run-2`" in report
    assert "mission-summary" in report


def test_operator_report_cli_loads_mission_summaries(tmp_path: Path, capsys) -> None:
    runs_db = tmp_path / "runs.db"
    task = tmp_path / "ISSUE-1.md"
    task.write_text("# Issue\n", encoding="utf-8")
    issue = issue_from_task_file("ISSUE-1", task)
    result = RunResult(
        issue=issue,
        agent="noop",
        status="pass",
        workspace=tmp_path / "workspace",
        run_dir=tmp_path / "runs" / "run-1",
        branch="runner/ISSUE-1",
        base_sha="abc",
        head_sha="def",
        command=("noop",),
        agent_exit_code=0,
        timed_out=False,
        validation={},
        diff_stat="",
        changed_files=(),
        artifacts=(),
    )
    store = RunStore(runs_db)
    try:
        store.record_run("run-1", result)
    finally:
        store.close()

    mission_root = tmp_path / "_missions"
    mission_store = MissionStateStore(mission_root, "mission-1")
    mission_store.save_mission({"title": "Export CSV", "goal": "ship export"})
    mission_store.save_mission_state({"status": "running", "current_milestone_id": "M001"})
    mission_store.save_milestones(())
    mission_store.save_feature_tasks(())
    mission_store.save_validation_contract(())
    mission_store.save_discovered_issues(())

    assert (
        main(
            [
                "operator-report",
                "--runs-db",
                str(runs_db),
                "--mission-root",
                str(mission_root),
                "--mission-id",
                "mission-1",
            ]
        )
        == 0
    )
    report = capsys.readouterr().out
    assert "`mission-1` `running`" in report
    assert "ship export" in report
