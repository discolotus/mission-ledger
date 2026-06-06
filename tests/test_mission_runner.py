"""Tests for the approved mission serial runner coordinator."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from agent_orchestrator.core import local_runner
from agent_orchestrator.core.config import MergeQueueConfig, OrchestratorConfig, RepairConfig, RepoConfig, RoleConfig, ValidationConfig
from agent_orchestrator.core.mission.runner import run_mission, select_next_feature
from agent_orchestrator.core.mission.artifacts import approve_mission_plan, write_mission_artifacts
from agent_orchestrator.core.models import (
    AssertionVerdict,
    Handoff,
    MissionDiscussionPacket,
    NormalizedIssue,
    RunConfig,
    RunResult,
    ValidatorRun,
    WorkerAttempt,
)
from agent_orchestrator.core.planning import build_deterministic_plan, build_goal_from_discussion


def _config(tmp_path: Path, *, repair_enabled: bool = False) -> OrchestratorConfig:
    repo = tmp_path / "repo"
    workspace = tmp_path / "workspaces"
    repo.mkdir(exist_ok=True)
    workspace.mkdir(exist_ok=True)
    return OrchestratorConfig(
        path=tmp_path / "orchestrator.json",
        repo=RepoConfig(local_path=repo, workspace_root=workspace),
        roles={"worker.default": RoleConfig(name="worker.default", agent="noop")},
        default_role="worker.default",
        repair=RepairConfig(enabled=repair_enabled, max_attempts=1),
    )


def _init_git_repo(repo: Path) -> None:
    subprocess.run(["git", "init", "--quiet", "--initial-branch=main"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=repo, check=True)
    (repo / "README.md").write_text("# mission fixture\n", encoding="utf-8")
    subprocess.run(["git", "add", "README.md"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "--quiet", "-m", "initial"], cwd=repo, check=True)


def _scripted_config(tmp_path: Path) -> OrchestratorConfig:
    repo = tmp_path / "repo"
    workspace = tmp_path / "workspaces"
    repo.mkdir()
    workspace.mkdir()
    _init_git_repo(repo)
    return OrchestratorConfig(
        path=tmp_path / "orchestrator.json",
        repo=RepoConfig(local_path=repo, workspace_root=workspace),
        roles={
            "worker.default": RoleConfig(name="worker.default", agent="worker", timeout_seconds=15),
            "validator.default": RoleConfig(name="validator.default", agent="validator", timeout_seconds=15),
        },
        default_role="worker.default",
        validation=ValidationConfig(commands=("git diff --check",), validator_role="validator.default", strict=True),
        repair=RepairConfig(enabled=True, max_attempts=1),
    )


def _result(config: RunConfig, tmp_path: Path, status: str = "pass", verdict_status: str | None = None) -> RunResult:
    run_dir = tmp_path / "workspaces" / "_runs" / f"{config.feature_task_id}-run"
    run_dir.mkdir(parents=True, exist_ok=True)
    return RunResult(
        issue=config.issue if isinstance(config.issue, NormalizedIssue) else NormalizedIssue(source="local", external_id="x", title="x", body="x"),
        agent=config.agent,
        status=status,  # type: ignore[arg-type]
        workspace=tmp_path / "workspace",
        run_dir=run_dir,
        branch="runner/test",
        base_sha="base",
        head_sha="head",
        command=("noop",),
        agent_exit_code=0 if status == "pass" else 1,
        timed_out=False,
        validation={},
        diff_stat="",
        changed_files=(),
        mission_id=config.mission_id,
        milestone_id=config.milestone_id,
        feature_task_id=config.feature_task_id,
        run_role=config.run_role,
        validator_run=ValidatorRun(
            status="pass" if verdict_status == "pass" else "failed",
            verdicts=(AssertionVerdict(assertion_id=config.issue.validation_contract[0].id, status=verdict_status),),  # type: ignore[arg-type]
            summary=f"validator {verdict_status}",
        ) if verdict_status and config.issue.validation_contract else None,
    )


def test_run_mission_refuses_unapproved_write_as_dry_run(tmp_path):
    planned = build_deterministic_plan("# Export\n\n- [ ] Export CSV", mission_id="m1")
    mission_dir = write_mission_artifacts(tmp_path / "_missions", planned)

    summary = run_mission(mission_root=tmp_path / "_missions", mission_id="m1", config=_config(tmp_path), dry_run=False)

    assert summary.dry_run is True
    assert summary.selected is not None
    assert summary.message.startswith("mission is not approved")
    state = json.loads((mission_dir / "mission_state.json").read_text())
    assert state["status"] == "planned"


def test_run_mission_advances_one_approved_feature_and_writes_status(tmp_path):
    planned = build_deterministic_plan("# Export\n\n- [ ] Export CSV", mission_id="m1")
    mission_dir = write_mission_artifacts(tmp_path / "_missions", planned)
    approve_mission_plan(tmp_path / "_missions", "m1", approved_by="tester")
    seen: list[RunConfig] = []

    def runner(config: RunConfig) -> RunResult:
        seen.append(config)
        return _result(config, tmp_path, verdict_status="pass")

    summary = run_mission(
        mission_root=tmp_path / "_missions",
        mission_id="m1",
        config=_config(tmp_path),
        dry_run=False,
        max_feature_runs=1,
        runner=runner,
    )

    assert summary.run_ids == ("F001-run",)
    assert seen[0].mission_id == "m1"
    assert seen[0].milestone_id == "M001"
    assert seen[0].feature_task_id == "F001"
    features = json.loads((mission_dir / "feature-tasks.json").read_text())["feature_tasks"]
    assert features[0]["status"] == "passed"
    assert features[0]["latest_run_refs"] == ["F001-run"]
    assert json.loads((mission_dir / "mission_state.json").read_text())["status"] == "passed"
    assert json.loads((mission_dir / "milestone-verdict.json").read_text())["status"] == "passed"
    assert "F001-run" in (mission_dir / "status.md").read_text()
    master_log = json.loads((mission_dir / "master-run-log.json").read_text())
    assert master_log["summary"]["run_count"] == 1
    assert master_log["summary"]["worker_attempt_count"] == 1
    assert master_log["runs"][0]["run_id"] == "F001-run"
    assert "F001-run" in (mission_dir / "master-run-log.md").read_text()
    reviews = sorted((mission_dir / "orchestrator-reviews").glob("*.md"))
    assert [path.name for path in reviews] == ["001-post-task-F001.md", "002-milestone-M001.md"]
    milestone_review = reviews[1].read_text()
    assert "Boundary: `milestone`" in milestone_review
    assert "Milestone: `M001`" in milestone_review
    assert "Open blocking issues: 0" in milestone_review


def test_run_mission_default_advances_until_complete(tmp_path):
    planned = build_deterministic_plan(
        "# CSV\n\n"
        "## Export CSV\n"
        "Download data.\n\n"
        "## Import CSV\n"
        "Upload data.\n\n"
        "## Acceptance Criteria\n"
        "- [ ] Export CSV works\n"
        "- [ ] Import CSV works",
        mission_id="m1",
    )
    mission_dir = write_mission_artifacts(tmp_path / "_missions", planned)
    approve_mission_plan(tmp_path / "_missions", "m1", approved_by="tester")
    seen: list[str] = []

    def runner(config: RunConfig) -> RunResult:
        seen.append(config.feature_task_id)
        return _result(config, tmp_path, verdict_status="pass")

    summary = run_mission(
        mission_root=tmp_path / "_missions",
        mission_id="m1",
        config=_config(tmp_path),
        dry_run=False,
        runner=runner,
    )

    assert summary.run_ids == ("F001-run", "F002-run")
    assert seen == ["F001", "F002"]
    features = json.loads((mission_dir / "feature-tasks.json").read_text())["feature_tasks"]
    assert [feature["status"] for feature in features] == ["passed", "passed"]
    assert json.loads((mission_dir / "mission_state.json").read_text())["status"] == "passed"


def test_run_mission_lands_passed_features_before_next_feature_workspace(tmp_path):
    repo = tmp_path / "repo"
    workspace_root = tmp_path / "workspaces"
    repo.mkdir()
    workspace_root.mkdir()
    _init_git_repo(repo)
    (repo / "app.txt").write_text("base\n", encoding="utf-8")
    subprocess.run(["git", "add", "app.txt"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "--quiet", "-m", "add app"], cwd=repo, check=True)
    discussion = MissionDiscussionPacket(
        mission_id="m1",
        goal="Ship a deterministic terminal Pomodoro timer MVP",
        context_summary="Local-only deterministic mission runner regression.",
        acceptance_criteria_candidates=(
            "CLI exposes a pomodoro command with configurable work minutes, break minutes, and cycle count",
            "Timer engine can run in a fast/test mode using an injectable clock or tick callback so tests do not sleep",
            "Terminal output clearly shows current phase, remaining time, cycle progress, and completion summary",
            "User can pause, resume, and quit via keyboard-friendly controls or documented commands",
            "Automated tests cover phase transitions, formatting, argument validation, and pause/resume/quit behavior",
            "README documents install/run/test commands and a short example session",
        ),
    )
    planned = build_deterministic_plan(
        build_goal_from_discussion(discussion),
        mission_id="m1",
        discussion=discussion,
    )
    mission_dir = write_mission_artifacts(tmp_path / "_missions", planned)
    approve_mission_plan(tmp_path / "_missions", "m1", approved_by="tester")
    config = OrchestratorConfig(
        path=tmp_path / "orchestrator.json",
        repo=RepoConfig(local_path=repo, workspace_root=workspace_root, default_branch="main"),
        roles={"worker.default": RoleConfig(name="worker.default", agent="noop")},
        default_role="worker.default",
        merge_queue=MergeQueueConfig(enabled=True, integration_root=workspace_root / "_integration", base_branch="main"),
        validation=ValidationConfig(commands=("git diff --check",)),
    )
    seen_contents: list[str] = []

    def runner(run_config: RunConfig) -> RunResult:
        feature_id = run_config.feature_task_id or "feature"
        run_dir = workspace_root / "_runs" / f"{feature_id}-run"
        run_dir.mkdir(parents=True, exist_ok=True)
        worker = tmp_path / "worker-clones" / feature_id
        subprocess.run(["git", "clone", "--quiet", str(run_config.repo), str(worker)], check=True)
        subprocess.run(["git", "checkout", "-b", f"runner/{feature_id}"], cwd=worker, check=True, capture_output=True)
        seen_contents.append((worker / "app.txt").read_text(encoding="utf-8"))
        with (worker / "app.txt").open("a", encoding="utf-8") as handle:
            handle.write(f"{feature_id}\n")
        pycache = worker / "src" / "demo" / "__pycache__"
        pycache.mkdir(parents=True, exist_ok=True)
        (pycache / "generated.pyc").write_bytes(b"compiled")
        (worker / "handoff.json").write_text('{"schema_version":"1"}\n', encoding="utf-8")
        subprocess.run(["git", "add", "-N", "."], cwd=worker, check=True)
        return RunResult(
            issue=run_config.issue,
            agent=run_config.agent,
            status="pass",
            workspace=worker,
            run_dir=run_dir,
            branch=f"runner/{feature_id}",
            base_sha="base",
            head_sha="head",
            command=("noop",),
            agent_exit_code=0,
            timed_out=False,
            validation={"git diff --check": 0},
            diff_stat="app.txt | 1 +",
            changed_files=("app.txt", "src/demo/__pycache__/generated.pyc", "handoff.json"),
            mission_id=run_config.mission_id,
            milestone_id=run_config.milestone_id,
            feature_task_id=feature_id,
            run_role=run_config.run_role,
            validator_run=ValidatorRun(
                status="pass",
                verdicts=(AssertionVerdict(assertion_id=run_config.issue.validation_contract[0].id, status="pass"),),
                summary="pass",
            ),
        )

    summary = run_mission(
        mission_root=tmp_path / "_missions",
        mission_id="m1",
        config=config,
        dry_run=False,
        max_feature_runs=2,
        runner=runner,
    )

    assert summary.run_ids == ("F001-run", "F002-run")
    assert seen_contents == ["base\n", "base\nF001\n"]
    assert (workspace_root / "_integration" / "app.txt").read_text(encoding="utf-8") == "base\nF001\nF002\n"
    assert not (workspace_root / "_integration" / "handoff.json").exists()
    assert not (workspace_root / "_integration" / "src" / "demo" / "__pycache__" / "generated.pyc").exists()
    assert json.loads((workspace_root / "_runs" / "F001-run" / "merge" / "attempt.json").read_text())["status"] == "landed"
    assert json.loads((workspace_root / "_runs" / "F001-run" / "run.json").read_text())["merge_attempt"]["status"] == "landed"
    assert json.loads((mission_dir / "feature-tasks.json").read_text())["feature_tasks"][1]["status"] == "passed"


def test_run_mission_continues_within_milestone_when_sibling_assertions_are_not_run_yet(tmp_path):
    discussion = MissionDiscussionPacket(
        mission_id="m1",
        goal="Ship a deterministic terminal Pomodoro timer MVP",
        context_summary="Local-only deterministic mission runner regression.",
        acceptance_criteria_candidates=(
            "CLI exposes a pomodoro command with configurable work minutes, break minutes, and cycle count",
            "Timer engine can run in a fast/test mode using an injectable clock or tick callback so tests do not sleep",
            "Terminal output clearly shows current phase, remaining time, cycle progress, and completion summary",
            "User can pause, resume, and quit via keyboard-friendly controls or documented commands",
            "Automated tests cover phase transitions, formatting, argument validation, and pause/resume/quit behavior",
            "README documents install/run/test commands and a short example session",
        ),
    )
    planned = build_deterministic_plan(
        build_goal_from_discussion(discussion),
        mission_id="m1",
        discussion=discussion,
    )
    mission_dir = write_mission_artifacts(tmp_path / "_missions", planned)
    approve_mission_plan(tmp_path / "_missions", "m1", approved_by="tester")
    seen: list[str] = []

    def runner(config: RunConfig) -> RunResult:
        seen.append(config.feature_task_id or "")
        return _result(config, tmp_path, verdict_status="pass")

    summary = run_mission(
        mission_root=tmp_path / "_missions",
        mission_id="m1",
        config=_config(tmp_path),
        dry_run=False,
        max_feature_runs=2,
        runner=runner,
    )

    assert summary.run_ids == ("F001-run", "F002-run")
    assert seen == ["F001", "F002"]
    milestones = json.loads((mission_dir / "milestones.json").read_text())["milestones"]
    assert milestones[0]["status"] == "passed"
    features = json.loads((mission_dir / "feature-tasks.json").read_text())["feature_tasks"]
    assert [feature["status"] for feature in features[:2]] == ["passed", "passed"]
    assert features[2]["status"] == "planned"


def test_run_mission_stops_before_next_milestone_when_current_feature_needs_repair(tmp_path):
    discussion = MissionDiscussionPacket(
        mission_id="m1",
        goal="Ship a deterministic terminal Pomodoro timer MVP",
        context_summary="Local-only deterministic mission runner regression.",
        acceptance_criteria_candidates=(
            "CLI exposes a pomodoro command with configurable work minutes, break minutes, and cycle count",
            "Timer engine can run in a fast/test mode using an injectable clock or tick callback so tests do not sleep",
            "Terminal output clearly shows current phase, remaining time, cycle progress, and completion summary",
            "User can pause, resume, and quit via keyboard-friendly controls or documented commands",
            "Automated tests cover phase transitions, formatting, argument validation, and pause/resume/quit behavior",
            "README documents install/run/test commands and a short example session",
        ),
    )
    planned = build_deterministic_plan(
        build_goal_from_discussion(discussion),
        mission_id="m1",
        discussion=discussion,
    )
    mission_dir = write_mission_artifacts(tmp_path / "_missions", planned)
    approve_mission_plan(tmp_path / "_missions", "m1", approved_by="tester")
    seen: list[str] = []

    def runner(config: RunConfig) -> RunResult:
        seen.append(config.feature_task_id or "")
        return _result(config, tmp_path, status="pass", verdict_status="fail")

    summary = run_mission(
        mission_root=tmp_path / "_missions",
        mission_id="m1",
        config=_config(tmp_path, repair_enabled=False),
        dry_run=False,
        max_feature_runs=3,
        runner=runner,
    )

    assert summary.run_ids == ("F001-run",)
    assert seen == ["F001"]
    milestones = json.loads((mission_dir / "milestones.json").read_text())["milestones"]
    assert milestones[0]["status"] == "needs_repair"
    assert milestones[1]["status"] == "planned"
    features = json.loads((mission_dir / "feature-tasks.json").read_text())["feature_tasks"]
    assert features[0]["status"] == "needs_repair"
    assert features[2]["status"] == "planned"
    assert json.loads((mission_dir / "mission_state.json").read_text())["status"] == "needs_repair"


def test_run_mission_blocks_on_unknown_required_assertion(tmp_path):
    planned = build_deterministic_plan("# Export\n\n- [ ] Export CSV", mission_id="m1")
    mission_dir = write_mission_artifacts(tmp_path / "_missions", planned)
    approve_mission_plan(tmp_path / "_missions", "m1", approved_by="tester")

    run_mission(
        mission_root=tmp_path / "_missions",
        mission_id="m1",
        config=_config(tmp_path),
        dry_run=False,
        runner=lambda config: _result(config, tmp_path),
    )

    assert json.loads((mission_dir / "mission_state.json").read_text())["status"] == "blocked"
    assert json.loads((mission_dir / "milestone-verdict.json").read_text())["status"] == "blocked"


def test_run_mission_blocking_handoff_issue_prevents_passed_status(tmp_path):
    planned = build_deterministic_plan("# Export\n\n- [ ] Export CSV", mission_id="m1")
    mission_dir = write_mission_artifacts(tmp_path / "_missions", planned)
    approve_mission_plan(tmp_path / "_missions", "m1", approved_by="tester")

    def runner(config: RunConfig) -> RunResult:
        result = _result(config, tmp_path, status="pass", verdict_status="pass")
        handoff = Handoff(
            path=result.run_dir / "handoff.json",
            present=True,
            valid=True,
            data={"blockers": ["Timer drift prevents pause/resume controls from passing"]},
        )
        return RunResult(**{**result.__dict__, "handoff": handoff})

    run_mission(
        mission_root=tmp_path / "_missions",
        mission_id="m1",
        config=_config(tmp_path),
        dry_run=False,
        runner=runner,
    )

    discovered = json.loads((mission_dir / "discovered-issues.json").read_text())["issues"]
    assert discovered[0]["source_type"] == "handoff"
    assert discovered[0]["blocking"] is True
    assert discovered[0]["source_ref"] == "blockers"
    assert json.loads((mission_dir / "feature-tasks.json").read_text())["feature_tasks"][0]["status"] == "needs_repair"
    assert json.loads((mission_dir / "mission_state.json").read_text())["status"] == "needs_repair"
    status_md = (mission_dir / "status.md").read_text()
    assert "Timer drift prevents pause/resume controls from passing" in status_md


def test_run_mission_handoff_risks_do_not_trap_passed_feature_in_repair(tmp_path):
    planned = build_deterministic_plan("# Export\n\n- [ ] Export CSV", mission_id="m1")
    mission_dir = write_mission_artifacts(tmp_path / "_missions", planned)
    approve_mission_plan(tmp_path / "_missions", "m1", approved_by="tester")

    def runner(config: RunConfig) -> RunResult:
        result = _result(config, tmp_path, status="pass", verdict_status="pass")
        handoff = Handoff(
            path=result.run_dir / "handoff.json",
            present=True,
            valid=True,
            data={
                "risks": ["Later persistence work still needs Postgres integration."],
                "followups": ["Add CSV streaming for large exports later."],
            },
        )
        return RunResult(**{**result.__dict__, "handoff": handoff})

    run_mission(
        mission_root=tmp_path / "_missions",
        mission_id="m1",
        config=_config(tmp_path),
        dry_run=False,
        runner=runner,
    )

    discovered = json.loads((mission_dir / "discovered-issues.json").read_text())["issues"]
    assert [issue["source_ref"] for issue in discovered] == ["risks", "followups"]
    assert [issue["blocking"] for issue in discovered] == [False, False]
    assert json.loads((mission_dir / "feature-tasks.json").read_text())["feature_tasks"][0]["status"] == "passed"
    assert json.loads((mission_dir / "mission_state.json").read_text())["status"] == "passed"
    assert not list((mission_dir / "repair-tasks").glob("R*.md"))
    review = json.loads((mission_dir / "orchestrator-reviews" / "001-post-task-F001.json").read_text())
    assert review["open_blocking_issue_ids"] == []
    assert review["risk_gate_decisions"][0]["action"] == "allow_continue"


def test_run_mission_orchestrator_can_promote_severe_cross_step_risk_to_blocker(tmp_path):
    planned = build_deterministic_plan(
        "# Trading\n\n"
        "## Paper mode guardrails\n"
        "Keep execution paper-only.\n\n"
        "## Strategy controls\n"
        "Add strategy controls.\n\n"
        "## Acceptance Criteria\n"
        "- [ ] Paper mode guardrails hold\n"
        "- [ ] Strategy controls work",
        mission_id="m1",
    )
    mission_dir = write_mission_artifacts(tmp_path / "_missions", planned)
    approve_mission_plan(tmp_path / "_missions", "m1", approved_by="tester")
    seen: list[str] = []

    def runner(config: RunConfig) -> RunResult:
        seen.append(config.feature_task_id)
        result = _result(config, tmp_path, status="pass", verdict_status="pass")
        handoff = Handoff(
            path=result.run_dir / "handoff.json",
            present=True,
            valid=True,
            data={
                "risks": [
                    {
                        "title": "Unsafe live trading guardrail",
                        "description": (
                            "Unsafe to continue: this affects later steps and live trading "
                            "could be enabled before paper-only guardrails are proven."
                        ),
                        "severity": "critical",
                    }
                ],
            },
        )
        return RunResult(**{**result.__dict__, "handoff": handoff})

    summary = run_mission(
        mission_root=tmp_path / "_missions",
        mission_id="m1",
        config=_config(tmp_path),
        dry_run=False,
        max_feature_runs=2,
        runner=runner,
    )

    assert summary.run_ids == ("F001-run",)
    assert seen == ["F001"]
    issue = json.loads((mission_dir / "discovered-issues.json").read_text())["issues"][0]
    assert issue["source_ref"] == "risks"
    assert issue["blocking"] is True
    assert issue["status"] == "blocked"
    assert issue["history"][0]["event_type"] == "risk_promoted_to_blocker"
    features = {
        feature["feature_task_id"]: feature
        for feature in json.loads((mission_dir / "feature-tasks.json").read_text())["feature_tasks"]
    }
    assert features["F001"]["status"] == "blocked"
    assert features["F002"]["status"] == "planned"
    assert json.loads((mission_dir / "milestones.json").read_text())["milestones"][0]["status"] == "blocked"
    assert json.loads((mission_dir / "mission_state.json").read_text())["status"] == "blocked"
    review = json.loads((mission_dir / "orchestrator-reviews" / "001-post-task-F001.json").read_text())
    assert review["risk_gate_decisions"][0]["action"] == "promote_to_blocker"
    assert "high/critical" in review["risk_gate_decisions"][0]["reason"]
    review_md = (mission_dir / "orchestrator-reviews" / "001-post-task-F001.md").read_text()
    assert "Risk gate decisions" in review_md
    assert "promote_to_blocker" in review_md


def test_run_mission_reconciles_stale_needs_repair_from_historical_handoff_risk(tmp_path):
    planned = build_deterministic_plan(
        "# CSV\n\n"
        "## Export CSV\n"
        "Download data.\n\n"
        "## Import CSV\n"
        "Upload data.\n\n"
        "## Acceptance Criteria\n"
        "- [ ] Export CSV works\n"
        "- [ ] Import CSV works",
        mission_id="m1",
    )
    mission_dir = write_mission_artifacts(tmp_path / "_missions", planned)
    approve_mission_plan(tmp_path / "_missions", "m1", approved_by="tester")

    f001_run_dir = tmp_path / "workspaces" / "_runs" / "F001-run"
    f001_run_dir.mkdir(parents=True, exist_ok=True)
    (f001_run_dir / "run.json").write_text(
        json.dumps(
            {
                "run_id": "F001-run",
                "status": "pass",
                "mission_id": "m1",
                "milestone_id": "M001",
                "feature_task_id": "F001",
                "validator_run": {
                    "status": "pass",
                    "summary": "historical pass",
                    "verdicts": [
                        {
                            "assertion_id": "A001",
                            "status": "pass",
                            "required": True,
                        }
                    ],
                },
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )

    contract = json.loads((mission_dir / "validation_contract.json").read_text())
    for assertion in contract["assertions"]:
        if assertion["id"] == "A001":
            assertion["status"] = "pass"
            assertion["applicable_feature_task_ids"] = ["F001"]
    (mission_dir / "validation_contract.json").write_text(json.dumps(contract, indent=2, sort_keys=True) + "\n")

    features = json.loads((mission_dir / "feature-tasks.json").read_text())
    for feature in features["feature_tasks"]:
        if feature["feature_task_id"] == "F001":
            feature["status"] = "needs_repair"
            feature["latest_run_refs"] = ["F001-run"]
            feature["validation_assertion_ids"] = []
            feature["discovered_issue_ids"] = ["DI-M1-F001-RISK"]
        elif feature["feature_task_id"] == "F002":
            feature["status"] = "planned"
    (mission_dir / "feature-tasks.json").write_text(json.dumps(features, indent=2, sort_keys=True) + "\n")

    milestones = json.loads((mission_dir / "milestones.json").read_text())
    milestones["milestones"][0]["status"] = "needs_repair"
    milestones["milestones"][0]["discovered_issue_ids"] = ["DI-M1-F001-RISK"]
    (mission_dir / "milestones.json").write_text(json.dumps(milestones, indent=2, sort_keys=True) + "\n")

    state = json.loads((mission_dir / "mission_state.json").read_text())
    state["status"] = "needs_repair"
    state["current_milestone_id"] = "M001"
    state["current_feature_task_id"] = "F001"
    (mission_dir / "mission_state.json").write_text(json.dumps(state, indent=2, sort_keys=True) + "\n")

    (mission_dir / "discovered-issues.json").write_text(
        json.dumps(
            {
                "schema_version": "1",
                "mission_id": "m1",
                "issues": [
                    {
                        "issue_id": "DI-M1-F001-RISK",
                        "mission_id": "m1",
                        "milestone_id": "M001",
                        "feature_task_id": "F001",
                        "run_id": "F001-run",
                        "run_role": "worker",
                        "source_type": "handoff",
                        "source_ref": "risks",
                        "title": "Later import streaming needs tuning",
                        "description": "Later import streaming needs tuning",
                        "category": "unknown",
                        "severity": "medium",
                        "status": "new",
                        "blocking": True,
                        "assertion_ids": [],
                        "affected_files": [],
                        "evidence_refs": [],
                        "history": [],
                    }
                ],
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    seen: list[str] = []

    def runner(config: RunConfig) -> RunResult:
        seen.append(config.feature_task_id)
        return _result(config, tmp_path, status="pass", verdict_status="pass")

    summary = run_mission(
        mission_root=tmp_path / "_missions",
        mission_id="m1",
        config=_config(tmp_path),
        dry_run=False,
        max_feature_runs=1,
        runner=runner,
    )

    assert summary.run_ids == ("F002-run",)
    assert seen == ["F002"]
    normalized_issue = json.loads((mission_dir / "discovered-issues.json").read_text())["issues"][0]
    assert normalized_issue["source_ref"] == "risks"
    assert normalized_issue["blocking"] is False
    features_after = {
        feature["feature_task_id"]: feature
        for feature in json.loads((mission_dir / "feature-tasks.json").read_text())["feature_tasks"]
    }
    assert features_after["F001"]["status"] == "passed"
    assert features_after["F002"]["status"] == "passed"
    assert json.loads((mission_dir / "mission_state.json").read_text())["status"] == "passed"


def test_run_mission_generates_repair_task_for_failed_assertion(tmp_path):
    planned = build_deterministic_plan("# Export\n\n- [ ] Export CSV", mission_id="m1")
    mission_dir = write_mission_artifacts(tmp_path / "_missions", planned)
    approve_mission_plan(tmp_path / "_missions", "m1", approved_by="tester")

    run_mission(
        mission_root=tmp_path / "_missions",
        mission_id="m1",
        config=_config(tmp_path),
        dry_run=False,
        runner=lambda config: _result(config, tmp_path, status="pass", verdict_status="fail"),
    )

    assert json.loads((mission_dir / "mission_state.json").read_text())["status"] == "needs_repair"
    repairs = sorted((mission_dir / "repair-tasks").glob("R*.md"))
    assert len(repairs) == 1
    repair_text = repairs[0].read_text()
    assert "Failed required assertions" in repair_text
    assert "Source discovered issues" in repair_text
    discovered = json.loads((mission_dir / "discovered-issues.json").read_text())["issues"]
    assert discovered[0]["source_type"] == "validator_finding"
    assert discovered[0]["feature_task_id"] == "F001"
    assert discovered[0]["assertion_ids"] == ["A001"]
    assert discovered[0]["issue_id"] in repair_text
    reviews = sorted((mission_dir / "orchestrator-reviews").glob("*.md"))
    assert [path.name for path in reviews] == ["001-post-task-F001.md", "002-milestone-M001.md"]
    review = reviews[0].read_text()
    assert "Boundary: `post_task`" in review
    assert "review all discovered issues" in review
    assert "Do not adjust the overall milestone task list" in review
    assert "Only recommend milestone-level task changes" in review


def test_run_mission_selects_pending_repair_task_after_worker_interruption(tmp_path):
    planned = build_deterministic_plan("# Export\n\n- [ ] Export CSV", mission_id="m1")
    mission_dir = write_mission_artifacts(tmp_path / "_missions", planned)
    approve_mission_plan(tmp_path / "_missions", "m1", approved_by="tester")
    seen_task_files: list[Path] = []

    def first_runner(config: RunConfig) -> RunResult:
        seen_task_files.append(config.task_file)
        return _result(config, tmp_path, status="failed")

    first = run_mission(
        mission_root=tmp_path / "_missions",
        mission_id="m1",
        config=_config(tmp_path, repair_enabled=True),
        dry_run=False,
        runner=first_runner,
    )

    assert first.status == "needs_repair"
    repairs = sorted((mission_dir / "repair-tasks").glob("R*.md"))
    assert len(repairs) == 1
    assert json.loads((mission_dir / "feature-tasks.json").read_text())["feature_tasks"][0]["status"] == "needs_repair"

    def repair_runner(config: RunConfig) -> RunResult:
        seen_task_files.append(config.task_file)
        result = _result(config, tmp_path, status="pass", verdict_status="pass")
        repair_run_dir = tmp_path / "workspaces" / "_runs" / "F001-repair-run"
        repair_run_dir.mkdir(parents=True, exist_ok=True)
        return RunResult(**{**result.__dict__, "run_dir": repair_run_dir})

    second = run_mission(
        mission_root=tmp_path / "_missions",
        mission_id="m1",
        config=_config(tmp_path, repair_enabled=True),
        dry_run=False,
        runner=repair_runner,
    )

    assert second.run_ids == ("F001-repair-run",)
    assert seen_task_files[0].parent.name == "feature-tasks"
    assert seen_task_files[1] == repairs[0]
    assert json.loads((mission_dir / "feature-tasks.json").read_text())["feature_tasks"][0]["status"] == "passed"
    assert json.loads((mission_dir / "mission_state.json").read_text())["status"] == "passed"


def test_successful_mission_repair_resolves_source_discovered_issues(tmp_path):
    planned = build_deterministic_plan("# Export\n\n- [ ] Export CSV", mission_id="m1")
    mission_dir = write_mission_artifacts(tmp_path / "_missions", planned)
    approve_mission_plan(tmp_path / "_missions", "m1", approved_by="tester")

    def first_runner(config: RunConfig) -> RunResult:
        result = _result(config, tmp_path, status="pass", verdict_status="pass")
        handoff = Handoff(
            path=result.run_dir / "handoff.json",
            present=True,
            valid=True,
            data={"blockers": ["Timer drift prevents pause/resume controls from passing"]},
        )
        return RunResult(**{**result.__dict__, "handoff": handoff})

    run_mission(
        mission_root=tmp_path / "_missions",
        mission_id="m1",
        config=_config(tmp_path, repair_enabled=True),
        dry_run=False,
        runner=first_runner,
    )

    issue_before = json.loads((mission_dir / "discovered-issues.json").read_text())["issues"][0]
    assert issue_before["status"] == "new"
    repairs = sorted((mission_dir / "repair-tasks").glob("R*.md"))
    assert issue_before["issue_id"] in repairs[0].read_text()

    def repair_runner(config: RunConfig) -> RunResult:
        assert config.task_file == repairs[0]
        result = _result(config, tmp_path, status="pass", verdict_status="pass")
        repair_run_dir = tmp_path / "workspaces" / "_runs" / "F001-handoff-repair-run"
        repair_run_dir.mkdir(parents=True, exist_ok=True)
        return RunResult(**{**result.__dict__, "run_dir": repair_run_dir})

    run_mission(
        mission_root=tmp_path / "_missions",
        mission_id="m1",
        config=_config(tmp_path, repair_enabled=True),
        dry_run=False,
        runner=repair_runner,
    )

    issue_after = json.loads((mission_dir / "discovered-issues.json").read_text())["issues"][0]
    assert issue_after["status"] == "resolved"
    assert issue_after["history"][0]["event_type"] == "issue_resolved_by_repair"
    assert json.loads((mission_dir / "mission_state.json").read_text())["status"] == "passed"


def test_run_mission_persists_validator_repair_state_when_repair_disabled(tmp_path):
    planned = build_deterministic_plan("# Export\n\n- [ ] Export CSV", mission_id="m1")
    mission_dir = write_mission_artifacts(tmp_path / "_missions", planned)
    approve_mission_plan(tmp_path / "_missions", "m1", approved_by="tester")

    def runner(config: RunConfig) -> RunResult:
        result = _result(config, tmp_path, status="failed", verdict_status="fail")
        validator_run = ValidatorRun(
            status="failed",
            verdicts=(
                AssertionVerdict(
                    assertion_id=config.issue.validation_contract[0].id,
                    status="fail",
                    reason="CSV file was not created",
                    evidence="missing mission_result.txt",
                    required=True,
                ),
            ),
            summary="required CSV assertion failed",
            repair_required=True,
            repair_instructions="Create mission_result.txt with CSV export contents.",
            raw_output_path=result.run_dir / "validator" / "validator.json",
        )
        return RunResult(
            **{
                **result.__dict__,
                "validator_run": validator_run,
                "worker_retry_count": 1,
                "worker_attempts": (
                    WorkerAttempt(
                        attempt=1,
                        exit_code=1,
                        timed_out=False,
                        retryable=True,
                        retry_reason="handoff missing",
                        log_path=result.run_dir / "agent-attempt-1.log",
                        prompt_path=result.run_dir / "prompt-attempt-1.md",
                        handoff_valid=False,
                    ),
                    WorkerAttempt(
                        attempt=2,
                        exit_code=1,
                        timed_out=False,
                        retryable=False,
                        retry_reason="validator failed",
                        log_path=result.run_dir / "agent-attempt-2.log",
                        prompt_path=result.run_dir / "prompt-attempt-2.md",
                        handoff_valid=True,
                    ),
                ),
            }
        )

    run_mission(
        mission_root=tmp_path / "_missions",
        mission_id="m1",
        config=_config(tmp_path, repair_enabled=False),
        dry_run=False,
        runner=runner,
    )

    repair_state = json.loads((mission_dir / "repair-state.json").read_text())
    issue = repair_state["repairs"][0]
    assert issue["status"] == "open"
    assert issue["mission_id"] == "m1"
    assert issue["feature_task_id"] == "F001"
    assert issue["failed_assertion_ids"] == ["A001"]
    assert issue["validator_reason"] == "CSV file was not created"
    assert issue["validator_evidence"] == "missing mission_result.txt"
    assert issue["repair_instructions"] == "Create mission_result.txt with CSV export contents."
    assert issue["source_run_id"] == "F001-run"
    assert issue["validator_artifact_path"].endswith("validator/validator.json")
    assert json.loads((mission_dir / "feature-tasks.json").read_text())["feature_tasks"][0]["status"] == "needs_repair"
    status_md = (mission_dir / "status.md").read_text()
    assert "## Blockers" in status_md
    assert "A001" in status_md
    master_log = json.loads((mission_dir / "master-run-log.json").read_text())
    assert master_log["summary"]["run_count"] == 1
    assert master_log["summary"]["worker_attempt_count"] == 2
    assert master_log["summary"]["blocker_count"] >= 1
    assert master_log["summary"]["open_blocker_count"] >= 1
    run_entry = master_log["runs"][0]
    assert run_entry["run_id"] == "F001-run"
    assert run_entry["worker_attempt_count"] == 2
    assert run_entry["worker_retry_count"] == 1
    assert run_entry["validator_failed_assertion_ids"] == ["A001"]
    assert any(
        "CSV file was not created" in reason
        for reason in run_entry["validator_blocking_reasons"]
    )
    assert any(blocker["assertion_ids"] == ["A001"] for blocker in master_log["blockers"])
    assert master_log["repairs"][0]["validator_reason"] == "CSV file was not created"
    assert master_log["repairs"][0]["source_run_id"] == "F001-run"
    master_md = (mission_dir / "master-run-log.md").read_text()
    assert "Blockers Ever Hit" in master_md
    assert "Run-Level Blockers" in master_md
    assert "F001-run" in master_md
    assert "A001" in master_md
    assert "CSV file was not created" in master_md
    assert "attempts=2" in master_md


def test_run_mission_blocks_when_validator_requests_repair_despite_passing_verdicts(tmp_path):
    planned = build_deterministic_plan("# Export\n\n- [ ] Export CSV", mission_id="m1")
    mission_dir = write_mission_artifacts(tmp_path / "_missions", planned)
    approve_mission_plan(tmp_path / "_missions", "m1", approved_by="tester")

    def runner(config: RunConfig) -> RunResult:
        result = _result(config, tmp_path, status="pass", verdict_status="pass")
        validator_run = ValidatorRun(
            status="pass",
            verdicts=(
                AssertionVerdict(
                    assertion_id=config.issue.validation_contract[0].id,
                    status="pass",
                    reason="automated checks passed",
                    evidence="pytest passed",
                    required=True,
                ),
            ),
            summary="validator still requires repair for missing manual proof",
            repair_required=True,
            repair_instructions="Attach the missing proof artifact before this can pass.",
            raw_output_path=result.run_dir / "validator" / "validator.json",
        )
        return RunResult(**{**result.__dict__, "validator_run": validator_run})

    run_mission(
        mission_root=tmp_path / "_missions",
        mission_id="m1",
        config=_config(tmp_path, repair_enabled=False),
        dry_run=False,
        runner=runner,
    )

    repair_state = json.loads((mission_dir / "repair-state.json").read_text())
    assert repair_state["repairs"][0]["status"] == "open"
    assert json.loads((mission_dir / "feature-tasks.json").read_text())["feature_tasks"][0]["status"] == "needs_repair"
    assert json.loads((mission_dir / "mission_state.json").read_text())["status"] == "needs_repair"
    assert "Attach the missing proof artifact" in repair_state["repairs"][0]["repair_instructions"]


def test_run_mission_marks_repair_state_resolved_after_enabled_repair_succeeds(tmp_path):
    planned = build_deterministic_plan("# Export\n\n- [ ] Export CSV", mission_id="m1")
    mission_dir = write_mission_artifacts(tmp_path / "_missions", planned)
    approve_mission_plan(tmp_path / "_missions", "m1", approved_by="tester")

    def runner(config: RunConfig) -> RunResult:
        assert config.repair_on_validator_fail is True
        result = _result(config, tmp_path, status="pass", verdict_status="pass")
        raw_validator = result.run_dir / "validator" / "validator.json"
        raw_validator.parent.mkdir(parents=True, exist_ok=True)
        raw_validator.write_text(
            json.dumps(
                {
                    "summary": "initial validator failed",
                    "repair_instructions": "write the missing export file",
                    "verdicts": [
                        {
                            "assertion_id": "A001",
                            "status": "fail",
                            "reason": "CSV file was not created",
                            "evidence": "missing mission_result.txt",
                            "required": True,
                        }
                    ],
                    "repair_required": True,
                }
            ),
            encoding="utf-8",
        )
        validator_run = ValidatorRun(
            status="pass",
            verdicts=(AssertionVerdict(assertion_id="A001", status="pass", reason="fixed", evidence="file exists"),),
            summary="repair succeeded",
            repair_required=False,
            raw_output_path=result.run_dir / "validator-post-repair" / "validator.json",
        )
        return RunResult(
            **{
                **result.__dict__,
                "validator_run": validator_run,
                "repair_attempt": 1,
                "repair_run_id": result.run_dir.name,
                "notes": "Repair completed.",
            }
        )

    run_mission(
        mission_root=tmp_path / "_missions",
        mission_id="m1",
        config=_config(tmp_path, repair_enabled=True),
        dry_run=False,
        runner=runner,
    )

    repair_state = json.loads((mission_dir / "repair-state.json").read_text())
    issue = repair_state["repairs"][0]
    assert issue["status"] == "resolved"
    assert issue["repair_attempts"] == 1
    assert issue["failed_assertion_ids"] == ["A001"]
    assert issue["validator_reason"] == "CSV file was not created"
    assert issue["validator_evidence"] == "missing mission_result.txt"
    assert issue["repair_instructions"] == "write the missing export file"
    assert issue["source_run_id"] == "F001-run"
    assert issue["post_repair_validator_artifact_path"].endswith("validator-post-repair/validator.json")
    assert json.loads((mission_dir / "feature-tasks.json").read_text())["feature_tasks"][0]["status"] == "passed"
    assert json.loads((mission_dir / "mission_state.json").read_text())["status"] == "passed"


def test_run_mission_uses_scripted_local_runner_repair_revalidation_loop(tmp_path, monkeypatch):
    planned = build_deterministic_plan("# Export\n\n- [ ] Export CSV", mission_id="m1")
    mission_dir = write_mission_artifacts(tmp_path / "_missions", planned)
    approve_mission_plan(tmp_path / "_missions", "m1", approved_by="tester")
    call_log: list[str] = []

    fail_output = json.dumps(
        {
            "summary": "export marker missing",
            "verdicts": [
                {
                    "assertion_id": "A001",
                    "status": "fail",
                    "reason": "mission_result.txt missing",
                    "evidence": "independent file check failed",
                }
            ],
            "repair_required": True,
            "repair_instructions": "Create mission_result.txt during repair.",
        }
    )
    pass_output = json.dumps(
        {
            "summary": "export marker present",
            "verdicts": [{"assertion_id": "A001", "status": "pass", "reason": "file exists"}],
            "repair_required": False,
            "repair_instructions": "",
        }
    )

    def fake_agent_command(agent, workspace, prompt_file, *, max_turns, command_template=None):
        call_log.append(agent)
        if agent == "worker" and call_log.count("worker") == 1:
            script = "from pathlib import Path; Path('worker.txt').write_text('initial\\n')"
            return ["python3", "-c", script]
        if agent == "worker":
            script = "from pathlib import Path; Path('mission_result.txt').write_text('done\\n')"
            return ["python3", "-c", script]
        if agent == "validator":
            output = fail_output if call_log.count("validator") == 1 else pass_output
            return ["python3", "-c", f"from pathlib import Path; Path('validator.json').write_text({output!r})"]
        raise AssertionError(f"unexpected agent {agent}")

    monkeypatch.setattr(local_runner, "build_agent_command", fake_agent_command)

    run_mission(
        mission_root=tmp_path / "_missions",
        mission_id="m1",
        config=_scripted_config(tmp_path),
        dry_run=False,
        runner=local_runner.run_local,
    )

    assert call_log == ["worker", "validator", "worker", "validator"]
    repair_state = json.loads((mission_dir / "repair-state.json").read_text())
    issue = repair_state["repairs"][0]
    assert issue["status"] == "resolved"
    assert issue["failed_assertion_ids"] == ["A001"]
    assert issue["validator_reason"] == "mission_result.txt missing"
    assert issue["repair_instructions"] == "Create mission_result.txt during repair."
    assert json.loads((mission_dir / "feature-tasks.json").read_text())["feature_tasks"][0]["status"] == "passed"


def test_run_mission_rejects_malformed_approval_marker(tmp_path):
    planned = build_deterministic_plan("# Export\n\n- [ ] Export CSV", mission_id="m1")
    mission_dir = write_mission_artifacts(tmp_path / "_missions", planned)
    mission = json.loads((mission_dir / "mission.json").read_text())
    mission["approval"] = {}
    mission["approved"] = True
    (mission_dir / "mission.json").write_text(json.dumps(mission))

    summary = run_mission(mission_root=tmp_path / "_missions", mission_id="m1", config=_config(tmp_path), dry_run=False)

    assert summary.dry_run is True
    assert summary.message.startswith("mission is not approved")


def test_select_next_feature_skips_passed_features(tmp_path):
    planned = build_deterministic_plan("# Export\n\n- [ ] Export CSV", mission_id="m1")
    mission_dir = write_mission_artifacts(tmp_path / "_missions", planned)
    doc = json.loads((mission_dir / "feature-tasks.json").read_text())
    doc["feature_tasks"][0]["status"] = "passed"
    (mission_dir / "feature-tasks.json").write_text(json.dumps(doc))

    assert select_next_feature(mission_dir, "m1") is None
