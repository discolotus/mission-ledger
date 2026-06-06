from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

from agent_orchestrator.cli import main
from agent_orchestrator.issue_sources.linear import LinearClient

pytestmark = [pytest.mark.live_linear, pytest.mark.host_cli, pytest.mark.slow]


def _required_env(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        pytest.skip(f"{name} is required for live Linear tests")
    return value


def _init_repo(repo: Path) -> None:
    repo.mkdir(parents=True)
    subprocess.run(
        ["git", "init", "--initial-branch=main"],
        cwd=repo,
        text=True,
        capture_output=True,
        check=True,
    )
    subprocess.run(
        ["git", "config", "user.email", "linear-smoke@example.test"],
        cwd=repo,
        check=True,
    )
    subprocess.run(["git", "config", "user.name", "Linear Smoke"], cwd=repo, check=True)
    (repo / "README.md").write_text("# Linear live smoke\n", encoding="utf-8")
    subprocess.run(["git", "add", "README.md"], cwd=repo, check=True)
    subprocess.run(
        ["git", "commit", "-m", "Initial Linear smoke fixture"],
        cwd=repo,
        text=True,
        capture_output=True,
        check=True,
    )


def test_live_linear_run_publishes_evidence_without_unapproved_state_mutation(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _required_env("LINEAR_API_KEY")
    issue_id = _required_env("AO_TEST_LINEAR_ISSUE_ID")

    issue = LinearClient.from_env().get_issue(issue_id)
    assert issue.source == "linear"
    assert issue.external_id

    repo = tmp_path / "repo"
    workspace_root = tmp_path / "workspaces"
    runs_db = tmp_path / "runs.db"
    _init_repo(repo)

    args = [
        "run-linear",
        "--issue-id",
        issue_id,
        "--agent",
        "noop",
        "--repo",
        str(repo),
        "--workspace-root",
        str(workspace_root),
        "--runs-db",
        str(runs_db),
        "--publish-evidence",
    ]
    allow_state_mutation = os.environ.get("AO_TEST_ALLOW_LINEAR_STATE_MUTATION") == "1"
    if allow_state_mutation:
        args.extend(["--move-to-review", "--close-done"])

    code = main(args)
    captured = capsys.readouterr()

    assert code == 0, captured.err
    payload = json.loads(captured.out)
    assert payload["status"] == "pass"
    assert Path(payload["run_dir"]).exists()
    assert runs_db.exists()

    mutations = payload["tracker_mutations"]
    assert any(
        mutation["action"] == "publish_evidence" and mutation["status"] == "success"
        for mutation in mutations
    )
    state_actions = {
        mutation["action"]
        for mutation in mutations
        if mutation["action"] in {"move_to_review", "close_done"}
    }
    if allow_state_mutation:
        assert state_actions == {"move_to_review", "close_done"}
    else:
        assert state_actions == set()
