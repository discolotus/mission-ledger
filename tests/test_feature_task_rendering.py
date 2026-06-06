"""Tests for feature task markdown rendering (Task 7)."""

from __future__ import annotations

import re

from agent_orchestrator.core.planning import build_deterministic_plan, render_feature_task_markdown


_GOAL = """# Export CSV

## Add export button
Allow users to download data.

## Wire API endpoint
Backend returns CSV payload.

## Acceptance Criteria
- [ ] Export button present on dashboard
- [ ] Endpoint returns 200 with content-type text/csv
"""


def test_render_includes_goal_scope_non_goals_and_assertions():
    planned = build_deterministic_plan(_GOAL, mission_id="export-csv-v1")
    task = planned.feature_tasks[0]
    rendered = render_feature_task_markdown(task, planned.assertions)

    assert "## Goal" in rendered
    assert "## Scope" in rendered
    assert "## Non-goals" in rendered
    assert "## Validation Assertions" in rendered
    assert "## Implementation Guidance" in rendered
    assert "## Required Evidence" in rendered
    assert "## Completion Checklist" in rendered


def test_render_includes_handoff_section():
    planned = build_deterministic_plan(_GOAL, mission_id="export-csv-v1")
    task = planned.feature_tasks[0]
    rendered = render_feature_task_markdown(task, planned.assertions)

    assert "## Required handoff" in rendered


def test_render_includes_future_run_command():
    planned = build_deterministic_plan(_GOAL, mission_id="export-csv-v1")
    task = planned.feature_tasks[0]
    rendered = render_feature_task_markdown(task, planned.assertions)

    assert "run-local" in rendered
    assert "feature-tasks/F001" in rendered


def test_stable_feature_task_filenames():
    planned1 = build_deterministic_plan(_GOAL, mission_id="m1")
    planned2 = build_deterministic_plan(_GOAL, mission_id="m1")

    ids1 = [t.feature_task_id for t in planned1.feature_tasks]
    ids2 = [t.feature_task_id for t in planned2.feature_tasks]
    assert ids1 == ids2


def test_each_feature_task_links_assertions():
    planned = build_deterministic_plan(_GOAL, mission_id="export-csv-v1")
    for task in planned.feature_tasks:
        assert task.validation_assertion_ids


def test_assertion_ids_in_rendered_output():
    planned = build_deterministic_plan(
        "# M\n\n## Widget\nDo stuff.\n\n- [ ] Widget shows data",
        mission_id="m1",
    )
    task = planned.feature_tasks[0]
    rendered = render_feature_task_markdown(task, planned.assertions)
    assert "`A001`" in rendered
    assert "Linked assertions are addressed: `A001`" in rendered
    assert "Evidence expected:" in rendered
