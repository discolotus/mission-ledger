"""Evidence packet generation."""

from __future__ import annotations

import json
from pathlib import Path

from agent_orchestrator.core.models import BehaviorArtifact, BehaviorArtifactManifest
from agent_orchestrator.core.prompt_bundle import render_prompt_provenance
from agent_orchestrator.core.run.models import Artifact, RunResult
from agent_orchestrator.core.run_store import write_artifact_manifest


def generate_evidence(result: RunResult) -> str:
    validation_lines = []
    for command, code in result.validation.items():
        verdict = "PASS" if code == 0 else f"FAIL ({code})"
        validation_lines.append(f"- `{command}`: {verdict}")
    changed_files = "\n".join(f"- `{path}`" for path in result.changed_files) or "- none"
    artifacts = "\n".join(_artifact_line(artifact) for artifact in result.artifacts) or "- none"
    validation_contract = _validation_contract_section(result)
    handoff = _handoff_section(result)
    validator_section = _validator_section(result)
    behavior_section = _behavior_section(result)
    tracker_section = _tracker_lifecycle_section(result)
    prompt_provenance = render_prompt_provenance(
        result.prompt_provenance,
        include_checksums=True,
        role=result.run_role,
        agent=result.agent,
        source_refs=(result.issue.source, *(result.issue.attachments or ())),
    )
    repair_note = f"\n**Repair attempt:** {result.repair_attempt}" if result.repair_attempt else ""
    retry_note = f"\n**Worker retries:** {result.worker_retry_count}" if result.worker_retry_count else ""
    return f"""# Evidence for {result.issue.external_id}

## Result

{result.status.upper()}{repair_note}{retry_note}

## Issue

- Source: `{result.issue.source}`
- Title: {result.issue.title}
- URL: {result.issue.url or 'n/a'}

## Agent

{result.agent}

## Harness policy

Profile: `{_policy_profile(result)}`

## Workspace

`{result.workspace}`

Branch: `{result.branch}`
Base SHA: `{result.base_sha}`
Head SHA: `{result.head_sha or 'n/a'}`

{prompt_provenance}## Agent command

```text
{' '.join(result.command)}
```

Exit code: `{result.agent_exit_code}`
Timed out: `{result.timed_out}`

## Changed files

{changed_files}

## Diff stat

```text
{result.diff_stat.strip() or 'no diff'}
```

## Validation

{chr(10).join(validation_lines) if validation_lines else '- not run'}

## Behavior QA

{behavior_section}

## Validation contract

{validation_contract}

## Validator verdicts

{validator_section}

## Worker handoff

{handoff}

## Artifacts

{artifacts}

## Tracker lifecycle

{tracker_section}

## Notes

{result.notes}
"""


def _policy_profile(result: RunResult) -> str:
    if isinstance(result.effective_config, dict):
        return str(result.effective_config.get("policy_profile") or "standard")
    return "standard"


def _validation_contract_section(result: RunResult) -> str:
    if not result.issue.validation_contract:
        return "- none declared"
    return "\n".join(
        f"- `{assertion.id}` [{assertion.status}] {assertion.statement} "
        f"(method: {assertion.method}, required: {assertion.required})"
        for assertion in result.issue.validation_contract
    )


def _handoff_section(result: RunResult) -> str:
    if result.handoff is None:
        return "- not collected"
    status = "valid" if result.handoff.valid else "invalid/missing"
    lines = [
        f"- Present: `{result.handoff.present}`",
        f"- Status: `{status}`",
        f"- Path: `{result.handoff.path or 'n/a'}`",
    ]
    if result.handoff.errors:
        lines.append("- Errors:")
        lines.extend(f"  - {error}" for error in result.handoff.errors)
    if result.handoff.data is not None:
        lines.extend(
            [
                "",
                "## Handoff JSON",
                "",
                "```json",
                json.dumps(result.handoff.data, indent=2, sort_keys=True),
                "```",
            ]
        )
    return "\n".join(lines)


def _validator_section(result: RunResult) -> str:
    if result.validator_run is None:
        return "- not run"
    vr = result.validator_run
    lines = [
        f"- Status: `{vr.status}`",
        f"- Repair required: `{vr.repair_required}`",
    ]
    if vr.summary:
        lines.append(f"- Summary: {vr.summary}")
    if vr.errors:
        lines.append("- Errors:")
        lines.extend(f"  - {e}" for e in vr.errors)
    if vr.verdicts:
        lines.append("")
        lines.append("| Assertion | Status | Required | Reason |")
        lines.append("|-----------|--------|----------|--------|")
        for v in vr.verdicts:
            lines.append(f"| `{v.assertion_id}` | `{v.status}` | {v.required} | {v.reason or '-'} |")
    return "\n".join(lines)


def _behavior_section(result: RunResult) -> str:
    if not result.behavior_results:
        return "- not run"
    lines: list[str] = []

    # Load typed manifest if available for richer rendering
    manifest: BehaviorArtifactManifest | None = None
    if result.behavior_artifact_manifest_path and result.behavior_artifact_manifest_path.exists():
        try:
            manifest = _load_manifest(result.behavior_artifact_manifest_path)
        except Exception:
            pass

    for br in result.behavior_results:
        lines.append(f"### {br.name}")
        lines.append(f"- Status: `{br.status}`")
        lines.append(f"- Command: `{br.command}`")
        if br.exit_code is not None:
            lines.append(f"- Exit code: `{br.exit_code}`")
        lines.append(f"- Timed out: `{br.timed_out}`")
        if br.log_path:
            lines.append(f"- Log: `{br.log_path}`")

        if manifest:
            from agent_orchestrator.core.behavior import slugify_behavior_name
            check_id = slugify_behavior_name(br.name)
            check_artifacts = [a for a in manifest.artifacts if a.behavior_check_id == check_id]
            if check_artifacts:
                lines.append("- Artifacts:")
                for ba in check_artifacts:
                    lines.append(_behavior_artifact_line(ba))
        else:
            if br.artifacts:
                lines.append("- Artifacts:")
                lines.extend(f"  - `{p}`" for p in br.artifacts)
            if br.missing_artifacts:
                lines.append("- Missing artifacts:")
                lines.extend(f"  - `{m}`" for m in br.missing_artifacts)

        if br.notes:
            lines.append(f"- Notes: {br.notes}")
        lines.append("")

    if manifest:
        lines.append(f"*Full manifest: `{result.behavior_artifact_manifest_path}`*")

    return "\n".join(lines).rstrip()


def _behavior_artifact_line(ba: BehaviorArtifact) -> str:
    if ba.capture_status == "captured":
        size_str = f"{ba.size_bytes}B" if ba.size_bytes is not None else "?"
        sha_prefix = ba.sha256[:12] if ba.sha256 else "?"
        path_str = ba.canonical_path or "?"
        delivery_str = _delivery_summary(ba)
        return (
            f"  - [{ba.capture_status}] `{ba.label}` ({ba.kind}, {size_str}, sha256:{sha_prefix}…)"
            f" — `{path_str}`{delivery_str}"
        )
    else:
        return f"  - [{ba.capture_status}] `{ba.label or ba.original_path}` ({ba.kind})"


def _delivery_summary(ba: BehaviorArtifact) -> str:
    if not ba.delivery:
        return ""
    parts = []
    for d in ba.delivery:
        detail = f"{d.target}:{d.status}"
        if d.url:
            detail += f"<{d.url}>"
        if d.error:
            detail += f" error={d.error}"
        parts.append(detail)
    return " delivery=[" + ", ".join(parts) + "]"


def _tracker_lifecycle_section(result: RunResult) -> str:
    if not result.tracker_mutations:
        return "- not requested"
    lines = ["| Action | Status | URL | Message | Errors |", "|--------|--------|-----|---------|--------|"]
    for mutation in result.tracker_mutations:
        data = mutation.to_json() if hasattr(mutation, "to_json") else dict(mutation)  # type: ignore[arg-type]
        errors = data.get("errors") or []
        error_text = ", ".join(str(e) for e in errors) if isinstance(errors, list) else str(errors)
        lines.append(
            f"| `{data.get('action') or '-'}` | `{data.get('status')}` | "
            f"{data.get('external_url') or '-'} | {data.get('message') or '-'} | {error_text or '-'} |"
        )
    return "\n".join(lines)


def _load_manifest(path: Path) -> BehaviorArtifactManifest:
    from agent_orchestrator.core.models import ArtifactDelivery, BehaviorArtifact, BehaviorArtifactManifest
    data = json.loads(path.read_text())
    artifacts = tuple(
        BehaviorArtifact(
            artifact_id=a["artifact_id"],
            run_id=a["run_id"],
            kind=a["kind"],
            media_type=a["media_type"],
            capture_status=a["capture_status"],
            behavior_check_id=a.get("behavior_check_id"),
            mime_type=a.get("mime_type"),
            original_path=a.get("original_path"),
            canonical_path=a.get("canonical_path"),
            size_bytes=a.get("size_bytes"),
            sha256=a.get("sha256"),
            created_at=a.get("created_at"),
            label=a.get("label", ""),
            description=a.get("description", ""),
            preview_path=a.get("preview_path"),
            redaction_status=a.get("redaction_status", "not_required"),
            delivery=tuple(
                ArtifactDelivery(
                    target=d["target"],
                    status=d["status"],
                    url=d.get("url"),
                    adapter_id=d.get("adapter_id"),
                    error=d.get("error"),
                    delivered_at=d.get("delivered_at"),
                )
                for d in a.get("delivery", [])
            ),
        )
        for a in data["artifacts"]
    )
    return BehaviorArtifactManifest(
        schema_version=data["schema_version"],
        run_id=data["run_id"],
        artifacts=artifacts,
    )


def _artifact_line(artifact: Artifact) -> str:
    target = artifact.url or (str(artifact.path) if artifact.path else "n/a")
    return f"- {artifact.type}: {artifact.label} — {target}"


def write_evidence_packet(result: RunResult) -> tuple[Artifact, ...]:
    """Write evidence.md, run.json, artifact manifest, and return final artifact set."""

    result.run_dir.mkdir(parents=True, exist_ok=True)
    evidence_path = result.run_dir / "evidence.md"
    run_json_path = result.run_dir / "run.json"
    evidence_artifact = Artifact("evidence", "Evidence packet", evidence_path, mime_type="text/markdown")
    run_json_artifact = Artifact("json", "Run JSON", run_json_path, mime_type="application/json")
    artifacts = (*result.artifacts, evidence_artifact, run_json_artifact)
    patched = RunResult(**{**result.__dict__, "artifacts": artifacts})
    evidence_path.write_text(generate_evidence(patched))
    run_json_path.write_text(json.dumps(patched.to_json(), indent=2))
    manifest = write_artifact_manifest(result.run_dir, artifacts)
    return (*artifacts, Artifact("json", "Artifact manifest", manifest, mime_type="application/json"))
