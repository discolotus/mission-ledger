"""JSON-backed mission state store."""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from agent_orchestrator.core.models import (
    DiscoveredIssue,
    FeatureTaskRecord,
    LifecycleEvent,
    MilestoneRecord,
    ValidationAssertion,
)

MISSION_SCHEMA_VERSION = "1"

# Legal (current_state, event) → new_state for missions and milestones.
# "archive" is allowed from any non-archived state.
_MISSION_TRANSITIONS: dict[tuple[str, str], str] = {
    ("planned", "approve"): "approved",
    ("approved", "start"): "running",
    ("running", "validate"): "validating",
    ("running", "fail"): "needs_repair",
    ("running", "block"): "blocked",
    ("validating", "pass"): "passed",
    ("validating", "fail"): "needs_repair",
    ("validating", "block"): "blocked",
    ("needs_repair", "retry"): "running",
    ("needs_repair", "block"): "blocked",
}

_MILESTONE_TRANSITIONS: dict[tuple[str, str], str] = {
    ("planned", "start"): "running",
    ("approved", "start"): "running",
    ("running", "validate"): "validating",
    ("running", "fail"): "needs_repair",
    ("running", "block"): "blocked",
    ("validating", "pass"): "passed",
    ("validating", "fail"): "needs_repair",
    ("validating", "block"): "blocked",
    ("needs_repair", "retry"): "running",
    ("needs_repair", "block"): "blocked",
}


class MissionStateError(ValueError):
    """Raised when mission state cannot be loaded or validated."""


class InvalidTransitionError(MissionStateError):
    """Raised when a requested state transition is not legal."""

    def __init__(self, *, kind: str, current: str, event: str, allowed: tuple[str, ...]) -> None:
        self.kind = kind
        self.current = current
        self.event = event
        self.allowed = allowed
        super().__init__(f"illegal {kind} transition: {current!r} + event {event!r}; allowed events: {', '.join(allowed) or 'none'}")

    def to_json(self) -> dict[str, object]:
        return {"kind": self.kind, "current": self.current, "event": self.event, "allowed_events": list(self.allowed)}


def transition_mission_state(current: str, event: str) -> str:
    """Return the next mission state for the given event, or raise InvalidTransitionError."""
    if event == "archive" and current != "archived":
        return "archived"
    key = (current, event)
    if key not in _MISSION_TRANSITIONS:
        allowed = tuple(sorted(e for (state, e), _new in _MISSION_TRANSITIONS.items() if state == current) + (["archive"] if current != "archived" else []))
        raise InvalidTransitionError(kind="mission", current=current, event=event, allowed=allowed)
    return _MISSION_TRANSITIONS[key]


def transition_milestone_state(current: str, event: str) -> str:
    """Return the next milestone state for the given event, or raise InvalidTransitionError."""
    if event == "archive" and current != "archived":
        return "archived"
    key = (current, event)
    if key not in _MILESTONE_TRANSITIONS:
        allowed = tuple(sorted(e for (state, e), _new in _MILESTONE_TRANSITIONS.items() if state == current) + (["archive"] if current != "archived" else []))
        raise InvalidTransitionError(kind="milestone", current=current, event=event, allowed=allowed)
    return _MILESTONE_TRANSITIONS[key]


class MissionStateStore:
    """Read/write canonical mission JSON indexes under ``_missions/<mission_id>``."""

    def __init__(self, root: Path, mission_id: str) -> None:
        if not mission_id:
            raise ValueError("mission_id is required")
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", mission_id) or mission_id in {".", ".."}:
            raise ValueError("mission_id must be a safe single path segment")
        self.root = root
        self.mission_id = mission_id
        self.path = root / mission_id

    def ensure(self) -> Path:
        self.path.mkdir(parents=True, exist_ok=True)
        return self.path

    def load_mission(self) -> dict[str, Any]:
        data = self._read_json("mission.json")
        self._validate_schema(data, "mission.json")
        if data.get("mission_id") != self.mission_id:
            raise MissionStateError("mission.json mission_id does not match store mission_id")
        return data

    def save_mission(self, mission: dict[str, Any]) -> Path:
        mission = {"schema_version": MISSION_SCHEMA_VERSION, **mission, "mission_id": self.mission_id}
        return self._write_json("mission.json", mission)

    def load_mission_state(self) -> dict[str, Any]:
        data = self._read_json("mission_state.json")
        self._validate_schema(data, "mission_state.json")
        return data

    def save_mission_state(self, state: dict[str, Any]) -> Path:
        state = {"schema_version": MISSION_SCHEMA_VERSION, **state, "mission_id": self.mission_id}
        return self._write_json("mission_state.json", state)

    def load_milestones(self) -> tuple[MilestoneRecord, ...]:
        data = self._read_json("milestones.json")
        self._validate_schema(data, "milestones.json")
        try:
            milestones = tuple(MilestoneRecord.from_json(item) for item in data.get("milestones", ()))
        except (KeyError, TypeError, ValueError) as exc:
            raise MissionStateError(f"invalid milestone record in milestones.json: {exc}") from exc
        _assert_unique([m.milestone_id for m in milestones], "milestone_id")
        return milestones

    def save_milestones(self, milestones: tuple[MilestoneRecord, ...]) -> Path:
        _assert_unique([m.milestone_id for m in milestones], "milestone_id")
        return self._write_json(
            "milestones.json",
            {
                "schema_version": MISSION_SCHEMA_VERSION,
                "mission_id": self.mission_id,
                "milestones": [m.to_json() for m in milestones],
            },
        )

    def load_feature_tasks(self) -> tuple[FeatureTaskRecord, ...]:
        data = self._read_json("feature-tasks.json")
        self._validate_schema(data, "feature-tasks.json")
        try:
            features = tuple(FeatureTaskRecord.from_json(item) for item in data.get("feature_tasks", ()))
        except (KeyError, TypeError, ValueError) as exc:
            raise MissionStateError(f"invalid feature task record in feature-tasks.json: {exc}") from exc
        _assert_unique([f.feature_task_id for f in features], "feature_task_id")
        return features

    def save_feature_tasks(self, features: tuple[FeatureTaskRecord, ...]) -> Path:
        _assert_unique([f.feature_task_id for f in features], "feature_task_id")
        return self._write_json(
            "feature-tasks.json",
            {
                "schema_version": MISSION_SCHEMA_VERSION,
                "mission_id": self.mission_id,
                "feature_tasks": [f.to_json() for f in features],
            },
        )

    def load_validation_contract(self) -> tuple[ValidationAssertion, ...]:
        data = self._read_json("validation_contract.json")
        self._validate_schema(data, "validation_contract.json")
        try:
            assertions = tuple(_assertion_from_json(item) for item in data.get("assertions", ()))
        except (KeyError, TypeError, ValueError) as exc:
            raise MissionStateError(f"invalid assertion record in validation_contract.json: {exc}") from exc
        _assert_unique([a.id for a in assertions], "assertion_id")
        return assertions

    def save_validation_contract(self, assertions: tuple[ValidationAssertion, ...]) -> Path:
        _assert_unique([a.id for a in assertions], "assertion_id")
        return self._write_json(
            "validation_contract.json",
            {
                "schema_version": MISSION_SCHEMA_VERSION,
                "mission_id": self.mission_id,
                "assertions": [a.to_json() for a in assertions],
            },
        )

    def load_discovered_issues(self) -> tuple[DiscoveredIssue, ...]:
        data = self._read_json("discovered-issues.json")
        self._validate_schema(data, "discovered-issues.json")
        try:
            issues = tuple(DiscoveredIssue.from_json(item) for item in data.get("issues", ()))
        except (KeyError, TypeError, ValueError) as exc:
            raise MissionStateError(f"invalid discovered issue record in discovered-issues.json: {exc}") from exc
        for issue in issues:
            if issue.mission_id != self.mission_id:
                raise MissionStateError("discovered-issues.json contains issue for another mission_id")
        _assert_unique([i.issue_id for i in issues], "issue_id")
        return issues

    def save_discovered_issues(self, issues: tuple[DiscoveredIssue, ...]) -> Path:
        _assert_unique([i.issue_id for i in issues], "issue_id")
        return self._write_json(
            "discovered-issues.json",
            {
                "schema_version": MISSION_SCHEMA_VERSION,
                "mission_id": self.mission_id,
                "issues": [i.to_json() for i in issues],
            },
        )

    def record_feature_started(self, *, milestone_id: str, feature_task_id: str) -> None:
        """Mark the mission, milestone, and feature indexes as running."""

        state = self.load_mission_state()
        if state.get("status") == "approved":
            state["status"] = transition_mission_state("approved", "start")
        else:
            state["status"] = "running"
        state["current_milestone_id"] = milestone_id
        state["current_feature_task_id"] = feature_task_id
        self.save_mission_state(state)
        self.set_milestone_status(milestone_id, "running")
        self.set_feature_status(feature_task_id, "running")
        self.append_timeline_text(f"`feature_started` `{feature_task_id}` in `{milestone_id}`")

    def set_mission_status(self, status: str, *, clear_current: bool = False) -> Path:
        """Persist the mission state status and optionally clear current work refs."""

        state = self.load_mission_state()
        state["status"] = status
        if clear_current:
            state.pop("current_feature_task_id", None)
            state.pop("current_milestone_id", None)
        return self.save_mission_state(state)

    def set_milestone_status(
        self,
        milestone_id: str,
        status: str,
        *,
        run_id: str | None = None,
    ) -> Path:
        """Persist a milestone status and optional run ref."""

        doc = self.load_raw_index("milestones.json")
        for milestone in doc.get("milestones", []):
            if not isinstance(milestone, dict) or milestone.get("milestone_id") != milestone_id:
                continue
            current = str(milestone.get("status", "planned"))
            if status == "running" and current in {"planned", "approved"}:
                milestone["status"] = transition_milestone_state(current, "start")
            else:
                milestone["status"] = status
            if run_id:
                refs = list(milestone.get("run_refs", []))
                refs.append(run_id)
                milestone["run_refs"] = refs
        return self._write_json("milestones.json", doc)

    def set_feature_status(
        self,
        feature_task_id: str,
        status: str,
        *,
        run_id: str | None = None,
    ) -> Path:
        """Persist a feature task status and optional latest run ref."""

        doc = self.load_raw_index("feature-tasks.json")
        for feature in doc.get("feature_tasks", []):
            if not isinstance(feature, dict) or feature.get("feature_task_id") != feature_task_id:
                continue
            feature["status"] = status
            if run_id:
                refs = list(feature.get("latest_run_refs", []))
                refs.append(run_id)
                feature["latest_run_refs"] = refs
        return self._write_json("feature-tasks.json", doc)

    def attach_discovered_issue_ids(
        self,
        *,
        milestone_id: str,
        feature_task_id: str,
        issue_ids: tuple[str, ...],
    ) -> None:
        """Attach discovered issue refs to the relevant milestone and feature indexes."""

        if not issue_ids:
            return
        milestones = self.load_raw_index("milestones.json")
        for milestone in milestones.get("milestones", []):
            if not isinstance(milestone, dict) or milestone.get("milestone_id") != milestone_id:
                continue
            refs = list(milestone.get("discovered_issue_ids", []))
            milestone["discovered_issue_ids"] = list(dict.fromkeys((*refs, *issue_ids)))
        self._write_json("milestones.json", milestones)

        features = self.load_raw_index("feature-tasks.json")
        for feature in features.get("feature_tasks", []):
            if not isinstance(feature, dict) or feature.get("feature_task_id") != feature_task_id:
                continue
            refs = list(feature.get("discovered_issue_ids", []))
            feature["discovered_issue_ids"] = list(dict.fromkeys((*refs, *issue_ids)))
        self._write_json("feature-tasks.json", features)

    def append_timeline_text(self, text: str) -> Path:
        """Append a timestamped host-authored timeline line."""

        self.ensure()
        timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        timeline = self.path / "timeline.md"
        with timeline.open("a", encoding="utf-8") as fh:
            fh.write(f"- {timestamp} {text}\n")
        return timeline

    def load_raw_index(self, filename: str) -> dict[str, Any]:
        """Load and validate a raw mission index for shape-preserving updates."""

        data = self._read_json(filename)
        self._validate_schema(data, filename)
        return data

    def append_event(self, event: LifecycleEvent) -> Path:
        self.ensure()
        timeline = self.path / "timeline.md"
        entry = (
            f"- {event.timestamp} `{event.event_type}` by `{event.actor}`"
            f" ({event.previous_status or '-'} → {event.new_status or '-'}): {event.summary}\n"
        )
        with timeline.open("a", encoding="utf-8") as fh:
            fh.write(entry)
        events_path = self.path / "events.json"
        if events_path.exists():
            data = json.loads(events_path.read_text())
            events = list(data.get("events", ()))
        else:
            events = []
        events.append(event.to_json())
        self._write_json("events.json", {"schema_version": MISSION_SCHEMA_VERSION, "mission_id": self.mission_id, "events": events})
        return timeline

    def _read_json(self, filename: str) -> dict[str, Any]:
        path = self.path / filename
        try:
            data = json.loads(path.read_text())
        except FileNotFoundError as exc:
            raise MissionStateError(f"missing mission state file: {filename}") from exc
        except json.JSONDecodeError as exc:
            raise MissionStateError(f"invalid JSON in {filename}: {exc.msg}") from exc
        if not isinstance(data, dict):
            raise MissionStateError(f"{filename} must contain a JSON object")
        return data

    def _write_json(self, filename: str, data: dict[str, Any]) -> Path:
        self.ensure()
        path = self.path / filename
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
        os.replace(tmp, path)
        return path

    def _validate_schema(self, data: dict[str, Any], filename: str) -> None:
        if str(data.get("schema_version")) != MISSION_SCHEMA_VERSION:
            raise MissionStateError(f"{filename} has unsupported schema_version")
        if data.get("mission_id") != self.mission_id:
            raise MissionStateError(f"{filename} mission_id does not match store mission_id")


def _assert_unique(ids: list[str], field_name: str) -> None:
    if len(ids) != len(set(ids)):
        raise MissionStateError(f"duplicate {field_name} in mission state")


def _assertion_from_json(data: dict[str, Any]) -> ValidationAssertion:
    required = data.get("required", True)
    if not isinstance(required, bool):
        raise ValueError("required must be a boolean")
    method = str(data.get("method", "scrutiny"))
    human_review_required = bool(data.get("human_review_required", False))
    if method == "human_review":
        method = "scrutiny"
        human_review_required = True
    if method not in {"static", "scrutiny", "behavior"}:
        raise ValueError("method has an unsupported value")
    status = str(data.get("status", "untested"))
    if status not in {"untested", "pass", "fail", "unknown", "waived"}:
        raise ValueError("status has an unsupported value")
    return ValidationAssertion(
        id=str(data["id"]),
        statement=str(data["statement"]),
        source=str(data.get("source", "mission")),
        required=required,
        method=method,  # type: ignore[arg-type]
        status=status,  # type: ignore[arg-type]
        evidence=tuple(str(v) for v in data.get("evidence", ())),
        applicable_feature_task_ids=tuple(str(v) for v in data.get("applicable_feature_task_ids", ())),
        human_review_required=human_review_required,
    )
