"""Deterministic mission planning helpers."""

from __future__ import annotations

import re
from dataclasses import dataclass, replace

from agent_orchestrator.core.models import (
    FeatureTask,
    MissionDiscussionPacket,
    MissionMilestone,
    MissionPlan,
    ValidationAssertion,
)
from agent_orchestrator.core.prompt_bundle import render_prompt_provenance
from agent_orchestrator.core.validation_contracts import infer_validation_assumption


@dataclass(frozen=True)
class PlannedMission:
    """In-memory mission planning result before artifact persistence."""

    plan: MissionPlan
    milestones: tuple[MissionMilestone, ...]
    feature_tasks: tuple[FeatureTask, ...]
    assertions: tuple[ValidationAssertion, ...]
    discussion: MissionDiscussionPacket | None = None
    prompt_provenance: dict[str, object] | None = None


def build_deterministic_plan(
    goal: str,
    validation_contract: tuple[ValidationAssertion, ...] = (),
    *,
    mission_id: str = "draft-mission",
    source: str = "local-goal",
    discussion: MissionDiscussionPacket | None = None,
    prompt_provenance: dict[str, object] | None = None,
) -> PlannedMission:
    """Build a conservative plan from markdown headings/checklists without an LLM."""

    title = _first_heading(goal) or "Mission plan"
    assertions = validation_contract or tuple(_assertions_from_goal(goal))
    goal_non_goals = tuple(_non_goal_items(goal))
    sections = _sections(goal)
    if not sections:
        sections = [(title, _first_non_empty_line(goal) or goal.strip() or title)]

    feature_tasks = (
        _feature_tasks_from_discussion(discussion, assertions, source)
        if discussion
        else []
    )
    if not feature_tasks:
        for index, (section_title, body) in enumerate(sections, start=1):
            task_id = f"F{index:03d}"
            linked = _nearby_assertion_ids(section_title, body, assertions) or tuple(
                a.id for a in assertions
            )
            feature_tasks.append(
                FeatureTask(
                    feature_task_id=task_id,
                    milestone_id="M001",
                    title=_clean_title(section_title) or f"Feature task {index}",
                    objective=_objective_from_body(body) or _clean_title(section_title),
                    scope=body.strip() or _clean_title(section_title),
                    non_goals=goal_non_goals,
                    validation_assertion_ids=linked,
                    source_refs=(source,),
                )
            )
    feature_tasks = _cover_unassigned_assertions(feature_tasks, assertions)
    feature_tasks = _split_overloaded_tasks(feature_tasks, assertions)
    feature_tasks = (
        _assign_discussion_milestones(feature_tasks)
        if discussion
        else _assign_goal_milestones(feature_tasks)
    )

    assertions = tuple(
        replace(
            assertion,
            applicable_feature_task_ids=tuple(
                task.feature_task_id
                for task in feature_tasks
                if assertion.id in task.validation_assertion_ids
            ),
        )
        for assertion in assertions
    )

    milestones = _milestones_from_discussion_tasks(title, feature_tasks, assertions) if discussion else _milestones_from_goal_tasks(title, feature_tasks, assertions)
    if not milestones:
        milestones = (
            MissionMilestone(
                milestone_id="M001",
                title="Default milestone",
                objective=f"Complete planned work for {title}",
                feature_task_ids=tuple(task.feature_task_id for task in feature_tasks),
                validation_assertion_ids=tuple(a.id for a in assertions),
            ),
        )
    plan_status = "needs_clarification" if discussion and discussion.open_questions else "draft"
    plan = MissionPlan(
        mission_id=mission_id,
        title=title,
        goal=goal.strip(),
        source=source,
        status=plan_status,
        milestone_ids=tuple(milestone.milestone_id for milestone in milestones),
        feature_task_ids=tuple(task.feature_task_id for task in feature_tasks),
        validation_assertion_ids=tuple(a.id for a in assertions),
        assumptions=(
            discussion.assumptions
            if discussion
            else (
                "No explicit acceptance criteria were found; generated a draft human-review assertion.",
            )
            if not validation_contract and not _acceptance_items(goal)
            else ()
        ),
        open_questions=discussion.open_questions if discussion else (),
    )
    return PlannedMission(
        plan=plan,
        milestones=milestones,
        feature_tasks=tuple(feature_tasks),
        assertions=assertions,
        discussion=discussion,
        prompt_provenance=prompt_provenance,
    )


def build_goal_from_discussion(packet: MissionDiscussionPacket) -> str:
    """Render a discussion packet into deterministic planner markdown."""

    lines = [f"# {packet.goal}", ""]
    if packet.context_summary:
        lines.extend(["## Context", packet.context_summary, ""])
    _append_list_section(lines, "Constraints", packet.constraints)
    _append_list_section(lines, "Non-goals", packet.non_goals)
    if packet.acceptance_criteria_candidates:
        lines.extend(["## Acceptance Criteria", ""])
        lines.extend(f"- [ ] {item}" for item in packet.acceptance_criteria_candidates)
        lines.append("")
    _append_list_section(lines, "Open Questions", packet.open_questions)
    _append_list_section(lines, "Assumptions", packet.assumptions)
    return "\n".join(lines).rstrip() + "\n"


def render_plan_markdown(planned: PlannedMission) -> str:
    """Render a human-readable plan summary."""

    lines = [
        f"# {planned.plan.title}",
        "",
        f"**Mission ID:** `{planned.plan.mission_id}`",
        f"**Status:** {planned.plan.status}",
        f"**Source:** {planned.plan.source}",
        "",
    ]
    prompt_provenance = render_prompt_provenance(
        planned.prompt_provenance,
        role="decomposition",
        source_refs=(planned.plan.source,),
    )
    if prompt_provenance:
        lines.extend(prompt_provenance.rstrip().splitlines())
        lines.append("")
    lines.extend([
        "## Goal",
        "",
        planned.plan.goal,
        "",
        "## Milestones",
        "",
    ])
    for milestone in planned.milestones:
        lines.extend([f"### {milestone.milestone_id} — {milestone.title}", "", milestone.objective, ""])
        for task in [t for t in planned.feature_tasks if t.milestone_id == milestone.milestone_id]:
            lines.extend([f"- `{task.feature_task_id}` {task.title}: {task.objective}"])
        lines.append("")
    lines.extend(["## Validation Contract", ""])
    for assertion in planned.assertions:
        req = "required" if assertion.required else "optional"
        lines.append(f"- `{assertion.id}` ({req}, {assertion.method}): {assertion.statement}")
    if planned.plan.assumptions:
        lines.extend(["", "## Assumptions", ""])
        lines.extend(f"- {assumption}" for assumption in planned.plan.assumptions)
    return "\n".join(lines).rstrip() + "\n"


def render_feature_task_markdown(
    task: FeatureTask,
    assertions: tuple[ValidationAssertion, ...],
    *,
    mission_id: str | None = None,
    mission_title: str | None = None,
    milestone_title: str | None = None,
) -> str:
    """Render one planned feature task as worker-ready markdown."""

    linked = [a for a in assertions if a.id in set(task.validation_assertion_ids)]
    lines = [
        f"# {task.feature_task_id} — {task.title}",
        "",
    ]
    if mission_id:
        mission_suffix = f" — {_one_line(mission_title)}" if mission_title else ""
        lines.append(f"Mission: `{mission_id}`{mission_suffix}")
        lines.append("")
    milestone_suffix = f" — {milestone_title}" if milestone_title else ""
    lines.extend([
        f"**Milestone:** `{task.milestone_id}`{milestone_suffix}",
        f"**Status:** {task.status}",
        "",
        "## Navigation",
        "",
        f"- [Mission index](../markdown/index.md)",
        f"- [Milestone reference](../markdown/milestones/{task.milestone_id}.md)",
        f"- [Feature task reference](../markdown/feature-tasks/{task.feature_task_id}.md)",
        "",
        "## Goal",
        "",
        task.objective,
        "",
        "## Scope",
        "",
        task.scope,
        "",
        "## Non-goals",
        "",
    ])
    lines.extend(f"- {item}" for item in (task.non_goals or ("No additional non-goals recorded.",)))
    lines.extend(["", "## Dependencies", ""])
    lines.extend(f"- `{item}`" for item in (task.dependencies or ("None",)))
    lines.extend(["", "## Validation Assertions", ""])
    if linked:
        lines.extend(_validation_assertion_detail_lines(linked))
    else:
        lines.append("- No linked validation assertions recorded.")
    lines.extend(["", "## Implementation Guidance", ""])
    lines.extend(_implementation_guidance_lines(task, linked))
    lines.extend(["", "## Required Evidence", ""])
    lines.extend(_required_evidence_lines(linked))
    lines.extend(["", "## Completion Checklist", ""])
    lines.extend(_completion_checklist_lines(task, linked))
    task_file = f"feature-tasks/{task.feature_task_id}-{_slug(task.title)}.md"
    lines.extend(
        [
            "",
            "## Required handoff",
            "",
            "Worker output must include completed work, files changed, validation commands, assertion status claims, risks, and follow-ups.",
            "",
            "## Future run command",
            "",
            "This command uses the current worker-cell CLI shape; future mission-runner slices may add first-class mission and milestone flags.",
            "",
            "```bash",
            f"PYTHONPATH=src python3 -m agent_orchestrator.cli run-local --issue-id {task.feature_task_id} --task-file {task_file} --repo <repo> --workspace-root <workspace> --agent <agent>",
            "```",
        ]
    )
    return "\n".join(lines).rstrip() + "\n"


def _append_list_section(lines: list[str], title: str, items: tuple[str, ...]) -> None:
    if not items:
        return
    lines.extend([f"## {title}", ""])
    lines.extend(f"- {item}" for item in items)
    lines.append("")


def _validation_assertion_detail_lines(
    assertions: tuple[ValidationAssertion, ...] | list[ValidationAssertion],
) -> list[str]:
    lines: list[str] = []
    for assertion in assertions:
        requirement = "required" if assertion.required else "optional"
        lines.append(
            f"- `{assertion.id}` ({requirement}, {assertion.method}): "
            f"{assertion.statement}"
        )
        if assertion.evidence:
            lines.append(f"  Evidence expected: {', '.join(assertion.evidence)}")
    return lines


def _implementation_guidance_lines(
    task: FeatureTask,
    assertions: tuple[ValidationAssertion, ...] | list[ValidationAssertion],
) -> list[str]:
    assertion_ids = ", ".join(f"`{assertion.id}`" for assertion in assertions)
    target = assertion_ids or "the mission contract"
    return [
        (
            f"- Deliver the smallest coherent product slice that makes "
            f"`{task.feature_task_id}` demonstrably satisfy {target}."
        ),
        "- Use existing project patterns, module boundaries, and validation scripts where possible.",
        "- Keep changes scoped to this feature task unless a dependency is required to make it runnable.",
        "- Preserve declared constraints and non-goals; call out unavoidable scope changes in the handoff.",
    ]


def _required_evidence_lines(
    assertions: tuple[ValidationAssertion, ...] | list[ValidationAssertion],
) -> list[str]:
    if not assertions:
        return [
            "- Handoff must describe what was changed and why no linked assertion was available.",
            "- Include validation commands, outputs, and any missing proof explicitly.",
        ]
    lines: list[str] = []
    for assertion in assertions:
        lines.append(f"- `{assertion.id}`: {assertion.statement}")
        if assertion.evidence:
            lines.extend(f"  - {item}" for item in assertion.evidence)
        else:
            lines.append("  - Handoff evidence showing pass/fail/unknown status.")
    return lines


def _completion_checklist_lines(
    task: FeatureTask,
    assertions: tuple[ValidationAssertion, ...] | list[ValidationAssertion],
) -> list[str]:
    checklist = [
        f"- `{task.feature_task_id}` behavior is implemented and runnable from a clean checkout.",
        "- Tests or validation commands relevant to this slice have been run and recorded.",
        "- Handoff lists files changed, validation results, risks, blockers, and follow-up work.",
    ]
    assertion_ids = ", ".join(f"`{assertion.id}`" for assertion in assertions)
    if assertion_ids:
        checklist.insert(1, f"- Linked assertions are addressed: {assertion_ids}.")
    return checklist


def _one_line(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


MAX_ASSERTIONS_PER_FEATURE_TASK = 3


def _cover_unassigned_assertions(
    tasks: list[FeatureTask],
    assertions: tuple[ValidationAssertion, ...],
) -> list[FeatureTask]:
    """Guarantee every assertion is owned by at least one feature task.

    Keyword matching can link a catch-all task to only a subset of the
    contract, leaving the rest dangling: no worker is ever asked to deliver
    them, yet the mission can complete. Dangling assertions become new
    feature tasks appended in contract order.
    """

    assigned = {a for task in tasks for a in task.validation_assertion_ids}
    dangling = [a for a in assertions if a.id not in assigned]
    if not dangling or not tasks:
        return tasks
    template = tasks[-1]
    out = list(tasks)
    for assertion in dangling:
        index = len(out) + 1
        out.append(
            replace(
                template,
                feature_task_id=f"F{index:03d}",
                title=_one_line(assertion.statement)[:80] or f"Feature task {index}",
                objective=assertion.statement,
                scope=assertion.statement,
                validation_assertion_ids=(assertion.id,),
            )
        )
    return out


def _split_overloaded_tasks(
    tasks: list[FeatureTask],
    assertions: tuple[ValidationAssertion, ...],
) -> list[FeatureTask]:
    """Split any feature task linked to too many assertions into bounded slices.

    A worker is asked to deliver one coherent slice; a task carrying a whole
    mission's assertion list invites partial delivery that a validator then
    judges against everything at once. Each split part keeps assertion order
    (typically dependency order) and carries its own assertion subset.
    """

    by_id = {assertion.id: assertion for assertion in assertions}
    split: list[FeatureTask] = []
    for task in tasks:
        ids = task.validation_assertion_ids
        if len(ids) <= MAX_ASSERTIONS_PER_FEATURE_TASK:
            split.append(task)
            continue
        chunks = [
            ids[i : i + MAX_ASSERTIONS_PER_FEATURE_TASK]
            for i in range(0, len(ids), MAX_ASSERTIONS_PER_FEATURE_TASK)
        ]
        for part, chunk in enumerate(chunks, start=1):
            statements = [by_id[a].statement for a in chunk if a in by_id]
            split.append(
                replace(
                    task,
                    title=f"{task.title} (part {part}/{len(chunks)})",
                    objective=statements[0] if statements else task.objective,
                    scope="\n".join(f"- {s}" for s in statements) or task.scope,
                    validation_assertion_ids=chunk,
                )
            )
    if len(split) == len(tasks):
        return tasks
    return [
        replace(task, feature_task_id=f"F{index:03d}")
        for index, task in enumerate(split, start=1)
    ]


def _feature_tasks_from_discussion(
    packet: MissionDiscussionPacket | None,
    assertions: tuple[ValidationAssertion, ...],
    source: str,
) -> list[FeatureTask]:
    """Create actionable product tasks from a discussion packet.

    Discussion rendering contains meta sections such as context, constraints,
    non-goals, and assumptions. Those are worker context, not feature tasks.
    Acceptance criteria are the best deterministic proxy for product slices
    until an agent planner is wired in.
    """

    if not packet or not packet.acceptance_criteria_candidates:
        return []

    tasks: list[FeatureTask] = []
    for index, criterion in enumerate(packet.acceptance_criteria_candidates, start=1):
        assertion_id = f"A{index:03d}"
        linked = (
            (assertion_id,)
            if any(a.id == assertion_id for a in assertions)
            else tuple(a.id for a in assertions)
        )
        title = _task_title_from_criterion(criterion)
        scope_lines = [
            f"Mission goal: {packet.goal}",
            f"Acceptance criterion: {criterion}",
        ]
        if packet.context_summary:
            scope_lines.append(f"Context: {packet.context_summary}")
        if packet.constraints:
            scope_lines.append(
                "Constraints:\n" + "\n".join(f"- {item}" for item in packet.constraints)
            )
        tasks.append(
            FeatureTask(
                feature_task_id=f"F{index:03d}",
                milestone_id="M001",
                title=title,
                objective=criterion.rstrip("."),
                scope="\n\n".join(scope_lines),
                non_goals=packet.non_goals,
                validation_assertion_ids=linked,
                source_refs=(source,),
            )
        )
    return tasks


def _task_title_from_criterion(criterion: str) -> str:
    title = criterion.strip().rstrip(".")
    return title[:77].rstrip() + "..." if len(title) > 80 else title


def _assign_discussion_milestones(tasks: list[FeatureTask]) -> list[FeatureTask]:
    return [
        replace(task, milestone_id=_discussion_milestone_id(task.title, task.objective))
        for task in tasks
    ]


def _discussion_milestone_id(title: str, objective: str) -> str:
    text = f"{title} {objective}".lower()
    if any(token in text for token in ("automated test", "tests cover", "readme")):
        return "M003"
    if any(
        token in text
        for token in (
            "output",
            "pause",
            "resume",
            "quit",
            "keyboard",
            "terminal",
            "summary",
            "user",
        )
    ):
        return "M002"
    if any(
        token in text
        for token in (
            "cli",
            "command",
            "configurable",
            "engine",
            "timer",
            "clock",
            "tick",
        )
    ):
        return "M001"
    if any(token in text for token in ("test", "document", "docs", "validation")):
        return "M003"
    return "M001"


def _milestones_from_discussion_tasks(
    mission_title: str,
    tasks: list[FeatureTask],
    assertions: tuple[ValidationAssertion, ...],
) -> tuple[MissionMilestone, ...]:
    if not tasks:
        return ()

    specs = {
        "M001": (
            "Timer CLI foundation",
            f"Build the core command and timer engine for {mission_title}",
        ),
        "M002": (
            "Terminal user experience",
            f"Make {mission_title} usable and controllable in the terminal",
        ),
        "M003": (
            "Quality and documentation",
            f"Prove and document {mission_title} for local use",
        ),
    }
    milestones: list[MissionMilestone] = []
    assertion_ids_by_task = {task.feature_task_id: set(task.validation_assertion_ids) for task in tasks}
    for milestone_id, (title, objective) in specs.items():
        milestone_tasks = [task for task in tasks if task.milestone_id == milestone_id]
        if not milestone_tasks:
            continue
        milestone_assertions = tuple(
            assertion.id
            for assertion in assertions
            if any(
                assertion.id in assertion_ids_by_task[task.feature_task_id]
                for task in milestone_tasks
            )
        )
        milestones.append(
            MissionMilestone(
                milestone_id=milestone_id,
                title=title,
                objective=objective,
                feature_task_ids=tuple(task.feature_task_id for task in milestone_tasks),
                validation_assertion_ids=milestone_assertions,
            )
        )
    return tuple(milestones)


def _assign_goal_milestones(tasks: list[FeatureTask]) -> list[FeatureTask]:
    if len(tasks) < 3:
        return tasks

    first_cut = max(1, len(tasks) // 3)
    second_cut = max(first_cut + 1, (len(tasks) * 2) // 3)
    assigned: list[FeatureTask] = []
    for index, task in enumerate(tasks):
        if index < first_cut:
            milestone_id = "M001"
        elif index < second_cut:
            milestone_id = "M002"
        else:
            milestone_id = "M003"
        assigned.append(replace(task, milestone_id=milestone_id))
    return assigned


def _milestones_from_goal_tasks(
    mission_title: str,
    tasks: list[FeatureTask],
    assertions: tuple[ValidationAssertion, ...],
) -> tuple[MissionMilestone, ...]:
    if len(tasks) < 3:
        return ()

    specs = {
        "M001": (
            "Foundation and architecture",
            f"Establish the first coherent implementation slice for {mission_title}",
        ),
        "M002": (
            "Core product behavior",
            f"Deliver the central user-facing behavior for {mission_title}",
        ),
        "M003": (
            "Integration, validation, and documentation",
            f"Complete integration, evidence, and operator-ready documentation for {mission_title}",
        ),
    }
    assertion_ids_by_task = {task.feature_task_id: set(task.validation_assertion_ids) for task in tasks}
    milestones: list[MissionMilestone] = []
    for milestone_id, (title, objective) in specs.items():
        milestone_tasks = [task for task in tasks if task.milestone_id == milestone_id]
        if not milestone_tasks:
            continue
        milestone_assertions = tuple(
            assertion.id
            for assertion in assertions
            if any(assertion.id in assertion_ids_by_task[task.feature_task_id] for task in milestone_tasks)
        )
        milestones.append(
            MissionMilestone(
                milestone_id=milestone_id,
                title=title,
                objective=objective,
                feature_task_ids=tuple(task.feature_task_id for task in milestone_tasks),
                validation_assertion_ids=milestone_assertions,
            )
        )
    return tuple(milestones)


def _assertions_from_goal(goal: str) -> list[ValidationAssertion]:
    items = _acceptance_items(goal)
    if not items:
        statement = _first_non_empty_line(goal) or "Mission goal must be satisfied"
        _, _, evidence, human_review_required = infer_validation_assumption(statement)
        return [
            ValidationAssertion(
                id="A001",
                statement=statement,
                source="goal",
                method="scrutiny",
                evidence=evidence,
                human_review_required=human_review_required,
            )
        ]
    assertions: list[ValidationAssertion] = []
    for index, item in enumerate(items, start=1):
        statement, method, evidence, human_review_required = infer_validation_assumption(item)
        assertions.append(
            ValidationAssertion(
                id=f"A{index:03d}",
                statement=statement,
                source="goal-checklist",
                method=method,
                evidence=evidence,
                human_review_required=human_review_required,
            )
        )
    return assertions


def _acceptance_items(text: str) -> list[str]:
    items = []
    seen: set[str] = set()
    capture_plain_bullets = False
    for line in text.splitlines():
        match = re.match(r"\s*[-*]\s+\[[ xX]?\]\s+(.+)", line)
        if match:
            item = match.group(1).strip()
            if item not in seen:
                items.append(item)
                seen.add(item)
            continue
        if re.match(r"\s*(?:#{2,6}\s+)?acceptance criteria\s*:?\s*$", line, re.IGNORECASE):
            capture_plain_bullets = True
            continue
        plain = re.match(r"\s*[-*]\s+(?!\[[ xX]?\])(.+)", line)
        if capture_plain_bullets and plain:
            item = plain.group(1).strip()
            if item and item not in seen:
                items.append(item)
                seen.add(item)
            continue
        if capture_plain_bullets and line.strip() and re.match(r"\s*#{1,6}\s+", line):
            capture_plain_bullets = False
    return items


def _checklist_items(text: str) -> list[str]:
    return _acceptance_items(text)


def _non_goal_items(text: str) -> list[str]:
    items: list[str] = []
    seen: set[str] = set()
    capture_bullets = False
    for line in text.splitlines():
        stripped = line.strip()
        inline = re.match(r"\*{0,2}[^:\n]*non-goals?\*{0,2}\s*:\s*(.+)", stripped, re.IGNORECASE)
        if inline:
            capture_bullets = True
            for item in re.split(r";|\n", inline.group(1)):
                cleaned = item.strip(" -*.")
                if cleaned and cleaned not in seen:
                    items.append(cleaned)
                    seen.add(cleaned)
            continue
        if re.match(r"\s*(?:#{2,6}\s+)?non-goals?\s*:?\s*$", line, re.IGNORECASE):
            capture_bullets = True
            continue
        plain = re.match(r"\s*[-*]\s+(.+)", line)
        if capture_bullets and plain:
            cleaned = plain.group(1).strip()
            if cleaned and cleaned not in seen:
                items.append(cleaned)
                seen.add(cleaned)
            continue
        if capture_bullets and stripped and re.match(r"\s*#{1,6}\s+", line):
            capture_bullets = False
    return items


def _sections(text: str) -> list[tuple[str, str]]:
    sections: list[tuple[str, list[str]]] = []
    current_title: str | None = None
    current_lines: list[str] = []
    for line in text.splitlines():
        match = re.match(r"^(#{2,4})\s+(.+)", line)
        if match:
            heading = match.group(2).strip()
            if _is_criteria_heading(heading):
                if current_title:
                    sections.append((current_title, current_lines))
                current_title = None
                current_lines = []
                continue
            if current_title:
                sections.append((current_title, current_lines))
            current_title = heading
            current_lines = []
        elif current_title:
            current_lines.append(line)
    if current_title:
        sections.append((current_title, current_lines))
    return [(title, "\n".join(lines).strip()) for title, lines in sections if title]


def _is_criteria_heading(title: str) -> bool:
    normalized = re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()
    return normalized in {"acceptance criteria", "definition of done", "requirements"}


def _nearby_assertion_ids(title: str, body: str, assertions: tuple[ValidationAssertion, ...]) -> tuple[str, ...]:
    haystack = f"{title}\n{body}".lower()
    exact = [a.id for a in assertions if a.statement.lower() in haystack]
    if exact:
        return tuple(exact)
    linked = [a.id for a in assertions if any(token in haystack for token in _keywords(a.statement))]
    return tuple(linked)


def _keywords(text: str) -> tuple[str, ...]:
    return tuple(token for token in re.findall(r"[a-zA-Z0-9]{4,}", text.lower())[:5])


def _first_heading(text: str) -> str | None:
    for line in text.splitlines():
        match = re.match(r"^#\s+(.+)", line)
        if match:
            return match.group(1).strip()
    return None


def _first_non_empty_line(text: str) -> str:
    return next((line.strip("# ") for line in text.splitlines() if line.strip()), "")


def _objective_from_body(body: str) -> str:
    return _first_non_empty_line(body)


def _clean_title(title: str) -> str:
    return title.strip().strip("# ")


def _slug(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:48] or "task"
