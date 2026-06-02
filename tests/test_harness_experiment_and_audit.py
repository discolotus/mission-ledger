from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

from agent_orchestrator.core.audit import audit_runs
from agent_orchestrator.core.experiments import HarnessVariant, run_task_experiment
from agent_orchestrator.core.run_store import RunStore

PROJECT_ROOT = Path(__file__).parent.parent
STANDARD_PROJECT = PROJECT_ROOT / "tests" / "fixtures" / "standard_python_project"
SCRIPT_DIR = PROJECT_ROOT / "tests" / "fixtures" / "agent_scripts"


def _materialize_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "standard-python-project"
    shutil.copytree(STANDARD_PROJECT, repo)
    subprocess.run(["git", "init", "--quiet"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=repo, check=True)
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(["git", "commit", "--quiet", "-m", "fixture"], cwd=repo, check=True)
    return repo


def _write_config(
    path: Path,
    *,
    repo: Path,
    workspace_root: Path,
    policy_profile: str,
    validator: bool,
    delivery: bool = False,
) -> None:
    roles: dict[str, object] = {
        "worker.default": {
            "agent": "scripted-worker",
            "command_template": f"{sys.executable} {SCRIPT_DIR / 'standard_worker.py'} {{prompt_file}}",
            "timeout_seconds": 30,
            "max_turns": 1,
        }
    }
    validation: dict[str, object] = {
        "commands": [f"{sys.executable} -m pytest -q"],
        "require_handoff": policy_profile == "release-strict",
    }
    if validator:
        roles["validator.scrutiny"] = {
            "agent": "scripted-validator",
            "command_template": f"{sys.executable} {SCRIPT_DIR / 'standard_validator.py'} {{prompt_file}}",
            "timeout_seconds": 30,
            "max_turns": 1,
        }
        validation["validator_role"] = "validator.scrutiny"
        validation["strict"] = True
    payload = {
        "project": {"name": path.stem},
        "policy": {"profile": policy_profile},
        "repo": {"local_path": str(repo), "workspace_root": str(workspace_root)},
        "roles": roles,
        "validation": validation,
        "security": {"allowed_workspace_roots": [str(workspace_root.parent)]},
    }
    if delivery:
        payload["artifact_delivery"] = {"targets": [{"name": "review", "type": "fake"}]}
    path.write_text(
        json.dumps(payload, indent=2),
        encoding="utf-8",
    )


def test_harness_experiment_persists_variant_comparison_and_runs_db(tmp_path: Path) -> None:
    repo = _materialize_repo(tmp_path)
    task = tmp_path / "task.md"
    task.write_text(
        "# Fix subtract\n\n## Acceptance Criteria\n- subtract is fixed and validated by tests.\n",
        encoding="utf-8",
    )
    lean = tmp_path / "lean.json"
    strict = tmp_path / "strict.json"
    runs_db = tmp_path / "runs.db"
    _write_config(
        lean,
        repo=repo,
        workspace_root=tmp_path / "lean-workspaces",
        policy_profile="lean-smoke",
        validator=False,
    )
    _write_config(
        strict,
        repo=repo,
        workspace_root=tmp_path / "strict-workspaces",
        policy_profile="release-strict",
        validator=True,
    )

    result = run_task_experiment(
        variants=(
            HarnessVariant("lean", lean),
            HarnessVariant("strict", strict),
        ),
        issue_id="EXP-1",
        task_file=task,
        output_dir=tmp_path / "experiment",
        runs_db=runs_db,
    )

    assert (tmp_path / "experiment" / "harness-experiment.json").exists()
    assert (tmp_path / "experiment" / "harness-experiment.md").exists()
    assert [variant.status for variant in result.variants] == ["pass", "pass"]
    assert result.variants[0].policy_profile == "lean-smoke"
    assert result.variants[1].validator_status == "pass"
    store = RunStore(runs_db)
    try:
        runs = store.list_runs(limit=10)
    finally:
        store.close()
    assert len(runs) == 2
    assert {run["policy_profile"] for run in runs} == {"lean-smoke", "release-strict"}


def test_harness_audit_reports_low_signal_settings(tmp_path: Path) -> None:
    repo = _materialize_repo(tmp_path)
    task = tmp_path / "task.md"
    task.write_text("# Fix subtract\n", encoding="utf-8")
    cfg = tmp_path / "strict.json"
    runs_db = tmp_path / "runs.db"
    _write_config(
        cfg,
        repo=repo,
        workspace_root=tmp_path / "workspaces",
        policy_profile="standard",
        validator=True,
        delivery=True,
    )

    run_task_experiment(
        variants=(
            HarnessVariant("strict-a", cfg),
            HarnessVariant("strict-b", cfg),
        ),
        issue_id="AUDIT-1",
        task_file=task,
        output_dir=tmp_path / "experiment",
        runs_db=runs_db,
    )
    store = RunStore(runs_db)
    try:
        report = audit_runs(store.list_runs(limit=10))
    finally:
        store.close()

    assert report.findings
    assert "delivery-without-behavior-artifacts" in {finding.code for finding in report.findings}
