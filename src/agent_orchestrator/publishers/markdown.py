"""Publisher contracts and markdown renderers."""

from __future__ import annotations

from agent_orchestrator.core.evidence import _load_manifest
from agent_orchestrator.core.models import BehaviorArtifact
from agent_orchestrator.core.run.models import RunResult


def evidence_comment(result: RunResult) -> str:
    """Render a tracker comment for Linear/GitHub."""

    validation = "\n".join(
        f"- `{command}`: {'PASS' if code == 0 else f'FAIL ({code})'}"
        for command, code in result.validation.items()
    ) or "- not run"
    changed = "\n".join(f"- `{path}`" for path in result.changed_files) or "- none"
    artifacts = "\n".join(_artifact_markdown(result, idx) for idx, _ in enumerate(result.artifacts)) or "- none"
    delivery = _artifact_delivery_markdown(result)
    return f"""## Agent run evidence: {result.status.upper()}

Issue: `{result.issue.external_id}`  
Agent: `{result.agent}`  
Branch: `{result.branch}`  
Workspace: `{result.workspace}`

### Changed files

{changed}

### Validation

{validation}

### Artifacts

{artifacts}

### Artifact delivery

{delivery}

### Notes

{result.notes}
"""


def _artifact_markdown(result: RunResult, idx: int) -> str:
    artifact = result.artifacts[idx]
    target = artifact.url or (str(artifact.path) if artifact.path else "")
    if not target:
        return f"- {artifact.type}: {artifact.label}"
    if artifact.type == "screenshot" and artifact.url:
        return f"- ![{artifact.label}]({artifact.url})"
    return f"- [{artifact.label}]({target}) ({artifact.type})"


def _artifact_delivery_markdown(result: RunResult) -> str:
    path = result.behavior_artifact_manifest_path
    if not path or not path.exists():
        return "- none"
    try:
        manifest = _load_manifest(path)
    except Exception:
        return f"- manifest unreadable: `{path}`"
    lines: list[str] = []
    for artifact in manifest.artifacts:
        lines.append(_behavior_artifact_delivery_line(artifact))
    return "\n".join(lines) if lines else "- none"


def _behavior_artifact_delivery_line(artifact: BehaviorArtifact) -> str:
    local = artifact.canonical_path or artifact.original_path or "n/a"
    if not artifact.delivery:
        return f"- `{artifact.label or artifact.artifact_id}`: local `{local}`; delivery `skipped`"
    parts = []
    for delivery in artifact.delivery:
        target = delivery.url or "n/a"
        text = f"{delivery.target} `{delivery.status}`"
        if delivery.url:
            text += f" ({target})"
        if delivery.error:
            text += f" — {delivery.error}"
        parts.append(text)
    return f"- `{artifact.label or artifact.artifact_id}`: local `{local}`; " + "; ".join(parts)
