from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

from agent_orchestrator.core.models import Artifact, NormalizedIssue, RunResult
from agent_orchestrator.core.run_store import RunStore

PROJECT_ROOT = Path(__file__).parent.parent

pytestmark = [pytest.mark.host_cli, pytest.mark.dogfood, pytest.mark.slow]


def _run_cli(*args: str, cwd: Path = PROJECT_ROOT) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    src_path = str(PROJECT_ROOT / "src")
    env["PYTHONPATH"] = (
        src_path if not env.get("PYTHONPATH") else f"{src_path}{os.pathsep}{env['PYTHONPATH']}"
    )
    return subprocess.run(
        [sys.executable, "-m", "agent_orchestrator.cli", *args],
        cwd=cwd,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )


def _assert_ok(result: subprocess.CompletedProcess[str]) -> None:
    assert result.returncode == 0, f"stdout:\n{result.stdout}\n\nstderr:\n{result.stderr}"


def _init_repo(repo: Path) -> None:
    repo.mkdir(parents=True)
    subprocess.run(
        ["git", "init", "--initial-branch=main"],
        cwd=repo,
        text=True,
        capture_output=True,
        check=True,
    )
    subprocess.run(["git", "config", "user.email", "smoke@example.test"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "Smoke Test"], cwd=repo, check=True)
    (repo / "README.md").write_text("# Smoke fixture\n", encoding="utf-8")
    subprocess.run(["git", "add", "README.md"], cwd=repo, check=True)
    subprocess.run(
        ["git", "commit", "-m", "Initial smoke fixture"],
        cwd=repo,
        text=True,
        capture_output=True,
        check=True,
    )


def _write_scripted_worker(path: Path) -> None:
    path.write_text(
        """
from __future__ import annotations

import json
import re
from pathlib import Path

task_text = Path("TASK.md").read_text(encoding="utf-8")
is_repair = "## Validator feedback — repair required" in task_text
Path("mission_result.txt").write_text("done\\n", encoding="utf-8")
assertion_ids = sorted(set(re.findall(r"- (A\\d{3}) ", task_text))) or ["A001"]
Path("handoff.json").write_text(json.dumps({
    "schema_version": "1",
    "completed": [
        "scripted worker completed deterministic smoke mission"
    ] + (["scripted worker applied validator repair feedback"] if is_repair else []),
    "not_completed": [] if is_repair else ["validator-requested repair not applied yet"],
    "commands_run": [{"command": "write mission_result.txt", "exit_code": 0}],
    "files_changed": ["mission_result.txt"],
    "acceptance_criteria_status": [
        {
            "id": assertion_id,
            "status": "pass" if is_repair else "fail",
            "evidence": "mission_result.txt contains done"
            if is_repair else "validator must request one bounded repair first",
        }
        for assertion_id in assertion_ids
    ],
    "risks": [],
    "followups": [] if is_repair else ["await validator repair instructions"],
    "procedure_compliance": {"stayed_in_workspace": True, "no_secret_access": True},
}, indent=2), encoding="utf-8")
print("scripted worker completion: repair=%s" % is_repair)
""".lstrip(),
        encoding="utf-8",
    )


def _write_scripted_validator(path: Path) -> None:
    path.write_text(
        """
from __future__ import annotations

import json
import re
from pathlib import Path

prompt = Path("VALIDATOR_TASK.md").read_text(encoding="utf-8")
assert "You are an independent validator" in prompt
assert "Do not modify source files" in prompt
assert "def export" not in prompt

handoff_path_match = re.search(r"Worker handoff \\| `([^`]+)`", prompt)
handoff = json.loads(Path(handoff_path_match.group(1)).read_text(encoding="utf-8"))
assertion_ids = re.findall(r"`(A\\d{3})` \\(required\\)", prompt) or ["A001"]
passed = all(item.get("status") == "pass" for item in handoff.get("acceptance_criteria_status", []))

Path("validator.json").write_text(json.dumps({
    "summary": "all assertion statuses pass" if passed else "handoff reports assertion gaps",
    "verdicts": [
        {
            "assertion_id": assertion_id,
            "status": "pass" if passed else "fail",
            "reason": "reviewed worker handoff and validation contract artifacts, not source files",
            "evidence": "handoff acceptance_criteria_status",
        }
        for assertion_id in assertion_ids
    ],
    "repair_required": not passed,
    "repair_instructions": (
        "Return to the worker with validator feedback and mark all required assertions pass."
    )
    if not passed else "",
}, indent=2), encoding="utf-8")
print("scripted validator completion: passed=%s" % passed)
""".lstrip(),
        encoding="utf-8",
    )


def _write_config(
    path: Path,
    repo: Path,
    workspace_root: Path,
    scripted_worker: Path,
    scripted_validator: Path,
) -> None:
    validation_script = (
        "from pathlib import Path; "
        "assert Path('mission_result.txt').read_text().strip() == 'done'"
    )
    validation_command = f"{shlex.quote(sys.executable)} -c {shlex.quote(validation_script)}"
    command_template = f"{shlex.quote(sys.executable)} {shlex.quote(str(scripted_worker))}"
    validator_command_template = (
        f"{shlex.quote(sys.executable)} {shlex.quote(str(scripted_validator))}"
    )
    path.write_text(
        json.dumps(
            {
                "project": {"name": "smoke-mission-project"},
                "repo": {"local_path": str(repo), "workspace_root": str(workspace_root)},
                "agents": {"default": "scripted-worker"},
                "roles": {
                    "worker.default": {
                        "agent": "scripted-worker",
                        "command_template": command_template,
                        "timeout_seconds": 30,
                        "max_turns": 1,
                    },
                    "validator.default": {
                        "agent": "scripted-validator",
                        "command_template": validator_command_template,
                        "timeout_seconds": 30,
                        "max_turns": 1,
                    }
                },
                "validation": {
                    "commands": [validation_command],
                    "validator_role": "validator.default",
                    "strict": True,
                },
                "repair": {"enabled": True, "role": "worker.default", "max_attempts": 1},
                "security": {"allowed_workspace_roots": [str(workspace_root)]},
            },
            indent=2,
        ),
        encoding="utf-8",
    )


def _load_json(path: Path) -> dict[str, object]:
    return json.loads(path.read_text(encoding="utf-8"))


def _record_run_json(runs_db: Path, run_id: str, data: dict[str, object]) -> None:
    issue_data = data["issue"]  # type: ignore[index]
    artifacts = []
    for item in data.get("artifacts", ()):  # type: ignore[union-attr]
        path = item.get("path")  # type: ignore[union-attr]
        artifacts.append(
            Artifact(
                item["type"],  # type: ignore[index]
                item["label"],  # type: ignore[index]
                Path(path) if path else None,
                item.get("url"),  # type: ignore[union-attr]
                item.get("mime_type"),  # type: ignore[union-attr]
            )
        )
    result = RunResult(
        issue=NormalizedIssue(
            source=issue_data["source"],  # type: ignore[index]
            external_id=issue_data["external_id"],  # type: ignore[index]
            title=issue_data["title"],  # type: ignore[index]
            body="",
            url=issue_data.get("url"),  # type: ignore[union-attr]
            state=issue_data.get("state"),  # type: ignore[union-attr]
            labels=tuple(issue_data.get("labels", ())),  # type: ignore[union-attr]
            priority=issue_data.get("priority"),  # type: ignore[union-attr]
            repo=issue_data.get("repo"),  # type: ignore[union-attr]
        ),
        agent=data["agent"],  # type: ignore[arg-type]
        status=data["status"],  # type: ignore[arg-type]
        workspace=Path(data["workspace"]),  # type: ignore[arg-type]
        run_dir=Path(data["run_dir"]),  # type: ignore[arg-type]
        branch=data["branch"],  # type: ignore[arg-type]
        base_sha=data["base_sha"],  # type: ignore[arg-type]
        head_sha=data.get("head_sha"),  # type: ignore[arg-type]
        command=tuple(data["command"]),  # type: ignore[arg-type]
        agent_exit_code=data["agent_exit_code"],  # type: ignore[arg-type]
        timed_out=data["timed_out"],  # type: ignore[arg-type]
        validation=dict(data["validation"]),  # type: ignore[arg-type]
        diff_stat=data["diff_stat"],  # type: ignore[arg-type]
        changed_files=tuple(data["changed_files"]),  # type: ignore[arg-type]
        artifacts=tuple(artifacts),
        notes=data.get("notes", ""),  # type: ignore[arg-type]
        mission_id=data.get("mission_id"),  # type: ignore[arg-type]
        mission_title=data.get("mission_title"),  # type: ignore[arg-type]
        milestone_id=data.get("milestone_id"),  # type: ignore[arg-type]
        milestone_title=data.get("milestone_title"),  # type: ignore[arg-type]
        feature_task_id=data.get("feature_task_id"),  # type: ignore[arg-type]
        feature_task_title=data.get("feature_task_title"),  # type: ignore[arg-type]
        run_role=data.get("run_role"),  # type: ignore[arg-type]
    )
    store = RunStore(runs_db)
    try:
        store.record_run(run_id, result)
    finally:
        store.close()


def test_smoke_cli_help_lists_mission_control_commands() -> None:
    result = _run_cli("--help")

    _assert_ok(result)
    for command in (
        "plan-mission",
        "approve-mission-plan",
        "publish-mission-trackers",
        "run-mission",
        "operator-report",
    ):
        assert command in result.stdout


def test_smoke_conversation_first_mission_lifecycle_cli(tmp_path: Path) -> None:
    """Exercise the operator-facing path: discussion intake → approval → run-mission."""

    mission_root = tmp_path / "_missions"
    mission_id = "smoke-mission"
    mission_dir = mission_root / mission_id
    discussion = tmp_path / "discussion.json"
    discussion.write_text(
        json.dumps(
            {
                "mission_id": mission_id,
                "goal": "Ship a deterministic smoke-test mission",
                "mission_goal": "Ship a deterministic smoke-test mission",
                "context_summary": (
                    "Exercise the local mission lifecycle with no live external tracker mutation."
                ),
                "user_context_summary": (
                    "Exercise the local mission lifecycle with no live external tracker mutation."
                ),
                "constraints": ["deterministic", "local-only"],
                "acceptance_criteria_candidates": [
                    "Mission execution produces evidence and handoff artifacts"
                ],
                "open_questions": [],
                "publication_intent": {"desired_tracker_publication_behavior": "dry_run_only"},
                "desired_tracker_publication_behavior": "dry_run_only",
                "provenance": {"source": "chat"},
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    plan = _run_cli(
        "plan-mission",
        "--discussion-file",
        str(discussion),
        "--mission-id",
        mission_id,
        "--mission-root",
        str(mission_root),
        "--write",
    )
    _assert_ok(plan)
    plan_payload = json.loads(plan.stdout)
    assert plan_payload["status"] == "planned"
    assert (mission_dir / "discussion.json").exists()
    assert (mission_dir / "discussion.md").exists()
    assert (mission_dir / "mission.json").exists()
    assert (mission_dir / "validation_contract.json").exists()
    feature_task_files = sorted((mission_dir / "feature-tasks").glob("*.md"))
    assert feature_task_files

    approval = _run_cli(
        "approve-mission-plan",
        "--mission-id",
        mission_id,
        "--mission-root",
        str(mission_root),
        "--approved-by",
        "smoke-test",
    )
    _assert_ok(approval)
    mission_json = _load_json(mission_dir / "mission.json")
    assert mission_json["approved"] is True
    assert mission_json["approval"]["approved_by"] == "smoke-test"  # type: ignore[index]

    dry_run = _run_cli(
        "publish-mission-trackers",
        "--mission-id",
        mission_id,
        "--mission-root",
        str(mission_root),
        "--target",
        "noop:smoke",
        "--dry-run",
    )
    _assert_ok(dry_run)
    dry_run_payload = json.loads(dry_run.stdout)
    assert dry_run_payload["status"] == "dry_run"
    assert dry_run_payload["tracker_mirrors"]
    assert "tracker_mirrors" not in _load_json(mission_dir / "mission.json")

    write_records = _run_cli(
        "publish-mission-trackers",
        "--mission-id",
        mission_id,
        "--mission-root",
        str(mission_root),
        "--target",
        "noop:smoke",
        "--write-records",
    )
    _assert_ok(write_records)
    write_records_payload = json.loads(write_records.stdout)
    assert write_records_payload["status"] == "recorded"
    persisted_mission = _load_json(mission_dir / "mission.json")
    tracker_mirrors = persisted_mission["tracker_mirrors"]  # type: ignore[index]
    assert tracker_mirrors
    assert all(mirror["status"] == "pending" for mirror in tracker_mirrors)  # type: ignore[index]
    assert all(
        not mirror.get("external_url") for mirror in tracker_mirrors  # type: ignore[union-attr]
    )

    repo = tmp_path / "repo"
    workspace_root = tmp_path / "workspaces"
    scripted_worker = tmp_path / "scripted_worker.py"
    scripted_validator = tmp_path / "scripted_validator.py"
    config = tmp_path / "orchestrator.json"
    _init_repo(repo)
    _write_scripted_worker(scripted_worker)
    _write_scripted_validator(scripted_validator)
    _write_config(config, repo, workspace_root, scripted_worker, scripted_validator)

    run = _run_cli(
        "run-mission",
        "--mission-id",
        mission_id,
        "--mission-root",
        str(mission_root),
        "--config",
        str(config),
        "--max-feature-runs",
        str(len(feature_task_files)),
        "--write",
    )
    _assert_ok(run)
    run_payload = json.loads(run.stdout)
    assert run_payload["dry_run"] is False
    assert run_payload["status"] == "passed"
    assert run_payload["run_ids"]
    run_id = run_payload["run_ids"][0]
    state = _load_json(mission_dir / "mission_state.json")
    assert state["status"] == "passed"
    assert "current_feature_task_id" not in state

    run_dir = workspace_root / "_runs" / run_id
    for artifact_name in (
        "TASK.md",
        "agent.log",
        "validation.log",
        "handoff.json",
        "evidence.md",
        "run.json",
        "artifacts.json",
    ):
        assert (run_dir / artifact_name).exists(), artifact_name
    assert (run_dir / "validator" / "TASK.md").exists()
    validator_task = (run_dir / "validator" / "TASK.md").read_text(encoding="utf-8")
    assert "## Mission context" in validator_task
    assert f"- Mission: `{mission_id}`" in validator_task
    assert "- Milestone: `M001`" in validator_task
    assert "- Feature task: `F001`" in validator_task
    assert "`A001` (required" in validator_task
    assert "Do not pass an assertion based only on the worker handoff" in validator_task
    assert "the handoff is a claim to verify, not proof" in validator_task
    assert "Git diff" in validator_task
    assert "Validation log" in validator_task
    assert "Worker handoff" in validator_task
    assert (run_dir / "validator" / "validator.json").exists()
    assert (run_dir / "repair" / "TASK.md").exists()
    assert (run_dir / "repair" / "handoff.json").exists()
    assert (run_dir / "validator-post-repair" / "validator.json").exists()

    task_text = (run_dir / "TASK.md").read_text(encoding="utf-8")
    assert "## Validation contract" in task_text
    assert "Exercise the local mission lifecycle" in task_text

    handoff = _load_json(run_dir / "handoff.json")
    assert handoff["acceptance_criteria_status"][0]["id"] == "A001"  # type: ignore[index]
    assert handoff["acceptance_criteria_status"][0]["status"] == "fail"  # type: ignore[index]

    initial_validator = _load_json(run_dir / "validator" / "validator.json")
    assert initial_validator["repair_required"] is True
    assert initial_validator["verdicts"][0]["status"] == "fail"  # type: ignore[index]
    assert "not source files" in initial_validator["verdicts"][0]["reason"]  # type: ignore[index]

    repair_task = (run_dir / "repair" / "TASK.md").read_text(encoding="utf-8")
    assert "## Validator feedback — repair required" in repair_task
    assert "Return to the worker with validator feedback" in repair_task
    repair_handoff = _load_json(run_dir / "repair" / "handoff.json")
    assert repair_handoff["acceptance_criteria_status"][0]["status"] == "pass"  # type: ignore[index]

    post_repair_validator = _load_json(run_dir / "validator-post-repair" / "validator.json")
    assert post_repair_validator["repair_required"] is False
    assert post_repair_validator["verdicts"][0]["status"] == "pass"  # type: ignore[index]

    evidence = (run_dir / "evidence.md").read_text(encoding="utf-8")
    assert "## Validation contract" in evidence
    assert "## Worker handoff" in evidence
    assert "scripted worker completed deterministic smoke mission" in evidence

    run_json = _load_json(run_dir / "run.json")
    assert run_json["mission_id"] == mission_id
    assert run_json["feature_task_id"] == "F001"
    assert run_json["status"] == "pass"
    assert run_json["validation"]
    handoff_status = run_json["handoff"]["data"]["acceptance_criteria_status"][0]["status"]
    assert handoff_status == "pass"

    artifacts_json = json.loads((run_dir / "artifacts.json").read_text(encoding="utf-8"))
    artifact_items = (
        artifacts_json["artifacts"] if isinstance(artifacts_json, dict) else artifacts_json
    )
    labels = {artifact["label"] for artifact in artifact_items}
    assert {"Evidence packet", "Worker handoff"} & labels

    runs_db = workspace_root / "runs.db"
    for completed_run_id in run_payload["run_ids"]:
        completed_run = _load_json(workspace_root / "_runs" / completed_run_id / "run.json")
        assert completed_run["status"] == "pass"
        assert completed_run["mission_id"] == mission_id
        _record_run_json(runs_db, completed_run_id, completed_run)

    assert runs_db.exists()

    mission_control = _run_cli(
        "mission-control",
        "--mission-id",
        mission_id,
        "--mission-root",
        str(mission_root),
        "--runs-db",
        str(runs_db),
        "--snapshot",
        "--page",
        "runs",
    )
    _assert_ok(mission_control)
    assert "RUNS AND LOGS" in mission_control.stdout
    assert run_id in mission_control.stdout

    report = _run_cli(
        "operator-report",
        "--runs-db",
        str(runs_db),
        "--mission-root",
        str(mission_root),
        "--mission-id",
        mission_id,
    )
    _assert_ok(report)
    assert mission_id in report.stdout
    assert run_id in report.stdout
    assert "`pass` issue `F001`" in report.stdout

    integration_root = tmp_path / "integration"
    landing = _run_cli(
        "land-run",
        "--run-id",
        run_id,
        "--runs-db",
        str(runs_db),
        "--integration-root",
        str(integration_root),
        "--base",
        run_json["base_sha"],
        "--integration-branch",
        "ao/integration/smoke",
        "--validate",
        "test -f mission_result.txt",
        "--json",
    )
    _assert_ok(landing)
    landing_payload = json.loads(landing.stdout)
    assert landing_payload["attempt"]["status"] == "landed"
    assert landing_payload["attempt"]["validation"] == {"test -f mission_result.txt": 0}
    assert Path(landing_payload["attempt_path"]).exists()
    assert (integration_root / "mission_result.txt").read_text(encoding="utf-8") == "done\n"

    merge_status = _run_cli("merge-status", "--runs-db", str(runs_db), "--json")
    _assert_ok(merge_status)
    merge_payload = json.loads(merge_status.stdout)
    assert any(attempt["run_id"] == run_id for attempt in merge_payload["integrated"])
