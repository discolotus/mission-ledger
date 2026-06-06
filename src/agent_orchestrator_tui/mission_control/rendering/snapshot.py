"""Plain-text rendering for Mission Control snapshots."""

from __future__ import annotations

import json
import re
import textwrap
from pathlib import Path

from agent_orchestrator.core.mission.models import (
    DiscoveredIssue,
    FeatureTaskRecord,
    ValidationAssertion,
)
from agent_orchestrator_tui.mission_control.domain.models import (
    ACTIVE_WORK_STATUSES,
    CHAT_LOG_FILENAME,
    DEFAULT_NEXT_ACTION,
    MissionControlPage,
    MissionControlSnapshot,
    StructuredRecord,
)

_ACTIVE_FEATURE_STATUS_ORDER = (
    "running",
    "validating",
    "repairing",
    "needs_repair",
    "blocked",
    "planned",
    "pending",
)
_INACTIVE_FEATURE_STATUSES = {"passed", "archived"}


def render_mission_control_snapshot(
    snapshot: MissionControlSnapshot,
    *,
    page: MissionControlPage = "overview",
    width: int = 100,
    height: int = 32,
    selected_record_id: str | None = None,
    expanded_record_ids: set[str] | None = None,
) -> str:
    """Render one Mission Control page as plain text."""

    width = max(60, width)
    height = max(12, height)
    expanded_record_ids = expanded_record_ids or set()
    header = _header_lines(snapshot, width)
    footer = _footer_lines()
    box_height = max(3, height - len(header) - len(footer))
    header, content, footer = _render_sections(
        snapshot,
        page=page,
        width=width,
        content_height=box_height - 2,
        selected_record_id=selected_record_id,
        expanded_record_ids=expanded_record_ids,
    )
    header = [_fit(line, width) for line in header]
    footer = [_fit(line, width) for line in footer]
    lines = [
        *header,
        *_round_box(
            content,
            width=width,
            title=page.replace("_", " ").upper(),
            min_height=box_height,
        ),
        *footer,
    ]
    return "\n".join(lines).rstrip() + "\n"


def _render_sections(
    snapshot: MissionControlSnapshot,
    *,
    page: MissionControlPage,
    width: int,
    content_height: int | None = None,
    selected_record_id: str | None = None,
    expanded_record_ids: set[str] | None = None,
) -> tuple[list[str], list[str], list[str]]:
    expanded_record_ids = expanded_record_ids or set()
    content_width = max(20, width - 4)
    content_height = max(1, content_height or 20)
    if page == "overview":
        content = _overview_lines(snapshot, content_width, content_height)
        should_wrap = False
    elif page == "milestones":
        content = _milestone_lines(snapshot)
        should_wrap = True
    elif page == "tasks":
        content = _task_lines(
            snapshot,
            selected_record_id=selected_record_id,
            expanded_record_ids=expanded_record_ids,
        )
        should_wrap = True
    elif page == "validation":
        content = _validation_lines(
            snapshot,
            selected_record_id=selected_record_id,
            expanded_record_ids=expanded_record_ids,
        )
        should_wrap = True
    elif page == "runs":
        content = _run_lines(
            snapshot,
            selected_record_id=selected_record_id,
            expanded_record_ids=expanded_record_ids,
        )
        should_wrap = True
    elif page == "artifacts":
        content = _artifact_lines(
            snapshot,
            selected_record_id=selected_record_id,
            expanded_record_ids=expanded_record_ids,
        )
        should_wrap = True
    elif page == "chat":
        content = _chat_lines(snapshot, content_width, content_height)
        should_wrap = False
    else:
        raise ValueError(f"unknown mission control page: {page}")
    if should_wrap:
        content = _wrap_lines(content, content_width)
    return _header_lines(snapshot, width), content, _footer_lines(page=page)


def _footer_lines(
    *,
    page: MissionControlPage | None = None,
    composing_chat: bool = False,
    chat_draft: str = "",
) -> list[str]:
    if composing_chat:
        return [f"Compose: {chat_draft}"]
    prefix = (
        "Keys: 1-7 pages | ←/→ tabs | ↑/↓/j/k PgUp/PgDn Home/End scroll | "
        "n/p select | Enter expand | s start"
    )
    if page == "chat":
        prefix += " | c compose"
    return [f"{prefix} | PgUp/PgDn page | r refresh | q quit"]


def _header_lines(snapshot: MissionControlSnapshot, width: int) -> list[str]:
    run_counts = _status_counts([str(run.get("status", "unknown")) for run in snapshot.runs])
    passed_milestones = len(
        [milestone for milestone in snapshot.milestones if milestone.status == "passed"]
    )
    passed_tasks = len([task for task in snapshot.feature_tasks if task.status == "passed"])
    return [
        f"MISSION CONTROL | {snapshot.mission_id} | {_status_label(snapshot)} | {snapshot.title}",
        (
            "Pages: 1 Overview  2 Milestones  3 Tasks  4 Validation  "
            "5 Runs/Logs  6 Artifacts  7 Chat  | q quit r refresh"
        ),
        (
            f"Progress: milestones {passed_milestones}/{len(snapshot.milestones)} passed, "
            f"tasks {passed_tasks}/{len(snapshot.feature_tasks)} passed, "
            f"blockers {len(snapshot.active_blockers)}, runs {len(snapshot.runs)} "
            f"(pass={run_counts.get('pass', 0)} failed={run_counts.get('failed', 0)})"
        ),
        "",
    ]


def _status_label(snapshot: MissionControlSnapshot) -> str:
    if snapshot.display_status == snapshot.status:
        return snapshot.status
    return f"{snapshot.display_status} (state: {snapshot.status})"


def _overview_lines(snapshot: MissionControlSnapshot, width: int, height: int) -> list[str]:
    mission = snapshot.combined_mission
    width = max(58, width)
    active_task = _active_feature_task(snapshot)
    active_run = _active_worker_run(snapshot)
    passed_tasks = len([task for task in snapshot.feature_tasks if task.status == "passed"])
    progress_width = max(10, width - 35)
    status_line = (
        f"● {_status_label(snapshot).upper()} "
        f"{_progress_bar(passed_tasks, len(snapshot.feature_tasks), progress_width)} "
        f"{passed_tasks}/{len(snapshot.feature_tasks)} tasks"
    )
    title_line = _fit(
        (
            f"Mission Control  /{snapshot.mission_id}  "
            f"Milestones {len(snapshot.milestones)}  Runs {len(snapshot.runs)}  "
            f"Artifacts {len(snapshot.behavior_artifacts) + len(snapshot.artifact_files)}"
        ),
        width,
    )

    worker_title = _worker_panel_title(snapshot, active_run)
    worker_box = _box_auto(
        worker_title.strip(),
        _active_worker_lines(snapshot, active_run),
        width=width,
    )
    feature_box = _box_auto(
        f"Active Feature {active_task.feature_task_id if active_task else '-'}",
        _active_feature_lines(snapshot, active_task, mission),
        width=width,
    )
    features_box = _box_auto(
        f"Features ({len(snapshot.feature_tasks)})",
        _feature_list_lines(snapshot, active_task),
        width=width,
    )
    progress_box = _box_auto(
        "Progress Log",
        _progress_log_lines(snapshot),
        width=width,
    )
    lines = [
        title_line,
        status_line,
        "─" * width,
        *worker_box,
        *feature_box,
        *features_box,
        *progress_box,
    ]
    return _fit_lines(lines, width, len(lines))


def _active_feature_task(snapshot: MissionControlSnapshot) -> FeatureTaskRecord | None:
    current_id = str(snapshot.combined_mission.get("current_feature_task_id") or "")
    if current_id:
        for task in snapshot.feature_tasks:
            if (
                task.feature_task_id == current_id
                and task.status not in _INACTIVE_FEATURE_STATUSES
            ):
                return task
    for status in _ACTIVE_FEATURE_STATUS_ORDER:
        for task in snapshot.feature_tasks:
            if task.status == status:
                return task
    return None


def _active_worker_run(snapshot: MissionControlSnapshot) -> dict[str, object] | None:
    if not snapshot.runs:
        return None
    for status in ACTIVE_WORK_STATUSES:
        for run in snapshot.runs:
            if str(run.get("status")) == status:
                return run
    for run in snapshot.runs:
        if str(run.get("run_role") or "") == "worker":
            return run
    return snapshot.runs[0]


def _worker_panel_title(snapshot: MissionControlSnapshot, run: dict[str, object] | None) -> str:
    if run is None:
        if snapshot.status == "running" and snapshot.has_running_feature:
            return "Worker Activity - telemetry pending"
        return "Worker Activity - paused"
    if str(run.get("status")) in ACTIVE_WORK_STATUSES:
        return (
            f"Active Worker {run.get('run_id')}"
            f"  {run.get('feature_task_id') or ''}"
        ).strip()
    return (
        f"Latest Worker {run.get('run_id')}"
        f"  {run.get('feature_task_id') or ''}"
    ).strip()


def _active_feature_lines(
    snapshot: MissionControlSnapshot,
    task: FeatureTaskRecord | None,
    mission: dict[str, object],
) -> list[str]:
    if task is None:
        return [
            "No active feature.",
            f"Goal: {mission.get('goal', '-')}",
            f"Next: {_next_action_text(snapshot)}",
        ]
    assertions = _assertions_for_task(snapshot, task)
    lines = [
        f"Task: {task.feature_task_id}",
        "Title:",
        f"  {_task_display_text(task)}",
        f"Status: {task.status}",
        f"Milestone: {task.milestone_id}",
    ]
    lines.extend(_task_specific_scope_lines(task, indent=""))
    lines.extend(_task_dependency_lines(task, indent=""))
    lines.append("")
    lines.append("Preconditions")
    if task.dependencies:
        lines.extend(f"- {dependency}" for dependency in task.dependencies)
    else:
        lines.append("- none")
    lines.extend(["", "Validation Assertions"])
    if assertions:
        for assertion in assertions:
            requirement = "required" if assertion.required else "optional"
            lines.append(
                f"- {assertion.id} [{assertion.status}] "
                f"{assertion.method} {requirement}: {assertion.statement}"
            )
            if assertion.evidence:
                lines.append(f"  Evidence: {', '.join(assertion.evidence)}")
    else:
        lines.append("- No validation contracts linked")
    lines.extend(["", "Description", task.scope])
    lines.extend(["", "Next", _next_action_text(snapshot)])
    return lines


def _assertions_for_task(
    snapshot: MissionControlSnapshot,
    task: FeatureTaskRecord,
) -> tuple[ValidationAssertion, ...]:
    task_id = task.feature_task_id
    linked_ids = set(task.validation_assertion_ids)
    return tuple(
        assertion
        for assertion in snapshot.validation_assertions
        if assertion.id in linked_ids or task_id in assertion.applicable_feature_task_ids
    )


def _feature_list_lines(
    snapshot: MissionControlSnapshot,
    active_task: FeatureTaskRecord | None,
) -> list[str]:
    if not snapshot.feature_tasks:
        return ["No feature tasks recorded"]
    lines: list[str] = []
    for task in snapshot.feature_tasks:
        marker = "✓" if task.status == "passed" else ("●" if task == active_task else "○")
        selector = ">" if task == active_task else " "
        lines.append(
            f"{selector} {marker} {task.feature_task_id:<6} "
            f"{task.status:<10} {task.title}"
        )
    return lines


def _progress_log_lines(snapshot: MissionControlSnapshot) -> list[str]:
    lines: list[str] = []
    for run in snapshot.runs[:6]:
        lines.append(
            f"{run.get('run_id')} [{run.get('status')}] "
            f"{run.get('feature_task_id') or run.get('issue_id') or '-'}"
        )
    for issue in snapshot.active_blockers[:4]:
        lines.append(f"{issue.issue_id} blocker {issue.severity}: {issue.title}")
    if not lines:
        lines.append("No progress events recorded")
    return lines


def _active_worker_lines(
    snapshot: MissionControlSnapshot,
    run: dict[str, object] | None,
) -> list[str]:
    if run is None:
        if snapshot.status == "running" and snapshot.has_running_feature:
            return [
                "A feature task is marked running.",
                "Run telemetry has not been recorded yet; worker output will appear after the run store updates.",
            ]
        if snapshot.status == "running":
            return [
                "No live worker is currently recorded.",
                "Mission state is running, but work is paused from available run data.",
            ]
        return ["No worker run has started for this mission."]
    if str(run.get("status")) not in ACTIVE_WORK_STATUSES:
        lines = [
            f"Latest worker run: {run.get('run_id')}",
            "No live worker is currently recorded.",
        ]
    else:
        lines = []
    run_id = str(run.get("run_id"))
    lines.extend(
        [
            f"Issue: {run.get('issue_id') or '-'} {run.get('issue_title') or ''}".rstrip(),
            (
                f"Agent: {run.get('agent') or '-'}  Status: {run.get('status') or '-'}  "
                f"Role: {run.get('run_role') or '-'}"
            ),
            "Tool calls / commands",
        ]
    )
    tool_lines = _worker_tool_call_lines(snapshot, run_id)
    lines.extend(tool_lines or ["- none recorded yet"])
    lines.append("Live log tail")
    logs = snapshot.run_logs or {}
    log_lines = _worker_log_tail_lines(logs.get(run_id, {}), max_lines=18)
    lines.extend(log_lines or ["- waiting for worker log output"])
    return lines


def _worker_tool_call_lines(snapshot: MissionControlSnapshot, run_id: str) -> list[str]:
    for record in snapshot.structured_records:
        if record.title == f"{run_id}/handoff.json" and record.content:
            try:
                data = json.loads(record.content)
            except json.JSONDecodeError:
                return []
            commands = data.get("commands_run") if isinstance(data, dict) else None
            if not isinstance(commands, list):
                return []
            lines: list[str] = []
            for command in commands[:6]:
                if isinstance(command, dict):
                    raw = command.get("command") or command.get("cmd") or command
                    exit_code = command.get("exit_code", command.get("returncode", "-"))
                    lines.append(f"$ {raw}  exit={exit_code}")
                else:
                    lines.append(f"$ {command}")
            return lines
    return []


def _worker_log_tail_lines(logs: dict[str, str], *, max_lines: int) -> list[str]:
    lines: list[str] = []
    preferred = ("agent.log", "status.txt", "validation.log", "validator-output.txt")
    for filename in preferred:
        content = logs.get(filename)
        if not content:
            continue
        for line in content.splitlines()[-max_lines:]:
            if line.strip():
                lines.append(f"{filename} | {line}")
    if len(lines) < max_lines:
        for filename, content in logs.items():
            if filename in preferred:
                continue
            for line in content.splitlines()[-max_lines:]:
                if line.strip():
                    lines.append(f"{filename} | {line}")
                if len(lines) >= max_lines:
                    break
            if len(lines) >= max_lines:
                break
    return lines[-max_lines:]


def _progress_bar(completed: int, total: int, width: int) -> str:
    width = max(8, width)
    filled = 0 if total <= 0 else min(width, round(width * completed / total))
    return "[" + "█" * filled + "░" * (width - filled) + "]"


def _box_fixed(title: str, lines: list[str], *, width: int, height: int) -> list[str]:
    width = max(8, width)
    height = max(3, height)
    inner_width = width - 2
    label = f" {title} " if title else ""
    top = "╭" + _fit(label, inner_width, fill="─") + "╮"
    bottom = "╰" + ("─" * inner_width) + "╯"
    body_height = height - 2
    body_lines = _wrap_panel_lines(lines, max(1, inner_width - 2))[:body_height]
    body_lines.extend([""] * (body_height - len(body_lines)))
    body = [f"│ {_fit(line, inner_width - 2)} │" for line in body_lines]
    return [top, *body, bottom]


def _box_auto(title: str, lines: list[str], *, width: int) -> list[str]:
    width = max(8, width)
    return _round_box(
        _wrap_panel_lines(lines, max(1, width - 4)),
        width=width,
        title=title,
    )


def _wrap_panel_lines(lines: list[str], width: int) -> list[str]:
    wrapped: list[str] = []
    for line in lines:
        if not line:
            wrapped.append("")
            continue
        indent = len(line) - len(line.lstrip(" "))
        subsequent = " " * min(indent + 2, 8)
        wrapped.extend(textwrap.wrap(line, width=width, subsequent_indent=subsequent) or [""])
    return wrapped


def _fit_lines(lines: list[str], width: int, height: int) -> list[str]:
    fitted = [_fit(line, width) for line in lines[:height]]
    fitted.extend([" " * width] * (height - len(fitted)))
    return fitted


def _fit_width_lines(lines: list[str], width: int) -> list[str]:
    return [_fit(line, width) for line in lines]


def _fit(line: str, width: int, *, fill: str = " ") -> str:
    if width <= 0:
        return ""
    if len(line) > width:
        return line[:width]
    return line + fill * (width - len(line))


def _milestone_lines(snapshot: MissionControlSnapshot) -> list[str]:
    lines = ["MILESTONES"]
    task_by_id = {task.feature_task_id: task for task in snapshot.feature_tasks}
    assertions_by_id = {assertion.id: assertion for assertion in snapshot.validation_assertions}
    for milestone in snapshot.milestones:
        lines.append("")
        lines.append(f"{milestone.milestone_id} [{milestone.status}] {milestone.title}")
        lines.append(f"  Objective: {milestone.objective}")
        lines.append(f"  Runs: {', '.join(milestone.run_refs) if milestone.run_refs else '-'}")
        lines.append("  Tasks:")
        for task_id in milestone.feature_task_ids:
            task = task_by_id.get(task_id)
            status = task.status if task else "missing"
            title = task.title if task else "missing task record"
            lines.append(f"  - {task_id} [{status}] {title}")
        lines.append("  Validation:")
        for assertion_id in milestone.validation_assertion_ids:
            assertion = assertions_by_id.get(assertion_id)
            lines.append(
                f"  - {assertion_id} [{assertion.status if assertion else 'missing'}] "
                f"{assertion.statement if assertion else 'missing assertion record'}"
            )
    if not snapshot.milestones:
        lines.append("- no milestones recorded")
    return lines


def _task_lines(
    snapshot: MissionControlSnapshot,
    *,
    selected_record_id: str | None,
    expanded_record_ids: set[str],
) -> list[str]:
    lines = ["FEATURE TASKS"]
    shared_context = _shared_task_scope_lines(snapshot)
    if shared_context:
        lines.extend(["", "SHARED MISSION CONTEXT", *shared_context])
    issue_by_task: dict[str, list[DiscoveredIssue]] = {}
    for issue in snapshot.discovered_issues:
        if issue.feature_task_id:
            issue_by_task.setdefault(issue.feature_task_id, []).append(issue)
    for task in snapshot.feature_tasks:
        lines.extend(
            [
                "",
                f"{task.feature_task_id} [{task.status}]",
                "  Task:",
                f"    {_task_display_text(task)}",
            ]
        )
        lines.append(f"  Milestone: {task.milestone_id}")
        lines.extend(_task_specific_scope_lines(task, indent="  "))
        lines.extend(_task_dependency_lines(task, indent="  "))
        task_assertions = _assertions_for_task(snapshot, task)
        if task_assertions:
            lines.append("  Validation assertions:")
            for assertion in task_assertions:
                requirement = "required" if assertion.required else "optional"
                lines.append(
                    f"  - {assertion.id} [{assertion.status}] "
                    f"{assertion.method} {requirement}: {assertion.statement}"
                )
        else:
            lines.append(f"  Validation: {_join_or_dash(task.validation_assertion_ids)}")
        lines.extend(
            [
                f"  Runs: {', '.join(task.latest_run_refs) if task.latest_run_refs else '-'}",
                f"  Repairs: {', '.join(task.repair_task_ids) if task.repair_task_ids else '-'}",
            ]
        )
        issues = issue_by_task.get(task.feature_task_id, [])
        if issues:
            lines.append("  Discovered issues:")
            for issue in issues:
                lines.append(f"  - {issue.issue_id} {issue.severity} {issue.status}: {issue.title}")
    if not snapshot.feature_tasks:
        lines.append("- no feature tasks recorded")
    records = _page_records(snapshot, "tasks")
    if records:
        lines.extend(["", "STRUCTURED DATA", "Select a record with ↑/↓ and press Enter to expand."])
        for record in records:
            lines.extend(
                _structured_record_lines(
                    record,
                    selected=record.record_id == selected_record_id,
                    expanded=record.record_id in expanded_record_ids,
                )
            )
    return lines


def _task_specific_scope_lines(task: FeatureTaskRecord, *, indent: str) -> list[str]:
    sections = _task_scope_sections(task.scope)
    acceptance = sections.get("acceptance_criterion", "")
    if acceptance:
        display_text = _task_display_text(task)
        if acceptance == display_text:
            return []
        return [f"{indent}Acceptance:", f"{indent}  {acceptance}"]
    raw_scope = sections.get("scope") or task.scope.strip()
    if raw_scope:
        return [f"{indent}Scope:", f"{indent}  {raw_scope}"]
    return [f"{indent}Scope: -"]


def _task_dependency_lines(task: FeatureTaskRecord, *, indent: str) -> list[str]:
    if not task.dependencies:
        return [f"{indent}Dependencies: none declared"]
    return [f"{indent}Dependencies:", *(f"{indent}  - {item}" for item in task.dependencies)]


def _task_display_text(task: FeatureTaskRecord) -> str:
    title = task.title.strip()
    acceptance = _task_scope_sections(task.scope).get("acceptance_criterion", "")
    if acceptance and title.endswith("..."):
        return acceptance
    return title or acceptance or "-"


def _shared_task_scope_lines(snapshot: MissionControlSnapshot) -> list[str]:
    if not snapshot.feature_tasks:
        return []
    sections = _task_scope_sections(snapshot.feature_tasks[0].scope)
    lines: list[str] = []
    mission_goal = sections.get("mission_goal", "")
    if mission_goal:
        lines.extend(["Mission goal:", f"  {mission_goal}"])
    context = sections.get("context", "")
    if context:
        lines.extend(["Context:", f"  {context}"])
    constraints = sections.get("constraints", "")
    if constraints:
        lines.append("Constraints:")
        lines.extend(f"  {line}" for line in constraints.splitlines() if line.strip())
    return lines


def _task_scope_sections(scope: str) -> dict[str, str]:
    labels = {
        "Mission goal": "mission_goal",
        "Acceptance criterion": "acceptance_criterion",
        "Context": "context",
        "Constraints": "constraints",
    }
    label_pattern = "|".join(re.escape(label) for label in labels)
    matches = list(
        re.finditer(rf"(?P<label>{label_pattern}):\s*", scope, flags=re.IGNORECASE)
    )
    if not matches:
        return {"scope": scope.strip()} if scope.strip() else {}
    sections: dict[str, str] = {}
    for index, match in enumerate(matches):
        label = next(
            canonical
            for canonical in labels
            if canonical.lower() == match.group("label").lower()
        )
        end = matches[index + 1].start() if index + 1 < len(matches) else len(scope)
        sections[labels[label]] = scope[match.end() : end].strip()
    return sections


def _validation_lines(
    snapshot: MissionControlSnapshot,
    *,
    selected_record_id: str | None,
    expanded_record_ids: set[str],
) -> list[str]:
    lines = ["VALIDATION CONTRACTS"]
    for assertion in snapshot.validation_assertions:
        required = "required" if assertion.required else "optional"
        lines.append("")
        lines.append(f"{assertion.id} [{assertion.status}] {assertion.method} {required}")
        lines.append(f"  {assertion.statement}")
        lines.append(f"  Source: {assertion.source}")
        feature_ids = (
            ", ".join(assertion.applicable_feature_task_ids)
            if assertion.applicable_feature_task_ids
            else "-"
        )
        lines.append(f"  Feature tasks: {feature_ids}")
        lines.append(f"  Evidence: {', '.join(assertion.evidence) if assertion.evidence else '-'}")
    if not snapshot.validation_assertions:
        lines.append("- no validation assertions recorded")
    records = _page_records(snapshot, "validation")
    if records:
        lines.extend(
            ["", "STRUCTURED DATA", "Validator and handoff payloads are inspectable here."]
        )
        for record in records:
            lines.extend(
                _structured_record_lines(
                    record,
                    selected=record.record_id == selected_record_id,
                    expanded=record.record_id in expanded_record_ids,
                )
            )
    return lines


def _run_lines(
    snapshot: MissionControlSnapshot,
    *,
    selected_record_id: str | None,
    expanded_record_ids: set[str],
) -> list[str]:
    lines = ["RUNS AND LOGS"]
    records = _page_records(snapshot, "runs")
    if records:
        lines.extend(
            ["", "STRUCTURED RUN FILES", "TASK.md, handoffs, logs, and validator outputs."]
        )
        for record in records:
            lines.extend(
                _structured_record_lines(
                    record,
                    selected=record.record_id == selected_record_id,
                    expanded=record.record_id in expanded_record_ids,
                )
            )
    lines.extend(["", "LIVE RUN LOGS"])
    logs = snapshot.run_logs or {}
    for run in snapshot.runs:
        run_id = str(run.get("run_id"))
        lines.extend(
            [
                "",
                (
                    f"{run_id} [{run.get('status')}] "
                    f"{run.get('run_role') or '-'} agent={run.get('agent')}"
                ),
                f"  Issue: {run.get('issue_id')} {run.get('issue_title')}",
                (
                    f"  Mission refs: milestone={run.get('milestone_id') or '-'} "
                    f"feature={run.get('feature_task_id') or '-'}"
                ),
                f"  Validation: {run.get('validator_status')} {run.get('validation')}",
                f"  Behavior: {run.get('behavior_status')}",
                f"  Changed files: {run.get('changed_file_count', 0)}",
                f"  Evidence: {run.get('evidence_path') or '-'}",
                f"  Run dir: {run.get('run_dir')}",
            ]
        )
        for filename, content in logs.get(run_id, {}).items():
            preview = _single_line(content)
            lines.append(f"  Log {filename}: {preview}")
    if not snapshot.runs:
        lines.append("- no mission runs recorded")
    return lines


def _artifact_lines(
    snapshot: MissionControlSnapshot,
    *,
    selected_record_id: str | None,
    expanded_record_ids: set[str],
) -> list[str]:
    lines = [
        "STRUCTURED DATA BROWSER",
        "Grouped by mission object, ticket/task ID, validation contract, milestone, and run.",
    ]
    records = _page_records(snapshot, "artifacts")
    if records:
        current_group = ""
        for record in records:
            group = _structured_group_label(record)
            if group != current_group:
                current_group = group
                lines.extend(["", group])
            lines.extend(
                _structured_record_lines(
                    record,
                    selected=record.record_id == selected_record_id,
                    expanded=record.record_id in expanded_record_ids,
                )
            )
        lines.append("")
    lines.append("Behavior QA artifacts:")
    if snapshot.behavior_artifacts:
        for artifact in snapshot.behavior_artifacts:
            lines.append(
                f"- {artifact.get('run_id')} {artifact.get('kind', 'other')} "
                f"{artifact.get('label') or artifact.get('artifact_id')} "
                f"capture={artifact.get('capture_status', 'unknown')} "
                f"path={artifact.get('canonical_path') or artifact.get('preview_path') or '-'}"
            )
    else:
        lines.append("- none")
    lines.append("")
    lines.append("Mission and run artifact files:")
    if snapshot.artifact_files:
        for artifact in snapshot.artifact_files:
            lines.append(
                f"- {artifact.get('scope')} {artifact.get('type')} {artifact.get('label')} "
                f"{artifact.get('path') or artifact.get('url') or '-'}"
            )
    else:
        lines.append("- none")
    return lines


def _chat_lines(snapshot: MissionControlSnapshot, width: int, height: int) -> list[str]:
    del height
    width = max(58, width)
    active_task = _active_feature_task(snapshot)
    active_run = _active_worker_run(snapshot)
    guidance_lines = _chat_guidance_lines(snapshot, active_task)
    if width < 84:
        lines = [
            "Operator Guidance Log",
            "─" * min(width, 12),
            *_wrap_panel_lines(_chat_transcript_lines(snapshot), width),
            "",
            "Mission Context",
            "─" * min(width, 15),
            *_wrap_panel_lines(_chat_context_lines(snapshot, active_task, active_run), width),
            "",
            "Guidance Contract",
            "─" * min(width, 17),
            *_wrap_panel_lines(guidance_lines, width),
        ]
        return _fit_width_lines(lines, width)

    gap = 3
    left_width = max(36, int(width * 0.6))
    right_width = max(26, width - left_width - gap)
    if left_width + right_width + gap > width:
        left_width = width - right_width - gap

    transcript_lines = _wrap_panel_lines(_chat_transcript_lines(snapshot), left_width)
    context_lines = _wrap_panel_lines(
        _chat_context_lines(snapshot, active_task, active_run),
        right_width,
    )
    body_height = max(6, len(transcript_lines), len(context_lines))
    transcript = _fit_lines(
        transcript_lines,
        left_width,
        body_height,
    )
    context = _fit_lines(
        context_lines,
        right_width,
        body_height,
    )
    lines = [
        f"{_fit('Operator Guidance Log', left_width)}{' ' * gap}Mission Context",
        f"{_fit('─' * min(left_width, 12), left_width)}{' ' * gap}{'─' * min(right_width, 15)}",
    ]
    lines.extend(
        f"{left}{' ' * gap}{right}"
        for left, right in zip(transcript, context, strict=True)
    )
    lines.append("")
    lines.extend(
        [
            "Guidance Contract",
            "─" * min(width, 17),
            *_wrap_panel_lines(guidance_lines, width),
        ]
    )
    return _fit_width_lines(lines, width)


def _chat_transcript_lines(snapshot: MissionControlSnapshot) -> list[str]:
    if not snapshot.chat_messages:
        return [
            "No chat messages have been captured yet.",
            "",
            "Press c in the live TUI to write a message.",
            f"Messages are persisted to {CHAT_LOG_FILENAME}.",
            "Replies appear here when the TUI is launched with a reply backend.",
        ]
    lines: list[str] = []
    for message in snapshot.chat_messages[-12:]:
        role = message.role.upper()
        timestamp = f" · {message.timestamp}" if message.timestamp else ""
        lines.append(f"{role}{timestamp}")
        lines.extend(f"  {line}" for line in message.content.splitlines() or [""])
        lines.append("")
    return lines[:-1] if lines else []


def _chat_context_lines(
    snapshot: MissionControlSnapshot,
    active_task: FeatureTaskRecord | None,
    active_run: dict[str, object] | None,
) -> list[str]:
    lines = [
        f"Mission: {snapshot.title}",
        f"Status: {snapshot.status}",
        f"Next: {_next_action_text(snapshot)}",
        "",
        "Active task",
    ]
    if active_task is None:
        lines.append("- none")
    else:
        lines.extend(
            [
                f"{active_task.feature_task_id} [{active_task.status}]",
                active_task.title,
                f"Milestone: {active_task.milestone_id}",
                f"Validation: {_join_or_dash(active_task.validation_assertion_ids)}",
            ]
        )
    lines.extend(["", "Active run"])
    if active_run is None:
        lines.append("- none")
    else:
        lines.extend(
            [
                f"{active_run.get('run_id')} [{active_run.get('status')}]",
                f"Agent: {active_run.get('agent') or '-'}",
                f"Role: {active_run.get('run_role') or '-'}",
            ]
        )
    if snapshot.active_blockers:
        lines.extend(["", "Blockers"])
        for issue in snapshot.active_blockers[:4]:
            lines.append(f"{issue.issue_id} {issue.severity}: {issue.title}")
    return lines


def _next_action_text(snapshot: MissionControlSnapshot) -> str:
    explicit = snapshot.combined_mission.get("next_recommended_action")
    if explicit:
        return str(explicit)
    if snapshot.status == "passed":
        return "Mission passed; review evidence and publish or archive when ready."
    return DEFAULT_NEXT_ACTION


def _chat_guidance_lines(
    snapshot: MissionControlSnapshot,
    active_task: FeatureTaskRecord | None,
) -> list[str]:
    target = active_task.feature_task_id if active_task else snapshot.mission_id
    lines = [
        f"Target: {target} | c compose | Enter send | Esc discard",
        "Mode: chat log with live replies when a reply backend is configured.",
        "Layout: no subpanes or Tab targets here; compose opens one lightweight input.",
        "Message shapes: adjust task <id>: <desired behavior and proof>",
        "                add validation <id>: <contract and required evidence>",
        "                pause/continue: <reason and next checkpoint>",
    ]
    if snapshot.chat_messages:
        latest = snapshot.chat_messages[-1]
        latest_content = " ".join(latest.content.split())
        lines.append(f"Latest {latest.role}: {latest_content}")
    return lines


def _wrap_lines(lines: list[str], width: int) -> list[str]:
    wrapped: list[str] = []
    for line in lines:
        if len(line) <= width:
            wrapped.append(line)
            continue
        indent = len(line) - len(line.lstrip(" "))
        subsequent = " " * min(indent + 2, 12)
        wrapped.extend(textwrap.wrap(line, width=width, subsequent_indent=subsequent) or [""])
    return wrapped


def _round_box(
    lines: list[str],
    *,
    width: int,
    title: str = "",
    min_height: int = 0,
) -> list[str]:
    width = max(10, width)
    inner_width = max(8, width - 2)
    content_width = max(1, inner_width - 2)
    label = f" {title} " if title else ""
    title_space = max(0, inner_width - len(label))
    top = f"╭{label}{'─' * title_space}╮"
    bottom = f"╰{'─' * inner_width}╯"
    if not lines:
        lines = [""]
    body_height = max(0, min_height - 2) if min_height else len(lines)
    padded_lines = [*lines[:body_height], *([""] * max(0, body_height - len(lines)))]
    boxed = [top]
    for line in padded_lines:
        clipped = line[:content_width]
        boxed.append(f"│ {clipped.ljust(content_width)} │")
    boxed.append(bottom)
    return boxed


def _two_column_boxes(
    left_title: str,
    left_lines: list[str],
    right_title: str,
    right_lines: list[str],
    column_width: int,
) -> list[str]:
    left = _round_box(
        _wrap_lines(left_lines, column_width - 4),
        width=column_width,
        title=left_title,
    )
    right = _round_box(
        _wrap_lines(right_lines, column_width - 4),
        width=column_width,
        title=right_title,
    )
    height = max(len(left), len(right))
    left.extend([" " * column_width] * (height - len(left)))
    right.extend([" " * column_width] * (height - len(right)))
    return [f"{left_line} {right_line}" for left_line, right_line in zip(left, right, strict=True)]


def _structured_record_lines(
    record: StructuredRecord,
    *,
    selected: bool,
    expanded: bool,
) -> list[str]:
    selector = ">" if selected else " "
    marker = "▼" if expanded else "▶"
    owner = _structured_owner_label(record)
    lines = [f"{selector} {marker} [{owner} {record.kind}] {record.title}"]
    if not expanded:
        meta = []
        if record.related_ids:
            meta.append(f"related={', '.join(record.related_ids)}")
        if record.path:
            meta.append(f"file={Path(record.path).name}")
        for key, value in record.fields[:3]:
            meta.append(f"{key}={value}")
        if meta:
            lines.append(f"    {' | '.join(meta)}")
        if len(record.fields) > 3:
            lines.append(f"    … {len(record.fields) - 3} more fields; press Enter for details")
        return lines
    if record.related_ids:
        lines.append(f"    related: {', '.join(record.related_ids)}")
    if record.kind == "image":
        for key, value in record.fields[:8]:
            lines.append(f"    {key}: {value}")
        lines.append("    ── image preview ──")
        for line in record.content.splitlines()[:24]:
            lines.append(f"    {line}")
        if record.path:
            lines.append(f"    path: {record.path}")
        return lines
    if record.path:
        lines.append(f"    path: {record.path}")
    if record.fields:
        for key, value in record.fields[:12]:
            lines.append(f"    {key}: {value}")
        if len(record.fields) > 12:
            lines.append(f"    … {len(record.fields) - 12} more fields")
    if expanded:
        lines.append("    ── expanded payload ──")
        for line in record.content.splitlines()[:80]:
            lines.append(f"    {line}")
        if len(record.content.splitlines()) > 80:
            lines.append("    … payload truncated in Mission Control preview")
    return lines

def _structured_owner_label(record: StructuredRecord) -> str:
    owner_id = record.owner_id or "-"
    return f"{record.owner_type.upper()} {owner_id}"


def _structured_group_label(record: StructuredRecord) -> str:
    if record.owner_type == "mission":
        return f"MISSION {record.owner_id or '-'}"
    if record.owner_type == "milestone":
        return f"MILESTONE {record.owner_id or '-'}"
    if record.owner_type == "task":
        return f"TASK {record.owner_id or '-'}"
    if record.owner_type == "contract":
        return f"CONTRACT {record.owner_id or '-'}"
    if record.owner_type == "issue":
        return f"ISSUES {record.owner_id or '-'}"
    if record.owner_type == "run":
        return f"RUN {record.owner_id or '-'}"
    return f"{record.owner_type.upper()} {record.owner_id or '-'}"


def _structured_group_sort_key(record: StructuredRecord) -> tuple[int, str, int, str]:
    group_order = {
        "mission": 0,
        "milestone": 1,
        "task": 2,
        "contract": 3,
        "issue": 4,
        "run": 5,
    }
    return (
        group_order.get(record.owner_type, 9),
        record.owner_id,
        _artifact_record_sort_key(record)[0],
        record.title,
    )


def _page_records(
    snapshot: MissionControlSnapshot,
    page: MissionControlPage,
) -> tuple[StructuredRecord, ...]:
    if page == "tasks":
        return tuple(record for record in snapshot.structured_records if "TASK.md" in record.title)
    if page == "validation":
        return tuple(
            record
            for record in snapshot.structured_records
            if record.owner_type == "contract"
            or "handoff.json" in record.title
            or "validator.json" in record.title
        )
    if page == "runs":
        return tuple(
            record
            for record in snapshot.structured_records
            if not record.title.startswith("mission/")
        )
    if page == "artifacts":
        return tuple(sorted(snapshot.structured_records, key=_structured_group_sort_key))
    return ()


def _artifact_record_sort_key(record: StructuredRecord) -> tuple[int, str]:
    title = record.title
    if "behavior-artifacts.json" in title:
        return (0, title)
    if "handoff.json" in title:
        return (1, title)
    if "TASK.md" in title:
        return (2, title)
    if not title.startswith("mission/"):
        return (3, title)
    return (4, title)


def _record_index_for_id(records: tuple[StructuredRecord, ...], record_id: str) -> int:
    for index, record in enumerate(records):
        if record.record_id == record_id:
            return index
    return 0


def _status_counts(statuses: list[str]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for status in statuses:
        counts[status] = counts.get(status, 0) + 1
    return counts


def _join_or_dash(values: tuple[str, ...]) -> str:
    return ", ".join(values) if values else "-"


def _single_line(text: str, *, limit: int = 180) -> str:
    flattened = " ".join(line.strip() for line in text.splitlines() if line.strip())
    if len(flattened) <= limit:
        return flattened or "-"
    return flattened[: limit - 3] + "..."
