"""Mission-specific run lookup helpers."""

from __future__ import annotations

from agent_orchestrator.core.mission.models import FeatureTaskRecord, MilestoneRecord
from agent_orchestrator.core.run_store import RunStore


def referenced_run_ids(
    milestones: tuple[MilestoneRecord, ...],
    feature_tasks: tuple[FeatureTaskRecord, ...],
) -> set[str]:
    ids: set[str] = set()
    for milestone in milestones:
        ids.update(milestone.run_refs)
    for task in feature_tasks:
        ids.update(task.latest_run_refs)
    return {run_id for run_id in ids if run_id}


def load_relevant_runs(
    run_store: RunStore,
    *,
    mission_id: str,
    milestones: tuple[MilestoneRecord, ...],
    feature_tasks: tuple[FeatureTaskRecord, ...],
    run_limit: int,
) -> tuple[dict[str, object], ...]:
    """Load mission runs plus directly referenced runs without unrelated recency loss."""

    mission_runs = run_store.list_runs_for_mission(mission_id, limit=max(1, run_limit))
    seen = {str(run.get("run_id")) for run in mission_runs}
    missing_refs = referenced_run_ids(milestones, feature_tasks) - seen
    referenced_runs = run_store.get_runs_by_ids(missing_refs)
    merged: list[dict[str, object]] = []
    emitted: set[str] = set()
    for run in [*mission_runs, *referenced_runs]:
        run_id = str(run.get("run_id"))
        if run_id in emitted:
            continue
        merged.append(run)
        emitted.add(run_id)
    return tuple(merged)
