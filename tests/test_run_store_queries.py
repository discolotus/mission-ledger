from pathlib import Path

from agent_orchestrator.core.models import Artifact, RunResult
from agent_orchestrator.core.run_store import RunStore
from agent_orchestrator.issue_sources.local_files import issue_from_task_file


def make_result(tmp_path: Path, issue_id: str, *, status: str = "pass", changed: tuple[str, ...] = ("a.py",)) -> RunResult:
    task = tmp_path / f"{issue_id}.md"
    task.write_text(f"# {issue_id}\n", encoding="utf-8")
    issue = issue_from_task_file(issue_id, task)
    return RunResult(
        issue=issue,
        agent="noop",
        status=status,  # type: ignore[arg-type]
        workspace=tmp_path / issue_id,
        run_dir=tmp_path / "runs" / issue_id,
        branch=f"runner/{issue_id}",
        base_sha="abc",
        head_sha="def",
        command=("noop",),
        agent_exit_code=0 if status == "pass" else 1,
        timed_out=False,
        validation={"git diff --check": 0 if status == "pass" else 1},
        diff_stat="1 file changed",
        changed_files=changed,
        artifacts=(Artifact("evidence", "evidence", tmp_path / "evidence.md"),),
        notes="ok",
        mission_id="mission-1",
        milestone_id="M001",
        feature_task_id="F001",
        run_role="worker",
    )


def test_list_runs_filters_and_orders_recent_runs(tmp_path: Path) -> None:
    store = RunStore(tmp_path / "runs.db")
    try:
        store.record_run("run-1", make_result(tmp_path, "ONE", status="failed"))
        store.record_run("run-2", make_result(tmp_path, "TWO", status="pass"))
        runs = store.list_runs(limit=10, status="pass")
    finally:
        store.close()

    assert [run["run_id"] for run in runs] == ["run-2"]
    assert runs[0]["issue_id"] == "TWO"
    assert runs[0]["validator_status"] == "not_run"
    assert runs[0]["mission_id"] == "mission-1"


def test_get_run_returns_artifacts_and_missing_run(tmp_path: Path) -> None:
    store = RunStore(tmp_path / "runs.db")
    try:
        store.record_run("run-1", make_result(tmp_path, "ONE"))
        run = store.get_run("run-1")
        missing = store.get_run("missing")
    finally:
        store.close()

    assert missing is None
    assert run is not None
    assert run["run_id"] == "run-1"
    assert run["changed_file_count"] == 1
    assert run["artifacts"] == [
        {
            "type": "evidence",
            "label": "evidence",
            "path": str(tmp_path / "evidence.md"),
            "url": None,
            "mime_type": None,
        }
    ]


def test_latest_runs_by_issue(tmp_path: Path) -> None:
    store = RunStore(tmp_path / "runs.db")
    try:
        store.record_run("run-1", make_result(tmp_path, "ONE"))
        store.record_run("run-2", make_result(tmp_path, "TWO"))
        runs = store.latest_runs_by_issue("ONE")
    finally:
        store.close()

    assert [run["run_id"] for run in runs] == ["run-1"]
