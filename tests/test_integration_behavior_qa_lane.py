"""End-to-end proof: worker → behavior QA → validator → evidence."""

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


def test_full_behavior_qa_lane(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    init_repo(repo)

    task = tmp_path / "task.md"
    task.write_text("## Acceptance Criteria\n- [ ] [behavior] command writes artifact\n")
    workspace_root = tmp_path / "workspaces"

    result = subprocess.run(
        [
            sys.executable,
            "-m", "agent_orchestrator.cli", "run-local",
            "--agent", "noop",
            "--issue-id", "BEHAVIOR-FULL",
            "--repo", str(repo),
            "--workspace-root", str(workspace_root),
            "--task-file", str(task),
            "--behavior-check", "python3 -c \"from pathlib import Path; Path('out').mkdir(); Path('out/report.json').write_text('{\\\"ok\\\": true}')\"",
            "--behavior-artifact", "out/report.json",
            "--validator-agent", "noop-validator",
        ],
        text=True,
        capture_output=True,
        check=False,
        cwd=str(PROJECT_ROOT),
    )

    assert result.returncode == 0, f"CLI failed:\n{result.stderr}"
    data = json.loads(result.stdout)

    # 1. Behavior status is pass
    assert len(data["behavior_results"]) == 1
    assert data["behavior_results"][0]["status"] == "pass"

    # 2. Behavior artifact manifest exists
    run_dir = Path(data["run_dir"])
    manifest_path = run_dir / "behavior" / "behavior-artifacts.json"
    assert manifest_path.exists(), f"Expected manifest at {manifest_path}"

    # 3. Artifact captured into behavior/artifacts/ with typed name
    artifacts_dir = run_dir / "behavior" / "artifacts"
    assert artifacts_dir.exists()
    captured_files = list(artifacts_dir.iterdir())
    assert len(captured_files) == 1
    assert captured_files[0].suffix == ".json"
    copied_artifact = captured_files[0]

    # 4. Manifest references the artifact as captured with sha256
    manifest_data = json.loads(manifest_path.read_text())
    assert manifest_data["schema_version"] == "1"
    assert len(manifest_data["artifacts"]) == 1
    art = manifest_data["artifacts"][0]
    assert art["capture_status"] == "captured"
    assert art["kind"] == "json_report"
    assert art["sha256"] is not None
    assert art["size_bytes"] is not None

    # 5. run.json references manifest path
    assert data["behavior_artifact_manifest_path"] is not None
    assert data["behavior_artifact_manifest_path"].endswith("behavior-artifacts.json")

    # 6. evidence.md contains ## Behavior QA and the artifact path
    evidence_path = run_dir / "evidence.md"
    assert evidence_path.exists()
    evidence_text = evidence_path.read_text()
    assert "## Behavior QA" in evidence_text
    assert str(copied_artifact) in evidence_text

    # 7. evidence.md shows artifact metadata (kind, size, sha256 prefix)
    assert "json_report" in evidence_text
    assert "sha256:" in evidence_text

    # 8. Validator TASK.md contains ## Behavior QA artifacts and manifest ref
    validator_task = run_dir / "validator" / "TASK.md"
    assert validator_task.exists()
    validator_task_text = validator_task.read_text()
    assert "## Behavior QA artifacts" in validator_task_text
    assert "behavior-artifacts.json" in validator_task_text

    # 9. Validator ran
    assert data["validator_run"] is not None
