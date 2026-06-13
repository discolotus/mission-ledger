"""JSON contract for desktop Mission Control surfaces."""

from __future__ import annotations

import base64
from collections.abc import Mapping, Sequence
from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any

from agent_orchestrator.core.mission.models import FeatureTaskRecord, ValidationAssertion
from agent_orchestrator.core.mission.state import MissionStateStore
from agent_orchestrator_tui.mission_control.data.chat.store import append_chat_message
from agent_orchestrator_tui.mission_control.data.snapshot_loader import (
    load_mission_control_snapshot,
)
from agent_orchestrator_tui.mission_control.domain.models import (
    ACTIVE_WORK_STATUSES,
    DEFAULT_NEXT_ACTION,
    PAGES,
    MissionControlSnapshot,
    StructuredRecord,
)

_PAGE_LABELS = {
    "overview": "Overview",
    "milestones": "Milestones",
    "tasks": "Tasks",
    "validation": "Validation",
    "runs": "Runs",
    "artifacts": "Artifacts",
    "chat": "Chat",
}
_ACTIVE_FEATURE_STATUS_ORDER = (
    "running",
    "validating",
    "repairing",
    "needs_repair",
    "blocked",
    "planned",
    "pending",
)
_INACTIVE_FEATURE_STATUSES = {"passed", "archived"}
_IMAGE_PREVIEW_MIME_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}
_MAX_IMAGE_PREVIEW_BYTES = 1_500_000


def load_mission_control_json(
    *,
    mission_root: Path,
    mission_id: str,
    runs_db: Path | None = None,
    run_limit: int = 50,
    include_logs: bool = True,
) -> dict[str, object]:
    """Load a desktop-friendly Mission Control snapshot."""

    snapshot = load_mission_control_snapshot(
        mission_root=mission_root,
        mission_id=mission_id,
        runs_db=runs_db,
        run_limit=run_limit,
        include_logs=include_logs,
    )
    return serialize_mission_control_snapshot(snapshot)


def append_mission_control_chat_json(
    *,
    mission_root: Path,
    mission_id: str,
    message: str,
    runs_db: Path | None = None,
    run_limit: int = 50,
) -> dict[str, object]:
    """Append a local operator message, then return the updated desktop snapshot."""

    append_chat_message(mission_root, mission_id, message)
    return load_mission_control_json(
        mission_root=mission_root,
        mission_id=mission_id,
        runs_db=runs_db,
        run_limit=run_limit,
    )


def rename_mission_title_json(
    *,
    mission_root: Path,
    mission_id: str,
    title: str,
    runs_db: Path | None = None,
    run_limit: int = 50,
) -> dict[str, object]:
    """Rename a mission's display title, then return the updated desktop snapshot."""

    next_title = title.strip()
    if not next_title:
        raise ValueError("mission title cannot be empty")
    store = MissionStateStore(mission_root, mission_id)
    mission = store.load_mission()
    mission["title"] = next_title
    store.save_mission(mission)
    return load_mission_control_json(
        mission_root=mission_root,
        mission_id=mission_id,
        runs_db=runs_db,
        run_limit=run_limit,
    )


def serialize_mission_control_snapshot(snapshot: MissionControlSnapshot) -> dict[str, object]:
    """Serialize the shared Mission Control read model into a stable UI contract."""

    active_task = _active_feature_task(snapshot)
    active_run = _active_worker_run(snapshot)
    structured_records = [_structured_record_json(record) for record in snapshot.structured_records]
    records_by_page = {
        page: [_structured_record_json(record) for record in _page_records(snapshot, page)]
        for page in ("tasks", "validation", "runs", "artifacts")
    }
    passed_milestones = len(
        [milestone for milestone in snapshot.milestones if milestone.status == "passed"]
    )
    passed_tasks = len([task for task in snapshot.feature_tasks if task.status == "passed"])
    run_counts = _status_counts(str(run.get("status", "unknown")) for run in snapshot.runs)

    return _json_safe(
        {
            "schemaVersion": 1,
            "mission": {
                "id": snapshot.mission_id,
                "title": snapshot.title,
                "status": snapshot.status,
                "displayStatus": snapshot.display_status,
                "goal": str(snapshot.combined_mission.get("goal") or ""),
                "nextAction": _next_action_text(snapshot),
                "root": str(snapshot.mission_root),
            },
            "summary": {
                "passedMilestones": passed_milestones,
                "totalMilestones": len(snapshot.milestones),
                "passedTasks": passed_tasks,
                "totalTasks": len(snapshot.feature_tasks),
                "blockers": len(snapshot.active_blockers),
                "runs": len(snapshot.runs),
                "runCounts": run_counts,
                "artifacts": len(snapshot.behavior_artifacts) + len(snapshot.artifact_files),
            },
            "pages": [{"id": page, "label": _PAGE_LABELS[page]} for page in PAGES],
            "overview": {
                "worker": _worker_panel_json(snapshot, active_run),
                "activeFeature": _feature_panel_json(snapshot, active_task),
                "features": [
                    _feature_summary_json(task, active_task) for task in snapshot.feature_tasks
                ],
                "progress": _progress_events_json(snapshot),
            },
            "milestones": [_dataclass_json(milestone) for milestone in snapshot.milestones],
            "tasks": [_task_json(snapshot, task) for task in snapshot.feature_tasks],
            "validation": [
                _validation_assertion_json(assertion)
                for assertion in snapshot.validation_assertions
            ],
            "runs": [_run_json(snapshot, run) for run in snapshot.runs],
            "artifacts": {
                "behavior": list(snapshot.behavior_artifacts),
                "files": list(snapshot.artifact_files),
                "records": records_by_page["artifacts"],
            },
            "chat": {
                "messages": [_dataclass_json(message) for message in snapshot.chat_messages],
                "context": {
                    "activeTaskId": active_task.feature_task_id if active_task else None,
                    "activeRunId": str(active_run.get("run_id")) if active_run else None,
                    "nextAction": _next_action_text(snapshot),
                    "blockers": [_dataclass_json(issue) for issue in snapshot.active_blockers],
                },
            },
            "structuredRecords": structured_records,
            "recordsByPage": records_by_page,
            "capabilities": {
                "canStartMission": False,
                "canChatReply": False,
                "canAppendChat": True,
                "canRevealFile": False,
                "canOpenWorkspace": False,
            },
        }
    )


def _active_feature_task(snapshot: MissionControlSnapshot) -> FeatureTaskRecord | None:
    current_id = str(snapshot.combined_mission.get("current_feature_task_id") or "")
    if current_id:
        for task in snapshot.feature_tasks:
            if task.feature_task_id == current_id and task.status not in _INACTIVE_FEATURE_STATUSES:
                return task
    for status in _ACTIVE_FEATURE_STATUS_ORDER:
        for task in snapshot.feature_tasks:
            if task.status == status:
                return task
    return None


def _active_worker_run(snapshot: MissionControlSnapshot) -> dict[str, object] | None:
    if not snapshot.runs:
        return None
    for status in ACTIVE_WORK_STATUSES:
        for run in snapshot.runs:
            if str(run.get("status")) == status:
                return run
    for run in snapshot.runs:
        if str(run.get("run_role") or "") == "worker":
            return run
    return snapshot.runs[0]


def _worker_panel_json(
    snapshot: MissionControlSnapshot,
    run: dict[str, object] | None,
) -> dict[str, object]:
    if run is None:
        title = (
            "Worker Activity - telemetry pending"
            if snapshot.status == "running" and snapshot.has_running_feature
            else "Worker Activity - paused"
        )
        return {
            "title": title,
            "run": None,
            "toolCalls": [],
            "logTail": [],
            "messages": _empty_worker_messages(snapshot),
        }
    run_id = str(run.get("run_id"))
    return {
        "title": _worker_title(snapshot, run),
        "run": run,
        "toolCalls": _worker_tool_call_lines(snapshot, run_id),
        "logTail": _worker_log_tail(snapshot, run_id, max_lines=18),
        "messages": (
            []
            if str(run.get("status")) in ACTIVE_WORK_STATUSES
            else [f"Latest worker run: {run_id}", "No live worker is currently recorded."]
        ),
    }


def _feature_panel_json(
    snapshot: MissionControlSnapshot,
    task: FeatureTaskRecord | None,
) -> dict[str, object]:
    if task is None:
        return {
            "id": None,
            "title": "No active feature",
            "task": None,
            "assertions": [],
            "nextAction": _next_action_text(snapshot),
        }
    return {
        "id": task.feature_task_id,
        "title": task.title,
        "task": _task_json(snapshot, task),
        "assertions": [
            _validation_assertion_json(assertion)
            for assertion in _assertions_for_task(snapshot, task)
        ],
        "nextAction": _next_action_text(snapshot),
    }


def _feature_summary_json(
    task: FeatureTaskRecord,
    active_task: FeatureTaskRecord | None,
) -> dict[str, object]:
    return {
        "id": task.feature_task_id,
        "milestoneId": task.milestone_id,
        "title": task.title,
        "status": task.status,
        "isActive": task == active_task,
    }


def _progress_events_json(snapshot: MissionControlSnapshot) -> list[dict[str, object]]:
    events: list[dict[str, object]] = []
    for run in snapshot.runs[:6]:
        events.append(
            {
                "id": str(run.get("run_id")),
                "kind": "run",
                "status": str(run.get("status") or "unknown"),
                "label": str(run.get("feature_task_id") or run.get("issue_id") or "-"),
                "title": str(run.get("issue_title") or ""),
            }
        )
    for issue in snapshot.active_blockers[:4]:
        events.append(
            {
                "id": issue.issue_id,
                "kind": "blocker",
                "status": issue.status,
                "severity": issue.severity,
                "label": issue.feature_task_id or issue.milestone_id or "",
                "title": issue.title,
            }
        )
    return events


def _task_json(
    snapshot: MissionControlSnapshot,
    task: FeatureTaskRecord,
) -> dict[str, object]:
    issues = [
        _dataclass_json(issue)
        for issue in snapshot.discovered_issues
        if issue.feature_task_id == task.feature_task_id
    ]
    return {
        **_dataclass_json(task),
        "assertions": [
            _validation_assertion_json(assertion)
            for assertion in _assertions_for_task(snapshot, task)
        ],
        "discoveredIssues": issues,
    }


def _validation_assertion_json(assertion: ValidationAssertion) -> dict[str, object]:
    return _dataclass_json(assertion)


def _run_json(
    snapshot: MissionControlSnapshot,
    run: dict[str, object],
) -> dict[str, object]:
    run_id = str(run.get("run_id"))
    logs = (snapshot.run_logs or {}).get(run_id, {})
    return {
        **dict(run),
        "logs": {
            filename: {
                "preview": _single_line(content),
                "tail": [line for line in content.splitlines()[-18:] if line.strip()],
            }
            for filename, content in logs.items()
        },
    }


def _structured_record_json(record: StructuredRecord) -> dict[str, object]:
    payload = {
        "id": record.record_id,
        "title": record.title,
        "kind": record.kind,
        "ownerType": record.owner_type,
        "ownerId": record.owner_id,
        "ownerLabel": _structured_owner_label(record),
        "group": _structured_group_label(record),
        "relatedIds": list(record.related_ids),
        "path": record.path,
        "fields": [{"key": key, "value": value} for key, value in record.fields],
        "content": record.content,
    }
    preview_data_url = _image_preview_data_url(record)
    if preview_data_url:
        payload["previewDataUrl"] = preview_data_url
    return payload


def _image_preview_data_url(record: StructuredRecord) -> str | None:
    if record.kind != "image" or not record.path:
        return None
    path = Path(record.path)
    mime_type = _IMAGE_PREVIEW_MIME_TYPES.get(path.suffix.lower())
    if mime_type is None:
        return None
    try:
        size = path.stat().st_size
        if size > _MAX_IMAGE_PREVIEW_BYTES:
            return None
        encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    except OSError:
        return None
    return f"data:{mime_type};base64,{encoded}"


def _page_records(
    snapshot: MissionControlSnapshot,
    page: str,
) -> tuple[StructuredRecord, ...]:
    if page == "tasks":
        return tuple(record for record in snapshot.structured_records if "TASK.md" in record.title)
    if page == "validation":
        return tuple(
            record
            for record in snapshot.structured_records
            if record.owner_type == "contract"
            or "handoff.json" in record.title
            or "validator.json" in record.title
        )
    if page == "runs":
        return tuple(
            record
            for record in snapshot.structured_records
            if not record.title.startswith("mission/")
        )
    if page == "artifacts":
        return tuple(sorted(snapshot.structured_records, key=_structured_group_sort_key))
    return ()


def _structured_group_sort_key(record: StructuredRecord) -> tuple[int, str, int, str]:
    group_order = {
        "mission": 0,
        "milestone": 1,
        "task": 2,
        "contract": 3,
        "issue": 4,
        "run": 5,
    }
    return (
        group_order.get(record.owner_type, 9),
        record.owner_id,
        _artifact_record_sort_key(record)[0],
        record.title,
    )


def _artifact_record_sort_key(record: StructuredRecord) -> tuple[int, str]:
    title = record.title
    if "behavior-artifacts.json" in title:
        return (0, title)
    if "handoff.json" in title:
        return (1, title)
    if "TASK.md" in title:
        return (2, title)
    if not title.startswith("mission/"):
        return (3, title)
    return (4, title)


def _assertions_for_task(
    snapshot: MissionControlSnapshot,
    task: FeatureTaskRecord,
) -> tuple[ValidationAssertion, ...]:
    task_id = task.feature_task_id
    linked_ids = set(task.validation_assertion_ids)
    return tuple(
        assertion
        for assertion in snapshot.validation_assertions
        if assertion.id in linked_ids or task_id in assertion.applicable_feature_task_ids
    )


def _worker_title(snapshot: MissionControlSnapshot, run: dict[str, object] | None) -> str:
    if run is None:
        if snapshot.status == "running" and snapshot.has_running_feature:
            return "Worker Activity - telemetry pending"
        return "Worker Activity - paused"
    prefix = "Active Worker" if str(run.get("status")) in ACTIVE_WORK_STATUSES else "Latest Worker"
    return f"{prefix} {run.get('run_id')} {run.get('feature_task_id') or ''}".strip()


def _empty_worker_messages(snapshot: MissionControlSnapshot) -> list[str]:
    if snapshot.status == "running" and snapshot.has_running_feature:
        return [
            "A feature task is marked running.",
            "Run telemetry will appear after the run store updates.",
        ]
    if snapshot.status == "running":
        return ["No live worker is currently recorded.", "Mission work appears paused."]
    return ["No worker run has started for this mission."]


def _worker_tool_call_lines(snapshot: MissionControlSnapshot, run_id: str) -> list[str]:
    for record in snapshot.structured_records:
        if record.title == f"{run_id}/handoff.json" and record.content:
            data = _try_json_object(record.content)
            commands = data.get("commands_run") if data else None
            if not isinstance(commands, list):
                return []
            lines: list[str] = []
            for command in commands[:6]:
                if isinstance(command, dict):
                    raw = command.get("command") or command.get("cmd") or command
                    exit_code = command.get("exit_code", command.get("returncode", "-"))
                    lines.append(f"$ {raw}  exit={exit_code}")
                else:
                    lines.append(f"$ {command}")
            return lines
    return []


def _worker_log_tail(
    snapshot: MissionControlSnapshot,
    run_id: str,
    *,
    max_lines: int,
) -> list[dict[str, str]]:
    logs = (snapshot.run_logs or {}).get(run_id, {})
    lines: list[dict[str, str]] = []
    preferred = ("agent.log", "status.txt", "validation.log", "validator-output.txt")
    for filename in preferred:
        content = logs.get(filename)
        if not content:
            continue
        for line in content.splitlines()[-max_lines:]:
            if line.strip():
                lines.append({"file": filename, "line": line})
    if len(lines) < max_lines:
        for filename, content in logs.items():
            if filename in preferred:
                continue
            for line in content.splitlines()[-max_lines:]:
                if line.strip():
                    lines.append({"file": filename, "line": line})
                if len(lines) >= max_lines:
                    break
            if len(lines) >= max_lines:
                break
    return lines[-max_lines:]


def _structured_owner_label(record: StructuredRecord) -> str:
    owner_id = record.owner_id or "-"
    return f"{record.owner_type.upper()} {owner_id}"


def _structured_group_label(record: StructuredRecord) -> str:
    if record.owner_type == "mission":
        return f"MISSION {record.owner_id or '-'}"
    if record.owner_type == "milestone":
        return f"MILESTONE {record.owner_id or '-'}"
    if record.owner_type == "task":
        return f"TASK {record.owner_id or '-'}"
    if record.owner_type == "contract":
        return f"CONTRACT {record.owner_id or '-'}"
    if record.owner_type == "issue":
        return f"ISSUES {record.owner_id or '-'}"
    if record.owner_type == "run":
        return f"RUN {record.owner_id or '-'}"
    return f"{record.owner_type.upper()} {record.owner_id or '-'}"


def _next_action_text(snapshot: MissionControlSnapshot) -> str:
    explicit = snapshot.combined_mission.get("next_recommended_action")
    if explicit:
        return str(explicit)
    if snapshot.status == "passed":
        return "Mission passed; review evidence and publish or archive when ready."
    return DEFAULT_NEXT_ACTION


def _status_counts(statuses: Sequence[str] | Any) -> dict[str, int]:
    counts: dict[str, int] = {}
    for status in statuses:
        counts[str(status)] = counts.get(str(status), 0) + 1
    return counts


def _single_line(text: str, *, limit: int = 180) -> str:
    flattened = " ".join(line.strip() for line in text.splitlines() if line.strip())
    if len(flattened) <= limit:
        return flattened or "-"
    return flattened[: limit - 3] + "..."


def _try_json_object(text: str) -> dict[str, object] | None:
    try:
        import json

        data = json.loads(text)
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def _dataclass_json(value: object) -> dict[str, object]:
    if not is_dataclass(value):
        raise TypeError(f"expected dataclass value, got {type(value).__name__}")
    data = asdict(value)
    return _json_safe(data)


def _json_safe(value: object) -> Any:
    if isinstance(value, Path):
        return str(value)
    if is_dataclass(value):
        return _json_safe(asdict(value))
    if isinstance(value, Mapping):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, tuple | list):
        return [_json_safe(item) for item in value]
    if isinstance(value, set):
        return sorted(_json_safe(item) for item in value)
    return value
