from pathlib import Path

from agent_orchestrator.core.models import (
    Artifact,
    ArtifactDelivery,
    AssertionVerdict,
    BehaviorArtifact,
    BehaviorArtifactManifest,
    BehaviorResult,
    NormalizedIssue,
    RunResult,
    ValidationAssertion,
    ValidatorRun,
)
from agent_orchestrator.core.proof_gates import can_close_done, can_mark_review, can_publish_evidence


def make_result(tmp_path: Path, **overrides) -> RunResult:
    run_dir = tmp_path / "run"
    run_dir.mkdir(parents=True, exist_ok=True)
    evidence = run_dir / "evidence.md"
    evidence.write_text("proof")
    data = dict(
        issue=NormalizedIssue(source="local", external_id="T-1", title="t", body="b"),
        agent="noop",
        status="pass",
        workspace=tmp_path / "ws",
        run_dir=run_dir,
        branch="b",
        base_sha="base",
        head_sha="head",
        command=("noop",),
        agent_exit_code=0,
        timed_out=False,
        validation={"true": 0},
        diff_stat="",
        changed_files=(),
        artifacts=(Artifact("evidence", "Evidence", evidence),),
    )
    data.update(overrides)
    return RunResult(**data)


def test_publish_review_close_pass_with_evidence(tmp_path: Path) -> None:
    result = make_result(tmp_path)
    assert can_publish_evidence(result).allowed
    assert can_mark_review(result).allowed
    assert can_close_done(result).allowed


def test_blocks_failed_unknown_validator_and_missing_evidence(tmp_path: Path) -> None:
    validator = ValidatorRun(status="pass", verdicts=(AssertionVerdict("AC-1", "unknown", required=True),))
    result = make_result(tmp_path, validator_run=validator)
    assert not can_publish_evidence(result).allowed
    missing = make_result(tmp_path / "missing", artifacts=(Artifact("evidence", "Evidence", tmp_path / "nope.md"),))
    decision = can_mark_review(missing)
    assert not decision.allowed
    assert "evidence path does not exist" in decision.message


def test_blocks_missing_required_validator_verdict(tmp_path: Path) -> None:
    issue = NormalizedIssue(
        source="local",
        external_id="T-1",
        title="t",
        body="b",
        validation_contract=(ValidationAssertion(id="AC-1", statement="must pass", source="test"),),
    )
    result = make_result(tmp_path, issue=issue)

    decision = can_mark_review(result)

    assert not decision.allowed
    assert "required validator verdicts are missing" in decision.message


def test_behavior_checks_required_when_configured(tmp_path: Path) -> None:
    result = make_result(tmp_path, behavior_results=(BehaviorResult(name="ui", status="failed", command="test"),))
    assert not can_close_done(result).allowed


def test_delivery_failures_block_required_and_warn_optional(tmp_path: Path) -> None:
    run_dir = tmp_path / "run-delivery"
    run_dir.mkdir()
    manifest_path = run_dir / "manifest.json"
    manifest = BehaviorArtifactManifest(
        schema_version="1",
        run_id="r",
        artifacts=(BehaviorArtifact(
            artifact_id="a1",
            run_id="r",
            kind="screenshot",
            media_type="image",
            capture_status="captured",
            canonical_path="local.png",
            delivery=(ArtifactDelivery(target="linear", status="failed", error="boom"),),
        ),),
    )
    import json
    manifest_path.write_text(json.dumps(manifest.to_json()))
    result = make_result(tmp_path, behavior_artifact_manifest_path=manifest_path)
    assert not can_close_done(result).allowed
    optional = can_close_done(result, optional_delivery_targets=("linear",))
    assert optional.allowed
    assert optional.warnings
