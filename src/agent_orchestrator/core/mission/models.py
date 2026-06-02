"""Mission-domain model re-exports.

The canonical dataclasses still live in ``agent_orchestrator.core.models`` for
backward compatibility with existing callers. New mission code should import
these through this domain namespace.
"""

from agent_orchestrator.core.models import (
    DiscoveredIssue,
    DiscoveredIssueStatus,
    FeatureTaskRecord,
    IssueCategory,
    IssueSeverity,
    LifecycleEvent,
    MilestoneRecord,
    MissionDiscussionPacket,
    MissionItemStatus,
    MissionTrackerMirror,
    RepairTaskRecord,
    SourceType,
    ValidationAssertion,
)
from agent_orchestrator.core.run.models import RunRole

__all__ = [
    "DiscoveredIssue",
    "DiscoveredIssueStatus",
    "FeatureTaskRecord",
    "IssueCategory",
    "IssueSeverity",
    "LifecycleEvent",
    "MilestoneRecord",
    "MissionDiscussionPacket",
    "MissionItemStatus",
    "MissionTrackerMirror",
    "RepairTaskRecord",
    "RunRole",
    "SourceType",
    "ValidationAssertion",
]
