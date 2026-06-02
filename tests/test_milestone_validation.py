"""Tests for milestone validation aggregation."""

import json

from agent_orchestrator.core.mission.validation import aggregate_milestone_verdict


def _run_json(path, verdicts):
    path.write_text(json.dumps({"validator_run": {"verdicts": verdicts}}))
    return path


def test_milestone_verdict_passes_when_required_pass(tmp_path):
    run = _run_json(tmp_path / "run.json", [{"assertion_id": "AC-1", "status": "pass", "required": True}])
    verdict = aggregate_milestone_verdict(
        mission_dir=tmp_path,
        mission_id="m1",
        milestone_id="M001",
        required_assertion_ids=("AC-1",),
        run_json_paths=(run,),
    )
    assert verdict.status == "passed"
    assert json.loads((tmp_path / "milestone-verdict.json").read_text())["status"] == "passed"


def test_milestone_verdict_failed_required_needs_repair(tmp_path):
    run = _run_json(tmp_path / "run.json", [{"assertion_id": "AC-1", "status": "fail", "required": True}])
    verdict = aggregate_milestone_verdict(
        mission_dir=tmp_path,
        mission_id="m1",
        milestone_id="M001",
        required_assertion_ids=("AC-1",),
        run_json_paths=(run,),
    )
    assert verdict.status == "needs_repair"
    assert verdict.required_failed == ("AC-1",)


def test_milestone_verdict_unknown_blocks_only_when_strict(tmp_path):
    run = _run_json(tmp_path / "run.json", [])
    strict = aggregate_milestone_verdict(
        mission_dir=tmp_path,
        mission_id="m1",
        milestone_id="M001",
        required_assertion_ids=("AC-1",),
        run_json_paths=(run,),
        strict_unknown=True,
    )
    relaxed = aggregate_milestone_verdict(
        mission_dir=tmp_path,
        mission_id="m1",
        milestone_id="M001",
        required_assertion_ids=("AC-1",),
        run_json_paths=(run,),
        strict_unknown=False,
    )
    assert strict.status == "blocked"
    assert relaxed.status == "passed"
    assert relaxed.warnings
