"""Behavior artifact delivery orchestration."""

from __future__ import annotations

import fnmatch
import json
import os
import time
from dataclasses import replace
from pathlib import Path
from typing import Protocol

from agent_orchestrator.core.models import (
    ArtifactDelivery,
    ArtifactDeliveryTarget,
    BehaviorArtifact,
    BehaviorArtifactManifest,
)
from agent_orchestrator.publishers.fake import FakePublisher


class ArtifactTargetPublisher(Protocol):
    """Adapter capable of delivering one artifact to one configured target."""

    def deliver_artifact(self, artifact: BehaviorArtifact, target: ArtifactDeliveryTarget) -> ArtifactDelivery:
        ...


def deliver_artifacts(
    manifest: BehaviorArtifactManifest,
    targets: tuple[ArtifactDeliveryTarget, ...],
    publishers: dict[str, ArtifactTargetPublisher] | None = None,
    *,
    manifest_path: Path | None = None,
) -> tuple[BehaviorArtifactManifest, tuple[ArtifactDelivery, ...], bool]:
    """Deliver manifest artifacts to targets and return updated manifest, records, required failure flag."""
    publishers = publishers or default_publishers()
    updated_artifacts: list[BehaviorArtifact] = []
    all_records: list[ArtifactDelivery] = []
    required_failed = False
    for artifact in manifest.artifacts:
        records = list(artifact.delivery)
        for target in targets:
            record = _preflight_record(artifact, target, manifest_path)
            if record is None:
                publisher = publishers.get(target.type)
                if publisher is None:
                    record = _record(target.name, "failed", error=f"no publisher registered for type={target.type}")
                else:
                    try:
                        record = publisher.deliver_artifact(artifact, target)
                    except Exception as exc:  # pragma: no cover - defensive boundary
                        record = _record(target.name, "failed", error=str(exc))
            records = [r for r in records if r.target != target.name]
            records.append(record)
            all_records.append(record)
            if target.required and record.status not in ("uploaded", "linked"):
                required_failed = True
        updated_artifacts.append(replace(artifact, delivery=tuple(records)))
    updated = replace(manifest, artifacts=tuple(updated_artifacts))
    if manifest_path is not None:
        write_manifest_atomic(manifest_path, updated)
    return updated, tuple(all_records), required_failed


def default_publishers() -> dict[str, ArtifactTargetPublisher]:
    from agent_orchestrator.publishers.telegram import TelegramArtifactPublisher

    return {
        "fake": _ManifestPublisherAdapter(FakePublisher()),
        "telegram": TelegramArtifactPublisher(),
    }


class _ManifestPublisherAdapter:
    def __init__(self, publisher: object) -> None:
        self.publisher = publisher

    def deliver_artifact(self, artifact: BehaviorArtifact, target: ArtifactDeliveryTarget) -> ArtifactDelivery:
        manifest = BehaviorArtifactManifest(schema_version="1", run_id=artifact.run_id, artifacts=(artifact,))
        records = self.publisher.deliver(manifest)  # type: ignore[attr-defined]
        record = records[0] if records else _record(target.name, "failed", error="publisher returned no record")
        return replace(record, target=target.name)


def _preflight_record(
    artifact: BehaviorArtifact,
    target: ArtifactDeliveryTarget,
    manifest_path: Path | None,
) -> ArtifactDelivery | None:
    if artifact.capture_status != "captured":
        return _record(target.name, "skipped", error=f"artifact not captured: {artifact.capture_status}")
    if artifact.redaction_status in ("skipped_sensitive", "failed"):
        return _record(target.name, "skipped", error=f"redaction_status={artifact.redaction_status}")
    if target.allowed_media_types and artifact.media_type not in target.allowed_media_types:
        return _record(target.name, "skipped", error=f"media_type {artifact.media_type} not allowed")
    if target.max_bytes is not None and artifact.size_bytes is not None and artifact.size_bytes > target.max_bytes:
        return _record(target.name, "skipped", error=f"artifact exceeds max_bytes={target.max_bytes}")
    if artifact.canonical_path is None:
        return _record(target.name, "skipped", error="artifact has no canonical_path")
    path = Path(artifact.canonical_path)
    if not path.exists():
        return _record(target.name, "skipped", error=f"artifact path missing: {path}")
    if any(fnmatch.fnmatch(path.name, glob) or fnmatch.fnmatch(str(path), glob) for glob in target.redact_globs):
        return _record(target.name, "skipped", error="artifact matched redact_globs")
    if manifest_path is not None and not _is_allowed_canonical_path(path, manifest_path):
        return _record(target.name, "failed", error="canonical_path is outside run behavior artifact directories")
    return None


def _is_allowed_canonical_path(path: Path, manifest_path: Path) -> bool:
    artifact_dir = manifest_path.resolve().parent / "artifacts"
    return _is_relative_to(path.resolve(), artifact_dir.resolve())


def _is_relative_to(path: Path, parent: Path) -> bool:
    try:
        path.relative_to(parent)
        return True
    except ValueError:
        return False


def _record(target: str, status: str, *, url: str | None = None, adapter_id: str | None = None, error: str | None = None) -> ArtifactDelivery:
    return ArtifactDelivery(
        target=target,
        status=status,  # type: ignore[arg-type]
        url=url,
        adapter_id=adapter_id,
        error=error,
        delivered_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    )


def load_manifest(path: Path) -> BehaviorArtifactManifest:
    from agent_orchestrator.core.models import BehaviorArtifact

    data = json.loads(path.read_text(encoding="utf-8"))
    artifacts = []
    for item in data.get("artifacts", []):
        deliveries = tuple(ArtifactDelivery(**delivery) for delivery in item.get("delivery", []))
        payload = dict(item)
        payload["delivery"] = deliveries
        artifacts.append(BehaviorArtifact(**payload))
    return BehaviorArtifactManifest(
        schema_version=str(data.get("schema_version", "1")),
        run_id=str(data.get("run_id", path.parent.parent.name)),
        artifacts=tuple(artifacts),
    )


def write_manifest_atomic(path: Path, manifest: BehaviorArtifactManifest) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(manifest.to_json(), indent=2), encoding="utf-8")
    os.replace(tmp, path)
