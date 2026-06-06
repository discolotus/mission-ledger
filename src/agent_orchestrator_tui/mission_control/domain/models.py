"""Mission Control domain read models."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from agent_orchestrator.core.mission.models import (
    DiscoveredIssue,
    FeatureTaskRecord,
    MilestoneRecord,
    ValidationAssertion,
)

MissionControlPage = Literal[
    "overview",
    "milestones",
    "tasks",
    "validation",
    "runs",
    "artifacts",
    "chat",
]
PAGES: tuple[MissionControlPage, ...] = (
    "overview",
    "milestones",
    "tasks",
    "validation",
    "runs",
    "artifacts",
    "chat",
)

ACTIVE_ISSUE_STATUSES = {"resolved", "waived", "deferred", "duplicate"}
ACTIVE_WORK_STATUSES = {"running", "validating", "repairing"}
DEFAULT_NEXT_ACTION = "Continue from the first non-passed feature or resolve blocking issues."
CHAT_LOG_FILENAME = "operator-chat.jsonl"
LOG_FILENAMES = ("agent.log", "validation.log", "validator-output.txt", "status.txt", "run.json")


@dataclass(frozen=True)
class StructuredRecord:
    """Inspectable structured or text record surfaced in Mission Control."""

    record_id: str
    title: str
    kind: str
    owner_type: str = "mission"
    owner_id: str = ""
    related_ids: tuple[str, ...] = ()
    path: str | None = None
    fields: tuple[tuple[str, str], ...] = ()
    content: str = ""


@dataclass(frozen=True)
class ChatMessage:
    """Operator/orchestrator conversation message persisted with the mission."""

    role: str
    content: str
    timestamp: str = ""
    kind: str = "message"


@dataclass(frozen=True)
class MissionControlSnapshot:
    """Fully loaded read model for the operator TUI."""

    mission_root: Path
    mission_id: str
    mission: dict[str, object]
    state: dict[str, object]
    milestones: tuple[MilestoneRecord, ...]
    feature_tasks: tuple[FeatureTaskRecord, ...]
    validation_assertions: tuple[ValidationAssertion, ...]
    discovered_issues: tuple[DiscoveredIssue, ...]
    runs: tuple[dict[str, object], ...] = ()
    run_logs: dict[str, dict[str, str]] | None = None
    behavior_artifacts: tuple[dict[str, object], ...] = ()
    artifact_files: tuple[dict[str, object], ...] = ()
    structured_records: tuple[StructuredRecord, ...] = ()
    chat_messages: tuple[ChatMessage, ...] = ()

    @property
    def combined_mission(self) -> dict[str, object]:
        return {**self.mission, **self.state}

    @property
    def title(self) -> str:
        combined = self.combined_mission
        return str(combined.get("title") or combined.get("goal") or self.mission_id)

    @property
    def status(self) -> str:
        return str(self.combined_mission.get("status", "planned"))

    @property
    def has_live_worker(self) -> bool:
        return any(str(run.get("status")) in ACTIVE_WORK_STATUSES for run in self.runs)

    @property
    def has_running_feature(self) -> bool:
        return any(task.status == "running" for task in self.feature_tasks)

    @property
    def display_status(self) -> str:
        if self.status == "running" and not self.has_live_worker and not self.has_running_feature:
            return "paused"
        return self.status

    @property
    def active_blockers(self) -> tuple[DiscoveredIssue, ...]:
        return tuple(
            issue
            for issue in self.discovered_issues
            if issue.blocking and issue.status not in ACTIVE_ISSUE_STATUSES
        )
