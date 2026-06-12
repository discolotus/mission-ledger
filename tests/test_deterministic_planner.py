from agent_orchestrator.core.planning import build_deterministic_plan, render_feature_task_markdown


def test_deterministic_plan_uses_checklist_as_assertions():
    planned = build_deterministic_plan(
        "# Export CSV\n\n## API\nAdd endpoint.\n\n- [ ] CSV includes filtered rows\n- [ ] Export rejects unauthorized users",
        mission_id="export-csv-v1",
        source="goal.md",
    )

    assert planned.plan.mission_id == "export-csv-v1"
    assert [a.id for a in planned.assertions] == ["A001", "A002"]
    assert planned.milestones[0].feature_task_ids == ("F001",)
    assert planned.feature_tasks[0].validation_assertion_ids == ("A001", "A002")


def test_deterministic_plan_splits_markdown_headings_into_features():
    planned = build_deterministic_plan(
        "# Mission\n\n## API\nAdd endpoint.\n\n## UI\nAdd button.\n\n- [ ] Users can export data",
        mission_id="mission-v1",
    )

    assert [task.feature_task_id for task in planned.feature_tasks] == ["F001", "F002"]
    assert [task.title for task in planned.feature_tasks] == ["API", "UI"]


def test_acceptance_criteria_heading_does_not_become_feature_task():
    planned = build_deterministic_plan(
        "# Mission\n\n## API\nAdd endpoint.\n\n## Acceptance Criteria\n- [ ] Endpoint returns CSV",
        mission_id="mission-v1",
    )

    assert [task.title for task in planned.feature_tasks] == ["API"]
    assert planned.assertions[0].statement == "Endpoint returns CSV"
    assert planned.assertions[0].applicable_feature_task_ids == ("F001",)


def test_plain_acceptance_criteria_bullets_become_local_assertions():
    planned = build_deterministic_plan(
        """# Terminal Pomodoro

## Feature 1: Engine
Build the timer engine.

Acceptance criteria:
- Supports work and break phases.
- Calculates remaining time deterministically.

## Feature 2: CLI
Build the command surface.

Acceptance criteria:
- Status output shows phase and remaining time.
""",
        mission_id="pomodoro-v1",
    )

    assert [assertion.statement for assertion in planned.assertions] == [
        "Supports work and break phases.",
        "Calculates remaining time deterministically.",
        "Status output shows phase and remaining time.",
    ]
    assert planned.feature_tasks[0].validation_assertion_ids == ("A001", "A002")
    assert planned.feature_tasks[1].validation_assertion_ids == ("A003",)


def test_goal_file_non_goals_are_preserved_on_feature_tasks():
    planned = build_deterministic_plan(
        """# Pomodoro

**Mission-wide non-goals:** cloud sync; App Store publishing.

## Feature 1
Build the timer.

Acceptance criteria:
- Timer starts.
""",
        mission_id="pomodoro-v1",
    )

    assert planned.feature_tasks[0].non_goals == ("cloud sync", "App Store publishing")


def test_goal_file_with_many_features_gets_three_milestones():
    planned = build_deterministic_plan(
        """# Terminal Pomodoro

## Feature 1
Set up project.

## Feature 2
Build engine.

## Feature 3
Build CLI.

## Feature 4
Expose state integration.

## Feature 5
Build menu bar display.

## Feature 6
Document validation evidence.

Acceptance criteria:
- Evidence is recorded.
""",
        mission_id="pomodoro-v1",
    )

    assert [milestone.milestone_id for milestone in planned.milestones] == ["M001", "M002", "M003"]
    assert [milestone.feature_task_ids for milestone in planned.milestones] == [
        ("F001", "F002"),
        ("F003", "F004"),
        ("F005", "F006"),
    ]
    assert [task.milestone_id for task in planned.feature_tasks] == [
        "M001",
        "M001",
        "M002",
        "M002",
        "M003",
        "M003",
    ]


def test_no_criteria_gets_draft_behavior_contract_assertion():
    planned = build_deterministic_plan("Ship CSV export", mission_id="mission-v1")

    assert planned.assertions[0].statement == "Ship CSV export"
    assert planned.assertions[0].method == "scrutiny"
    assert planned.plan.assumptions


def test_feature_task_rendering_includes_scope_assertions_and_handoff():
    planned = build_deterministic_plan("# Mission\n\n## API\nAdd endpoint.\n\n- [ ] Endpoint returns CSV", mission_id="m1")

    rendered = render_feature_task_markdown(planned.feature_tasks[0], planned.assertions)

    assert "## Required handoff" in rendered
    assert "`A001`: Endpoint returns CSV" in rendered
    assert "## Dependencies" in rendered
    assert "PYTHONPATH=src python3 -m agent_orchestrator.cli run-local" in rendered
    assert "--issue-id F001" in rendered
    assert "feature-tasks/F001-api.md" in rendered


def test_prose_goal_with_many_criteria_splits_into_bounded_feature_tasks():
    bullets = "\n".join(f"- criterion number {i} behaves correctly" for i in range(1, 11))
    goal = f"Build a complete interpreter for a small language.\n\nAcceptance criteria:\n{bullets}\n"
    planned = build_deterministic_plan(goal, mission_id="m1", source="goal.md")

    assert len(planned.assertions) == 10
    # never one mega-task holding every assertion
    assert len(planned.feature_tasks) == 4  # ceil(10 / 3)
    for task in planned.feature_tasks:
        assert 1 <= len(task.validation_assertion_ids) <= 3
    # order preserved and ids re-sequenced
    assert [t.feature_task_id for t in planned.feature_tasks] == ["F001", "F002", "F003", "F004"]
    assert planned.feature_tasks[0].validation_assertion_ids == ("A001", "A002", "A003")
    assert planned.feature_tasks[-1].validation_assertion_ids == ("A010",)
    # each assertion maps back to exactly one task
    for assertion in planned.assertions:
        assert len(assertion.applicable_feature_task_ids) == 1
    # split parts carry their own scope text
    assert "criterion number 4" in planned.feature_tasks[1].scope


def test_every_assertion_is_owned_by_a_feature_task():
    bullets = "\n".join(
        f"- the system handles scenario {word} correctly"
        for word in ["alpha", "beta", "gamma", "delta", "epsilon", "zeta"]
    )
    goal = f"Build an interpreter for a small language.\n\nAcceptance criteria:\n{bullets}\n"
    planned = build_deterministic_plan(goal, mission_id="m1", source="goal.md")

    assigned = {a for t in planned.feature_tasks for a in t.validation_assertion_ids}
    assert assigned == {a.id for a in planned.assertions}
    for assertion in planned.assertions:
        assert assertion.applicable_feature_task_ids
    for task in planned.feature_tasks:
        assert len(task.validation_assertion_ids) <= 3
