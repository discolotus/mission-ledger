"""Command-based behavior check runner."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from agent_orchestrator.core.artifact_capture import (
    build_behavior_artifact_manifest,
    capture_artifact,
)
from agent_orchestrator.core.models import (
    BehaviorArtifact,
    BehaviorCheck,
    BehaviorResult,
)
from agent_orchestrator.core.run.models import Artifact

_SLUG_RE = re.compile(r"[^a-z0-9]+")


def slugify_behavior_name(name: str) -> str:
    return _SLUG_RE.sub("-", name.lower()).strip("-") or "check"


def run_behavior_checks(
    checks: tuple[BehaviorCheck, ...],
    workspace: Path,
    run_dir: Path,
) -> tuple[tuple[BehaviorResult, ...], tuple[Artifact, ...], Path]:
    """Run all behavior checks and return (results, legacy_artifacts, manifest_path).

    Artifacts are captured into run_dir/behavior/artifacts/ with typed manifest.
    Legacy Artifact records are returned for backward compat with the evidence pipeline.
    The manifest is written to run_dir/behavior/behavior-artifacts.json.
    """
    results: list[BehaviorResult] = []
    legacy_artifacts: list[Artifact] = []
    behavior_artifacts: list[BehaviorArtifact] = []

    behavior_dir = run_dir / "behavior"
    artifacts_dir = behavior_dir / "artifacts"
    run_id = run_dir.name

    global_artifact_idx = 0

    for check in checks:
        slug = slugify_behavior_name(check.name)
        check_dir = behavior_dir / slug
        check_dir.mkdir(parents=True, exist_ok=True)
        log_path = check_dir / "command.log"

        timed_out = False
        exit_code: int | None = None

        with log_path.open("w") as log:
            log.write(f"$ {check.command}\n\n")
            try:
                completed = subprocess.run(
                    check.command,
                    shell=True,
                    cwd=workspace,
                    text=True,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    timeout=check.timeout_seconds,
                    check=False,
                )
                exit_code = completed.returncode
            except subprocess.TimeoutExpired as exc:
                timed_out = True
                exit_code = 124
                log.write(f"\nCOMMAND TIMED OUT after {check.timeout_seconds} seconds\n")
                if exc.stdout:
                    log.write(str(exc.stdout))
                if exc.stderr:
                    log.write(str(exc.stderr))

        legacy_artifacts.append(Artifact("log", f"Behavior log: {check.name}", log_path, mime_type="text/plain"))

        if timed_out:
            # Record all expected artifacts as missing when timed out
            for rel in check.expected_artifacts:
                artifact_id = f"{slug}-{global_artifact_idx}"
                global_artifact_idx += 1
                from pathlib import Path as _Path
                label = _Path(rel).name
                ba = _make_missing_artifact(artifact_id, run_id, slug, rel, label)
                behavior_artifacts.append(ba)

            results.append(
                BehaviorResult(
                    name=check.name,
                    status="timeout",
                    command=check.command,
                    exit_code=exit_code,
                    timed_out=True,
                    log_path=log_path,
                )
            )
            continue

        if exit_code != 0:
            missing = tuple(check.expected_artifacts)
            for rel in check.expected_artifacts:
                artifact_id = f"{slug}-{global_artifact_idx}"
                global_artifact_idx += 1
                from pathlib import Path as _Path
                label = _Path(rel).name
                ba = _make_missing_artifact(artifact_id, run_id, slug, rel, label)
                behavior_artifacts.append(ba)

            results.append(
                BehaviorResult(
                    name=check.name,
                    status="failed",
                    command=check.command,
                    exit_code=exit_code,
                    timed_out=False,
                    log_path=log_path,
                    missing_artifacts=missing,
                )
            )
            continue

        # Capture declared artifacts into behavior/artifacts/
        collected: list[Path] = []
        missing_artifact_rels: list[str] = []

        for rel in check.expected_artifacts:
            artifact_id = f"{slug}-{global_artifact_idx}"
            global_artifact_idx += 1
            from pathlib import Path as _Path
            label = _Path(rel).name

            ba = capture_artifact(
                artifact_id=artifact_id,
                run_id=run_id,
                check_id=slug,
                original_rel=rel,
                workspace=workspace,
                artifacts_dir=artifacts_dir,
                label=label,
            )
            behavior_artifacts.append(ba)

            if ba.capture_status == "captured" and ba.canonical_path:
                dest = Path(ba.canonical_path)
                collected.append(dest)
                legacy_artifacts.append(
                    Artifact(
                        _legacy_type_for_kind(ba.kind),
                        f"Behavior artifact: {check.name}/{label}",
                        dest,
                    )
                )
            else:
                missing_artifact_rels.append(rel)

        status = "failed" if missing_artifact_rels else "pass"
        results.append(
            BehaviorResult(
                name=check.name,
                status=status,  # type: ignore[arg-type]
                command=check.command,
                exit_code=exit_code,
                timed_out=False,
                log_path=log_path,
                artifacts=tuple(collected),
                missing_artifacts=tuple(missing_artifact_rels),
            )
        )

    # Write behavior-artifacts.json manifest
    manifest = build_behavior_artifact_manifest(run_id, behavior_artifacts)
    manifest_path = behavior_dir / "behavior-artifacts.json"
    behavior_dir.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest.to_json(), indent=2))

    return tuple(results), tuple(legacy_artifacts), manifest_path


def _make_missing_artifact(
    artifact_id: str,
    run_id: str,
    check_id: str,
    original_rel: str,
    label: str,
) -> BehaviorArtifact:
    from agent_orchestrator.core.models import BehaviorArtifact as _BA
    return _BA(
        artifact_id=artifact_id,
        run_id=run_id,
        behavior_check_id=check_id,
        kind="other",
        media_type="binary",
        mime_type=None,
        original_path=original_rel,
        canonical_path=None,
        capture_status="missing",
        label=label,
    )


def _legacy_type_for_kind(kind: str) -> str:
    mapping = {
        "screenshot": "screenshot",
        "video": "video",
        "trace": "trace",
        "log": "log",
        "json_report": "json",
        "other": "other",
    }
    return mapping.get(kind, "other")
