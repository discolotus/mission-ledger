"""Tracker lifecycle interfaces and mutation result models."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, Protocol, runtime_checkable, Any

TrackerMutationStatus = Literal["skipped", "success", "failed", "blocked_by_policy"]
TRACKER_MUTATION_STATUSES = {"skipped", "success", "failed", "blocked_by_policy"}


@dataclass(frozen=True)
class TrackerMutationResult:
    """Auditable result for a host-owned tracker mutation."""

    status: TrackerMutationStatus
    action: str = ""
    external_url: str | None = None
    message: str = ""
    errors: tuple[str, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        if self.status not in TRACKER_MUTATION_STATUSES:
            raise ValueError(f"status must be one of {sorted(TRACKER_MUTATION_STATUSES)}")
        object.__setattr__(self, "errors", tuple(str(e) for e in self.errors))

    def to_json(self) -> dict[str, object]:
        return {
            "status": self.status,
            "action": self.action,
            "external_url": self.external_url,
            "message": self.message,
            "errors": list(self.errors),
        }

    @classmethod
    def from_json(cls, data: dict[str, object]) -> "TrackerMutationResult":
        return cls(
            status=str(data["status"]),  # type: ignore[arg-type]
            action=str(data.get("action", "")),
            external_url=data.get("external_url") and str(data.get("external_url")),
            message=str(data.get("message", "")),
            errors=tuple(str(e) for e in data.get("errors", ())),
        )


@runtime_checkable
class TrackerLifecycle(Protocol):
    """Common lifecycle surface for issue trackers."""

    def fetch(self, issue_id: str) -> Any:
        """Fetch and normalize a tracker issue."""
        ...

    def claim(self, issue_id: str, *, assignee: str | None = None) -> TrackerMutationResult:
        """Claim or assign an issue when configured policy permits."""
        ...

    def publish_evidence(self, issue_id: str, evidence: str, *, run_result: Any | None = None) -> TrackerMutationResult:
        """Publish a proof/evidence comment or equivalent tracker record."""
        ...

    def move_to_review(self, issue_id: str, *, run_result: Any | None = None) -> TrackerMutationResult:
        """Move a tracker item into a review state."""
        ...

    def close_done(self, issue_id: str, *, run_result: Any | None = None) -> TrackerMutationResult:
        """Close or mark a tracker item done."""
        ...
