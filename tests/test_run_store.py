from pathlib import Path

from agent_orchestrator.core.models import Artifact
from agent_orchestrator.core.run_store import RunStore
from agent_orchestrator.issue_sources.local_files import issue_from_task_file
from agent_orchestrator.core.models import RunResult


def make_result(tmp_path: Path, issue_id: str, changed: tuple[str, ...]) -> RunResult:
    task = tmp_path / f"{issue_id}.md"
    task.write_text(f"# {issue_id}\n")
    issue = issue_from_task_file(issue_id, task)
    return RunResult(
        issue=issue,
        agent="noop",
        status="pass",
        workspace=tmp_path / issue_id,
        run_dir=tmp_path / "runs" / issue_id,
        branch=f"runner/{issue_id}",
        base_sha="abc",
        head_sha="def",
        command=("noop",),
        agent_exit_code=0,
        timed_out=False,
        validation={"git diff --check": 0},
        diff_stat="",
        changed_files=changed,
        artifacts=(Artifact("log", "log", tmp_path / "log.txt"),),
        notes="ok",
    )


def test_changed_file_index(tmp_path: Path) -> None:
    store = RunStore(tmp_path / "runs.db")
    try:
        store.record_run("run-1", make_result(tmp_path, "ONE", ("a.py", "shared.py")))
        store.record_run("run-2", make_result(tmp_path, "TWO", ("b.py", "shared.py")))
        index = store.changed_file_index()
    finally:
        store.close()

    assert index["shared.py"] == ["run-1", "run-2"]
