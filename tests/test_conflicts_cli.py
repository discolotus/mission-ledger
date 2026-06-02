from agent_orchestrator.cli import main
from agent_orchestrator.core.models import RunResult
from agent_orchestrator.core.run_store import RunStore
from agent_orchestrator.issue_sources.local_files import issue_from_task_file


def make_result(tmp_path, issue_id, changed):
    task = tmp_path / f"{issue_id}.md"
    task.write_text(f"# {issue_id}\n", encoding="utf-8")
    return RunResult(
        issue=issue_from_task_file(issue_id, task),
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
    )


def test_conflicts_text_and_json(tmp_path, capsys) -> None:
    db_path = tmp_path / "runs.db"
    store = RunStore(db_path)
    try:
        store.record_run("run-1", make_result(tmp_path, "ONE", ("shared.py",)))
        store.record_run("run-2", make_result(tmp_path, "TWO", ("shared.py", "other.py")))
    finally:
        store.close()

    assert main(["conflicts", "--runs-db", str(db_path)]) == 0
    text = capsys.readouterr().out
    assert "shared.py: run-1, run-2" in text

    assert main(["conflicts", "--runs-db", str(db_path), "--json"]) == 0
    assert '"shared.py"' in capsys.readouterr().out
