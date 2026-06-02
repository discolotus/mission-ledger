import json
import subprocess
from pathlib import Path

from agent_orchestrator.cli import main
from agent_orchestrator.core.models import RunResult
from agent_orchestrator.core.run_store import RunStore
from agent_orchestrator.issue_sources.local_files import issue_from_task_file
from agent_orchestrator.merge.queue import (
    IntegrationCandidate,
    MergeAttempt,
    land_integration_branch,
    prepare_integration_workspace,
)
from agent_orchestrator.merge.repair import write_conflict_packet


def _git(repo: Path, *args: str) -> str:
    completed = subprocess.run(("git", *args), cwd=repo, text=True, capture_output=True, check=True)
    return completed.stdout.strip()


def _init_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "--initial-branch=main")
    _git(repo, "config", "user.email", "test@example.com")
    _git(repo, "config", "user.name", "Test User")
    (repo / "app.txt").write_text("base\n", encoding="utf-8")
    _git(repo, "add", "app.txt")
    _git(repo, "commit", "-m", "base")
    return repo


def _diff_patch(repo: Path, tmp_path: Path, branch: str, content: str) -> Path:
    _git(repo, "checkout", "main")
    _git(repo, "checkout", "-b", branch)
    (repo / "app.txt").write_text(content, encoding="utf-8")
    patch = tmp_path / f"{branch}.diff.patch"
    patch.write_text(_git(repo, "diff", "main") + "\n", encoding="utf-8")
    _git(repo, "reset", "--hard")
    _git(repo, "checkout", "main")
    return patch


def _run_result(tmp_path: Path, repo: Path, run_id: str, run_dir: Path) -> RunResult:
    task = tmp_path / f"{run_id}.md"
    task.write_text(f"# {run_id}\n", encoding="utf-8")
    return RunResult(
        issue=issue_from_task_file(run_id, task),
        agent="noop",
        status="pass",
        workspace=repo,
        run_dir=run_dir,
        branch=f"runner/{run_id}",
        base_sha="abc",
        head_sha="def",
        command=("noop",),
        agent_exit_code=0,
        timed_out=False,
        validation={"git diff --check": 0},
        diff_stat="app.txt | 1 +",
        changed_files=("app.txt",),
    )


def test_merge_attempt_serializes_required_fields() -> None:
    attempt = MergeAttempt(
        run_id="run-1",
        status="landed",
        base_ref="main",
        integration_branch="ao/integration/run-1",
        changed_files=("app.txt",),
        validation={"python -m pytest": 0},
        validation_status="pass",
    )

    data = attempt.to_json()

    assert data["run_id"] == "run-1"
    assert data["changed_files"] == ["app.txt"]
    assert data["validation_status"] == "pass"


def test_prepare_integration_workspace_refuses_dirty_clone(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    integration = prepare_integration_workspace(repo=repo, integration_root=tmp_path / "integration", base_ref="main")
    (integration / "dirty.txt").write_text("dirty\n", encoding="utf-8")

    try:
        prepare_integration_workspace(repo=repo, integration_root=integration, base_ref="main")
    except ValueError as exc:
        assert "dirty integration workspace" in str(exc)
    else:
        raise AssertionError("expected dirty workspace refusal")


def test_land_run_writes_attempt_validation_and_conflict_packets(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    run_dir = tmp_path / "runs" / "run-1"
    patch = _diff_patch(repo, tmp_path, "run-1-branch", "changed\n")
    candidate = IntegrationCandidate(run_id="run-1", patch_path=patch, run_dir=run_dir, changed_files=("app.txt",))

    attempts = land_integration_branch(
        repo=repo,
        base_branch="main",
        integration_branch="ao/integration/run-1",
        candidates=(candidate,),
        validation_commands=("test -f app.txt",),
    )

    assert attempts[0].status == "landed"
    assert (run_dir / "merge" / "attempt.json").exists()
    assert (run_dir / "merge" / "validation" / "01.stdout.txt").exists()
    assert json.loads((run_dir / "merge" / "attempt.json").read_text(encoding="utf-8"))["status"] == "landed"


def test_conflict_attempt_json_keeps_full_attempt_context(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    first_patch = _diff_patch(repo, tmp_path, "run-1-branch", "first\n")
    second_patch = _diff_patch(repo, tmp_path, "run-2-branch", "second\n")
    run_dir = tmp_path / "runs" / "run-2"

    attempts = land_integration_branch(
        repo=repo,
        base_branch="main",
        integration_branch="ao/integration/conflict",
        candidates=(
            IntegrationCandidate(run_id="run-1", patch_path=first_patch, changed_files=("app.txt",)),
            IntegrationCandidate(run_id="run-2", patch_path=second_patch, run_dir=run_dir, changed_files=("app.txt",)),
        ),
        validation_commands=("test -f app.txt",),
    )

    assert attempts[1].status == "conflicted"
    data = json.loads((run_dir / "merge" / "attempt.json").read_text(encoding="utf-8"))
    assert data["base_ref"] == "main"
    assert data["integration_branch"] == "ao/integration/conflict"
    assert data["conflict_files"] == ["app.txt"]
    assert data["repair_task_path"].endswith("REPAIR_TASK.md")


def test_allow_non_passing_debug_landing(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    patch = _diff_patch(repo, tmp_path, "run-1-branch", "debug\n")

    attempts = land_integration_branch(
        repo=repo,
        base_branch="main",
        integration_branch="ao/integration/debug",
        candidates=(IntegrationCandidate(run_id="run-1", patch_path=patch, status="fail"),),
        validation_commands=("test -f app.txt",),
        allow_non_passing=True,
    )

    assert attempts[0].status == "landed"


def test_write_conflict_packet_renders_scope_warning(tmp_path: Path) -> None:
    packet, repair = write_conflict_packet(
        merge_dir=tmp_path / "merge",
        run_id="run-2",
        base_ref="main",
        patch_path=tmp_path / "diff.patch",
        conflict_files=("app.txt",),
        git_status="UU app.txt",
        command_output="patch failed",
    )

    assert json.loads(packet.read_text(encoding="utf-8"))["conflict_files"] == ["app.txt"]
    assert "Repair only conflict-related files" in repair.read_text(encoding="utf-8")


def test_land_run_cli_and_merge_status(tmp_path: Path, capsys) -> None:
    repo = _init_repo(tmp_path)
    run_dir = tmp_path / "runs" / "run-1"
    run_dir.mkdir(parents=True)
    (run_dir / "diff.patch").write_text(_diff_patch(repo, tmp_path, "run-1-branch", "cli\n").read_text(encoding="utf-8"), encoding="utf-8")
    db_path = tmp_path / "runs.db"
    store = RunStore(db_path)
    try:
        store.record_run("run-1", _run_result(tmp_path, repo, "run-1", run_dir))
    finally:
        store.close()

    assert main(["merge-status", "--runs-db", str(db_path)]) == 0
    assert "Passed candidates" in capsys.readouterr().out

    assert main([
        "land-run",
        "--run-id", "run-1",
        "--runs-db", str(db_path),
        "--integration-root", str(tmp_path / "integration"),
        "--base", "main",
        "--validate", "test -f app.txt",
    ]) == 0
    output = capsys.readouterr().out
    assert "run-1: landed" in output
    assert (run_dir / "merge" / "attempt.json").exists()
