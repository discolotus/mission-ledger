import json
from pathlib import Path

from agent_orchestrator.core.handoff import load_and_validate_handoff, validate_handoff_data


def valid_handoff() -> dict[str, object]:
    return {
        "schema_version": "1",
        "completed": ["Added export"],
        "not_completed": [],
        "commands_run": [{"command": "python3 -m pytest", "exit_code": 0}],
        "files_changed": ["src/export.py"],
        "acceptance_criteria_status": [
            {"id": "AC-001", "status": "pass", "evidence": "pytest passed"}
        ],
        "risks": [],
        "followups": [],
        "procedure_compliance": {"stayed_in_workspace": True, "no_secret_access": True},
    }


def test_load_and_validate_handoff_missing_file(tmp_path: Path) -> None:
    result = load_and_validate_handoff(tmp_path / "handoff.json")

    assert result.present is False
    assert result.valid is False
    assert result.data is None
    assert "missing" in result.errors[0]


def test_load_and_validate_handoff_malformed_json(tmp_path: Path) -> None:
    path = tmp_path / "handoff.json"
    path.write_text("not-json")

    result = load_and_validate_handoff(path)

    assert result.present is True
    assert result.valid is False
    assert "invalid JSON" in result.errors[0]


def test_load_and_validate_handoff_valid(tmp_path: Path) -> None:
    path = tmp_path / "handoff.json"
    path.write_text(json.dumps(valid_handoff()))

    result = load_and_validate_handoff(path)

    assert result.present is True
    assert result.valid is True
    assert result.data == valid_handoff()
    assert result.errors == ()


def test_validate_handoff_data_reports_schema_errors() -> None:
    errors = validate_handoff_data(
        {
            "schema_version": "2",
            "completed": ["done", 123],
            "commands_run": [{"command": "", "exit_code": "zero"}],
            "acceptance_criteria_status": [{"id": "", "status": "maybe"}],
        }
    )

    assert "missing required field: not_completed" in errors
    assert "missing required field: risks" in errors
    assert "missing required field: followups" in errors
    assert "unsupported schema_version: '2'; expected '1'" in errors
    assert "completed[1] must be a string" in errors
    assert "commands_run[0].command must be a non-empty string" in errors
    assert "commands_run[0].exit_code must be an integer or null" in errors
    assert "acceptance_criteria_status[0].id must be a non-empty string" in errors
