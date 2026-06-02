import json
import subprocess
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).parent.parent


def init_repo(path: Path) -> None:
    path.mkdir()
    subprocess.run(["git", "init"], cwd=path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=path, check=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=path, check=True)
    (path / "README.md").write_text("# repo\n")
    subprocess.run(["git", "add", "README.md"], cwd=path, check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=path, check=True, capture_output=True)


def test_run_local_executes_behavior_check_before_validator(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    init_repo(repo)
    task = tmp_path / "task.md"
    task.write_text("## Acceptance Criteria\n- [ ] [behavior] command writes artifact\n")
    workspace_root = tmp_path / "workspaces"

    result = subprocess.run(
        [
            sys.executable, "-m", "agent_orchestrator.cli", "run-local",
            "--agent", "noop",
            "--issue-id", "BEHAVIOR-CLI",
            "--repo", str(repo),
            "--workspace-root", str(workspace_root),
            "--task-file", str(task),
            "--behavior-check", "python3 -c \"from pathlib import Path; Path('out').mkdir(); Path('out/report.json').write_text('ok')\"",
            "--behavior-artifact", "out/report.json",
            "--validator-agent", "noop-validator",
        ],
        text=True,
        capture_output=True,
        check=False,
        cwd=PROJECT_ROOT,
    )

    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    assert data["behavior_results"][0]["status"] == "pass"
    assert data["validator_run"] is not None
