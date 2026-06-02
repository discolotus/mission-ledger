"""Publisher protocol for artifact delivery."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from agent_orchestrator.core.models import ArtifactDelivery, BehaviorArtifactManifest


@runtime_checkable
class ArtifactPublisher(Protocol):
    """Deliver behavior artifacts to a user-facing surface."""

    name: str

    def deliver(self, manifest: BehaviorArtifactManifest) -> list[ArtifactDelivery]:
        """Deliver artifacts in manifest; return one delivery record per artifact."""
        ...

    @property
    def required(self) -> bool:
        """Whether failures from this target should block done transitions."""
        ...
