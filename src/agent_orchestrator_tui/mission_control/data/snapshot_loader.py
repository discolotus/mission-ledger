"""Mission Control snapshot loading orchestration."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from agent_orchestrator.core.mission.state import MissionStateStore
from agent_orchestrator.core.run_store import RunStore
from agent_orchestrator_tui.mission_control.data.artifacts.discovery import (
    _behavior_manifest_path,
    _load_artifact_manifest,
    _load_behavior_artifacts,
    _load_mission_artifact_files,
    _load_run_logs,
    _load_structured_records,
)
from agent_orchestrator_tui.mission_control.data.chat.store import load_chat_messages
from agent_orchestrator_tui.mission_control.data.runs.lookup import load_relevant_runs
from agent_orchestrator_tui.mission_control.domain.models import MissionControlSnapshot


def load_mission_control_snapshot(
    *,
    mission_root: Path,
    mission_id: str,
    runs_db: Path | None = None,
    run_limit: int = 50,
    include_logs: bool = True,
) -> MissionControlSnapshot:
    """Load mission, run, log, chat, and artifact data for Mission Control."""

    store = MissionStateStore(mission_root, mission_id)
    mission = store.load_mission()
    state = store.load_mission_state()
    milestones = store.load_milestones()
    feature_tasks = store.load_feature_tasks()
    assertions = store.load_validation_contract()
    issues = store.load_discovered_issues()
    mission_dir = mission_root / mission_id
    chat_messages = load_chat_messages(mission_dir)

    runs: tuple[dict[str, object], ...] = ()
    if runs_db is not None and runs_db.exists():
        run_store = RunStore(runs_db)
        try:
            runs = load_relevant_runs(
                run_store,
                mission_id=mission_id,
                milestones=milestones,
                feature_tasks=feature_tasks,
                run_limit=run_limit,
            )
        finally:
            run_store.close()
    runs = _with_referenced_run_json_fallback(
        runs,
        mission_dir=mission_dir,
        milestones=milestones,
        feature_tasks=feature_tasks,
    )

    run_logs: dict[str, dict[str, str]] = {}
    behavior_artifacts: list[dict[str, object]] = []
    artifact_files: list[dict[str, object]] = []
    for run in runs:
        run_id = str(run.get("run_id", ""))
        run_dir = Path(str(run.get("run_dir", "")))
        if include_logs:
            run_logs[run_id] = _load_run_logs(run_dir)
        behavior_artifacts.extend(_load_behavior_artifacts(run_id, run_dir))
        behavior_manifest = _behavior_manifest_path(run_dir)
        if behavior_manifest.exists():
            artifact_files.append(
                {
                    "scope": run_id,
                    "type": "json",
                    "label": "behavior-artifacts.json",
                    "path": str(behavior_manifest),
                }
            )
        artifact_files.extend(_load_artifact_manifest(run_id, run_dir))

    mission_files = _load_mission_artifact_files(mission_dir)
    artifact_files.extend(mission_files)
    structured_records = _load_structured_records(
        mission_dir=mission_dir,
        runs=runs,
        validation_assertions=assertions,
        artifact_files=artifact_files,
    )

    return MissionControlSnapshot(
        mission_root=mission_root,
        mission_id=mission_id,
        mission=mission,
        state=state,
        milestones=milestones,
        feature_tasks=feature_tasks,
        validation_assertions=assertions,
        discovered_issues=issues,
        runs=runs,
        run_logs=run_logs,
        behavior_artifacts=tuple(behavior_artifacts),
        artifact_files=tuple(artifact_files),
        structured_records=tuple(structured_records),
        chat_messages=tuple(chat_messages),
    )


def _with_referenced_run_json_fallback(
    runs: tuple[dict[str, object], ...],
    *,
    mission_dir: Path,
    milestones: tuple[object, ...],
    feature_tasks: tuple[object, ...],
) -> tuple[dict[str, object], ...]:
    """Add directly referenced run.json records when no run DB row is available."""

    seen = {str(run.get("run_id")) for run in runs}
    missing = _referenced_run_ids(milestones, feature_tasks) - seen
    if not missing:
        return runs
    discovered: list[dict[str, object]] = []
    search_root = mission_dir.parent.parent
    for run_id in sorted(missing):
        for path in sorted(search_root.glob(f"**/_runs/{run_id}/run.json")):
            record = _run_record_from_json(path, run_id=run_id)
            if record is not None:
                discovered.append(record)
                break
    return (*runs, *tuple(discovered))


def _referenced_run_ids(milestones: tuple[object, ...], feature_tasks: tuple[object, ...]) -> set[str]:
    ids: set[str] = set()
    for milestone in milestones:
        ids.update(str(run_id) for run_id in getattr(milestone, "run_refs", ()) if run_id)
    for task in feature_tasks:
        ids.update(str(run_id) for run_id in getattr(task, "latest_run_refs", ()) if run_id)
    return ids


def _run_record_from_json(path: Path, *, run_id: str) -> dict[str, object] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    issue = data.get("issue") if isinstance(data.get("issue"), dict) else {}
    run_dir = Path(str(data.get("run_dir") or path.parent))
    changed_files = data.get("changed_files")
    if not isinstance(changed_files, list):
        changed_files = []
    created_at = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat()
    return {
        "run_id": run_id,
        "source": str(issue.get("source") or "local"),
        "issue_id": str(issue.get("external_id") or data.get("feature_task_id") or run_id),
        "issue_title": str(issue.get("title") or data.get("feature_task_title") or run_id),
        "agent": str(data.get("agent") or ""),
        "status": str(data.get("status") or "unknown"),
        "run_role": data.get("run_role"),
        "workspace": str(data.get("workspace") or ""),
        "run_dir": str(run_dir),
        "branch": str(data.get("branch") or ""),
        "base_sha": str(data.get("base_sha") or ""),
        "head_sha": str(data.get("head_sha") or ""),
        "agent_exit_code": int(data.get("agent_exit_code") or 0),
        "timed_out": bool(data.get("timed_out")),
        "validation": data.get("validation") if isinstance(data.get("validation"), dict) else {},
        "validator_status": _validator_status_from_json(data),
        "diff_stat": str(data.get("diff_stat") or ""),
        "changed_files": changed_files,
        "changed_file_count": len(changed_files),
        "notes": str(data.get("notes") or ""),
        "mission_id": data.get("mission_id"),
        "milestone_id": data.get("milestone_id"),
        "feature_task_id": data.get("feature_task_id"),
        "created_at": created_at,
        "behavior_status": _behavior_status_from_json(data),
        "policy_profile": _policy_profile_from_json(data),
        "evidence_path": _evidence_path_from_json(data),
    }


def _validator_status_from_json(data: dict[str, object]) -> str:
    validator = data.get("validator_run")
    if not isinstance(validator, dict):
        return "not_run"
    return str(validator.get("status") or "unknown")


def _behavior_status_from_json(data: dict[str, object]) -> str:
    results = data.get("behavior_results")
    if not isinstance(results, list) or not results:
        return "not_available"
    if any(isinstance(item, dict) and item.get("status") in {"failed", "timeout"} for item in results):
        return "failed"
    return "available"


def _policy_profile_from_json(data: dict[str, object]) -> str:
    effective = data.get("effective_config")
    if isinstance(effective, dict):
        return str(effective.get("policy_profile") or "standard")
    return "unknown"


def _evidence_path_from_json(data: dict[str, object]) -> str:
    artifacts = data.get("artifacts")
    if not isinstance(artifacts, list):
        return ""
    for artifact in artifacts:
        if isinstance(artifact, dict) and artifact.get("type") == "evidence":
            return str(artifact.get("url") or artifact.get("path") or "")
    return ""
