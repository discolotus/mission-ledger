from agent_orchestrator.core.planner_prompt import render_planner_prompt


def test_planner_prompt_contains_source_specs_schema_and_approval_guardrail():
    prompt = render_planner_prompt(
        goal="Export CSV",
        repo_map="src/agent_orchestrator",
        specs={"specs/planning-system.md": "Planning must happen before implementation."},
        debt_links=("TD-001",),
    )

    assert "Export CSV" in prompt
    assert "src/agent_orchestrator" in prompt
    assert "specs/planning-system.md" in prompt
    assert "TD-001" in prompt
    assert '"validation_assertions"' in prompt
    assert "explicitly approves" in prompt
    assert "do not implement code" in prompt.lower()


def test_planner_prompt_requires_atomic_feature_tasks():
    prompt = render_planner_prompt(goal="Build a thing")
    assert "atomic" in prompt
    assert "at most three validation assertions" in prompt
    assert "split" in prompt.lower()
