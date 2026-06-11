"""Serial coordinator for approved mission artifacts."""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from agent_orchestrator.core.config import OrchestratorConfig, enforce_security_policy, resolve_role
from agent_orchestrator.core.issues.discovered import TERMINAL_STATUSES
from agent_orchestrator.core.local_runner import run_local
from agent_orchestrator.core.models import BehaviorCheck, DiscoveredIssue, FeatureTask, LifecycleEvent, MissionApproval, MissionMilestone, NormalizedIssue, ValidationAssertion
from agent_orchestrator.core.mission.artifacts import MissionArtifactError
from agent_orchestrator.core.mission.discovered_issues import (
    issue_ids_for_repair,
    load_discovered_issues,
    mark_repair_source_issues_resolved,
    record_discovered_issues_for_result,
    record_merge_attempt_issue,
    record_resolved_repair_issue,
)
from agent_orchestrator.core.mission.master_log import write_master_run_log
from agent_orchestrator.core.mission.repair import RepairTaskInput, render_repair_task
from agent_orchestrator.core.mission.state import MissionStateStore
from agent_orchestrator.core.mission.status import derive_feature_status
from agent_orchestrator.core.mission.validation import MilestoneVerdict, aggregate_milestone_verdict
from agent_orchestrator.core.prompt_bundle import load_prompt_provenance
from agent_orchestrator.core.run.models import DEFAULT_AGENT_MAX_TURNS, RunConfig, RunResult, RunStarted
from agent_orchestrator.merge.queue import IntegrationCandidate, MergeAttempt, land_integration_branch, prepare_integration_workspace

RunnerCallable = Callable[[RunConfig], RunResult]


@dataclass(frozen=True)
class MissionSelection:
    mission_id: str
    mission_title: str
    milestone_id: str
    milestone_title: str
    feature_task_id: str
    feature_task_title: str
    task_file: Path
    is_repair: bool = False
    repair_issue_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class MissionRunSummary:
    mission_id: str
    dry_run: bool
    selected: MissionSelection | None
    run_ids: tuple[str, ...] = ()
    status: str = "planned"
    message: str = ""

    def to_json(self) -> dict[str, object]:
        return {
            "mission_id": self.mission_id,
            "dry_run": self.dry_run,
            "selected": {
                "milestone_id": self.selected.milestone_id,
                "milestone_title": self.selected.milestone_title,
                "feature_task_id": self.selected.feature_task_id,
                "feature_task_title": self.selected.feature_task_title,
                "task_file": str(self.selected.task_file),
            } if self.selected else None,
            "run_ids": list(self.run_ids),
            "status": self.status,
            "message": self.message,
        }


@dataclass(frozen=True)
class MissionIntegrationContext:
    root: Path
    base_branch: str
    integration_branch: str


def run_mission(
    *,
    mission_root: Path,
    mission_id: str,
    config: OrchestratorConfig,
    max_feature_runs: int | None = None,
    dry_run: bool = True,
    runner: RunnerCallable = run_local,
    run_recorder: Callable[[RunResult], None] | None = None,
    run_start_recorder: Callable[[RunStarted], None] | None = None,
) -> MissionRunSummary:
    """Advance an approved mission until complete, stopped, or an explicit run cap is reached."""

    if max_feature_runs is not None and max_feature_runs < 1:
        raise MissionArtifactError("--max-feature-runs must be at least 1")

    mission_dir = mission_root / mission_id
    store = MissionStateStore(mission_root, mission_id)
    mission = _read_json(mission_dir / "mission.json")
    state = _read_json(mission_dir / "mission_state.json")
    if mission.get("mission_id") != mission_id:
        raise MissionArtifactError(f"mission_id mismatch in {mission_dir / 'mission.json'}")
    approved = _mission_has_valid_approval(mission)
    if not approved:
        selection = select_next_feature(mission_dir, mission_id)
        write_master_run_log(mission_dir, workspace_root=config.repo.workspace_root)
        return MissionRunSummary(mission_id, True, selection, status=str(state.get("status", "planned")), message="mission is not approved; refusing write mode")

    _reconcile_repair_statuses(mission_dir, mission_id)
    mission = _read_json(mission_dir / "mission.json")
    state = _read_json(mission_dir / "mission_state.json")
    selection = _select_next_mission_work(mission_dir, mission_id, repair_enabled=config.repair.enabled)
    if selection is None:
        _write_status_report(mission_dir, mission, state, next_action="No runnable feature tasks remain.")
        write_master_run_log(mission_dir, workspace_root=config.repo.workspace_root)
        return MissionRunSummary(mission_id, dry_run, None, status=str(state.get("status", "approved")), message="no runnable feature tasks")
    if dry_run:
        _write_status_report(mission_dir, mission, state, next_action=f"Next feature task: {selection.feature_task_id}")
        write_master_run_log(mission_dir, workspace_root=config.repo.workspace_root)
        return MissionRunSummary(mission_id, True, selection, status=str(state.get("status", "approved")), message=_expected_command(selection))

    integration = _prepare_mission_integration_context(mission_id=mission_id, config=config)
    run_config_source = _config_for_integration(config, integration.root) if integration else config
    run_ids: list[str] = []
    while max_feature_runs is None or len(run_ids) < max_feature_runs:
        selection = _select_next_mission_work(mission_dir, mission_id, repair_enabled=config.repair.enabled)
        if selection is None:
            break
        store.record_feature_started(
            milestone_id=selection.milestone_id,
            feature_task_id=selection.feature_task_id,
        )

        run_config = build_feature_run_config(run_config_source, mission_id, selection)
        if run_start_recorder is not None:
            run_config = replace(run_config, run_started_recorder=run_start_recorder)
        result = runner(run_config)
        run_id = result.run_dir.name
        run_ids.append(run_id)
        run_json_path = _ensure_run_json(result)
        if run_recorder is not None:
            run_recorder(result)

        repair_issue = None
        if _result_has_repair_signal(result):
            repair_issue = _record_repair_state(
                mission_dir,
                selection,
                result,
                repair_enabled=config.repair.enabled,
                repair_cap=config.repair.max_attempts,
            )

        repair_unresolved = bool(repair_issue and repair_issue.get("status") != "resolved")
        if repair_issue and repair_issue.get("status") == "resolved":
            record_resolved_repair_issue(mission_dir, repair_issue)
        new_issues = record_discovered_issues_for_result(
            mission_dir,
            mission_id=selection.mission_id,
            milestone_id=selection.milestone_id,
            feature_task_id=selection.feature_task_id,
            result=result,
        )
        if selection.is_repair and result.status == "pass":
            mark_repair_source_issues_resolved(
                mission_dir,
                mission_id=selection.mission_id,
                feature_task_id=selection.feature_task_id,
                repair_issue_ids=selection.repair_issue_ids,
                result=result,
            )
        risk_decisions = _apply_orchestrator_risk_gate(mission_dir, selection, result)
        current_feature_issues = tuple(
            issue
            for issue in _load_discovered_issues_for_review(mission_dir)
            if issue.feature_task_id == selection.feature_task_id and issue.status not in TERMINAL_STATUSES
        )
        unresolved_blocking_issues = tuple(issue for issue in current_feature_issues if issue.blocking)
        if result.status == "pass" and not repair_unresolved and not unresolved_blocking_issues:
            feature_status = "passed"
        elif any(issue.status == "blocked" for issue in unresolved_blocking_issues):
            feature_status = "blocked"
        else:
            feature_status = "needs_repair"
        if feature_status == "passed" and integration:
            merge_attempt = _land_passed_feature_run(
                integration=integration,
                result=result,
                validation_commands=config.validation.commands,
            )
            _record_merge_attempt_for_result(mission_dir, selection, result, merge_attempt)
            if merge_attempt.status != "landed":
                feature_status = "needs_repair"
        store.set_feature_status(selection.feature_task_id, feature_status, run_id=run_id)
        _write_orchestrator_issue_review(mission_dir, selection, result, boundary="post_task", risk_decisions=risk_decisions)
        verdict = _aggregate_current_milestone(mission_dir, mission_id, selection.milestone_id, run_json_path=run_json_path)
        milestone_status = _refresh_milestone_status(
            mission_dir,
            selection.mission_id,
            selection.milestone_id,
            run_id=run_id,
            verdict=verdict,
        )
        if milestone_status == "needs_repair":
            _render_repair_from_verdict(mission_dir, selection, result, verdict)
        if milestone_status != "running":
            _write_orchestrator_issue_review(mission_dir, selection, result, boundary="milestone")
        mission_status = _derive_mission_state_after_milestone(mission_dir, milestone_status)
        store.set_mission_status(mission_status, clear_current=mission_status == "passed")
        store.append_timeline_text(f"`feature_finished` `{selection.feature_task_id}` status `{feature_status}` run `{run_id}`")
        write_master_run_log(mission_dir, workspace_root=config.repo.workspace_root)
        if _should_stop_mission_slice(
            result,
            feature_status=feature_status,
            milestone_status=milestone_status,
            mission_status=mission_status,
        ):
            break

    mission = _read_json(mission_dir / "mission.json")
    state = _read_json(mission_dir / "mission_state.json")
    _write_status_report(mission_dir, mission, state, next_action="Continue running mission or repair failed features.")
    write_master_run_log(mission_dir, workspace_root=config.repo.workspace_root)
    return MissionRunSummary(mission_id, False, selection, tuple(run_ids), str(state.get("status", "running")), "mission advanced")


def _mission_has_valid_approval(mission: dict[str, object]) -> bool:
    if mission.get("approved") is not True or not isinstance(mission.get("approval"), dict):
        return False
    try:
        approval = MissionApproval.from_json(mission["approval"])  # type: ignore[arg-type]
    except (KeyError, TypeError, ValueError):
        return False
    return bool(approval.approved_by and approval.approved_at)


def _should_stop_mission_slice(
    result: RunResult,
    *,
    feature_status: str,
    milestone_status: str,
    mission_status: str,
) -> bool:
    """Return whether a bounded run-mission slice must stop before selecting more work."""

    return (
        result.status != "pass"
        or feature_status != "passed"
        or milestone_status in {"needs_repair", "blocked"}
        or mission_status in {"needs_repair", "blocked"}
    )


def _reconcile_repair_statuses(mission_dir: Path, mission_id: str) -> None:
    """Clear stale repair statuses when current contract/issues prove the feature is healthy."""

    store = MissionStateStore(mission_dir.parent, mission_id)
    features = store.load_feature_tasks()
    assertions = store.load_validation_contract()
    issues = store.load_discovered_issues()
    store.save_discovered_issues(issues)
    changed = False
    for feature in features:
        if feature.status not in {"needs_repair", "blocked"}:
            continue
        derived = derive_feature_status(feature, assertions, issues, strict_unknown=False)
        if derived != "passed":
            continue
        store.set_feature_status(feature.feature_task_id, "passed")
        store.append_timeline_text(
            f"`feature_repair_reconciled` `{feature.feature_task_id}` status `passed`"
        )
        changed = True
    if changed:
        _reconcile_mission_after_feature_repair(mission_dir, mission_id)


def _reconcile_mission_after_feature_repair(mission_dir: Path, mission_id: str) -> None:
    store = MissionStateStore(mission_dir.parent, mission_id)
    features_doc = store.load_raw_index("feature-tasks.json")
    milestones_doc = store.load_raw_index("milestones.json")
    for milestone in milestones_doc.get("milestones", []):
        if not isinstance(milestone, dict) or milestone.get("status") not in {"needs_repair", "blocked"}:
            continue
        feature_ids = set(str(value) for value in milestone.get("feature_task_ids", ()))
        statuses = [
            str(feature.get("status", "planned"))
            for feature in features_doc.get("feature_tasks", [])
            if isinstance(feature, dict) and str(feature.get("feature_task_id")) in feature_ids
        ]
        if any(status in {"needs_repair", "blocked"} for status in statuses):
            continue
        new_status = "passed" if statuses and all(status == "passed" for status in statuses) else "running"
        store.set_milestone_status(str(milestone.get("milestone_id")), new_status)
    milestones = store.load_milestones()
    if any(milestone.status in {"needs_repair", "blocked"} for milestone in milestones):
        return
    if milestones and all(milestone.status == "passed" for milestone in milestones):
        store.set_mission_status("passed", clear_current=True)
    else:
        store.set_mission_status("running")


def _prepare_mission_integration_context(
    *,
    mission_id: str,
    config: OrchestratorConfig,
) -> MissionIntegrationContext | None:
    """Prepare the sequential integration clone used as the source for feature workspaces."""

    if not config.merge_queue.enabled:
        return None
    repo = config.repo.local_path
    workspace_root = config.repo.workspace_root
    if repo is None or workspace_root is None:
        raise MissionArtifactError("run-mission merge_queue requires repo.local_path and repo.workspace_root in config")
    integration_root = config.merge_queue.integration_root or (workspace_root / "_integration" / safe_mission_path(mission_id))
    enforce_security_policy(config, {"workspace_root": workspace_root, "integration_root": integration_root})
    base_branch = config.merge_queue.base_branch or config.repo.default_branch or _current_branch(repo) or "main"
    integration_branch = config.merge_queue.integration_branch or base_branch
    root = prepare_integration_workspace(
        repo=repo,
        integration_root=integration_root,
        base_ref=base_branch,
        integration_branch=integration_branch,
        reset_integration=False,
    )
    return MissionIntegrationContext(root=root, base_branch=base_branch, integration_branch=integration_branch)


def _config_for_integration(config: OrchestratorConfig, integration_repo: Path) -> OrchestratorConfig:
    """Return a config whose workers clone from the current integration branch."""

    return replace(config, repo=replace(config.repo, local_path=integration_repo))


def _current_branch(repo: Path) -> str | None:
    completed = subprocess.run(
        ("git", "rev-parse", "--abbrev-ref", "HEAD"),
        cwd=repo,
        text=True,
        capture_output=True,
        check=False,
    )
    branch = completed.stdout.strip()
    if completed.returncode != 0 or not branch or branch == "HEAD":
        return None
    return branch


def safe_mission_path(mission_id: str) -> str:
    return "".join(ch.lower() if ch.isalnum() else "-" for ch in mission_id).strip("-")[:80] or "mission"


def _land_passed_feature_run(
    *,
    integration: MissionIntegrationContext,
    result: RunResult,
    validation_commands: tuple[str, ...],
) -> MergeAttempt:
    """Land a passed feature's product diff onto the integration branch."""

    merge_dir = result.run_dir / "merge"
    merge_dir.mkdir(parents=True, exist_ok=True)
    patch_path = merge_dir / "product.diff.patch"
    # Diff against the run's base sha so work the agent committed is still
    # part of the product diff; a bare `git diff` only sees the working tree.
    # Fall back to a bare diff when the recorded base sha is not resolvable
    # in this workspace (e.g. synthetic run records).
    diff_base: tuple[str, ...] = ()
    if result.base_sha:
        base_check = subprocess.run(
            ("git", "cat-file", "-e", f"{result.base_sha}^{{commit}}"),
            cwd=result.workspace,
            capture_output=True,
            check=False,
        )
        if base_check.returncode == 0:
            diff_base = (result.base_sha,)
    patch_result = subprocess.run(
        (
            "git",
            "diff",
            *diff_base,
            "--",
            ".",
            ":(exclude)TASK.md",
            ":(exclude)VALIDATOR_TASK.md",
            ":(exclude)handoff.json",
            ":(exclude)validator.json",
            ":(exclude).agent-orchestrator/**",
            ":(exclude).pytest_cache/**",
            ":(exclude).ruff_cache/**",
            ":(exclude).mypy_cache/**",
            ":(exclude).venv/**",
            ":(exclude)**/*.egg-info/**",
            ":(exclude)**/__pycache__/**",
            ":(exclude)**/*.pyc",
            ":(exclude).DS_Store",
        ),
        cwd=result.workspace,
        text=True,
        capture_output=True,
        check=False,
    )
    patch_path.write_text(patch_result.stdout, encoding="utf-8")
    if patch_result.returncode != 0:
        return _merge_attempt_for_host_failure(
            result=result,
            patch_path=patch_path,
            status="patch_generation_failed",
            integration=integration,
            notes=(patch_result.stderr or patch_result.stdout).strip(),
        )
    if not patch_result.stdout.strip():
        return _merge_attempt_for_host_failure(
            result=result,
            patch_path=patch_path,
            status="empty_patch",
            integration=integration,
            notes="passed run produced no product diff after excluding orchestrator handoff artifacts",
        )

    candidate = IntegrationCandidate(
        run_id=result.run_dir.name,
        patch_path=patch_path,
        run_dir=result.run_dir,
        status=result.status,
        changed_files=_product_changed_files(result.changed_files),
    )
    attempts = land_integration_branch(
        repo=integration.root,
        base_branch=integration.base_branch,
        integration_branch=integration.integration_branch,
        candidates=(candidate,),
        validation_commands=validation_commands,
        reset_integration=False,
    )
    return attempts[0]


def _product_changed_files(changed_files: tuple[str, ...]) -> tuple[str, ...]:
    excluded = {"TASK.md", "VALIDATOR_TASK.md", "handoff.json", "validator.json"}
    return tuple(
        path
        for path in changed_files
        if path not in excluded
        and not path.startswith(".agent-orchestrator/")
        and not path.startswith(".pytest_cache/")
        and not path.startswith(".ruff_cache/")
        and not path.startswith(".mypy_cache/")
        and not path.startswith(".venv/")
        and ".egg-info/" not in path
        and "__pycache__/" not in path
        and not path.endswith(".pyc")
        and path != ".DS_Store"
    )


def _merge_attempt_for_host_failure(
    *,
    result: RunResult,
    patch_path: Path,
    status: str,
    integration: MissionIntegrationContext,
    notes: str,
) -> MergeAttempt:
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    attempt = MergeAttempt(
        run_id=result.run_dir.name,
        status=status,
        base_ref=integration.base_branch,
        integration_branch=integration.integration_branch,
        started_at=now,
        completed_at=now,
        changed_files=_product_changed_files(result.changed_files),
        patch_path=patch_path,
        merge_dir=result.run_dir / "merge",
        validation_status="not_run",
        notes=notes,
    )
    (result.run_dir / "merge" / "attempt.json").write_text(json.dumps(attempt.to_json(), indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return attempt


def _record_merge_attempt_for_result(
    mission_dir: Path,
    selection: MissionSelection,
    result: RunResult,
    attempt: MergeAttempt,
) -> None:
    """Persist merge-queue evidence and create a blocking issue when landing fails."""

    _attach_merge_attempt_to_run_json(result.run_dir, attempt)
    store = MissionStateStore(mission_dir.parent, selection.mission_id)
    if attempt.status == "landed":
        store.append_timeline_text(
            f"`feature_landed` `{selection.feature_task_id}` "
            f"run `{result.run_dir.name}` branch `{attempt.integration_branch}`"
        )
        return
    record_merge_attempt_issue(
        mission_dir,
        mission_id=selection.mission_id,
        milestone_id=selection.milestone_id,
        feature_task_id=selection.feature_task_id,
        attempt=attempt,
        result=result,
    )
    store.append_timeline_text(
        f"`feature_land_failed` `{selection.feature_task_id}` "
        f"run `{result.run_dir.name}` status `{attempt.status}`"
    )


def _attach_merge_attempt_to_run_json(run_dir: Path, attempt: MergeAttempt) -> None:
    path = run_dir / "run.json"
    if not path.exists():
        return
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return
    data["merge_attempt"] = attempt.to_json()
    _write_json(path, data)


def _select_next_mission_work(mission_dir: Path, mission_id: str, *, repair_enabled: bool) -> MissionSelection | None:
    """Select ordinary planned work, or a pending repair task when enabled."""

    selection = select_next_feature(mission_dir, mission_id)
    if selection is not None:
        return selection
    if repair_enabled:
        return select_next_repair_feature(mission_dir, mission_id)
    return None


def select_next_feature(mission_dir: Path, mission_id: str) -> MissionSelection | None:
    mission = _read_json(mission_dir / "mission.json")
    mission_title = str(mission.get("title") or mission.get("goal") or mission_id)
    milestones_doc = _read_json(mission_dir / "milestones.json")
    features_doc = _read_json(mission_dir / "feature-tasks.json")
    milestones = [MissionMilestone.from_json(m) for m in milestones_doc.get("milestones", [])]
    features = {str(f["feature_task_id"]): FeatureTask.from_json(f) for f in features_doc.get("feature_tasks", [])}
    if any(milestone.status in {"needs_repair", "blocked"} for milestone in milestones):
        return None
    if any(feature.status in {"needs_repair", "blocked"} for feature in features.values()):
        return None
    for milestone in milestones:
        if milestone.status in {"passed", "blocked", "archived", "needs_repair"}:
            continue
        for feature_id in milestone.feature_task_ids:
            feature = features.get(feature_id)
            if feature and feature.status == "planned":
                return MissionSelection(
                    mission_id,
                    mission_title,
                    milestone.milestone_id,
                    milestone.title,
                    feature.feature_task_id,
                    feature.title,
                    _feature_task_path(mission_dir, feature.feature_task_id),
                )
    return None


def select_next_repair_feature(mission_dir: Path, mission_id: str) -> MissionSelection | None:
    """Return the next feature-scoped repair task for a blocked mission slice."""

    mission = _read_json(mission_dir / "mission.json")
    mission_title = str(mission.get("title") or mission.get("goal") or mission_id)
    milestones_doc = _read_json(mission_dir / "milestones.json")
    features_doc = _read_json(mission_dir / "feature-tasks.json")
    milestones = [MissionMilestone.from_json(m) for m in milestones_doc.get("milestones", [])]
    features = {str(f["feature_task_id"]): FeatureTask.from_json(f) for f in features_doc.get("feature_tasks", [])}
    repair_dir = mission_dir / "repair-tasks"
    if not repair_dir.exists():
        return None

    for milestone in milestones:
        if milestone.status not in {"needs_repair", "blocked", "running"}:
            continue
        for feature_id in milestone.feature_task_ids:
            feature = features.get(feature_id)
            if not feature or feature.status not in {"needs_repair", "blocked"}:
                continue
            repair_tasks = sorted(repair_dir.glob(f"R*-{feature.feature_task_id}*.md"))
            if not repair_tasks:
                continue
            repair_task = repair_tasks[-1]
            return MissionSelection(
                mission_id,
                mission_title,
                milestone.milestone_id,
                milestone.title,
                feature.feature_task_id,
                f"Repair {feature.feature_task_id}: {feature.title}",
                repair_task,
                is_repair=True,
                repair_issue_ids=_repair_task_issue_ids(repair_task),
            )
    return None


def _repair_task_issue_ids(path: Path) -> tuple[str, ...]:
    """Extract source discovered issue IDs from rendered repair task markdown."""

    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return ()
    ids: list[str] = []
    in_section = False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("## "):
            in_section = stripped == "## Source discovered issues"
            continue
        if not in_section or not stripped.startswith("- `"):
            continue
        issue_id = stripped.split("`", 2)[1].strip()
        if issue_id:
            ids.append(issue_id)
    return tuple(dict.fromkeys(ids))


def build_feature_run_config(config: OrchestratorConfig, mission_id: str, selection: MissionSelection) -> RunConfig:
    worker_role = resolve_role(config, config.default_role)
    validator_role = resolve_role(config, config.validation.validator_role) if config.validation.validator_role else None
    repair_role = resolve_role(config, config.repair.role) if config.repair.role else None
    repo = config.repo.local_path
    workspace_root = config.repo.workspace_root
    if repo is None or workspace_root is None:
        raise MissionArtifactError("run-mission requires repo.local_path and repo.workspace_root in config")
    policy_summary = enforce_security_policy(config, {"repo": repo, "workspace_root": workspace_root, "task_file": selection.task_file})
    issue = NormalizedIssue(
        source="local",
        external_id=selection.feature_task_id,
        title=selection.feature_task_id,
        body=selection.task_file.read_text(encoding="utf-8"),
        repo=str(repo),
        validation_contract=_assertions_for_feature(selection.task_file.parent.parent, selection.feature_task_id),
    )
    behavior_checks = tuple(
        BehaviorCheck(
            name=str(check.get("name", f"behavior-{idx}")),
            command=str(check["command"]),
            expected_artifacts=tuple(str(p) for p in check.get("expected_artifacts", config.behavior.artifact_paths)),
            timeout_seconds=float(check.get("timeout_seconds", config.behavior.timeout_seconds)),
        )
        for idx, check in enumerate(config.behavior.checks, start=1)
    )
    effective = config.effective_summary()
    effective.update({"mission_id": mission_id, "milestone_id": selection.milestone_id, "feature_task_id": selection.feature_task_id})
    return RunConfig(
        issue=issue,
        agent=worker_role.agent,
        repo=repo.resolve(),
        workspace_root=workspace_root.resolve(),
        task_file=selection.task_file.resolve(),
        max_seconds=worker_role.timeout_seconds or 900,
        agent_max_turns=worker_role.max_turns or DEFAULT_AGENT_MAX_TURNS,
        validation_commands=config.validation.commands,
        validator_agent=validator_role.agent if validator_role else None,
        validator_max_seconds=validator_role.timeout_seconds if validator_role and validator_role.timeout_seconds else 300,
        validator_max_turns=validator_role.max_turns if validator_role and validator_role.max_turns else 4,
        strict_validator=config.validation.strict,
        repair_on_validator_fail=config.repair.enabled,
        require_handoff=config.validation.require_handoff,
        behavior_checks=behavior_checks,
        config_path=config.path,
        effective_config=effective,
        security_policy_summary=policy_summary,
        security_forbidden_paths=config.security.forbidden_paths,
        security_allowed_workspace_roots=config.security.allowed_workspace_roots,
        agent_command_template=worker_role.command_template,
        validator_command_template=validator_role.command_template if validator_role else None,
        repair_agent=repair_role.agent if repair_role else None,
        repair_command_template=repair_role.command_template if repair_role else None,
        mission_id=mission_id,
        mission_title=selection.mission_title,
        milestone_id=selection.milestone_id,
        milestone_title=selection.milestone_title,
        feature_task_id=selection.feature_task_id,
        feature_task_title=selection.feature_task_title,
        run_role="worker",
        prompt_provenance=load_prompt_provenance(config.prompt_bundle),
        worker_retry_attempts=config.repair.worker_retry_attempts,
    )


def _assertions_for_feature(mission_dir: Path, feature_task_id: str) -> tuple[ValidationAssertion, ...]:
    path = mission_dir / "validation_contract.json"
    if not path.exists():
        return ()
    doc = _read_json(path)
    assertions = []
    for raw in doc.get("assertions", []):
        task_ids = tuple(str(v) for v in raw.get("applicable_feature_task_ids", ()))
        if not task_ids or feature_task_id in task_ids:
            assertions.append(ValidationAssertion(
                id=str(raw["id"]), statement=str(raw.get("statement", "")), source=str(raw.get("source", "mission")),
                required=bool(raw.get("required", True)), method=str(raw.get("method", "scrutiny")),
                status=str(raw.get("status", "untested")), evidence=tuple(str(v) for v in raw.get("evidence", ())),
                applicable_feature_task_ids=task_ids,
            ))
    return tuple(assertions)


def _aggregate_current_milestone(mission_dir: Path, mission_id: str, milestone_id: str, *, run_json_path: Path) -> MilestoneVerdict:
    required_ids = _required_assertion_ids_for_milestone(mission_dir, milestone_id)
    run_json_paths = _milestone_run_json_paths(mission_dir, milestone_id) + (run_json_path,)
    return aggregate_milestone_verdict(
        mission_dir=mission_dir,
        mission_id=mission_id,
        milestone_id=milestone_id,
        required_assertion_ids=required_ids,
        run_json_paths=run_json_paths,
        strict_unknown=True,
    )


def _required_assertion_ids_for_milestone(mission_dir: Path, milestone_id: str) -> tuple[str, ...]:
    milestones_doc = _read_json(mission_dir / "milestones.json")
    milestone = next((m for m in milestones_doc.get("milestones", []) if m.get("milestone_id") == milestone_id), {})
    feature_ids = set(str(v) for v in milestone.get("feature_task_ids", ()))
    contract = _read_json(mission_dir / "validation_contract.json") if (mission_dir / "validation_contract.json").exists() else {"assertions": []}
    ids: list[str] = []
    for assertion in contract.get("assertions", []):
        if not assertion.get("required", True):
            continue
        applicable = set(str(v) for v in assertion.get("applicable_feature_task_ids", ()))
        if not applicable or applicable & feature_ids:
            ids.append(str(assertion["id"]))
    return tuple(ids)


def _milestone_run_json_paths(mission_dir: Path, milestone_id: str) -> tuple[Path, ...]:
    features_doc = _read_json(mission_dir / "feature-tasks.json") if (mission_dir / "feature-tasks.json").exists() else {"feature_tasks": []}
    milestones_doc = _read_json(mission_dir / "milestones.json")
    milestone = next((m for m in milestones_doc.get("milestones", []) if m.get("milestone_id") == milestone_id), {})
    feature_ids = set(str(v) for v in milestone.get("feature_task_ids", ()))
    run_refs: list[str] = []
    for feature in features_doc.get("feature_tasks", []):
        if str(feature.get("feature_task_id")) not in feature_ids:
            continue
        refs = [str(ref) for ref in feature.get("latest_run_refs", [])]
        if refs:
            run_refs.append(refs[-1])
    if not run_refs:
        run_refs = [str(ref) for ref in milestone.get("run_refs", [])]
    paths: list[Path] = []
    for run_ref in run_refs:
        paths.extend(sorted(mission_dir.parent.parent.glob(f"**/_runs/{run_ref}/run.json")))
    return tuple(paths)


def _refresh_milestone_status(
    mission_dir: Path,
    mission_id: str,
    milestone_id: str,
    *,
    run_id: str,
    verdict: MilestoneVerdict,
) -> str:
    store = MissionStateStore(mission_dir.parent, mission_id)
    features_doc = store.load_raw_index("feature-tasks.json")
    milestones_doc = store.load_raw_index("milestones.json")
    milestone = next(m for m in milestones_doc["milestones"] if m["milestone_id"] == milestone_id)
    statuses = [f.get("status", "planned") for f in features_doc["feature_tasks"] if f["feature_task_id"] in milestone.get("feature_task_ids", [])]
    if any(s == "blocked" for s in statuses):
        status = "blocked"
    elif any(s == "needs_repair" for s in statuses):
        status = "needs_repair"
    elif "planned" in statuses or "running" in statuses:
        # Serial execution should keep the current milestone runnable while sibling
        # feature tasks have not run yet. Unknown assertions for planned siblings are
        # expected progress state, not a terminal milestone blocker.
        status = "running"
    elif verdict.status in {"needs_repair", "blocked"}:
        status = verdict.status
    elif statuses and all(s == "passed" for s in statuses):
        status = "passed"
    else:
        status = "running"
    store.set_milestone_status(milestone_id, status, run_id=run_id)
    return status


def _derive_mission_state_after_milestone(mission_dir: Path, milestone_status: str) -> str:
    if milestone_status == "needs_repair":
        return "needs_repair"
    if milestone_status == "blocked":
        return "blocked"
    milestones = _read_json(mission_dir / "milestones.json").get("milestones", [])
    if milestones and all(m.get("status") == "passed" for m in milestones):
        return "passed"
    return "approved" if milestone_status == "passed" else "running"


def _render_repair_from_verdict(mission_dir: Path, selection: MissionSelection, result: RunResult, verdict: MilestoneVerdict) -> None:
    open_issue_ids = _issue_ids_for_repair(mission_dir, selection.feature_task_id, ())
    failed = (
        verdict.required_failed
        or (("worker run did not pass",) if result.status != "pass" else ())
        or (("discovered issue requires repair",) if open_issue_ids else ())
    )
    if not failed:
        return
    repair_dir = mission_dir / "repair-tasks"
    existing_for_feature = tuple(repair_dir.glob(f"R*-{selection.feature_task_id}*.md")) if repair_dir.exists() else ()
    existing_for_milestone = tuple(repair_dir.glob("R*.md")) if repair_dir.exists() else ()
    render_repair_task(
        mission_dir,
        RepairTaskInput(
            mission_id=selection.mission_id,
            milestone_id=selection.milestone_id,
            feature_task_id=selection.feature_task_id,
            feature_task_path=selection.task_file,
            changed_files=result.changed_files,
            behavior_artifacts=tuple(str(a.path or a.url or a.label) for a in result.artifacts),
            validator_summary=result.notes or "Milestone validation found failed required assertions.",
            failed_assertions=tuple(failed),
            discovered_issue_ids=_issue_ids_for_repair(mission_dir, selection.feature_task_id, tuple(failed)),
        ),
        feature_attempt_count=len(existing_for_feature),
        milestone_attempt_count=len(existing_for_milestone),
    )


def _issue_ids_for_repair(mission_dir: Path, feature_task_id: str, failed_assertions: tuple[str, ...]) -> tuple[str, ...]:
    return issue_ids_for_repair(
        mission_dir,
        feature_task_id=feature_task_id,
        failed_assertions=failed_assertions,
    )


def _result_has_repair_signal(result: RunResult) -> bool:
    validator_run = result.validator_run
    if result.repair_attempt > 0:
        return True
    if validator_run is None:
        return False
    if validator_run.repair_required:
        return True
    return any(v.required and v.status == "fail" for v in validator_run.verdicts)


def _record_repair_state(
    mission_dir: Path,
    selection: MissionSelection,
    result: RunResult,
    *,
    repair_enabled: bool,
    repair_cap: int,
) -> dict[str, object]:
    """Persist host-owned repair state for validator-gated mission runs."""

    path = mission_dir / "repair-state.json"
    state = _read_json(path) if path.exists() else {"mission_id": selection.mission_id, "repairs": []}
    repairs = list(state.get("repairs", []))
    validator_run = result.validator_run
    failed_verdicts = tuple(
        v for v in (validator_run.verdicts if validator_run else ())
        if v.required and v.status == "fail"
    )
    original_failure = _load_original_validator_failure(result) if result.repair_attempt else {}
    failed_assertion_ids = list(
        dict.fromkeys(
            [v.assertion_id for v in failed_verdicts]
            or list(original_failure.get("failed_assertion_ids", []))
        )
    )
    validator_reason = "; ".join(v.reason for v in failed_verdicts if v.reason) or str(original_failure.get("validator_reason", ""))
    validator_evidence = "; ".join(v.evidence for v in failed_verdicts if v.evidence) or str(original_failure.get("validator_evidence", ""))
    repair_instructions = (validator_run.repair_instructions if validator_run else "") or str(original_failure.get("repair_instructions", ""))
    validator_summary = (validator_run.summary if validator_run else result.notes) or str(original_failure.get("validator_summary", ""))
    unresolved_validator_signal = bool(validator_run and (validator_run.repair_required or failed_verdicts))
    status = "resolved" if result.status == "pass" and result.repair_attempt > 0 and not unresolved_validator_signal else "open"
    cap_reached = bool(repair_cap and result.repair_attempt >= repair_cap and status != "resolved")
    if cap_reached:
        status = "cap_reached"
    validator_path = _source_validator_artifact_path(result)
    post_repair_path = validator_run.raw_output_path if validator_run and result.repair_attempt else None
    repair_id = f"repair-{selection.feature_task_id}-{result.run_dir.name}"
    issue = {
        "repair_id": repair_id,
        "status": status,
        "mission_id": selection.mission_id,
        "milestone_id": selection.milestone_id,
        "feature_task_id": selection.feature_task_id,
        "failed_assertion_ids": failed_assertion_ids,
        "validator_summary": validator_summary,
        "validator_reason": validator_reason,
        "validator_evidence": validator_evidence,
        "repair_instructions": repair_instructions,
        "repair_enabled": repair_enabled,
        "repair_attempts": result.repair_attempt,
        "repair_cap": repair_cap,
        "cap_reached": cap_reached,
        "source_run_id": result.run_dir.name,
        "validator_artifact_path": str(validator_path) if validator_path else None,
        "post_repair_validator_artifact_path": str(post_repair_path) if post_repair_path else None,
    }
    repairs = [r for r in repairs if not (isinstance(r, dict) and r.get("repair_id") == repair_id)]
    repairs.append(issue)
    state["mission_id"] = selection.mission_id
    state["repairs"] = repairs
    _write_json(path, state)
    return issue


def _source_validator_artifact_path(result: RunResult) -> Path | None:
    original = result.run_dir / "validator" / "validator.json"
    if original.exists() or result.repair_attempt:
        return original
    if result.validator_run and result.validator_run.raw_output_path:
        return result.validator_run.raw_output_path
    return None


def _load_original_validator_failure(result: RunResult) -> dict[str, object]:
    path = result.run_dir / "validator" / "validator.json"
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    verdicts = data.get("verdicts", [])
    if not isinstance(verdicts, list):
        verdicts = []
    failed = [v for v in verdicts if isinstance(v, dict) and v.get("status") == "fail" and v.get("required", True)]
    return {
        "failed_assertion_ids": [str(v.get("assertion_id")) for v in failed if v.get("assertion_id")],
        "validator_summary": str(data.get("summary", "")),
        "validator_reason": "; ".join(str(v.get("reason", "")) for v in failed if v.get("reason")),
        "validator_evidence": "; ".join(str(v.get("evidence", "")) for v in failed if v.get("evidence")),
        "repair_instructions": str(data.get("repair_instructions", "")),
    }


def _write_orchestrator_issue_review(
    mission_dir: Path,
    selection: MissionSelection,
    result: RunResult,
    *,
    boundary: str,
    risk_decisions: list[dict[str, object]] | None = None,
) -> None:
    """Write a host-owned orchestrator review packet after task/milestone boundaries."""

    review_dir = mission_dir / "orchestrator-reviews"
    review_dir.mkdir(exist_ok=True)
    ordinal = len(tuple(review_dir.glob("*.md"))) + 1
    suffix = f"post-task-{selection.feature_task_id}" if boundary == "post_task" else f"milestone-{selection.milestone_id}"
    issues = _load_discovered_issues_for_review(mission_dir)
    relevant = tuple(
        issue for issue in issues
        if issue.mission_id == selection.mission_id
        and (boundary == "milestone" and issue.milestone_id == selection.milestone_id or boundary == "post_task" and issue.feature_task_id == selection.feature_task_id)
    )
    open_relevant = tuple(issue for issue in relevant if issue.status not in TERMINAL_STATUSES)
    open_blocking = tuple(issue for issue in open_relevant if issue.blocking)
    if risk_decisions is None:
        risk_decisions = _risk_gate_decisions(open_relevant)
    recommendations = _issue_review_recommendations(open_relevant)
    review_json = {
        "schema_version": "1",
        "mission_id": selection.mission_id,
        "boundary": boundary,
        "milestone_id": selection.milestone_id,
        "feature_task_id": selection.feature_task_id if boundary == "post_task" else None,
        "source_run_id": result.run_dir.name,
        "open_issue_ids": [issue.issue_id for issue in open_relevant],
        "open_blocking_issue_ids": [issue.issue_id for issue in open_blocking],
        "risk_gate_decisions": risk_decisions,
        "recommendations": recommendations,
        "policy": {
            "default_scope": "create scoped repair/follow-up work for the completed feature task",
            "milestone_adjustment_rule": "do not adjust the overall milestone task list unless an issue is severe and affects other steps",
            "risk_gate_rule": "worker risks are non-blocking by default; promote only high/critical cross-step risks with explicit hard-stop language",
        },
    }
    json_path = review_dir / f"{ordinal:03d}-{suffix}.json"
    md_path = review_dir / f"{ordinal:03d}-{suffix}.md"
    _write_json(json_path, review_json)
    md_path.write_text(
        _render_orchestrator_issue_review_markdown(
            selection,
            boundary,
            result.run_dir.name,
            open_relevant,
            open_blocking,
            recommendations,
            risk_decisions,
            json_path,
        ),
        encoding="utf-8",
    )
    MissionStateStore(mission_dir.parent, selection.mission_id).append_timeline_text(
        f"`orchestrator_issue_review` boundary `{boundary}` "
        f"for `{selection.feature_task_id}` wrote `{md_path.name}`"
    )


def _load_discovered_issues_for_review(mission_dir: Path) -> tuple[DiscoveredIssue, ...]:
    return load_discovered_issues(mission_dir)


def _apply_orchestrator_risk_gate(
    mission_dir: Path,
    selection: MissionSelection,
    result: RunResult,
) -> list[dict[str, object]]:
    store = MissionStateStore(mission_dir.parent, selection.mission_id)
    issues = store.load_discovered_issues()
    relevant = tuple(
        issue
        for issue in issues
        if issue.feature_task_id == selection.feature_task_id
        and issue.status not in TERMINAL_STATUSES
    )
    decisions = _risk_gate_decisions(relevant)
    promote_ids = {
        str(decision["issue_id"])
        for decision in decisions
        if decision.get("action") == "promote_to_blocker"
    }
    if not promote_ids:
        return decisions

    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    updated: list[DiscoveredIssue] = []
    promoted: list[str] = []
    for issue in issues:
        if issue.issue_id not in promote_ids or issue.status in TERMINAL_STATUSES:
            updated.append(issue)
            continue
        decision = next(item for item in decisions if item["issue_id"] == issue.issue_id)
        event = LifecycleEvent(
            event_id=f"risk-gate-{issue.issue_id}-{result.run_dir.name}",
            timestamp=now,
            actor="mission-runner",
            event_type="risk_promoted_to_blocker",
            affected_ids={
                "issue_id": issue.issue_id,
                "feature_task_id": selection.feature_task_id,
                "run_id": result.run_dir.name,
            },
            previous_status=issue.status,
            new_status="blocked",
            evidence_refs=(str(result.run_dir / "run.json"),),
            summary=str(decision.get("reason") or "Orchestrator risk gate promoted this risk to a blocker."),
        )
        updated.append(
            DiscoveredIssue(
                **{
                    **issue.__dict__,
                    "status": "blocked",
                    "blocking": True,
                    "updated_at": now,
                    "history": (*issue.history, event),
                }
            )
        )
        promoted.append(issue.issue_id)
    store.save_discovered_issues(tuple(updated))
    store.append_timeline_text(
        f"`orchestrator_risk_gate` blocked `{selection.feature_task_id}` "
        f"from risks `{', '.join(promoted)}`"
    )
    return decisions


def _risk_gate_decisions(issues: tuple[DiscoveredIssue, ...]) -> list[dict[str, object]]:
    return [
        decision
        for issue in issues
        if (decision := _risk_gate_decision(issue)) is not None
    ]


def _risk_gate_decision(issue: DiscoveredIssue) -> dict[str, object] | None:
    if not issue.source_ref.startswith("risks"):
        return None
    severe = issue.severity in {"critical", "high"}
    affects_other_steps = _issue_affects_other_steps(issue)
    hard_stop = _risk_has_hard_stop_marker(issue)
    should_block = bool(not issue.blocking and severe and affects_other_steps and hard_stop)
    if should_block:
        action = "promote_to_blocker"
        reason = (
            "Risk is high/critical, affects later mission steps, and contains explicit "
            "hard-stop language; continuing could invalidate subsequent work."
        )
    elif issue.blocking:
        action = "already_blocking"
        reason = "Risk is already blocking; keep execution halted until triaged."
    else:
        action = "allow_continue"
        reason = (
            "Risk is recorded for orchestrator visibility, but does not meet the "
            "high bar for blocking the next task."
        )
    return {
        "issue_id": issue.issue_id,
        "action": action,
        "severity": issue.severity,
        "affects_other_steps": affects_other_steps,
        "hard_stop_language": hard_stop,
        "reason": reason,
    }


def _risk_has_hard_stop_marker(issue: DiscoveredIssue) -> bool:
    text = " ".join((issue.title, issue.description, issue.source_ref)).lower()
    markers = (
        "cannot continue",
        "do not continue",
        "must stop",
        "stop further",
        "unsafe to continue",
        "blocks later",
        "blocks other",
        "will invalidate",
        "invalidates later",
        "data loss",
        "security vulnerability",
        "live trading",
    )
    return any(marker in text for marker in markers)


def _issue_review_recommendations(issues: tuple[DiscoveredIssue, ...]) -> list[dict[str, object]]:
    recommendations: list[dict[str, object]] = []
    for issue in issues:
        action = "create_scoped_repair_task" if issue.blocking else "create_followup_task"
        affects_other_steps = _issue_affects_other_steps(issue)
        adjust_milestone = issue.severity in {"critical", "high"} and affects_other_steps
        recommendations.append({
            "issue_id": issue.issue_id,
            "action": action,
            "scope": "milestone" if adjust_milestone else "feature_task",
            "adjust_milestone_tasks": adjust_milestone,
            "reason": issue.description or issue.title,
        })
    return recommendations


def _issue_affects_other_steps(issue: DiscoveredIssue) -> bool:
    text = " ".join((issue.title, issue.description, issue.source_ref)).lower()
    markers = (
        "affects other steps",
        "affects later steps",
        "cross-step",
        "cross step",
        "milestone-wide",
        "milestone wide",
        "other feature",
        "other tasks",
    )
    return issue.feature_task_id is None or any(marker in text for marker in markers)


def _render_orchestrator_issue_review_markdown(
    selection: MissionSelection,
    boundary: str,
    run_id: str,
    issues: tuple[DiscoveredIssue, ...],
    blocking: tuple[DiscoveredIssue, ...],
    recommendations: list[dict[str, object]],
    risk_decisions: list[dict[str, object]],
    json_path: Path,
) -> str:
    lines = [
        f"# Orchestrator Issue Review: {selection.mission_id}",
        "",
        "Purpose: review all discovered issues after a completed task or milestone boundary and create additional work only when necessary.",
        "",
        f"Boundary: `{boundary}`",
        f"Mission: `{selection.mission_id}` — {selection.mission_title}",
        f"Milestone: `{selection.milestone_id}` — {selection.milestone_title}",
    ]
    if boundary == "post_task":
        lines.append(f"Feature task: `{selection.feature_task_id}` — {selection.feature_task_title}")
    lines.extend([
        f"Source run: `{run_id}`",
        f"Machine-readable packet: `{json_path}`",
        "",
        "## Review policy",
        "",
        "- The orchestrator must review all discovered issues before the next task advances.",
        "- Treat worker-reported risks as non-blocking evidence by default.",
        "- Promote a risk to blocking only when it is high/critical, affects later mission steps, and includes explicit hard-stop language.",
        "- Default to scoped repair or follow-up work tied to the just-completed feature task.",
        "- Do not adjust the overall milestone task list for ordinary feature-scoped issues.",
        "- Only recommend milestone-level task changes when an issue is severe and affects other steps.",
        "- Do not edit `milestones.json` or `feature-tasks.json` from this review packet; emit proposed additional work for operator/host approval.",
        "",
        "## Issue summary",
        "",
        f"Open issues reviewed: {len(issues)}",
        f"Open blocking issues: {len(blocking)}",
        "",
    ])
    if issues:
        for issue in issues:
            assertions = ", ".join(issue.assertion_ids) or "none"
            lines.append(f"- `{issue.issue_id}` `{issue.severity}` `{issue.status}` blocking={issue.blocking} assertions={assertions}: {issue.title}")
    else:
        lines.append("- No open discovered issues at this boundary.")
    lines.extend(["", "## Risk gate decisions", ""])
    if risk_decisions:
        for decision in risk_decisions:
            lines.append(
                "- "
                f"`{decision['issue_id']}`: `{decision['action']}` "
                f"severity=`{decision['severity']}` "
                f"affects_other_steps={decision['affects_other_steps']} "
                f"hard_stop_language={decision['hard_stop_language']} - "
                f"{decision['reason']}"
            )
    else:
        lines.append("- No risks required a gate decision at this boundary.")
    lines.extend(["", "## Recommended additional work", ""])
    if recommendations:
        for rec in recommendations:
            lines.append(f"- `{rec['issue_id']}`: `{rec['action']}` scoped to `{rec['scope']}`; adjust_milestone_tasks={rec['adjust_milestone_tasks']}")
    else:
        lines.append("- None.")
    return "\n".join(lines) + "\n"


def _ensure_run_json(result: RunResult) -> Path:
    path = result.run_dir / "run.json"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        _write_json(path, result.to_json())
    return path


def _write_status_report(mission_dir: Path, mission: dict[str, object], state: dict[str, object], *, next_action: str) -> None:
    milestones = _read_json(mission_dir / "milestones.json").get("milestones", []) if (mission_dir / "milestones.json").exists() else []
    features = _read_json(mission_dir / "feature-tasks.json").get("feature_tasks", []) if (mission_dir / "feature-tasks.json").exists() else []
    lines = [f"# Mission Status: {mission.get('title') or mission.get('mission_id')}", ""]
    lines.append(f"Mission ID: `{mission.get('mission_id')}`")
    lines.append(f"Status: `{state.get('status', mission.get('status', 'planned'))}`")
    lines.extend(["", "## Goal", "", str(mission.get("goal", "")), "", "## Current milestone", ""])
    lines.append(str(state.get("current_milestone_id") or "No milestone currently running."))
    lines.extend(["", "## Features", ""])
    run_refs: list[str] = []
    for f in features:
        refs = ", ".join(f.get("latest_run_refs", [])) or "no runs"
        run_refs.extend(f.get("latest_run_refs", []))
        lines.append(f"- `{f.get('feature_task_id')}` `{f.get('status', 'planned')}` — {f.get('title', '')} ({refs})")
    lines.extend(["", "## Milestones", ""])
    for m in milestones:
        refs = ", ".join(m.get("run_refs", [])) or "no runs"
        lines.append(f"- `{m.get('milestone_id')}` `{m.get('status', 'planned')}` — {m.get('title', '')} ({refs})")
    lines.extend(["", "## Validator verdicts and behavior artifacts", ""])
    lines.append("See linked run evidence under workspace `_runs/` for validator verdicts, behavior manifests, and artifacts." if run_refs else "No run evidence recorded yet.")
    lines.extend(["", "## Blockers", ""])
    blockers = _status_repair_blockers(mission_dir)
    if blockers:
        lines.extend(blockers)
    else:
        lines.append("None recorded in this runner slice.")
    lines.extend(["", "## Next actions", "", next_action])
    (mission_dir / "status.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _status_repair_blockers(mission_dir: Path) -> list[str]:
    lines: list[str] = []
    path = mission_dir / "repair-state.json"
    if path.exists():
        state = _read_json(path)
        for repair in state.get("repairs", []):
            if not isinstance(repair, dict) or repair.get("status") == "resolved":
                continue
            assertions = ", ".join(str(v) for v in repair.get("failed_assertion_ids", [])) or "unknown assertion"
            reason = str(repair.get("validator_reason") or repair.get("validator_summary") or "validator requested repair")
            lines.append(f"- `{repair.get('feature_task_id')}` `{repair.get('status')}` — {assertions}: {reason}")
    for issue in _load_discovered_issues_for_review(mission_dir):
        if issue.status in TERMINAL_STATUSES or not issue.blocking:
            continue
        if any(issue.issue_id in line for line in lines):
            continue
        scope = issue.feature_task_id or issue.milestone_id or issue.mission_id
        lines.append(f"- `{scope}` `{issue.status}` — {issue.issue_id}: {issue.description or issue.title}")
    return lines


def _expected_command(selection: MissionSelection) -> str:
    return f"run-local --mission-id {selection.mission_id} --milestone-id {selection.milestone_id} --feature-task-id {selection.feature_task_id} --task-file {selection.task_file}"


def _feature_task_path(mission_dir: Path, feature_task_id: str) -> Path:
    matches = sorted((mission_dir / "feature-tasks").glob(f"{feature_task_id}*.md"))
    return matches[0] if matches else mission_dir / "feature-tasks" / f"{feature_task_id}.md"


def _read_json(path: Path) -> dict[str, object]:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, data: dict[str, object]) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)
