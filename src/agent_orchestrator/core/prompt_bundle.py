"""Versioned prompt bundle loading and provenance rendering."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

DEFAULT_LINE_BUDGET_TARGET = 700

ROLE_MAPPINGS: dict[str, str] = {
    "orchestrator": "orchestrator.md",
    "decomposition": "decomposition.md",
    "validation_contract": "validation-contract.md",
    "worker": "worker-procedure.md",
    "handoff": "handoff-procedure.md",
    "validator": "validator-scrutiny.md",
    "validator_behavior": "validator-behavior.md",
    "repair": "repair-strategy.md",
    "escalation": "escalation-policy.md",
    "mission_control_summary": "mission-control-summary.md",
}


class PromptBundleError(ValueError):
    """Raised when a prompt bundle is missing or incomplete."""


@dataclass(frozen=True)
class PromptBundleConfig:
    """Config location and declared identity for a prompt bundle."""

    path: Path | None = None
    id: str = "mission"
    version: str = "0"
    line_budget_target: int = DEFAULT_LINE_BUDGET_TARGET

    def to_json(self) -> dict[str, object]:
        return {
            "path": str(self.path) if self.path else None,
            "id": self.id,
            "version": self.version,
            "line_budget_target": self.line_budget_target,
        }


@dataclass(frozen=True)
class PromptBundle:
    """Loaded prompt bundle metadata suitable for deterministic provenance."""

    path: Path
    id: str
    version: str
    line_budget_target: int = DEFAULT_LINE_BUDGET_TARGET
    checksums: dict[str, str] = field(default_factory=dict)
    strategy_line_counts: dict[str, int] = field(default_factory=dict)
    role_mappings: dict[str, str] = field(default_factory=dict)

    @property
    def line_count(self) -> int:
        return sum(self.strategy_line_counts.values())

    @property
    def line_budget_exceeded(self) -> bool:
        return self.line_count > self.line_budget_target

    def to_provenance_json(self) -> dict[str, object]:
        return {
            "id": self.id,
            "version": self.version,
            "path": str(self.path),
            "line_count": self.line_count,
            "line_budget_target": self.line_budget_target,
            "line_budget_exceeded": self.line_budget_exceeded,
            "checksums": dict(sorted(self.checksums.items())),
            "strategy_line_counts": dict(sorted(self.strategy_line_counts.items())),
            "role_mappings": dict(sorted(self.role_mappings.items())),
        }


def load_prompt_bundle(
    path: Path,
    *,
    bundle_id: str = "mission",
    version: str = "0",
    line_budget_target: int = DEFAULT_LINE_BUDGET_TARGET,
) -> PromptBundle:
    """Load prompt bundle metadata from a directory of Markdown files."""

    root = path.resolve()
    if not root.exists():
        raise PromptBundleError(f"prompt bundle path does not exist: {root}")
    if not root.is_dir():
        raise PromptBundleError(f"prompt bundle path is not a directory: {root}")
    missing = sorted(file_name for file_name in ROLE_MAPPINGS.values() if not (root / file_name).is_file())
    if missing:
        raise PromptBundleError(f"prompt bundle missing required files: {', '.join(missing)}")
    checksums: dict[str, str] = {}
    line_counts: dict[str, int] = {}
    for markdown_file in sorted(root.glob("*.md"), key=lambda p: p.name):
        text = markdown_file.read_text()
        checksums[markdown_file.name] = "sha256:" + hashlib.sha256(text.encode()).hexdigest()
        if markdown_file.name in ROLE_MAPPINGS.values():
            line_counts[markdown_file.name] = _count_strategy_lines(text)
    return PromptBundle(
        path=root,
        id=bundle_id,
        version=version,
        line_budget_target=line_budget_target,
        checksums=checksums,
        strategy_line_counts=line_counts,
        role_mappings={role: file_name for role, file_name in ROLE_MAPPINGS.items() if (root / file_name).exists()},
    )


def load_prompt_provenance(config: PromptBundleConfig | None) -> dict[str, object] | None:
    """Load provenance from config, returning None when no bundle path is configured."""

    if config is None or config.path is None:
        return None
    return load_prompt_bundle(
        config.path,
        bundle_id=config.id,
        version=config.version,
        line_budget_target=config.line_budget_target,
    ).to_provenance_json()


def render_prompt_provenance(
    provenance: dict[str, Any] | None,
    *,
    include_checksums: bool = False,
    role: str | None = None,
    agent: str | None = None,
    provider: str | None = None,
    model: str | None = None,
    source_refs: tuple[str, ...] | list[str] = (),
) -> str:
    """Render a compact Markdown provenance block for prompts/evidence."""

    if not provenance:
        return ""
    bundle_id = provenance.get("id", "unknown")
    version = provenance.get("version", "unknown")
    line_count = provenance.get("line_count", "?")
    budget = provenance.get("line_budget_target", "?")
    exceeded = provenance.get("line_budget_exceeded", False)
    lines = [
        "## Prompt provenance",
        "",
        f"- Bundle: `{bundle_id}` version `{version}`",
        f"- Strategy lines: `{line_count}/{budget}` (exceeded: `{exceeded}`)",
    ]
    if role:
        lines.append(f"- Role: `{role}`")
    if agent:
        lines.append(f"- Agent: `{agent}`")
    if provider or model:
        lines.append(f"- Model: provider `{provider or 'unknown'}`, model `{model or 'unknown'}`")
    if source_refs:
        lines.append("- Source refs: " + ", ".join(f"`{ref}`" for ref in source_refs))
    role_mappings = provenance.get("role_mappings")
    if isinstance(role_mappings, dict) and role_mappings:
        rendered = ", ".join(f"{role} -> {file_name}" for role, file_name in sorted(role_mappings.items()))
        lines.append(f"- Role mappings: {rendered}")
    if include_checksums:
        checksums = provenance.get("checksums")
        if isinstance(checksums, dict) and checksums:
            lines.append("- Checksums:")
            lines.extend(f"  - `{name}`: `{checksum}`" for name, checksum in sorted(checksums.items()))
    return "\n".join(lines) + "\n\n"


def prompt_provenance_json(provenance: dict[str, Any] | None) -> str:
    """Stable JSON string for storage/debugging."""

    return json.dumps(provenance or {}, sort_keys=True, separators=(",", ":"))


def _count_strategy_lines(text: str) -> int:
    count = 0
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("<!--") or line.startswith("//"):
            continue
        count += 1
    return count
