"""Core data models for issue orchestration."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from agent_orchestrator.core.run.models import (
    DEFAULT_AGENT_MAX_TURNS,
    MAX_WORKER_RETRY_ATTEMPTS,
    RUN_ROLES,
    Artifact,
    ArtifactType,
    Handoff,
    RunConfig,
    RunResult,
    RunRole,
    RunStarted,
    RunStatus,
    WorkerAttempt,
)

IssueSource = Literal["local", "linear", "github"]
AssertionStatus = Literal["untested", "pass", "fail", "unknown", "waived"]
ValidationMethod = Literal["static", "scrutiny", "behavior"]
VerdictStatus = Literal["pass", "fail", "unknown"]
BehaviorStatus = Literal["pass", "failed", "timeout", "not_run"]
ArtifactKind = Literal["screenshot", "video", "trace", "log", "json_report", "other"]
ArtifactMediaType = Literal["image", "video", "archive", "text", "json", "binary"]
ArtifactDeliveryStatus = Literal["pending", "uploaded", "linked", "skipped", "failed"]
ArtifactDeliveryTargetType = Literal["fake", "telegram"]
ArtifactCaptureStatus = Literal["captured", "missing", "skipped", "failed"]
MissionDiscussionSourceType = Literal[
    "mission_discussion",
    "telegram_discussion",
    "tui_discussion",
    "cli_discussion",
    "github_import",
    "linear_import",
]
TrackerMirrorTargetType = Literal["github", "linear", "local", "noop"]
TrackerMirrorItemType = Literal["mission", "milestone", "feature_task", "validation_assertion", "discovered_issue"]
TrackerMirrorPublicationMode = Literal["create", "update", "create_or_update", "link_only"]
TrackerMirrorStatus = Literal["planned", "pending", "published", "failed", "skipped"]
TrackerMirrorHealth = Literal["unknown", "healthy", "degraded"]
MissionItemStatus = Literal[
    "planned",
    "approved",
    "running",
    "validating",
    "needs_repair",
    "blocked",
    "passed",
    "archived",
    "failed",
]
DiscoveredIssueStatus = Literal[
    "new",
    "triaged",
    "accepted",
    "repair_planned",
    "repair_running",
    "resolved_pending_validation",
    "resolved",
    "waived",
    "deferred",
    "duplicate",
    "blocked",
]
IssueSeverity = Literal["critical", "high", "medium", "low", "info"]
IssueCategory = Literal[
    "defect",
    "missing_requirement",
    "scope_drift",
    "regression",
    "flaky_test",
    "merge_conflict",
    "security_risk",
    "documentation",
    "followup",
    "unknown",
]
SourceType = Literal[
    "handoff",
    "validator_finding",
    "behavior_result",
    "host_validation",
    "merge_conflict",
    "operator",
    "tracker",
]
RedactionStatus = Literal["not_required", "redacted", "skipped_sensitive", "failed"]

MISSION_ITEM_STATUSES = {
    "planned",
    "approved",
    "running",
    "validating",
    "needs_repair",
    "blocked",
    "passed",
    "archived",
    "failed",
}
DISCOVERED_ISSUE_STATUSES = {
    "new",
    "triaged",
    "accepted",
    "repair_planned",
    "repair_running",
    "resolved_pending_validation",
    "resolved",
    "waived",
    "deferred",
    "duplicate",
    "blocked",
}
ISSUE_SEVERITIES = {"critical", "high", "medium", "low", "info"}
ISSUE_CATEGORIES = {
    "defect",
    "missing_requirement",
    "scope_drift",
    "regression",
    "flaky_test",
    "merge_conflict",
    "security_risk",
    "documentation",
    "followup",
    "unknown",
}
SOURCE_TYPES = {"handoff", "validator_finding", "behavior_result", "host_validation", "merge_conflict", "operator", "tracker"}
ASSERTION_STATUSES = {"untested", "pass", "fail", "unknown", "waived"}
VALIDATION_METHODS = {"static", "scrutiny", "behavior"}
TRACKER_MIRROR_TARGET_TYPES = {"github", "linear", "local", "noop"}
TRACKER_MIRROR_ITEM_TYPES = {"mission", "milestone", "feature_task", "validation_assertion", "discovered_issue"}
TRACKER_MIRROR_PUBLICATION_MODES = {"create", "update", "create_or_update", "link_only"}
TRACKER_MIRROR_STATUSES = {"planned", "pending", "published", "failed", "skipped"}
TRACKER_MIRROR_HEALTH = {"unknown", "healthy", "degraded"}


def _required_str(data: dict[str, object], key: str) -> str:
    value = data[key]
    if not isinstance(value, str) or not value:
        raise ValueError(f"{key} must be a non-empty string")
    return value


def _optional_str(data: dict[str, object], key: str) -> str | None:
    value = data.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{key} must be a string when set")
    return value


def _enum_value(data: dict[str, object], key: str, allowed: set[str], default: str) -> str:
    value = data.get(key, default)
    if not isinstance(value, str) or value not in allowed:
        raise ValueError(f"{key} must be one of {sorted(allowed)}")
    return value


def _bool_value(data: dict[str, object], key: str, default: bool) -> bool:
    value = data.get(key, default)
    if not isinstance(value, bool):
        raise ValueError(f"{key} must be a boolean")
    return value


def _str_tuple(data: dict[str, object], key: str) -> tuple[str, ...]:
    value = data.get(key, ())
    if value is None:
        return ()
    if isinstance(value, str):
        raise ValueError(f"{key} must be a list of strings")
    return tuple(str(v) for v in value)


def _dict_value(data: dict[str, object], key: str) -> dict[str, object]:
    value = data.get(key, {})
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError(f"{key} must be an object")
    return dict(value)


@dataclass(frozen=True)
class MissionDiscussionPacket:
    """Conversation-authored packet used as first-class mission input."""

    mission_id: str
    goal: str
    context_summary: str = ""
    constraints: tuple[str, ...] = ()
    non_goals: tuple[str, ...] = ()
    acceptance_criteria_candidates: tuple[str, ...] = ()
    open_questions: tuple[str, ...] = ()
    assumptions: tuple[str, ...] = ()
    publication_intent: dict[str, object] = field(default_factory=dict)
    provenance: dict[str, object] = field(default_factory=dict)

    def to_json(self) -> dict[str, object]:
        return {
            "mission_id": self.mission_id,
            "goal": self.goal,
            "context_summary": self.context_summary,
            "constraints": list(self.constraints),
            "non_goals": list(self.non_goals),
            "acceptance_criteria_candidates": list(self.acceptance_criteria_candidates),
            "open_questions": list(self.open_questions),
            "assumptions": list(self.assumptions),
            "publication_intent": dict(self.publication_intent),
            "provenance": dict(self.provenance),
        }

    @classmethod
    def from_json(cls, data: dict[str, object]) -> "MissionDiscussionPacket":
        return cls(
            mission_id=_required_str(data, "mission_id"),
            goal=_required_str(data, "goal"),
            context_summary=str(data.get("context_summary", "")),
            constraints=_str_tuple(data, "constraints"),
            non_goals=_str_tuple(data, "non_goals"),
            acceptance_criteria_candidates=_str_tuple(data, "acceptance_criteria_candidates"),
            open_questions=_str_tuple(data, "open_questions"),
            assumptions=_str_tuple(data, "assumptions"),
            publication_intent=dict(data.get("publication_intent", {})),
            provenance=dict(data.get("provenance", {})),
        )


@dataclass(frozen=True)
class MissionTrackerMirror:
    """Desired or completed projection of a local mission record to a tracker."""

    mirror_id: str
    target_type: TrackerMirrorTargetType
    target_ref: str
    item_type: TrackerMirrorItemType
    item_id: str
    publication_mode: TrackerMirrorPublicationMode = "create_or_update"
    status: TrackerMirrorStatus = "planned"
    title: str = ""
    body: str = ""
    external_id: str | None = None
    external_url: str | None = None
    error: str | None = None
    local_id: str = ""
    desired_parent_refs: tuple[str, ...] = ()
    desired_child_refs: tuple[str, ...] = ()
    related_item_refs: tuple[str, ...] = ()
    ao_identity: dict[str, object] = field(default_factory=dict)
    mirror_health: TrackerMirrorHealth = "unknown"
    relationship_failures: tuple[str, ...] = ()
    tracker_comment_cursor: str | None = None
    required: bool = True
    target_metadata: dict[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.local_id:
            object.__setattr__(self, "local_id", self.item_id)

    def to_json(self) -> dict[str, object]:
        return {
            "mirror_id": self.mirror_id,
            "target_type": self.target_type,
            "target_ref": self.target_ref,
            "item_type": self.item_type,
            "item_id": self.item_id,
            "publication_mode": self.publication_mode,
            "status": self.status,
            "title": self.title,
            "body": self.body,
            "external_id": self.external_id,
            "external_url": self.external_url,
            "error": self.error,
            "local_id": self.local_id,
            "desired_parent_refs": list(self.desired_parent_refs),
            "desired_child_refs": list(self.desired_child_refs),
            "related_item_refs": list(self.related_item_refs),
            "ao_identity": dict(self.ao_identity),
            "mirror_health": self.mirror_health,
            "relationship_failures": list(self.relationship_failures),
            "tracker_comment_cursor": self.tracker_comment_cursor,
            "required": self.required,
            "target_metadata": dict(self.target_metadata),
        }

    @classmethod
    def from_json(cls, data: dict[str, object]) -> "MissionTrackerMirror":
        item_id = _required_str(data, "item_id")
        return cls(
            mirror_id=_required_str(data, "mirror_id"),
            target_type=_enum_value(data, "target_type", TRACKER_MIRROR_TARGET_TYPES, "noop"),  # type: ignore[arg-type]
            target_ref=str(data.get("target_ref", "")),
            item_type=_enum_value(data, "item_type", TRACKER_MIRROR_ITEM_TYPES, "mission"),  # type: ignore[arg-type]
            item_id=item_id,
            publication_mode=_enum_value(data, "publication_mode", TRACKER_MIRROR_PUBLICATION_MODES, "create_or_update"),  # type: ignore[arg-type]
            status=_enum_value(data, "status", TRACKER_MIRROR_STATUSES, "planned"),  # type: ignore[arg-type]
            title=str(data.get("title", "")),
            body=str(data.get("body", "")),
            external_id=_optional_str(data, "external_id"),
            external_url=_optional_str(data, "external_url"),
            error=_optional_str(data, "error"),
            local_id=str(data.get("local_id") or item_id),
            desired_parent_refs=_str_tuple(data, "desired_parent_refs"),
            desired_child_refs=_str_tuple(data, "desired_child_refs"),
            related_item_refs=_str_tuple(data, "related_item_refs"),
            ao_identity=_dict_value(data, "ao_identity"),
            mirror_health=_enum_value(data, "mirror_health", TRACKER_MIRROR_HEALTH, "unknown"),  # type: ignore[arg-type]
            relationship_failures=_str_tuple(data, "relationship_failures"),
            tracker_comment_cursor=_optional_str(data, "tracker_comment_cursor"),
            required=_bool_value(data, "required", True),
            target_metadata=_dict_value(data, "target_metadata"),
        )


@dataclass(frozen=True)
class ArtifactDeliveryTarget:
    """Configured destination for behavior artifact delivery."""

    name: str
    type: ArtifactDeliveryTargetType
    required: bool = False
    max_bytes: int | None = None
    allowed_media_types: tuple[ArtifactMediaType, ...] = ()
    redact_globs: tuple[str, ...] = ()

    def to_json(self) -> dict[str, object]:
        return {
            "name": self.name,
            "type": self.type,
            "required": self.required,
            "max_bytes": self.max_bytes,
            "allowed_media_types": list(self.allowed_media_types),
            "redact_globs": list(self.redact_globs),
        }


@dataclass(frozen=True)
class ArtifactDelivery:
    """Delivery record for one artifact to one publisher target."""

    target: str
    status: ArtifactDeliveryStatus
    url: str | None = None
    adapter_id: str | None = None
    error: str | None = None
    delivered_at: str | None = None

    def to_json(self) -> dict[str, object]:
        return {
            "target": self.target,
            "status": self.status,
            "url": self.url,
            "adapter_id": self.adapter_id,
            "error": self.error,
            "delivered_at": self.delivered_at,
        }


@dataclass(frozen=True)
class BehaviorArtifact:
    """Typed record for one captured behavior artifact."""

    artifact_id: str
    run_id: str
    kind: ArtifactKind
    media_type: ArtifactMediaType
    capture_status: ArtifactCaptureStatus
    behavior_check_id: str | None = None
    mime_type: str | None = None
    original_path: str | None = None
    canonical_path: str | None = None
    size_bytes: int | None = None
    sha256: str | None = None
    created_at: str | None = None
    label: str = ""
    description: str = ""
    preview_path: str | None = None
    redaction_status: RedactionStatus = "not_required"
    delivery: tuple[ArtifactDelivery, ...] = ()

    def to_json(self) -> dict[str, object]:
        return {
            "artifact_id": self.artifact_id,
            "run_id": self.run_id,
            "kind": self.kind,
            "media_type": self.media_type,
            "capture_status": self.capture_status,
            "behavior_check_id": self.behavior_check_id,
            "mime_type": self.mime_type,
            "original_path": self.original_path,
            "canonical_path": self.canonical_path,
            "size_bytes": self.size_bytes,
            "sha256": self.sha256,
            "created_at": self.created_at,
            "label": self.label,
            "description": self.description,
            "preview_path": self.preview_path,
            "redaction_status": self.redaction_status,
            "delivery": [d.to_json() for d in self.delivery],
        }


@dataclass(frozen=True)
class BehaviorArtifactManifest:
    """Schema-versioned container for all behavior artifacts in a run."""

    schema_version: str
    run_id: str
    artifacts: tuple[BehaviorArtifact, ...]

    def to_json(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "run_id": self.run_id,
            "artifacts": [a.to_json() for a in self.artifacts],
        }


@dataclass(frozen=True)
class BehaviorCheck:
    """One configured host-owned behavior check."""

    name: str
    command: str
    expected_artifacts: tuple[str, ...] = ()
    timeout_seconds: float = 120

    def to_json(self) -> dict[str, object]:
        return {
            "name": self.name,
            "command": self.command,
            "expected_artifacts": list(self.expected_artifacts),
            "timeout_seconds": self.timeout_seconds,
        }


@dataclass(frozen=True)
class BehaviorResult:
    """Collected result for one behavior check."""

    name: str
    status: BehaviorStatus
    command: str
    exit_code: int | None = None
    timed_out: bool = False
    log_path: Path | None = None
    artifacts: tuple[Path, ...] = ()
    missing_artifacts: tuple[str, ...] = ()
    notes: str = ""

    def to_json(self) -> dict[str, object]:
        return {
            "name": self.name,
            "status": self.status,
            "command": self.command,
            "exit_code": self.exit_code,
            "timed_out": self.timed_out,
            "log_path": str(self.log_path) if self.log_path else None,
            "artifacts": [str(p) for p in self.artifacts],
            "missing_artifacts": list(self.missing_artifacts),
            "notes": self.notes,
        }


@dataclass(frozen=True)
class ValidationAssertion:
    """One pre-implementation claim that must be checked later."""

    id: str
    statement: str
    source: str
    required: bool = True
    method: ValidationMethod = "scrutiny"
    status: AssertionStatus = "untested"
    evidence: tuple[str, ...] = ()
    applicable_feature_task_ids: tuple[str, ...] = ()
    human_review_required: bool = False

    def to_json(self) -> dict[str, object]:
        data: dict[str, object] = {
            "id": self.id,
            "statement": self.statement,
            "source": self.source,
            "required": self.required,
            "method": self.method,
            "status": self.status,
            "evidence": list(self.evidence),
        }
        if self.applicable_feature_task_ids:
            data["applicable_feature_task_ids"] = list(self.applicable_feature_task_ids)
        if self.human_review_required:
            data["human_review_required"] = True
        return data

    def to_agent_json(self) -> dict[str, object]:
        """Return the agent-visible validation contract shape.

        Human-review routing is host-owned metadata; workers and validators get
        only inspectable validation methods and evidence expectations.
        """

        data = self.to_json()
        data.pop("human_review_required", None)
        return data


@dataclass(frozen=True)
class AssertionVerdict:
    """Validator-authored verdict for one assertion."""

    assertion_id: str
    status: VerdictStatus
    reason: str = ""
    evidence: str = ""
    required: bool = True

    def to_json(self) -> dict[str, object]:
        return {
            "assertion_id": self.assertion_id,
            "status": self.status,
            "reason": self.reason,
            "evidence": self.evidence,
            "required": self.required,
        }


@dataclass(frozen=True)
class ValidatorRun:
    """Host-owned record of one validator agent invocation."""

    status: RunStatus
    verdicts: tuple[AssertionVerdict, ...]
    summary: str = ""
    repair_required: bool = False
    repair_instructions: str = ""
    raw_output_path: Path | None = None
    errors: tuple[str, ...] = ()

    def to_json(self) -> dict[str, object]:
        return {
            "status": self.status,
            "verdicts": [v.to_json() for v in self.verdicts],
            "summary": self.summary,
            "repair_required": self.repair_required,
            "repair_instructions": self.repair_instructions,
            "raw_output_path": str(self.raw_output_path) if self.raw_output_path else None,
            "errors": list(self.errors),
        }


@dataclass(frozen=True)
class LifecycleEvent:
    """Append-friendly state transition record for missions."""

    event_id: str
    timestamp: str
    actor: str
    event_type: str
    affected_ids: dict[str, str] = field(default_factory=dict)
    previous_status: str | None = None
    new_status: str | None = None
    evidence_refs: tuple[str, ...] = ()
    summary: str = ""
    source_path: str | None = None
    prompt_template: str | None = None

    def to_json(self) -> dict[str, object]:
        return {
            "event_id": self.event_id,
            "timestamp": self.timestamp,
            "actor": self.actor,
            "event_type": self.event_type,
            "affected_ids": dict(self.affected_ids),
            "previous_status": self.previous_status,
            "new_status": self.new_status,
            "evidence_refs": list(self.evidence_refs),
            "summary": self.summary,
            "source_path": self.source_path,
            "prompt_template": self.prompt_template,
        }

    @classmethod
    def from_json(cls, data: dict[str, object]) -> "LifecycleEvent":
        return cls(
            event_id=str(data["event_id"]),
            timestamp=str(data["timestamp"]),
            actor=str(data["actor"]),
            event_type=str(data["event_type"]),
            affected_ids={str(k): str(v) for k, v in dict(data.get("affected_ids", {})).items()},
            previous_status=data.get("previous_status") and str(data.get("previous_status")),
            new_status=data.get("new_status") and str(data.get("new_status")),
            evidence_refs=tuple(str(v) for v in data.get("evidence_refs", ())),
            summary=str(data.get("summary", "")),
            source_path=data.get("source_path") and str(data.get("source_path")),
            prompt_template=data.get("prompt_template") and str(data.get("prompt_template")),
        )


@dataclass(frozen=True)
class MilestoneRecord:
    """Mission milestone index record."""

    milestone_id: str
    title: str
    objective: str
    status: MissionItemStatus = "planned"
    feature_task_ids: tuple[str, ...] = ()
    validation_assertion_ids: tuple[str, ...] = ()
    run_refs: tuple[str, ...] = ()
    discovered_issue_ids: tuple[str, ...] = ()
    repair_attempt_counts: dict[str, int] = field(default_factory=dict)
    evidence_refs: tuple[str, ...] = ()
    created_at: str | None = None
    updated_at: str | None = None
    history: tuple[LifecycleEvent, ...] = ()

    def to_json(self) -> dict[str, object]:
        return {
            "milestone_id": self.milestone_id,
            "title": self.title,
            "objective": self.objective,
            "status": self.status,
            "feature_task_ids": list(self.feature_task_ids),
            "validation_assertion_ids": list(self.validation_assertion_ids),
            "run_refs": list(self.run_refs),
            "discovered_issue_ids": list(self.discovered_issue_ids),
            "repair_attempt_counts": dict(self.repair_attempt_counts),
            "evidence_refs": list(self.evidence_refs),
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "history": [event.to_json() for event in self.history],
        }

    @classmethod
    def from_json(cls, data: dict[str, object]) -> "MilestoneRecord":
        return cls(
            milestone_id=_required_str(data, "milestone_id"),
            title=_required_str(data, "title"),
            objective=str(data.get("objective", "")),
            status=_enum_value(data, "status", MISSION_ITEM_STATUSES, "planned"),  # type: ignore[arg-type]
            feature_task_ids=tuple(str(v) for v in data.get("feature_task_ids", ())),
            validation_assertion_ids=tuple(str(v) for v in data.get("validation_assertion_ids", ())),
            run_refs=tuple(str(v) for v in data.get("run_refs", ())),
            discovered_issue_ids=tuple(str(v) for v in data.get("discovered_issue_ids", ())),
            repair_attempt_counts={str(k): int(v) for k, v in dict(data.get("repair_attempt_counts", {})).items()},
            evidence_refs=tuple(str(v) for v in data.get("evidence_refs", ())),
            created_at=data.get("created_at") and str(data.get("created_at")),
            updated_at=data.get("updated_at") and str(data.get("updated_at")),
            history=tuple(LifecycleEvent.from_json(e) for e in data.get("history", ())),
        )


@dataclass(frozen=True)
class FeatureTaskRecord:
    """One feature task belonging to a mission milestone."""

    feature_task_id: str
    milestone_id: str
    title: str
    scope: str
    status: MissionItemStatus = "planned"
    non_goals: tuple[str, ...] = ()
    dependencies: tuple[str, ...] = ()
    validation_assertion_ids: tuple[str, ...] = ()
    latest_run_refs: tuple[str, ...] = ()
    discovered_issue_ids: tuple[str, ...] = ()
    repair_task_ids: tuple[str, ...] = ()
    tracker_refs: tuple[str, ...] = ()
    status_history: tuple[LifecycleEvent, ...] = ()

    def to_json(self) -> dict[str, object]:
        return {
            "feature_task_id": self.feature_task_id,
            "milestone_id": self.milestone_id,
            "title": self.title,
            "scope": self.scope,
            "status": self.status,
            "non_goals": list(self.non_goals),
            "dependencies": list(self.dependencies),
            "validation_assertion_ids": list(self.validation_assertion_ids),
            "latest_run_refs": list(self.latest_run_refs),
            "discovered_issue_ids": list(self.discovered_issue_ids),
            "repair_task_ids": list(self.repair_task_ids),
            "tracker_refs": list(self.tracker_refs),
            "status_history": [event.to_json() for event in self.status_history],
        }

    @classmethod
    def from_json(cls, data: dict[str, object]) -> "FeatureTaskRecord":
        return cls(
            feature_task_id=_required_str(data, "feature_task_id"),
            milestone_id=_required_str(data, "milestone_id"),
            title=_required_str(data, "title"),
            scope=str(data.get("scope", "")),
            status=_enum_value(data, "status", MISSION_ITEM_STATUSES, "planned"),  # type: ignore[arg-type]
            non_goals=tuple(str(v) for v in data.get("non_goals", ())),
            dependencies=tuple(str(v) for v in data.get("dependencies", ())),
            validation_assertion_ids=tuple(str(v) for v in data.get("validation_assertion_ids", ())),
            latest_run_refs=tuple(str(v) for v in data.get("latest_run_refs", ())),
            discovered_issue_ids=tuple(str(v) for v in data.get("discovered_issue_ids", ())),
            repair_task_ids=tuple(str(v) for v in data.get("repair_task_ids", ())),
            tracker_refs=tuple(str(v) for v in data.get("tracker_refs", ())),
            status_history=tuple(LifecycleEvent.from_json(e) for e in data.get("status_history", ())),
        )


@dataclass(frozen=True)
class RepairTaskRecord:
    """Repair work created from discovered issues."""

    repair_task_id: str
    source_discovered_issue_ids: tuple[str, ...]
    status: MissionItemStatus = "planned"
    target_feature_task_id: str | None = None
    target_milestone_id: str | None = None
    attempt_number: int = 1
    evidence_refs: tuple[str, ...] = ()
    history: tuple[LifecycleEvent, ...] = ()

    def to_json(self) -> dict[str, object]:
        return {
            "repair_task_id": self.repair_task_id,
            "source_discovered_issue_ids": list(self.source_discovered_issue_ids),
            "target_feature_task_id": self.target_feature_task_id,
            "target_milestone_id": self.target_milestone_id,
            "status": self.status,
            "attempt_number": self.attempt_number,
            "evidence_refs": list(self.evidence_refs),
            "history": [event.to_json() for event in self.history],
        }

    @classmethod
    def from_json(cls, data: dict[str, object]) -> "RepairTaskRecord":
        return cls(
            repair_task_id=_required_str(data, "repair_task_id"),
            source_discovered_issue_ids=tuple(str(v) for v in data.get("source_discovered_issue_ids", ())),
            target_feature_task_id=_optional_str(data, "target_feature_task_id"),
            target_milestone_id=_optional_str(data, "target_milestone_id"),
            status=_enum_value(data, "status", MISSION_ITEM_STATUSES, "planned"),  # type: ignore[arg-type]
            attempt_number=int(data.get("attempt_number", 1)),
            evidence_refs=tuple(str(v) for v in data.get("evidence_refs", ())),
            history=tuple(LifecycleEvent.from_json(e) for e in data.get("history", ())),
        )


@dataclass(frozen=True)
class DiscoveredIssue:
    """Durable mission issue found by workers, validators, host checks, or operators."""

    issue_id: str
    mission_id: str
    title: str
    description: str
    source_type: SourceType
    status: DiscoveredIssueStatus = "new"
    category: IssueCategory = "unknown"
    severity: IssueSeverity = "medium"
    blocking: bool = True
    milestone_id: str | None = None
    feature_task_id: str | None = None
    run_id: str | None = None
    run_role: RunRole | None = None
    source_ref: str = ""
    assertion_ids: tuple[str, ...] = ()
    affected_files: tuple[str, ...] = ()
    evidence_refs: tuple[str, ...] = ()
    created_at: str | None = None
    updated_at: str | None = None
    assigned_repair_task_id: str | None = None
    external_tracker_ref: str | None = None
    waiver: dict[str, object] | None = None
    duplicate_of: str | None = None
    history: tuple[LifecycleEvent, ...] = ()

    def to_json(self) -> dict[str, object]:
        return {
            "issue_id": self.issue_id,
            "mission_id": self.mission_id,
            "milestone_id": self.milestone_id,
            "feature_task_id": self.feature_task_id,
            "run_id": self.run_id,
            "run_role": self.run_role,
            "source_type": self.source_type,
            "source_ref": self.source_ref,
            "title": self.title,
            "description": self.description,
            "category": self.category,
            "severity": self.severity,
            "status": self.status,
            "blocking": self.blocking,
            "assertion_ids": list(self.assertion_ids),
            "affected_files": list(self.affected_files),
            "evidence_refs": list(self.evidence_refs),
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "assigned_repair_task_id": self.assigned_repair_task_id,
            "external_tracker_ref": self.external_tracker_ref,
            "waiver": self.waiver,
            "duplicate_of": self.duplicate_of,
            "history": [event.to_json() for event in self.history],
        }

    @classmethod
    def from_json(cls, data: dict[str, object]) -> "DiscoveredIssue":
        source_type = _enum_value(data, "source_type", SOURCE_TYPES, "operator")
        source_ref = str(data.get("source_ref", ""))
        status = _enum_value(data, "status", DISCOVERED_ISSUE_STATUSES, "new")
        blocking = _bool_value(data, "blocking", True)
        if source_type == "handoff" and source_ref.startswith("risks") and status != "blocked":
            blocking = False
        return cls(
            issue_id=_required_str(data, "issue_id"),
            mission_id=_required_str(data, "mission_id"),
            title=_required_str(data, "title"),
            description=str(data.get("description", "")),
            source_type=source_type,  # type: ignore[arg-type]
            status=status,  # type: ignore[arg-type]
            category=_enum_value(data, "category", ISSUE_CATEGORIES, "unknown"),  # type: ignore[arg-type]
            severity=_enum_value(data, "severity", ISSUE_SEVERITIES, "medium"),  # type: ignore[arg-type]
            blocking=blocking,
            milestone_id=_optional_str(data, "milestone_id"),
            feature_task_id=_optional_str(data, "feature_task_id"),
            run_id=_optional_str(data, "run_id"),
            run_role=(
                _enum_value({"run_role": data["run_role"]}, "run_role", RUN_ROLES, "worker")
                if data.get("run_role") is not None
                else None
            ),  # type: ignore[arg-type]
            source_ref=source_ref,
            assertion_ids=tuple(str(v) for v in data.get("assertion_ids", ())),
            affected_files=tuple(str(v) for v in data.get("affected_files", ())),
            evidence_refs=tuple(str(v) for v in data.get("evidence_refs", ())),
            created_at=data.get("created_at") and str(data.get("created_at")),
            updated_at=data.get("updated_at") and str(data.get("updated_at")),
            assigned_repair_task_id=_optional_str(data, "assigned_repair_task_id"),
            external_tracker_ref=_optional_str(data, "external_tracker_ref"),
            waiver=data.get("waiver") if isinstance(data.get("waiver"), dict) else None,
            duplicate_of=data.get("duplicate_of") and str(data.get("duplicate_of")),
            history=tuple(LifecycleEvent.from_json(e) for e in data.get("history", ())),
        )


@dataclass(frozen=True)
class MissionPlan:
    """Approved or draft plan for one mission before workers run."""

    mission_id: str
    title: str
    goal: str
    source: str
    status: str = "draft"
    milestone_ids: tuple[str, ...] = ()
    feature_task_ids: tuple[str, ...] = ()
    validation_assertion_ids: tuple[str, ...] = ()
    assumptions: tuple[str, ...] = ()
    open_questions: tuple[str, ...] = ()
    created_at: str | None = None
    approved: bool = False

    def to_json(self) -> dict[str, object]:
        return {
            "mission_id": self.mission_id,
            "title": self.title,
            "goal": self.goal,
            "source": self.source,
            "status": self.status,
            "milestone_ids": list(self.milestone_ids),
            "feature_task_ids": list(self.feature_task_ids),
            "validation_assertion_ids": list(self.validation_assertion_ids),
            "assumptions": list(self.assumptions),
            "open_questions": list(self.open_questions),
            "created_at": self.created_at,
            "approved": self.approved,
        }

    @classmethod
    def from_json(cls, data: dict[str, object]) -> "MissionPlan":
        return cls(
            mission_id=_required_str(data, "mission_id"),
            title=_required_str(data, "title"),
            goal=str(data.get("goal", "")),
            source=str(data.get("source", "")),
            status=str(data.get("status", "draft")),
            milestone_ids=tuple(str(v) for v in data.get("milestone_ids", ())),
            feature_task_ids=tuple(str(v) for v in data.get("feature_task_ids", ())),
            validation_assertion_ids=tuple(str(v) for v in data.get("validation_assertion_ids", ())),
            assumptions=tuple(str(v) for v in data.get("assumptions", ())),
            open_questions=tuple(str(v) for v in data.get("open_questions", ())),
            created_at=data.get("created_at") and str(data.get("created_at")),
            approved=_bool_value(data, "approved", False),
        )


@dataclass(frozen=True)
class MissionMilestone:
    """Planner-authored milestone grouping for feature tasks."""

    milestone_id: str
    title: str
    objective: str
    feature_task_ids: tuple[str, ...] = ()
    validation_assertion_ids: tuple[str, ...] = ()
    status: MissionItemStatus = "planned"

    def to_json(self) -> dict[str, object]:
        return {
            "milestone_id": self.milestone_id,
            "title": self.title,
            "objective": self.objective,
            "feature_task_ids": list(self.feature_task_ids),
            "validation_assertion_ids": list(self.validation_assertion_ids),
            "status": self.status,
        }

    @classmethod
    def from_json(cls, data: dict[str, object]) -> "MissionMilestone":
        return cls(
            milestone_id=_required_str(data, "milestone_id"),
            title=_required_str(data, "title"),
            objective=str(data.get("objective", "")),
            feature_task_ids=tuple(str(v) for v in data.get("feature_task_ids", ())),
            validation_assertion_ids=tuple(str(v) for v in data.get("validation_assertion_ids", ())),
            status=_enum_value(data, "status", MISSION_ITEM_STATUSES, "planned"),  # type: ignore[arg-type]
        )


@dataclass(frozen=True)
class FeatureTask:
    """Planner-authored feature task ready to render as worker input."""

    feature_task_id: str
    milestone_id: str
    title: str
    objective: str
    scope: str
    non_goals: tuple[str, ...] = ()
    dependencies: tuple[str, ...] = ()
    validation_assertion_ids: tuple[str, ...] = ()
    source_refs: tuple[str, ...] = ()
    status: MissionItemStatus = "planned"

    def to_json(self) -> dict[str, object]:
        return {
            "feature_task_id": self.feature_task_id,
            "milestone_id": self.milestone_id,
            "title": self.title,
            "objective": self.objective,
            "scope": self.scope,
            "non_goals": list(self.non_goals),
            "dependencies": list(self.dependencies),
            "validation_assertion_ids": list(self.validation_assertion_ids),
            "source_refs": list(self.source_refs),
            "status": self.status,
        }

    @classmethod
    def from_json(cls, data: dict[str, object]) -> "FeatureTask":
        return cls(
            feature_task_id=_required_str(data, "feature_task_id"),
            milestone_id=_required_str(data, "milestone_id"),
            title=_required_str(data, "title"),
            objective=str(data.get("objective", "")),
            scope=str(data.get("scope", "")),
            non_goals=tuple(str(v) for v in data.get("non_goals", ())),
            dependencies=tuple(str(v) for v in data.get("dependencies", ())),
            validation_assertion_ids=tuple(str(v) for v in data.get("validation_assertion_ids", ())),
            source_refs=tuple(str(v) for v in data.get("source_refs", ())),
            status=_enum_value(data, "status", MISSION_ITEM_STATUSES, "planned"),  # type: ignore[arg-type]
        )


@dataclass(frozen=True)
class MissionApproval:
    """Auditable approval gate for a mission plan."""

    approved_by: str
    approved_at: str
    notes: str = ""
    approval_ref: str | None = None

    def to_json(self) -> dict[str, object]:
        return {
            "approved_by": self.approved_by,
            "approved_at": self.approved_at,
            "notes": self.notes,
            "approval_ref": self.approval_ref,
        }

    @classmethod
    def from_json(cls, data: dict[str, object]) -> "MissionApproval":
        return cls(
            approved_by=_required_str(data, "approved_by"),
            approved_at=_required_str(data, "approved_at"),
            notes=str(data.get("notes", "")),
            approval_ref=data.get("approval_ref") and str(data.get("approval_ref")),
        )


@dataclass(frozen=True)
class NormalizedIssue:
    """Tracker-neutral issue representation used by the scheduler."""

    source: IssueSource
    external_id: str
    title: str
    body: str
    url: str | None = None
    state: str | None = None
    labels: tuple[str, ...] = ()
    priority: int | None = None
    repo: str | None = None
    attachments: tuple[str, ...] = ()
    acceptance_criteria: tuple[str, ...] = ()
    validation_contract: tuple[ValidationAssertion, ...] = ()

    def to_json(self) -> dict[str, object]:
        return {
            "source": self.source,
            "external_id": self.external_id,
            "title": self.title,
            "url": self.url,
            "state": self.state,
            "labels": list(self.labels),
            "priority": self.priority,
            "repo": self.repo,
            "validation_contract": [a.to_json() for a in self.validation_contract],
        }
