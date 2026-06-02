from pathlib import Path

from agent_orchestrator.core.evidence import generate_evidence
from agent_orchestrator.core.models import Artifact, NormalizedIssue, RunResult
from agent_orchestrator.issue_sources.lifecycle import TrackerMutationResult


def test_run_result_json_includes_tracker_mutations(tmp_path: Path) -> None:
    result = _result(tmp_path, (TrackerMutationResult(status="blocked_by_policy", action="close_done", message="missing evidence"),))
    data = result.to_json()
    assert data["tracker_mutations"][0]["status"] == "blocked_by_policy"
    assert data["tracker_mutations"][0]["action"] == "close_done"


def test_evidence_renders_tracker_lifecycle_section(tmp_path: Path) -> None:
    result = _result(tmp_path, (
        TrackerMutationResult(status="success", action="move_to_review", external_url="https://linear/issue", message="review"),
        TrackerMutationResult(status="blocked_by_policy", action="close_done", message="run status is failed", errors=("run status is failed",)),
    ))
    text = generate_evidence(result)
    assert "## Tracker lifecycle" in text
    assert "`move_to_review`" in text
    assert "`blocked_by_policy`" in text


def _result(tmp_path: Path, mutations) -> RunResult:
    evidence = tmp_path / "evidence.md"
    evidence.write_text("proof")
    return RunResult(
        issue=NormalizedIssue(source="local", external_id="T", title="t", body="b"),
        agent="noop",
        status="pass",
        workspace=tmp_path,
        run_dir=tmp_path,
        branch="b",
        base_sha="base",
        head_sha="head",
        command=("noop",),
        agent_exit_code=0,
        timed_out=False,
        validation={},
        diff_stat="",
        changed_files=(),
        artifacts=(Artifact("evidence", "Evidence", evidence),),
        tracker_mutations=mutations,
    )
