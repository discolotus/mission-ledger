from pathlib import Path

from agent_orchestrator.core import models as core_models
from agent_orchestrator.core.models import NormalizedIssue
from agent_orchestrator.core.run import models as run_models


def test_core_models_reexports_canonical_run_models() -> None:
    assert core_models.Artifact is run_models.Artifact
    assert core_models.Handoff is run_models.Handoff
    assert core_models.WorkerAttempt is run_models.WorkerAttempt
    assert core_models.RunConfig is run_models.RunConfig
    assert core_models.RunResult is run_models.RunResult
    assert core_models.DEFAULT_AGENT_MAX_TURNS == run_models.DEFAULT_AGENT_MAX_TURNS
    assert core_models.MAX_WORKER_RETRY_ATTEMPTS == run_models.MAX_WORKER_RETRY_ATTEMPTS


def test_run_result_serializes_from_canonical_module(tmp_path: Path) -> None:
    issue = NormalizedIssue(
        source="local",
        external_id="TASK-1",
        title="Task",
        body="Do the thing.",
    )
    artifact = run_models.Artifact("log", "Agent log", tmp_path / "agent.log")
    result = run_models.RunResult(
        issue=issue,
        agent="noop",
        status="pass",
        workspace=tmp_path / "workspace",
        run_dir=tmp_path / "run",
        branch="runner/task",
        base_sha="base",
        head_sha="head",
        command=("noop",),
        agent_exit_code=0,
        timed_out=False,
        validation={"git diff --check": 0},
        diff_stat="",
        changed_files=("src/app.py",),
        artifacts=(artifact,),
    )

    data = result.to_json()

    assert data["issue"]["external_id"] == "TASK-1"
    assert data["artifacts"][0]["label"] == "Agent log"
    assert data["changed_files"] == ["src/app.py"]
