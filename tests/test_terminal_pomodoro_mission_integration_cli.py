from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).parent.parent
DISCUSSION_FILE = PROJECT_ROOT / "examples/mission-intake/terminal-pomodoro-v1.discussion.json"
EXPECTED_MILESTONES = {
    "M001": ["F001", "F002"],
    "M002": ["F003", "F004"],
    "M003": ["F005", "F006"],
}
EXPECTED_ASSERTIONS = {
    "F001": "A001",
    "F002": "A002",
    "F003": "A003",
    "F004": "A004",
    "F005": "A005",
    "F006": "A006",
}


def _run_cli(*args: str, cwd: Path = PROJECT_ROOT) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    src_path = str(PROJECT_ROOT / "src")
    env["PYTHONPATH"] = src_path if not env.get("PYTHONPATH") else f"{src_path}{os.pathsep}{env['PYTHONPATH']}"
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


def _load_json(path: Path) -> dict[str, object]:
    return json.loads(path.read_text(encoding="utf-8"))


def _init_repo(repo: Path) -> None:
    repo.mkdir(parents=True)
    subprocess.run(["git", "init"], cwd=repo, text=True, capture_output=True, check=True)
    subprocess.run(["git", "config", "user.email", "pomodoro@example.test"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "Pomodoro Integration"], cwd=repo, check=True)
    (repo / "README.md").write_text("# Terminal Pomodoro fixture\n", encoding="utf-8")
    subprocess.run(["git", "add", "README.md"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-m", "Initial Pomodoro fixture"], cwd=repo, text=True, capture_output=True, check=True)


def _write_pomodoro_worker(path: Path) -> None:
    path.write_text(
        r'''
from __future__ import annotations

import json
import re
from pathlib import Path

TASK = Path("TASK.md").read_text(encoding="utf-8")
IS_REPAIR = "## Validator feedback — repair required" in TASK
feature_match = (
    re.search(r"Feature task: `(F\d{3})`", TASK)
    or re.search(r"Feature task ID: `(F\d{3})`", TASK)
    or re.search(r"^# (F\d{3})", TASK, re.MULTILINE)
)
FEATURE_ID = feature_match.group(1) if feature_match else "F000"
ASSERTION_IDS = sorted(set(re.findall(r"- (A\d{3}) ", TASK) + re.findall(r"`(A\d{3})`", TASK))) or ["A000"]
ASSERTION_ID = ASSERTION_IDS[0]

FEATURE_DETAILS = {
    "F001": ("CLI command/options", "pomodoro --work-minutes --break-minutes --cycles"),
    "F002": ("deterministic timer engine", "injectable clock/tick callback; no sleeps in tests"),
    "F003": ("terminal output", "phase, remaining time, cycle progress, completion summary"),
    "F004": ("pause/resume/quit controls", "pause, resume, quit command flow"),
    "F005": ("automated tests", "pytest covers phase transitions, formatting, args, controls"),
    "F006": ("README docs", "install/run/test commands and example session"),
}
summary, evidence_text = FEATURE_DETAILS.get(FEATURE_ID, ("unknown feature", "generic proof"))
needs_repair = FEATURE_ID == "F004" and not IS_REPAIR

Path("pomodoro.py").write_text(
    "def main():\n"
    f"    return 'feature {FEATURE_ID}: {summary}'\n",
    encoding="utf-8",
)
Path("tests").mkdir(exist_ok=True)
Path("tests/test_pomodoro_contract.py").write_text(
    "from pomodoro import main\n\n"
    "def test_feature_contract():\n"
    f"    assert '{FEATURE_ID}' in main()\n",
    encoding="utf-8",
)
Path("pomodoro_behavior.txt").write_text(
    f"terminal-pomodoro behavior transcript for {FEATURE_ID}: {evidence_text}\n",
    encoding="utf-8",
)
Path("README.md").write_text(
    "# Terminal Pomodoro\n\n"
    "Run: `python pomodoro.py --work-minutes 25 --break-minutes 5 --cycles 4`\n\n"
    "Test: `python -m pytest -q`\n\n"
    f"Latest implemented slice: {FEATURE_ID} — {summary}.\n",
    encoding="utf-8",
)

handoff = {
    "schema_version": "1",
    "completed": [
        f"Implemented deterministic terminal Pomodoro slice {FEATURE_ID}: {summary}",
        "Captured terminal behavior transcript",
    ] + (["Applied validator repair feedback for pause/resume/quit controls"] if IS_REPAIR else []),
    "not_completed": ["pause/resume/quit repair intentionally pending for validator"] if needs_repair else [],
    "commands_run": [
        {"command": "python -m pytest -q", "exit_code": 0},
        {"command": "python pomodoro.py --work-minutes 1 --break-minutes 1 --cycles 1", "exit_code": 0},
    ],
    "files_changed": ["pomodoro.py", "tests/test_pomodoro_contract.py", "pomodoro_behavior.txt", "README.md"],
    "acceptance_criteria_status": [
        {
            "id": assertion_id,
            "status": "fail" if needs_repair and assertion_id == ASSERTION_ID else "pass",
            "evidence": "validator-requested repair intentionally required first" if needs_repair and assertion_id == ASSERTION_ID else f"pomodoro_behavior.txt and pytest output demonstrate {evidence_text}",
        }
        for assertion_id in ASSERTION_IDS
    ],
    "risks": [],
    "followups": ["repair F004 controls per validator feedback"] if needs_repair else [],
    "procedure_compliance": {"stayed_in_workspace": True, "no_secret_access": True},
}
Path("handoff.json").write_text(json.dumps(handoff, indent=2), encoding="utf-8")
print(f"pomodoro scripted worker completed {FEATURE_ID}; repair={IS_REPAIR}; needs_repair={needs_repair}")
'''.lstrip(),
        encoding="utf-8",
    )


def _write_pomodoro_validator(path: Path) -> None:
    path.write_text(
        r'''
from __future__ import annotations

import json
import re
from pathlib import Path

PROMPT = Path("VALIDATOR_TASK.md").read_text(encoding="utf-8")
assert "You are an independent validator" in PROMPT
assert "Mission: `terminal-pomodoro-v1`" in PROMPT
assert "Milestone: `M" in PROMPT
assert "Feature task: `F" in PROMPT
assert "Do not pass an assertion based only on the worker handoff" in PROMPT
assert "Behavior artifact manifest" in PROMPT

assertion_ids = re.findall(r"`(A\d{3})` \(required", PROMPT) or ["A000"]
handoff_match = re.search(r"Worker handoff \| `([^`]+)`", PROMPT)
validation_log_match = re.search(r"Validation log \| `([^`]+)`", PROMPT)
behavior_manifest_match = re.search(r"Behavior artifact manifest:\*\* `([^`]+)`", PROMPT)
assert handoff_match, PROMPT
assert validation_log_match, PROMPT
assert behavior_manifest_match, PROMPT

handoff = json.loads(Path(handoff_match.group(1)).read_text(encoding="utf-8"))
validation_log = Path(validation_log_match.group(1)).read_text(encoding="utf-8")
behavior_manifest = json.loads(Path(behavior_manifest_match.group(1)).read_text(encoding="utf-8"))
assert "pytest -q" in validation_log
assert behavior_manifest.get("artifacts")
status_by_id = {item["id"]: item["status"] for item in handoff.get("acceptance_criteria_status", [])}
failed = [assertion_id for assertion_id in assertion_ids if status_by_id.get(assertion_id) != "pass"]

Path("validator.json").write_text(json.dumps({
    "summary": "concrete Pomodoro artifacts satisfy assertions" if not failed else "Pomodoro assertion needs bounded repair",
    "verdicts": [
        {
            "assertion_id": assertion_id,
            "status": "fail" if assertion_id in failed else "pass",
            "reason": "inspected validation.log, behavior artifact manifest, diff, and handoff; handoff alone was not treated as proof",
            "evidence": f"validation.log plus behavior-artifacts.json and pomodoro_behavior.txt for {assertion_id}",
        }
        for assertion_id in assertion_ids
    ],
    "repair_required": bool(failed),
    "repair_instructions": "Implement and document pause/resume/quit behavior, then update the handoff evidence." if failed else "",
}, indent=2), encoding="utf-8")
print(f"pomodoro scripted validator completed; failed={failed}")
'''.lstrip(),
        encoding="utf-8",
    )


def _write_behavior_probe(path: Path) -> None:
    path.write_text(
        "from pathlib import Path\n"
        "text = Path('pomodoro_behavior.txt').read_text(encoding='utf-8')\n"
        "assert 'terminal-pomodoro behavior transcript' in text\n"
        "print(text.strip())\n",
        encoding="utf-8",
    )


def _write_config(config: Path, repo: Path, workspace_root: Path, worker: Path, validator: Path, behavior_probe: Path) -> None:
    validation_command = f"{shlex.quote(sys.executable)} -m pytest -q"
    behavior_command = f"{shlex.quote(sys.executable)} {shlex.quote(str(behavior_probe))}"
    config.write_text(
        json.dumps(
            {
                "project": {"name": "terminal-pomodoro-integration"},
                "repo": {"local_path": str(repo), "workspace_root": str(workspace_root)},
                "agents": {"default": "pomodoro-scripted-worker"},
                "roles": {
                    "worker.default": {
                        "agent": "pomodoro-scripted-worker",
                        "command_template": f"{shlex.quote(sys.executable)} {shlex.quote(str(worker))}",
                        "timeout_seconds": 30,
                        "max_turns": 1,
                    },
                    "validator.default": {
                        "agent": "pomodoro-scripted-validator",
                        "command_template": f"{shlex.quote(sys.executable)} {shlex.quote(str(validator))}",
                        "timeout_seconds": 30,
                        "max_turns": 1,
                    },
                },
                "validation": {
                    "commands": [validation_command],
                    "validator_role": "validator.default",
                    "strict": True,
                    "require_handoff": True,
                },
                "behavior": {
                    "checks": [
                        {
                            "name": "terminal-pomodoro-cli-smoke",
                            "command": behavior_command,
                            "expected_artifacts": ["pomodoro_behavior.txt"],
                            "timeout_seconds": 30,
                        }
                    ]
                },
                "repair": {"enabled": True, "role": "worker.default", "max_attempts": 1},
                "security": {"allowed_workspace_roots": [str(workspace_root)]},
            },
            indent=2,
        ),
        encoding="utf-8",
    )


@pytest.mark.parametrize(
    "stability_iteration",
    range(3),
    ids=lambda index: f"fresh-mission-{index + 1}",
)
def test_terminal_pomodoro_full_mission_runs_to_completion_and_self_heals(
    tmp_path: Path,
    stability_iteration: int,
) -> None:
    assert stability_iteration in range(3)
    mission_root = tmp_path / "_missions"
    mission_id = "terminal-pomodoro-v1"
    mission_dir = mission_root / mission_id

    plan = _run_cli(
        "plan-mission",
        "--discussion-file",
        str(DISCUSSION_FILE),
        "--mission-id",
        mission_id,
        "--mission-root",
        str(mission_root),
        "--write",
    )
    _assert_ok(plan)
    assert json.loads(plan.stdout)["status"] == "planned"

    mission = _load_json(mission_dir / "mission.json")
    assert mission["mission_id"] == mission_id
    assert mission["approved"] is False

    milestones = _load_json(mission_dir / "milestones.json")["milestones"]  # type: ignore[index]
    assert {m["milestone_id"]: m["feature_task_ids"] for m in milestones} == EXPECTED_MILESTONES  # type: ignore[index]

    feature_tasks = _load_json(mission_dir / "feature-tasks.json")["feature_tasks"]  # type: ignore[index]
    assert [task["feature_task_id"] for task in feature_tasks] == list(EXPECTED_ASSERTIONS)  # type: ignore[index]
    assert all(task["status"] == "planned" for task in feature_tasks)  # type: ignore[index]

    contract = _load_json(mission_dir / "validation_contract.json")
    assertions = contract["assertions"]  # type: ignore[index]
    assert {a["applicable_feature_task_ids"][0]: a["id"] for a in assertions} == EXPECTED_ASSERTIONS  # type: ignore[index]
    assert {a["method"] for a in assertions} <= {"behavior", "static", "scrutiny"}  # type: ignore[index]
    assert "human_review" not in {a["method"] for a in assertions}  # type: ignore[index]

    for task_file in sorted((mission_dir / "feature-tasks").glob("F*.md")):
        text = task_file.read_text(encoding="utf-8")
        assert "Mission: `terminal-pomodoro-v1`" in text
        assert "**Milestone:** `M" in text
        assert "## Validation Assertions" in text
        assert f"--task-file feature-tasks/{task_file.name}" in text

    approval = _run_cli(
        "approve-mission-plan",
        "--mission-id",
        mission_id,
        "--mission-root",
        str(mission_root),
        "--approved-by",
        "pomodoro-integration-test",
    )
    _assert_ok(approval)

    repo = tmp_path / "repo"
    workspace_root = tmp_path / "workspaces"
    worker = tmp_path / "pomodoro_worker.py"
    validator = tmp_path / "pomodoro_validator.py"
    behavior_probe = tmp_path / "behavior_probe.py"
    config = tmp_path / "orchestrator.json"
    _init_repo(repo)
    _write_pomodoro_worker(worker)
    _write_pomodoro_validator(validator)
    _write_behavior_probe(behavior_probe)
    _write_config(config, repo, workspace_root, worker, validator, behavior_probe)

    run = _run_cli(
        "run-mission",
        "--mission-id",
        mission_id,
        "--mission-root",
        str(mission_root),
        "--config",
        str(config),
        "--max-feature-runs",
        "6",
        "--write",
    )
    _assert_ok(run)
    run_payload = json.loads(run.stdout)
    assert run_payload["status"] == "passed"
    assert len(run_payload["run_ids"]) == 6

    state = _load_json(mission_dir / "mission_state.json")
    assert state["status"] == "passed"
    assert "current_feature_task_id" not in state
    assert "current_milestone_id" not in state

    milestones_after = _load_json(mission_dir / "milestones.json")["milestones"]  # type: ignore[index]
    assert {m["milestone_id"]: m["status"] for m in milestones_after} == {"M001": "passed", "M002": "passed", "M003": "passed"}  # type: ignore[index]
    features_after = _load_json(mission_dir / "feature-tasks.json")["feature_tasks"]  # type: ignore[index]
    assert {f["feature_task_id"]: f["status"] for f in features_after} == {feature_id: "passed" for feature_id in EXPECTED_ASSERTIONS}  # type: ignore[index]

    seen_assertions: set[str] = set()
    repaired_features: set[str] = set()
    for run_id in run_payload["run_ids"]:
        run_dir = workspace_root / "_runs" / run_id
        run_json = _load_json(run_dir / "run.json")
        feature_id = str(run_json["feature_task_id"])
        assertion_id = EXPECTED_ASSERTIONS[feature_id]
        seen_assertions.add(assertion_id)
        assert run_json["mission_id"] == mission_id
        assert run_json["milestone_id"] in EXPECTED_MILESTONES
        assert run_json["status"] == "pass"
        assert run_json["behavior_results"][0]["status"] == "pass"  # type: ignore[index]
        assert run_json["behavior_artifact_manifest_path"]
        assert run_json["handoff"]["data"]["acceptance_criteria_status"][0]["id"] == assertion_id  # type: ignore[index]
        assert run_json["validator_run"]["verdicts"][0]["assertion_id"] == assertion_id  # type: ignore[index]
        assert run_json["validator_run"]["verdicts"][0]["status"] == "pass"  # type: ignore[index]

        for artifact in ("TASK.md", "agent.log", "validation.log", "status.txt", "diff.patch", "handoff.json", "evidence.md", "run.json", "artifacts.json"):
            assert (run_dir / artifact).exists(), f"missing {artifact} for {run_id}"
        assert (run_dir / "validator" / "TASK.md").exists()
        assert (run_dir / "validator" / "validator.json").exists()
        assert (run_dir / "behavior" / "behavior-artifacts.json").exists()

        validator_task = (run_dir / "validator" / "TASK.md").read_text(encoding="utf-8")
        assert f"Mission: `{mission_id}`" in validator_task
        assert f"Feature task: `{feature_id}`" in validator_task
        assert f"`{assertion_id}` (required" in validator_task
        assert "expected evidence:" in validator_task
        assert "Do not pass an assertion based only on the worker handoff" in validator_task
        assert "Behavior artifact manifest" in validator_task

        evidence = (run_dir / "evidence.md").read_text(encoding="utf-8")
        assert "## Validation contract" in evidence
        assert "## Worker handoff" in evidence
        assert assertion_id in evidence

        if feature_id == "F004":
            repaired_features.add(feature_id)
            initial_validator = _load_json(run_dir / "validator" / "validator.json")
            assert initial_validator["repair_required"] is True
            assert initial_validator["verdicts"][0]["status"] == "fail"  # type: ignore[index]
            assert (run_dir / "repair" / "TASK.md").exists()
            assert "## Validator feedback — repair required" in (run_dir / "repair" / "TASK.md").read_text(encoding="utf-8")
            repair_handoff = _load_json(run_dir / "repair" / "handoff.json")
            assert repair_handoff["acceptance_criteria_status"][0]["status"] == "pass"  # type: ignore[index]
            post_repair = _load_json(run_dir / "validator-post-repair" / "validator.json")
            assert post_repair["repair_required"] is False
            assert post_repair["verdicts"][0]["status"] == "pass"  # type: ignore[index]

    assert seen_assertions == set(EXPECTED_ASSERTIONS.values())
    assert repaired_features == {"F004"}

    repair_state = _load_json(mission_dir / "repair-state.json")
    assert repair_state["repairs"]
    repair = repair_state["repairs"][0]  # type: ignore[index]
    assert repair["status"] == "resolved"
    assert repair["feature_task_id"] == "F004"
    assert repair["failed_assertion_ids"] == ["A004"]
    assert repair["post_repair_validator_artifact_path"]

    discovered = _load_json(mission_dir / "discovered-issues.json")
    assert any(issue["feature_task_id"] == "F004" and issue["status"] == "resolved" for issue in discovered["issues"])  # type: ignore[index]

    final_contract = _load_json(mission_dir / "validation_contract.json")
    assert {a["id"]: a["status"] for a in final_contract["assertions"]} == {assertion_id: "pass" for assertion_id in EXPECTED_ASSERTIONS.values()}  # type: ignore[index]

    summary = _run_cli(
        "mission-summary",
        "--mission-id",
        mission_id,
        "--mission-root",
        str(mission_root),
        "--json",
    )
    _assert_ok(summary)
    summary_payload = json.loads(summary.stdout)
    assert summary_payload["status"] == "passed"
