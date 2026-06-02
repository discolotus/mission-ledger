"""Telegram artifact publisher boundary.

The default publisher has no transport, so it never sends to external services during
local tests or dry local operation. Production integrations can inject a transport
that implements ``send_media``.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Protocol

from agent_orchestrator.core.models import ArtifactDelivery, ArtifactDeliveryTarget, BehaviorArtifact


class TelegramTransport(Protocol):
    def send_media(self, target: str, path: Path, caption: str) -> str:
        """Send media/file to target and return a URL or transport message id."""
        ...


class TelegramArtifactPublisher:
    """Deliver behavior artifacts through an injected Telegram transport."""

    native_media = {"image", "video", "archive", "text", "json"}

    def __init__(self, transport: TelegramTransport | None = None) -> None:
        self.transport = transport

    def deliver_artifact(self, artifact: BehaviorArtifact, target: ArtifactDeliveryTarget) -> ArtifactDelivery:
        if artifact.media_type not in self.native_media:
            return _record(target.name, "skipped", error=f"unsupported media_type={artifact.media_type}")
        if artifact.canonical_path is None:
            return _record(target.name, "skipped", error="artifact has no canonical_path")
        if self.transport is None:
            return _record(target.name, "failed", error="telegram transport is not configured")
        path = Path(artifact.canonical_path)
        caption = _caption(artifact)
        try:
            url = self.transport.send_media(target.name, path, caption)
        except Exception as exc:
            return _record(target.name, "failed", error=str(exc))
        return _record(target.name, "uploaded", url=url, adapter_id=url)


def _caption(artifact: BehaviorArtifact) -> str:
    label = artifact.label or artifact.artifact_id
    checksum = (artifact.sha256 or "")[:12]
    parts = [f"{artifact.kind}: {label}", f"artifact_id={artifact.artifact_id}"]
    if checksum:
        parts.append(f"sha256={checksum}")
    return " | ".join(parts)


def _record(target: str, status: str, *, url: str | None = None, adapter_id: str | None = None, error: str | None = None) -> ArtifactDelivery:
    return ArtifactDelivery(
        target=target,
        status=status,  # type: ignore[arg-type]
        url=url,
        adapter_id=adapter_id,
        error=error,
        delivered_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    )
