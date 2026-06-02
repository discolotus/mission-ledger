"""Regression tests for North-Star gap closure control surfaces."""

import json
import subprocess
import sys
from pathlib import Path

from agent_orchestrator import cli
from agent_orchestrator.core import local_runner
from agent_orchestrator.core.mission.validation import aggregate_milestone_verdict
from agent_orchestrator.core.models import Artifact, NormalizedIssue, RunConfig, RunResult, ValidationAssertion
from agent_orchestrator.core.run_store import RunStore
from agent_orchestrator.core.validate_run import validate_existing_run

PROJECT_ROOT = Path(__file__).parent.parent


def init_repo(path: Path) -> None:
    path.mkdir()
    subprocess.run(["git", "init", "--quiet"], cwd=path, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=path, check=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=path, check=True)
    (path / "README.md").write_text("# repo\n")
    subprocess.run(["git", "add", "README.md"], cwd=path, check=True)
    subprocess.run(["git", "commit", "--quiet", "-m", "init"], cwd=path, check=True)


def test_validation_contract_ledger_records_latest_verdict(tmp_path: Path) -> None:
    (tmp_path / "validation_contract.json").write_text(json.dumps({
        "schema_version": "1",
        "mission_id": "m1",
        "assertions": [{"id": "AC-1", "statement": "works", "source": "test", "required": True, "method": "scrutiny", "status": "untested", "evidence": []}],
    }))
    run = tmp_path / "run.json"
    run.write_text(json.dumps({"validator_run": {"verdicts": [{"assertion_id": "AC-1", "status": "pass", "required": True, "evidence": "validator checked diff"}]}}))

    verdict = aggregate_milestone_verdict(
        mission_dir=tmp_path,
        mission_id="m1",
        milestone_id="M001",
        required_assertion_ids=("AC-1",),
        run_json_paths=(run,),
    )

    assert verdict.status == "passed"
    assertion = json.loads((tmp_path / "validation_contract.json").read_text())["assertions"][0]
    assert assertion["status"] == "pass"
    assert assertion["latest_verdict"]["assertion_id"] == "AC-1"
    assert "validator checked diff" in assertion["evidence"]


def test_strict_handoff_policy_fails_missing_handoff(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    init_repo(repo)
    task = tmp_path / "task.md"
    task.write_text("noop")
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "agent_orchestrator.cli",
            "run-local",
            "--agent",
            "noop",
            "--issue-id",
            "HANDOFF-1",
            "--repo",
            str(repo),
            "--workspace-root",
            str(tmp_path / "workspaces"),
            "--task-file",
            str(task),
            "--strict-handoff",
        ],
        cwd=PROJECT_ROOT,
        text=True,
        capture_output=True,
        check=False,
    )

    assert result.returncode == 1
    data = json.loads(result.stdout)
    assert data["status"] == "failed"
    assert data["handoff"]["present"] is False
    assert "Required handoff" in data["notes"]


def test_prompt_bundle_status_cli_exposes_role_mapping(tmp_path: Path, capsys) -> None:
    cfg = tmp_path / "orchestrator.json"
    cfg.write_text(json.dumps({"prompt_bundle": {"path": str(PROJECT_ROOT / "prompts" / "mission"), "id": "mission", "version": "test"}}))

    assert cli.main(["prompt-bundle-status", "--config", str(cfg), "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["id"] == "mission"
    assert "worker" in data["role_mappings"]
    assert data["line_budget_exceeded"] is False


def test_list_missions_cli_summarizes_canonical_mission(tmp_path: Path, capsys) -> None:
    mission_dir = tmp_path / "_missions" / "m1"
    mission_dir.mkdir(parents=True)
    (mission_dir / "mission.json").write_text(json.dumps({"schema_version": "1", "mission_id": "m1", "goal": "Ship", "status": "approved", "approved": True}))
    (mission_dir / "mission_state.json").write_text(json.dumps({"schema_version": "1", "mission_id": "m1", "status": "running"}))
    (mission_dir / "milestones.json").write_text(json.dumps({"schema_version": "1", "mission_id": "m1", "milestones": []}))
    (mission_dir / "feature-tasks.json").write_text(json.dumps({"schema_version": "1", "mission_id": "m1", "feature_tasks": []}))
    (mission_dir / "validation_contract.json").write_text(json.dumps({"schema_version": "1", "mission_id": "m1", "assertions": []}))
    (mission_dir / "discovered-issues.json").write_text(json.dumps({"schema_version": "1", "mission_id": "m1", "issues": []}))

    assert cli.main(["list-missions", "--mission-root", str(tmp_path / "_missions"), "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["missions"][0]["mission_id"] == "m1"
    assert data["missions"][0]["status"] == "running"


def test_land_batch_help_and_validate_run_help_are_registered(capsys) -> None:
    for command in ("land-batch", "validate-run"):
        try:
            cli.main([command, "--help"])
        except SystemExit as exc:
            assert exc.code == 0
        assert command in capsys.readouterr().out


def test_validate_existing_run_writes_standalone_validator_artifacts(tmp_path: Path, monkeypatch) -> None:
    repo = tmp_path / "repo"
    init_repo(repo)

    def fake_agent_command(agent, workspace, prompt_file, *, max_turns):
        if agent == "worker":
            return [
                "python3",
                "-c",
                "import json; open('handoff.json','w').write(json.dumps({'schema_version':'1','completed':[],'not_completed':[],'commands_run':[],'acceptance_criteria_status':[],'risks':[],'followups':[]}))",
            ]
        return [
            "python3",
            "-c",
            "import json; open('validator.json','w').write(json.dumps({'summary':'ok','verdicts':[{'assertion_id':'AC-001','status':'pass','evidence':'diff reviewed'}],'repair_required':False,'repair_instructions':''}))",
        ]

    monkeypatch.setattr(local_runner, "build_agent_command", fake_agent_command)
    result = local_runner.run_local(
        RunConfig(
            issue=NormalizedIssue(
                source="local",
                external_id="VAL-1",
                title="Validate me",
                body="Implement the thing",
                validation_contract=(ValidationAssertion(id="AC-001", statement="Thing works", source="test"),),
            ),
            agent="worker",
            repo=repo,
            workspace_root=tmp_path / "ws",
            validation_commands=("git diff --check",),
        )
    )
    assert result.validator_run is None

    updated, validator_run = validate_existing_run(run_dir=result.run_dir, validator_agent="validator", strict=True)

    assert updated.status == "pass"
    assert validator_run.status == "pass"
    assert (result.run_dir / "validator" / "TASK.md").exists()
    persisted = json.loads((result.run_dir / "run.json").read_text())
    assert persisted["validator_run"]["verdicts"][0]["assertion_id"] == "AC-001"



def _git(repo: Path, *args: str) -> str:
    completed = subprocess.run(("git", *args), cwd=repo, text=True, capture_output=True, check=True)
    return completed.stdout.strip()


def _format_patch(repo: Path, tmp_path: Path, branch: str, rel: str, text: str) -> Path:
    _git(repo, "checkout", "main")
    _git(repo, "checkout", "-b", branch)
    (repo / rel).write_text(text, encoding="utf-8")
    _git(repo, "add", rel)
    _git(repo, "commit", "-m", branch)
    patch = tmp_path / f"{branch}.patch"
    patch.write_text(_git(repo, "format-patch", "main", "--stdout"), encoding="utf-8")
    _git(repo, "checkout", "main")
    return patch


def _record_merge_candidate(store: RunStore, repo: Path, run_id: str, patch: Path, changed: tuple[str, ...]) -> None:
    run_dir = repo.parent / "runs" / run_id
    run_dir.mkdir(parents=True)
    (run_dir / "diff.patch").write_text(patch.read_text(encoding="utf-8"), encoding="utf-8")
    issue = NormalizedIssue(source="local", external_id=run_id, title=run_id, body="merge candidate")
    store.record_run(
        run_id,
        RunResult(
            issue=issue,
            agent="noop",
            status="pass",
            workspace=repo,
            run_dir=run_dir,
            branch=f"runner/{run_id}",
            base_sha="base",
            head_sha="head",
            command=("noop",),
            agent_exit_code=0,
            timed_out=False,
            validation={"git diff --check": 0},
            diff_stat="1 file changed",
            changed_files=changed,
            artifacts=(Artifact("diff", "diff", run_dir / "diff.patch"),),
            notes="ok",
        ),
    )


def test_land_batch_cli_lands_passed_candidates_and_writes_queue_index(tmp_path: Path, capsys) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "--initial-branch=main")
    _git(repo, "config", "user.email", "test@example.com")
    _git(repo, "config", "user.name", "Test User")
    (repo / "base.txt").write_text("base\n", encoding="utf-8")
    _git(repo, "add", "base.txt")
    _git(repo, "commit", "-m", "base")
    patch1 = _format_patch(repo, tmp_path, "candidate-1", "one.txt", "one\n")
    patch2 = _format_patch(repo, tmp_path, "candidate-2", "two.txt", "two\n")

    store = RunStore(tmp_path / "runs.db")
    try:
        _record_merge_candidate(store, repo, "run-1", patch1, ("one.txt",))
        _record_merge_candidate(store, repo, "run-2", patch2, ("two.txt",))
    finally:
        store.close()

    integration_root = tmp_path / "integration"
    assert cli.main([
        "land-batch",
        "--runs-db", str(tmp_path / "runs.db"),
        "--integration-root", str(integration_root),
        "--base", "main",
        "--limit", "2",
        "--json",
    ]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert [attempt["status"] for attempt in payload["attempts"]] == ["landed", "landed"]
    index = json.loads((integration_root / "merge-queue-index.json").read_text(encoding="utf-8"))
    assert [attempt["run_id"] for attempt in index["attempts"]] == ["run-1", "run-2"]
    assert (integration_root / "one.txt").read_text(encoding="utf-8") == "one\n"
    assert (integration_root / "two.txt").read_text(encoding="utf-8") == "two\n"
