"""Mission workspace artifact writer."""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

from agent_orchestrator.core.models import (
    MissionApproval,
    MissionDiscussionPacket,
    MissionPlan,
    ValidationAssertion,
)
from agent_orchestrator.core.mission.state import (
    InvalidTransitionError as IllegalStateTransition,
    transition_milestone_state,
    transition_mission_state,
)
from agent_orchestrator.core.planning import PlannedMission, render_feature_task_markdown, render_plan_markdown

MISSIONS_SCHEMA_VERSION = "1"
_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")


class MissionArtifactError(ValueError):
    """Raised when a mission workspace cannot be created or written."""


def create_mission_workspace(root: Path, mission_id: str) -> Path:
    """Create and validate a mission directory.

    Raises MissionArtifactError for unsafe IDs or if mission.json already
    exists (indicating the mission was previously written).
    """
    _validate_mission_id(mission_id)
    mission_dir = root / mission_id
    if (mission_dir / "mission.json").exists():
        raise MissionArtifactError(f"mission already exists: {mission_dir}")
    mission_dir.mkdir(parents=True, exist_ok=True)
    return mission_dir


def write_mission_artifacts(
    root: Path,
    planned: PlannedMission,
    *,
    force: bool = False,
) -> Path:
    """Write all mission artifacts for a planned mission.

    Creates the mission directory (via create_mission_workspace) then writes
    mission.json, mission_state.json, milestones.json, feature-tasks.json,
    validation_contract.json, discovered-issues.json, plan.md, timeline.md,
    and feature-tasks/*.md.

    Pass ``force=True`` to overwrite an existing mission directory.
    """
    mission_id = planned.plan.mission_id
    _validate_mission_id(mission_id)
    mission_dir = root / mission_id

    if not force and (mission_dir / "mission.json").exists():
        raise MissionArtifactError(f"mission already exists: {mission_dir}  (use force=True to overwrite)")

    mission_dir.mkdir(parents=True, exist_ok=True)
    (mission_dir / "feature-tasks").mkdir(exist_ok=True)
    (mission_dir / "markdown" / "milestones").mkdir(parents=True, exist_ok=True)
    (mission_dir / "markdown" / "feature-tasks").mkdir(parents=True, exist_ok=True)
    (mission_dir / "markdown" / "validation-assertions").mkdir(parents=True, exist_ok=True)
    (mission_dir / "repair-tasks").mkdir(exist_ok=True)
    (mission_dir / "orchestrator-reviews").mkdir(exist_ok=True)
    (mission_dir / "discovered-issues").mkdir(exist_ok=True)

    _write_json(mission_dir / "mission.json", _mission_doc(planned))
    _write_json(mission_dir / "mission_state.json", _mission_state_doc(planned))
    _write_json(mission_dir / "milestones.json", _milestones_doc(planned))
    _write_json(mission_dir / "feature-tasks.json", _feature_tasks_doc(planned))
    _write_json(mission_dir / "validation_contract.json", _contract_doc(mission_id, planned.assertions))
    if planned.prompt_provenance:
        _write_json(mission_dir / "prompt_provenance.json", planned.prompt_provenance)
    _write_json(mission_dir / "discovered-issues.json", _discovered_issues_doc(mission_id))
    if planned.discussion:
        _write_json(mission_dir / "discussion.json", planned.discussion.to_json())
        _write_text(mission_dir / "discussion.md", render_discussion_markdown(planned.discussion))
    _write_text(mission_dir / "plan.md", render_plan_markdown(planned))
    _write_text(mission_dir / "timeline.md", _initial_timeline(planned.plan))
    _write_text(mission_dir / "discovered-issues.md", _empty_discovered_issues_markdown(planned.plan.mission_id))
    _write_markdown_tree(mission_dir, planned)

    milestone_titles = {m.milestone_id: m.title for m in planned.milestones}
    for task in planned.feature_tasks:
        filename = f"{task.feature_task_id}-{_slug(task.title)}.md"
        _write_text(
            mission_dir / "feature-tasks" / filename,
            render_feature_task_markdown(
                task,
                planned.assertions,
                mission_id=planned.plan.mission_id,
                mission_title=planned.plan.title,
                milestone_title=milestone_titles.get(task.milestone_id),
            ),
        )

    return mission_dir


def approve_mission_plan(
    root: Path,
    mission_id: str,
    *,
    approved_by: str,
    notes: str = "",
    approval_ref: str | None = None,
    allow_empty_contract: bool = False,
) -> MissionApproval:
    """Approve a mission plan and persist approval metadata.

    Returns the MissionApproval record written.
    """
    _validate_mission_id(mission_id)
    approval = MissionApproval(
        approved_by=approved_by,
        approved_at=_now_iso(),
        notes=notes,
        approval_ref=approval_ref,
    )
    record_approval(root / mission_id, approval, allow_empty_contract=allow_empty_contract)
    return approval


def record_approval(
    mission_dir: Path,
    approval: MissionApproval,
    *,
    allow_empty_contract: bool = False,
) -> None:
    """Write approval metadata into mission.json and append to timeline.md.

    Raises MissionArtifactError if required artifacts are missing or the
    validation contract is empty (unless allow_empty_contract is True).
    """
    _require_artifact(mission_dir, "mission.json")
    _require_artifact(mission_dir, "validation_contract.json")
    _require_artifact(mission_dir, "plan.md")
    _require_artifact(mission_dir, "timeline.md")

    if not allow_empty_contract:
        contract = json.loads((mission_dir / "validation_contract.json").read_text(encoding="utf-8"))
        if not contract.get("assertions"):
            raise MissionArtifactError(
                "validation contract has no assertions; pass allow_empty_contract=True to override"
            )

    mission_path = mission_dir / "mission.json"
    mission_data = json.loads(mission_path.read_text(encoding="utf-8"))
    mission_data["approved"] = True
    mission_data["status"] = "approved"
    mission_data["approval"] = approval.to_json()
    _write_json(mission_path, mission_data)

    state_path = mission_dir / "mission_state.json"
    if state_path.exists():
        state_data = json.loads(state_path.read_text(encoding="utf-8"))
        state_data["status"] = transition_mission_state(str(state_data.get("status", "planned")), "approve")
        _write_json(state_path, state_data)

    timeline = mission_dir / "timeline.md"
    entry = (
        f"- {approval.approved_at} `plan_approved` by `{approval.approved_by}`"
        f": {approval.notes or 'Plan approved.'}\n"
    )
    with timeline.open("a", encoding="utf-8") as fh:
        fh.write(entry)


def render_discussion_markdown(packet: MissionDiscussionPacket) -> str:
    """Render a discussion packet for human review in the mission workspace."""

    lines = [f"# Mission Discussion: {packet.mission_id}", "", "## Goal", "", packet.goal, ""]
    if packet.context_summary:
        lines.extend(["## Context Summary", "", packet.context_summary, ""])
    _append_md_list(lines, "Constraints", packet.constraints)
    _append_md_list(lines, "Non-goals", packet.non_goals)
    _append_md_list(lines, "Acceptance Criteria Candidates", packet.acceptance_criteria_candidates)
    _append_md_list(lines, "Open Questions", packet.open_questions)
    _append_md_list(lines, "Assumptions", packet.assumptions)
    if packet.publication_intent:
        lines.extend(["## Publication Intent", ""])
        lines.extend(f"- `{key}`: {value}" for key, value in sorted(packet.publication_intent.items()))
        lines.append("")
    if packet.provenance:
        lines.extend(["## Provenance", ""])
        lines.extend(f"- `{key}`: {value}" for key, value in sorted(packet.provenance.items()))
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _write_markdown_tree(mission_dir: Path, planned: PlannedMission) -> None:
    """Write linked human-facing mission documentation."""

    _write_text(mission_dir / "markdown" / "index.md", _markdown_index(planned))
    _write_text(mission_dir / "markdown" / "context.md", _markdown_context(planned))
    _write_text(mission_dir / "markdown" / "milestones" / "index.md", _milestones_index(planned))
    _write_text(mission_dir / "markdown" / "feature-tasks" / "index.md", _feature_tasks_index(planned))
    _write_text(
        mission_dir / "markdown" / "validation-assertions" / "index.md",
        _validation_assertions_index(planned),
    )

    for milestone in planned.milestones:
        _write_text(
            mission_dir / "markdown" / "milestones" / f"{milestone.milestone_id}.md",
            _milestone_markdown(planned, milestone),
        )
    for task in planned.feature_tasks:
        _write_text(
            mission_dir / "markdown" / "feature-tasks" / f"{task.feature_task_id}.md",
            _feature_task_reference_markdown(planned, task),
        )
    for assertion in planned.assertions:
        _write_text(
            mission_dir / "markdown" / "validation-assertions" / f"{assertion.id}.md",
            _validation_assertion_markdown(planned, assertion),
        )


def _markdown_index(planned: PlannedMission) -> str:
    lines = [
        f"# {planned.plan.title}",
        "",
        f"Mission ID: `{planned.plan.mission_id}`",
        f"Status: `{planned.plan.status}`",
        "",
        "## Context",
        "",
        "- [Mission context](context.md)",
        "- [Machine plan](../plan.md)",
        "- [Timeline](../timeline.md)",
        "- [Discovered issues](../discovered-issues.md)",
        "",
        "## Milestones",
        "",
    ]
    lines.extend(
        f"- [{milestone.milestone_id} - {milestone.title}](milestones/{milestone.milestone_id}.md)"
        for milestone in planned.milestones
    )
    lines.extend(["", "## Feature Tasks", ""])
    lines.extend(
        f"- [{task.feature_task_id} - {task.title}](feature-tasks/{task.feature_task_id}.md)"
        for task in planned.feature_tasks
    )
    lines.extend(["", "## Validation Assertions", ""])
    lines.extend(
        f"- [{assertion.id} - {_one_line(assertion.statement)}](validation-assertions/{assertion.id}.md)"
        for assertion in planned.assertions
    )
    return "\n".join(lines).rstrip() + "\n"


def _markdown_context(planned: PlannedMission) -> str:
    lines = [f"# Context - {planned.plan.title}", "", "[Mission index](index.md)", "", "## Goal", "", planned.plan.goal, ""]
    if planned.discussion:
        packet = planned.discussion
        if packet.context_summary:
            lines.extend(["## Context Summary", "", packet.context_summary, ""])
        _append_md_list(lines, "Constraints", packet.constraints)
        _append_md_list(lines, "Non-goals", packet.non_goals)
        _append_md_list(lines, "Assumptions", packet.assumptions)
        _append_md_list(lines, "Open Questions", packet.open_questions)
    elif planned.plan.assumptions:
        _append_md_list(lines, "Assumptions", planned.plan.assumptions)
    return "\n".join(lines).rstrip() + "\n"


def _milestones_index(planned: PlannedMission) -> str:
    lines = ["# Milestones", "", "[Mission index](../index.md)", ""]
    for milestone in planned.milestones:
        lines.extend(
            [
                f"## [{milestone.milestone_id} - {milestone.title}]({milestone.milestone_id}.md)",
                "",
                milestone.objective,
                "",
                "Feature tasks: "
                + ", ".join(
                    f"[{task_id}](../feature-tasks/{task_id}.md)" for task_id in milestone.feature_task_ids
                ),
                "",
            ]
        )
    return "\n".join(lines).rstrip() + "\n"


def _feature_tasks_index(planned: PlannedMission) -> str:
    lines = ["# Feature Tasks", "", "[Mission index](../index.md)", ""]
    for task in planned.feature_tasks:
        lines.extend(
            [
                f"## [{task.feature_task_id} - {task.title}]({task.feature_task_id}.md)",
                "",
                f"Milestone: [{task.milestone_id}](../milestones/{task.milestone_id}.md)",
                "",
                task.objective,
                "",
            ]
        )
    return "\n".join(lines).rstrip() + "\n"


def _validation_assertions_index(planned: PlannedMission) -> str:
    lines = ["# Validation Assertions", "", "[Mission index](../index.md)", ""]
    for assertion in planned.assertions:
        tasks = ", ".join(
            f"[{task_id}](../feature-tasks/{task_id}.md)"
            for task_id in assertion.applicable_feature_task_ids
        ) or "None"
        lines.extend(
            [
                f"## [{assertion.id}]({assertion.id}.md)",
                "",
                assertion.statement,
                "",
                f"Method: `{assertion.method}`",
                f"Feature tasks: {tasks}",
                "",
            ]
        )
    return "\n".join(lines).rstrip() + "\n"


def _milestone_markdown(planned: PlannedMission, milestone) -> str:
    tasks = [task for task in planned.feature_tasks if task.feature_task_id in set(milestone.feature_task_ids)]
    assertions = [a for a in planned.assertions if a.id in set(milestone.validation_assertion_ids)]
    lines = [
        f"# {milestone.milestone_id} - {milestone.title}",
        "",
        "[Mission index](../index.md) | [All milestones](index.md)",
        "",
        "## Objective",
        "",
        milestone.objective,
        "",
        "## Feature Tasks",
        "",
    ]
    lines.extend(f"- [{task.feature_task_id} - {task.title}](../feature-tasks/{task.feature_task_id}.md)" for task in tasks)
    lines.extend(["", "## Validation Assertions", ""])
    lines.extend(
        f"- [{assertion.id}](../validation-assertions/{assertion.id}.md): {assertion.statement}"
        for assertion in assertions
    )
    return "\n".join(lines).rstrip() + "\n"


def _feature_task_reference_markdown(planned: PlannedMission, task) -> str:
    assertions = [a for a in planned.assertions if a.id in set(task.validation_assertion_ids)]
    worker_packet = f"../../feature-tasks/{task.feature_task_id}-{_slug(task.title)}.md"
    lines = [
        f"# {task.feature_task_id} - {task.title}",
        "",
        "[Mission index](../index.md) | [All feature tasks](index.md)",
        "",
        f"Milestone: [{task.milestone_id}](../milestones/{task.milestone_id}.md)",
        f"Worker packet: [{task.feature_task_id}]({worker_packet})",
        "",
        "## Goal",
        "",
        task.objective,
        "",
        "## Scope",
        "",
        task.scope,
        "",
        "## Dependencies",
        "",
    ]
    lines.extend(f"- [{item}]({item}.md)" for item in task.dependencies)
    if not task.dependencies:
        lines.append("- None")
    lines.extend(["", "## Validation Assertions", ""])
    if assertions:
        for assertion in assertions:
            requirement = "required" if assertion.required else "optional"
            lines.append(
                f"- [{assertion.id}](../validation-assertions/{assertion.id}.md) "
                f"({requirement}, {assertion.method}): {assertion.statement}"
            )
            if assertion.evidence:
                lines.append(f"  Evidence expected: {', '.join(assertion.evidence)}")
    else:
        lines.append("- No linked validation assertions recorded.")
    lines.extend(["", "## Implementation Guidance", ""])
    lines.extend(
        [
            (
                f"- Deliver the smallest coherent product slice that makes "
                f"`{task.feature_task_id}` satisfy its linked validation assertions."
            ),
            "- Keep changes scoped to this feature task unless a dependency is required.",
            "- Record validation commands, artifacts, risks, blockers, and follow-ups in the handoff.",
        ]
    )
    lines.extend(["", "## Required Evidence", ""])
    if assertions:
        for assertion in assertions:
            lines.append(f"- `{assertion.id}`: {assertion.statement}")
            if assertion.evidence:
                lines.extend(f"  - {item}" for item in assertion.evidence)
            else:
                lines.append("  - Handoff evidence showing pass/fail/unknown status.")
    else:
        lines.append("- Handoff must explain why no linked assertion was available.")
    return "\n".join(lines).rstrip() + "\n"


def _validation_assertion_markdown(planned: PlannedMission, assertion: ValidationAssertion) -> str:
    del planned
    lines = [
        f"# {assertion.id}",
        "",
        "[Mission index](../index.md) | [All validation assertions](index.md)",
        "",
        "## Statement",
        "",
        assertion.statement,
        "",
        "## Method",
        "",
        f"`{assertion.method}`",
        "",
        "## Required Evidence",
        "",
    ]
    lines.extend(f"- {item}" for item in assertion.evidence)
    lines.extend(["", "## Feature Tasks", ""])
    lines.extend(
        f"- [{task_id}](../feature-tasks/{task_id}.md)"
        for task_id in assertion.applicable_feature_task_ids
    )
    return "\n".join(lines).rstrip() + "\n"


def _empty_discovered_issues_markdown(mission_id: str) -> str:
    return f"# Discovered Issues\n\nMission: `{mission_id}`\n\nNo discovered issues recorded yet.\n"


def _append_md_list(lines: list[str], title: str, items: tuple[str, ...]) -> None:
    if not items:
        return
    lines.extend([f"## {title}", ""])
    lines.extend(f"- {item}" for item in items)
    lines.append("")


def _validate_mission_id(mission_id: str) -> None:
    if not mission_id or not _SAFE_ID_RE.match(mission_id) or mission_id in {".", ".."}:
        raise MissionArtifactError(f"mission_id is not a safe path segment: {mission_id!r}")


def _require_artifact(mission_dir: Path, filename: str) -> None:
    if not (mission_dir / filename).exists():
        raise MissionArtifactError(f"required artifact missing: {mission_dir / filename}")


def _mission_doc(planned: PlannedMission) -> dict[str, object]:
    doc: dict[str, object] = {
        "schema_version": MISSIONS_SCHEMA_VERSION,
        **planned.plan.to_json(),
        "milestones": [m.to_json() for m in planned.milestones],
        "feature_tasks": [t.to_json() for t in planned.feature_tasks],
    }
    if planned.prompt_provenance:
        doc["prompt_provenance"] = planned.prompt_provenance
    if not doc.get("created_at"):
        doc["created_at"] = _now_iso()
    return doc


def _milestones_doc(planned: PlannedMission) -> dict[str, object]:
    return {
        "schema_version": MISSIONS_SCHEMA_VERSION,
        "mission_id": planned.plan.mission_id,
        "milestones": [m.to_json() for m in planned.milestones],
    }


def _feature_tasks_doc(planned: PlannedMission) -> dict[str, object]:
    return {
        "schema_version": MISSIONS_SCHEMA_VERSION,
        "mission_id": planned.plan.mission_id,
        "feature_tasks": [t.to_json() for t in planned.feature_tasks],
    }


def _discovered_issues_doc(mission_id: str) -> dict[str, object]:
    return {
        "schema_version": MISSIONS_SCHEMA_VERSION,
        "mission_id": mission_id,
        "issues": [],
    }


def _mission_state_doc(planned: PlannedMission) -> dict[str, object]:
    return {
        "schema_version": MISSIONS_SCHEMA_VERSION,
        "mission_id": planned.plan.mission_id,
        "status": "planned",
        "milestone_ids": list(planned.plan.milestone_ids),
        "feature_task_ids": list(planned.plan.feature_task_ids),
    }


def _contract_doc(mission_id: str, assertions: tuple[ValidationAssertion, ...]) -> dict[str, object]:
    return {
        "schema_version": MISSIONS_SCHEMA_VERSION,
        "mission_id": mission_id,
        "assertions": [a.to_json() for a in assertions],
    }


def _initial_timeline(plan: MissionPlan) -> str:
    ts = plan.created_at or _now_iso()
    return f"- {ts} `plan_created` by `planner`: Mission plan created for `{plan.mission_id}`.\n"


def _write_json(path: Path, data: dict[str, object]) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _slug(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:48] or "task"


def _one_line(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()
