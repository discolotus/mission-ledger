"""Tests for parse_validator_output."""

import json
from pathlib import Path

from agent_orchestrator.core.models import ValidationAssertion
from agent_orchestrator.core.validator import parse_validator_output


def _assertions() -> tuple[ValidationAssertion, ...]:
    return (
        ValidationAssertion(id="AC-001", statement="Feature works", source="test", required=True),
        ValidationAssertion(id="AC-002", statement="Tests pass", source="test", required=False),
    )


def _write(tmp_path: Path, data: object) -> Path:
    p = tmp_path / "validator.json"
    p.write_text(json.dumps(data))
    return p


def test_missing_file(tmp_path: Path) -> None:
    result = parse_validator_output(tmp_path / "validator.json", _assertions())
    assert result.status == "failed"
    assert any("missing" in e for e in result.errors)
    assert result.verdicts == ()


def test_malformed_json(tmp_path: Path) -> None:
    p = tmp_path / "validator.json"
    p.write_text("not-json{{{")
    result = parse_validator_output(p, _assertions())
    assert result.status == "failed"
    assert any("malformed JSON" in e for e in result.errors)


def test_non_object_root(tmp_path: Path) -> None:
    p = _write(tmp_path, [1, 2, 3])
    result = parse_validator_output(p, _assertions())
    assert result.status == "failed"
    assert any("JSON object" in e for e in result.errors)


def test_unknown_assertion_id(tmp_path: Path) -> None:
    p = _write(tmp_path, {
        "summary": "ok",
        "verdicts": [{"assertion_id": "AC-999", "status": "pass"}],
    })
    result = parse_validator_output(p, _assertions())
    # AC-999 unknown, AC-001 missing (required), so status=failed
    assert "unknown assertion ID: AC-999" in result.errors
    # AC-001 required, not reported -> unknown -> no required fail yet; AC-002 also missing
    # both are "unknown", neither is "fail", so no required fail
    assert result.status == "pass"  # unknown is not fail


def test_missing_required_assertion_becomes_unknown(tmp_path: Path) -> None:
    # Only report AC-002, not AC-001 (required)
    p = _write(tmp_path, {
        "summary": "partial",
        "verdicts": [{"assertion_id": "AC-002", "status": "pass"}],
    })
    result = parse_validator_output(p, _assertions())
    # AC-001 not reported -> unknown
    ac001 = next(v for v in result.verdicts if v.assertion_id == "AC-001")
    assert ac001.status == "unknown"
    assert ac001.required is True
    # unknown required is NOT a fail by default
    assert result.status == "pass"


def test_required_fail_makes_status_failed(tmp_path: Path) -> None:
    p = _write(tmp_path, {
        "summary": "failed",
        "verdicts": [
            {"assertion_id": "AC-001", "status": "fail", "reason": "not done"},
            {"assertion_id": "AC-002", "status": "pass"},
        ],
    })
    result = parse_validator_output(p, _assertions())
    assert result.status == "failed"
    assert result.repair_required is True


def test_all_pass(tmp_path: Path) -> None:
    p = _write(tmp_path, {
        "summary": "all good",
        "verdicts": [
            {"assertion_id": "AC-001", "status": "pass", "evidence": "tests passed"},
            {"assertion_id": "AC-002", "status": "pass"},
        ],
    })
    result = parse_validator_output(p, _assertions())
    assert result.status == "pass"
    assert result.repair_required is False
    assert result.errors == ()


def test_optional_fail_does_not_block(tmp_path: Path) -> None:
    p = _write(tmp_path, {
        "summary": "partial",
        "verdicts": [
            {"assertion_id": "AC-001", "status": "pass"},
            {"assertion_id": "AC-002", "status": "fail", "reason": "optional failed"},
        ],
    })
    result = parse_validator_output(p, _assertions())
    # AC-002 is optional so fail doesn't block
    assert result.status == "pass"


def test_repair_instructions_preserved(tmp_path: Path) -> None:
    p = _write(tmp_path, {
        "summary": "needs work",
        "repair_instructions": "add missing tests",
        "verdicts": [{"assertion_id": "AC-001", "status": "fail"}],
    })
    result = parse_validator_output(p, _assertions())
    assert result.repair_instructions == "add missing tests"


def test_empty_assertions_all_pass(tmp_path: Path) -> None:
    p = _write(tmp_path, {"summary": "ok", "verdicts": []})
    result = parse_validator_output(p, ())
    assert result.status == "pass"
    assert result.verdicts == ()
