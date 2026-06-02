from agent_orchestrator.core.models import FeatureTask, MissionApproval, MissionMilestone, MissionPlan


def test_mission_plan_round_trips_stable_ids():
    plan = MissionPlan(
        mission_id="export-csv-v1",
        title="Export CSV",
        goal="Add CSV export",
        source="docs/goal.md",
        milestone_ids=("M001",),
        feature_task_ids=("F001",),
        validation_assertion_ids=("A001",),
    )

    assert MissionPlan.from_json(plan.to_json()) == plan


def test_feature_task_round_trips_scope_and_assertions():
    task = FeatureTask(
        feature_task_id="F001",
        milestone_id="M001",
        title="Add export button",
        objective="Users can export CSV",
        scope="UI and endpoint wiring",
        non_goals=("No PDF export",),
        validation_assertion_ids=("A001",),
    )

    restored = FeatureTask.from_json(task.to_json())

    assert restored.feature_task_id == "F001"
    assert restored.validation_assertion_ids == ("A001",)
    assert restored.non_goals == ("No PDF export",)


def test_milestone_and_approval_round_trip():
    milestone = MissionMilestone(
        milestone_id="M001",
        title="CSV export",
        objective="Land the export workflow",
        feature_task_ids=("F001",),
    )
    approval = MissionApproval(approved_by="Tanner", approved_at="2026-05-14T00:00:00Z", notes="ship it")

    assert MissionMilestone.from_json(milestone.to_json()) == milestone
    assert MissionApproval.from_json(approval.to_json()) == approval
