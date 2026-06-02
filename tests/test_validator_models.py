"""Tests for AssertionVerdict and ValidatorRun models."""

from pathlib import Path

from agent_orchestrator.core.models import AssertionVerdict, ValidatorRun


def test_assertion_verdict_pass_serialization() -> None:
    v = AssertionVerdict(assertion_id="AC-001", status="pass", reason="all good", evidence="test output", required=True)
    d = v.to_json()
    assert d["assertion_id"] == "AC-001"
    assert d["status"] == "pass"
    assert d["reason"] == "all good"
    assert d["evidence"] == "test output"
    assert d["required"] is True


def test_assertion_verdict_fail_serialization() -> None:
    v = AssertionVerdict(assertion_id="AC-002", status="fail", reason="missing feature", required=True)
    d = v.to_json()
    assert d["status"] == "fail"
    assert d["required"] is True


def test_assertion_verdict_unknown_serialization() -> None:
    v = AssertionVerdict(assertion_id="AC-003", status="unknown", required=False)
    d = v.to_json()
    assert d["status"] == "unknown"
    assert d["required"] is False


def test_validator_run_pass_serialization() -> None:
    verdicts = (
        AssertionVerdict("AC-001", "pass"),
        AssertionVerdict("AC-002", "pass"),
    )
    vr = ValidatorRun(
        status="pass",
        verdicts=verdicts,
        summary="all assertions passed",
        repair_required=False,
    )
    d = vr.to_json()
    assert d["status"] == "pass"
    assert len(d["verdicts"]) == 2
    assert d["summary"] == "all assertions passed"
    assert d["repair_required"] is False
    assert d["errors"] == []
    assert d["raw_output_path"] is None


def test_validator_run_fail_with_repair_instructions() -> None:
    verdicts = (AssertionVerdict("AC-001", "fail", reason="not implemented"),)
    vr = ValidatorRun(
        status="failed",
        verdicts=verdicts,
        summary="AC-001 not implemented",
        repair_required=True,
        repair_instructions="implement the feature",
        raw_output_path=Path("/tmp/validator.json"),
        errors=(),
    )
    d = vr.to_json()
    assert d["status"] == "failed"
    assert d["repair_required"] is True
    assert d["repair_instructions"] == "implement the feature"
    assert d["raw_output_path"] == "/tmp/validator.json"


def test_validator_run_with_errors() -> None:
    vr = ValidatorRun(
        status="failed",
        verdicts=(),
        errors=("malformed JSON", "unknown assertion ID: AC-999"),
    )
    d = vr.to_json()
    assert d["errors"] == ["malformed JSON", "unknown assertion ID: AC-999"]
    assert d["verdicts"] == []
