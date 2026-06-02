import subprocess
from pathlib import Path

from agent_orchestrator.merge.queue import IntegrationCandidate, land_integration_branch


def _git(repo: Path, *args: str) -> str:
    completed = subprocess.run(
        ("git", *args), cwd=repo, text=True, capture_output=True, check=True
    )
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


def _candidate_patch(
    repo: Path,
    tmp_path: Path,
    branch: str,
    content: str,
    relative_path: str = "app.txt",
) -> Path:
    _git(repo, "checkout", "main")
    _git(repo, "checkout", "-b", branch)
    (repo / relative_path).write_text(content, encoding="utf-8")
    _git(repo, "add", relative_path)
    _git(repo, "commit", "-m", branch)
    patch_path = tmp_path / f"{branch}.patch"
    patch_path.write_text(_git(repo, "format-patch", "main", "--stdout"), encoding="utf-8")
    _git(repo, "checkout", "main")
    return patch_path


def test_land_integration_branch_applies_candidates_and_validates_each_one(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    first_patch = _candidate_patch(repo, tmp_path, "run-1-branch", "first\n", "first.txt")
    second_patch = _candidate_patch(repo, tmp_path, "run-2-branch", "second\n", "second.txt")

    attempts = land_integration_branch(
        repo=repo,
        base_branch="main",
        integration_branch="integration/test",
        candidates=(
            IntegrationCandidate(run_id="run-1", patch_path=first_patch),
            IntegrationCandidate(run_id="run-2", patch_path=second_patch),
        ),
        validation_commands=("test -f app.txt",),
    )

    assert [attempt.status for attempt in attempts] == ["landed", "landed"]
    assert [attempt.validation for attempt in attempts] == [
        {"test -f app.txt": 0},
        {"test -f app.txt": 0},
    ]
    assert _git(repo, "branch", "--show-current") == "integration/test"
    assert (repo / "first.txt").read_text(encoding="utf-8") == "first\n"
    assert (repo / "second.txt").read_text(encoding="utf-8") == "second\n"


def test_land_integration_branch_rolls_back_validation_failure_and_continues(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    failing_patch = _candidate_patch(repo, tmp_path, "run-1-branch", "base\nbad\n")
    passing_patch = _candidate_patch(repo, tmp_path, "run-2-branch", "base\ngood\n")

    attempts = land_integration_branch(
        repo=repo,
        base_branch="main",
        integration_branch="integration/test",
        candidates=(
            IntegrationCandidate(run_id="run-1", patch_path=failing_patch),
            IntegrationCandidate(run_id="run-2", patch_path=passing_patch),
        ),
        validation_commands=("! grep -q bad app.txt",),
    )

    assert [attempt.status for attempt in attempts] == ["validation_failed", "landed"]
    assert attempts[0].validation == {"! grep -q bad app.txt": 1}
    assert attempts[1].validation == {"! grep -q bad app.txt": 0}
    assert (repo / "app.txt").read_text(encoding="utf-8") == "base\ngood\n"


def test_land_integration_branch_records_conflict_context_and_continues(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    first_patch = _candidate_patch(repo, tmp_path, "run-1-branch", "base\nfirst\n")
    conflicting_patch = _candidate_patch(repo, tmp_path, "run-2-branch", "base\nconflict\n")

    attempts = land_integration_branch(
        repo=repo,
        base_branch="main",
        integration_branch="integration/test",
        candidates=(
            IntegrationCandidate(run_id="run-1", patch_path=first_patch),
            IntegrationCandidate(run_id="run-2", patch_path=conflicting_patch),
        ),
        validation_commands=("test -f app.txt",),
    )

    assert [attempt.status for attempt in attempts] == ["landed", "conflicted"]
    assert attempts[1].conflict_files == ("app.txt",)
    assert "Patch failed" in attempts[1].notes or "patch does not apply" in attempts[1].notes
    assert (repo / "app.txt").read_text(encoding="utf-8") == "base\nfirst\n"
