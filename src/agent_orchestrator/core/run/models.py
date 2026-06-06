"""Run-domain data models."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from agent_orchestrator.core.models import (
        ArtifactDelivery,
        ArtifactDeliveryTarget,
        BehaviorCheck,
        BehaviorResult,
        NormalizedIssue,
        ValidatorRun,
    )

DEFAULT_AGENT_MAX_TURNS = 30
MAX_WORKER_RETRY_ATTEMPTS = 3

RunStatus = Literal["pass", "failed", "timeout", "blocked"]
ArtifactType = Literal["evidence", "log", "diff", "screenshot", "video", "trace", "json", "other"]
RunRole = Literal[
    "worker",
    "scrutiny_validator",
    "behavior_validator",
    "repair_worker",
    "merge_queue",
    "operator",
]

RUN_ROLES = {
    "worker",
    "scrutiny_validator",
    "behavior_validator",
    "repair_worker",
    "merge_queue",
    "operator",
}


@dataclass(frozen=True)
class Handoff:
    """Structured worker-authored handoff collected after a run."""

    path: Path | None
    present: bool
    valid: bool
    data: dict[str, object] | None = None
    errors: tuple[str, ...] = ()

    def to_json(self) -> dict[str, object]:
        return {
            "path": str(self.path) if self.path else None,
            "present": self.present,
            "valid": self.valid,
            "data": self.data,
            "errors": list(self.errors),
        }


@dataclass(frozen=True)
class Artifact:
    """One file or URL produced by a run."""

    type: ArtifactType
    label: str
    path: Path | None = None
    url: str | None = None
    mime_type: str | None = None

    def to_json(self) -> dict[str, str | None]:
        return {
            "type": self.type,
            "label": self.label,
            "path": str(self.path) if self.path else None,
            "url": self.url,
            "mime_type": self.mime_type,
        }


@dataclass(frozen=True)
class WorkerAttempt:
    """Structured metadata for one bounded worker agent attempt."""

    attempt: int
    exit_code: int
    timed_out: bool
    retryable: bool
    retry_reason: str
    log_path: Path
    prompt_path: Path
    handoff_valid: bool | None = None

    def to_json(self) -> dict[str, object]:
        return {
            "attempt": self.attempt,
            "exit_code": self.exit_code,
            "timed_out": self.timed_out,
            "retryable": self.retryable,
            "retry_reason": self.retry_reason,
            "log_path": str(self.log_path),
            "prompt_path": str(self.prompt_path),
            "handoff_valid": self.handoff_valid,
        }


@dataclass(frozen=True)
class RunStarted:
    """Metadata available when a worker run starts, before final results exist."""

    issue: NormalizedIssue
    agent: str
    workspace: Path
    run_dir: Path
    branch: str
    base_sha: str
    command: tuple[str, ...]
    mission_id: str | None = None
    milestone_id: str | None = None
    feature_task_id: str | None = None
    run_role: RunRole | None = None


@dataclass(frozen=True)
class RunConfig:
    """Configuration for one isolated agent invocation."""

    issue: NormalizedIssue
    agent: str
    repo: Path
    workspace_root: Path
    task_file: Path | None = None
    max_seconds: float = 900
    agent_max_turns: int = DEFAULT_AGENT_MAX_TURNS
    validation_commands: tuple[str, ...] = ("git diff --check",)
    create_pr: bool = False
    merge: bool = False
    validator_agent: str | None = None
    validator_max_seconds: float = 300
    validator_max_turns: int = 4
    strict_validator: bool = False
    repair_on_validator_fail: bool = False
    behavior_checks: tuple[BehaviorCheck, ...] = ()
    config_path: Path | None = None
    effective_config: dict[str, object] | None = None
    security_policy_summary: dict[str, object] | None = None
    security_forbidden_paths: tuple[Path, ...] = ()
    security_allowed_workspace_roots: tuple[Path, ...] = ()
    agent_command_template: str | None = None
    validator_command_template: str | None = None
    repair_agent: str | None = None
    repair_command_template: str | None = None
    mission_id: str | None = None
    mission_title: str | None = None
    milestone_id: str | None = None
    milestone_title: str | None = None
    feature_task_id: str | None = None
    feature_task_title: str | None = None
    run_role: RunRole | None = None
    artifact_delivery_targets: tuple[ArtifactDeliveryTarget, ...] = ()
    prompt_provenance: dict[str, object] | None = None
    require_handoff: bool = False
    worker_retry_attempts: int = 0
    run_started_recorder: Callable[[RunStarted], None] | None = None


@dataclass(frozen=True)
class RunResult:
    """Review and scheduler relevant result for one run."""

    issue: NormalizedIssue
    agent: str
    status: RunStatus
    workspace: Path
    run_dir: Path
    branch: str
    base_sha: str
    head_sha: str | None
    command: tuple[str, ...]
    agent_exit_code: int
    timed_out: bool
    validation: dict[str, int]
    diff_stat: str
    changed_files: tuple[str, ...]
    artifacts: tuple[Artifact, ...] = field(default_factory=tuple)
    notes: str = ""
    handoff: Handoff | None = None
    validator_run: ValidatorRun | None = None
    repair_run_id: str | None = None
    repair_attempt: int = 0
    behavior_results: tuple[BehaviorResult, ...] = ()
    behavior_artifact_manifest_path: Path | None = None
    config_path: Path | None = None
    effective_config: dict[str, object] | None = None
    security_policy_summary: dict[str, object] | None = None
    tracker_mutations: tuple[object, ...] = ()
    mission_id: str | None = None
    mission_title: str | None = None
    milestone_id: str | None = None
    milestone_title: str | None = None
    feature_task_id: str | None = None
    feature_task_title: str | None = None
    run_role: RunRole | None = None
    artifact_delivery: tuple[ArtifactDelivery, ...] = ()
    prompt_provenance: dict[str, object] | None = None
    worker_retry_count: int = 0
    worker_attempts: tuple[WorkerAttempt, ...] = ()

    def to_json(self) -> dict[str, object]:
        return {
            "issue": self.issue.to_json(),
            "agent": self.agent,
            "status": self.status,
            "workspace": str(self.workspace),
            "run_dir": str(self.run_dir),
            "branch": self.branch,
            "base_sha": self.base_sha,
            "head_sha": self.head_sha,
            "command": list(self.command),
            "agent_exit_code": self.agent_exit_code,
            "timed_out": self.timed_out,
            "validation": self.validation,
            "diff_stat": self.diff_stat,
            "changed_files": list(self.changed_files),
            "artifacts": [artifact.to_json() for artifact in self.artifacts],
            "notes": self.notes,
            "handoff": self.handoff.to_json() if self.handoff else None,
            "validator_run": self.validator_run.to_json() if self.validator_run else None,
            "repair_run_id": self.repair_run_id,
            "repair_attempt": self.repair_attempt,
            "behavior_results": [br.to_json() for br in self.behavior_results],
            "behavior_artifact_manifest_path": (
                str(self.behavior_artifact_manifest_path)
                if self.behavior_artifact_manifest_path
                else None
            ),
            "config_path": str(self.config_path) if self.config_path else None,
            "effective_config": self.effective_config,
            "security_policy_summary": self.security_policy_summary,
            "tracker_mutations": [
                mutation.to_json() if hasattr(mutation, "to_json") else mutation
                for mutation in self.tracker_mutations
            ],
            "mission_id": self.mission_id,
            "mission_title": self.mission_title,
            "milestone_id": self.milestone_id,
            "milestone_title": self.milestone_title,
            "feature_task_id": self.feature_task_id,
            "feature_task_title": self.feature_task_title,
            "run_role": self.run_role,
            "artifact_delivery": [delivery.to_json() for delivery in self.artifact_delivery],
            "prompt_provenance": self.prompt_provenance,
            "worker_retry_count": self.worker_retry_count,
            "worker_attempts": [attempt.to_json() for attempt in self.worker_attempts],
        }
