import json
from pathlib import Path

from agent_orchestrator.cli import main
from agent_orchestrator.core.models import Artifact, RunResult
from agent_orchestrator.core.run_store import RunStore
from agent_orchestrator.issue_sources.local_files import issue_from_task_file


def make_result(tmp_path: Path, issue_id: str) -> RunResult:
    task = tmp_path / f"{issue_id}.md"
    task.write_text(f"# {issue_id}\n", encoding="utf-8")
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
        diff_stat="1 file changed",
        changed_files=("src/app.py",),
        artifacts=(Artifact("evidence", "evidence", tmp_path / "evidence.md"),),
        notes="ok",
    )


def seed_db(tmp_path: Path) -> Path:
    db_path = tmp_path / "runs.db"
    run_dir = tmp_path / "runs" / "ISSUE-1"
    behavior_dir = run_dir / "behavior"
    behavior_dir.mkdir(parents=True)
    (behavior_dir / "behavior-artifacts.json").write_text(
        json.dumps({"run_id": "run-1", "artifacts": [{"artifact_id": "A001", "capture_status": "captured"}]}),
        encoding="utf-8",
    )
    store = RunStore(db_path)
    try:
        store.record_run("run-1", make_result(tmp_path, "ISSUE-1"))
    finally:
        store.close()
    return db_path


def test_list_runs_text_and_json(tmp_path: Path, capsys) -> None:
    db_path = seed_db(tmp_path)

    assert main(["list-runs", "--runs-db", str(db_path)]) == 0
    text = capsys.readouterr().out
    assert "run-1" in text
    assert "ISSUE-1" in text
    assert "available" in text
    assert "CHANGED" in text
    assert "1" in text
    assert str(tmp_path / "evidence.md") in text
    assert str(tmp_path / "runs" / "ISSUE-1") in text

    assert main(["list-runs", "--runs-db", str(db_path), "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["runs"][0]["run_id"] == "run-1"


def test_show_run_text_and_missing(tmp_path: Path, capsys) -> None:
    db_path = seed_db(tmp_path)

    assert main(["show-run", "--run-id", "run-1", "--runs-db", str(db_path)]) == 0
    text = capsys.readouterr().out
    assert "Run: run-1" in text
    assert "Evidence:" in text
    assert str(tmp_path / "evidence.md") in text

    assert main(["show-run", "--run-id", "missing", "--runs-db", str(db_path)]) == 2


def test_read_only_status_commands_reject_missing_db(tmp_path: Path, capsys) -> None:
    missing = tmp_path / "missing" / "runs.db"

    assert main(["list-runs", "--runs-db", str(missing)]) == 2

    captured = capsys.readouterr()
    assert "runs DB does not exist" in captured.err
    assert not missing.exists()


def test_show_artifacts_from_run_dir(tmp_path: Path, capsys) -> None:
    run_dir = tmp_path / "runs" / "run-1"
    run_dir.mkdir(parents=True)
    (run_dir / "behavior").mkdir()
    (run_dir / "behavior" / "behavior-artifacts.json").write_text(
        json.dumps(
            {
                "run_id": "run-1",
                "artifacts": [
                    {
                        "artifact_id": "A001",
                        "kind": "screenshot",
                        "label": "home page",
                        "size_bytes": 12,
                        "sha256": "abcdef1234567890",
                        "capture_status": "captured",
                        "delivery": [{"target": "origin", "status": "linked"}],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    assert main(["show-artifacts", "--run-dir", str(run_dir)]) == 0
    text = capsys.readouterr().out
    assert "screenshot home page" in text
    assert "origin:linked" in text
