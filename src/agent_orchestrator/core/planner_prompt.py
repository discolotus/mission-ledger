"""Prompt packet rendering for future agent mission planners."""

from __future__ import annotations

import json
from pathlib import Path


OUTPUT_SCHEMA = {
    "mission": {"mission_id": "string", "title": "string", "goal": "string"},
    "milestones": [{"milestone_id": "M001", "title": "string", "feature_task_ids": ["F001"]}],
    "feature_tasks": [{"feature_task_id": "F001", "title": "string", "scope": "string", "validation_assertion_ids": ["A001"]}],
    "validation_assertions": [{"id": "A001", "statement": "observable behavior string", "required": True, "method": "behavior"}],
    "markdown_summary": "string",
}


def render_planner_prompt(
    *,
    goal: str,
    repo_map: str = "",
    specs: dict[str, str] | None = None,
    debt_links: tuple[str, ...] = (),
) -> str:
    """Render the source/context/schema packet for an LLM planner role."""

    specs = specs or {}
    lines = [
        "# Mission Planner Prompt Packet",
        "",
        "You are the planner role. Produce a mission plan and validation contract only; do not implement code.",
        "Write artifacts only under `_missions/<mission_id>/` when a host command asks you to write.",
        "If the goal is ambiguous, mark the plan as needing clarification instead of inventing hidden approval.",
        "No worker execution may begin until an operator explicitly approves the mission plan.",
        "",
        "## Source goal",
        "",
        goal.strip(),
        "",
        "## Repository map",
        "",
        repo_map.strip() or "No repository map provided.",
        "",
        "## Relevant specs",
        "",
    ]
    if specs:
        for path, content in specs.items():
            lines.extend([f"### {path}", "", content.strip(), ""])
    else:
        lines.append("No specs provided.")
    lines.extend(["", "## Technical debt links", ""])
    lines.extend(f"- {link}" for link in (debt_links or ("None provided.",)))
    lines.extend(
        [
            "",
            "## Required JSON output schema",
            "",
            "```json",
            json.dumps(OUTPUT_SCHEMA, indent=2),
            "```",
            "",
            "## Guardrails",
            "",
            "- Do not edit source code or execute implementation tasks.",
            "- Feature tasks must be atomic: one task = one observable behavior a"
            " validator can confirm or reject on its own, completable by a single"
            " worker in a single isolated run.",
            "- Link at most three validation assertions to any feature task; split"
            " a task rather than bundle behaviors. If a task title needs an 'and',"
            " split it.",
            "- Order feature tasks so earlier slices land foundations for later"
            " ones; a task may assume previously landed work, never future work.",
            "- Distinguish requirements, assumptions, non-goals, and open questions.",
            "- Emit stable ids for missions, milestones, feature tasks, and assertions.",
            "- Assign validation assertions to feature tasks before any worker runs.",
            "- Require explicit approval for ambiguous or high-risk plans.",
        ]
    )
    return "\n".join(lines).rstrip() + "\n"


def read_specs(paths: tuple[Path, ...]) -> dict[str, str]:
    """Read spec files for prompt context."""

    return {str(path): path.read_text(encoding="utf-8") for path in paths}
