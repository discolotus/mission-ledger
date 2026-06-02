"""Worker handoff schema validation."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

REQUIRED_FIELDS = (
    "schema_version",
    "completed",
    "not_completed",
    "commands_run",
    "risks",
    "followups",
    "acceptance_criteria_status",
)
SUPPORTED_SCHEMA_VERSION = "1"


@dataclass(frozen=True)
class HandoffValidationResult:
    """Result of validating a worker-authored handoff file."""

    present: bool
    valid: bool
    data: dict[str, object] | None = None
    errors: tuple[str, ...] = ()


def load_and_validate_handoff(path: Path) -> HandoffValidationResult:
    """Load and validate a `handoff.json` file."""

    if not path.exists():
        return HandoffValidationResult(present=False, valid=False, errors=("handoff.json missing",))

    try:
        raw = json.loads(path.read_text())
    except json.JSONDecodeError as exc:
        return HandoffValidationResult(present=True, valid=False, errors=(f"invalid JSON: {exc}",))

    if not isinstance(raw, dict):
        return HandoffValidationResult(
            present=True,
            valid=False,
            errors=("handoff.json root must be an object",),
        )

    errors = validate_handoff_data(raw)
    return HandoffValidationResult(
        present=True,
        valid=not errors,
        data=raw,
        errors=tuple(errors),
    )


def validate_handoff_data(data: dict[str, Any]) -> tuple[str, ...]:
    """Return schema validation errors for handoff data."""

    errors: list[str] = []
    for field in REQUIRED_FIELDS:
        if field not in data:
            errors.append(f"missing required field: {field}")

    schema_version = data.get("schema_version")
    if schema_version is not None and schema_version != SUPPORTED_SCHEMA_VERSION:
        errors.append(
            f"unsupported schema_version: {schema_version!r}; expected {SUPPORTED_SCHEMA_VERSION!r}"
        )

    for field in ("completed", "not_completed", "risks", "followups"):
        _require_list_of_strings(data, field, errors)

    _require_commands_run(data, errors)
    _require_acceptance_criteria_status(data, errors)

    files_changed = data.get("files_changed")
    if files_changed is not None:
        _require_list_of_strings(data, "files_changed", errors)

    procedure_compliance = data.get("procedure_compliance")
    if procedure_compliance is not None and not isinstance(procedure_compliance, dict):
        errors.append("procedure_compliance must be an object when provided")

    return tuple(errors)


def _require_list_of_strings(data: dict[str, Any], field: str, errors: list[str]) -> None:
    value = data.get(field)
    if value is None:
        return
    if not isinstance(value, list):
        errors.append(f"{field} must be an array")
        return
    for index, item in enumerate(value):
        if not isinstance(item, str):
            errors.append(f"{field}[{index}] must be a string")


def _require_commands_run(data: dict[str, Any], errors: list[str]) -> None:
    value = data.get("commands_run")
    if value is None:
        return
    if not isinstance(value, list):
        errors.append("commands_run must be an array")
        return
    for index, item in enumerate(value):
        if not isinstance(item, dict):
            errors.append(f"commands_run[{index}] must be an object")
            continue
        command = item.get("command")
        exit_code = item.get("exit_code")
        if not isinstance(command, str) or not command.strip():
            errors.append(f"commands_run[{index}].command must be a non-empty string")
        if exit_code is not None and not isinstance(exit_code, int):
            errors.append(f"commands_run[{index}].exit_code must be an integer or null")


def _require_acceptance_criteria_status(data: dict[str, Any], errors: list[str]) -> None:
    value = data.get("acceptance_criteria_status")
    if value is None:
        return
    if not isinstance(value, list):
        errors.append("acceptance_criteria_status must be an array")
        return
    allowed = {"pass", "fail", "unknown", "waived", "untested"}
    for index, item in enumerate(value):
        if not isinstance(item, dict):
            errors.append(f"acceptance_criteria_status[{index}] must be an object")
            continue
        assertion_id = item.get("id")
        status = item.get("status")
        if not isinstance(assertion_id, str) or not assertion_id.strip():
            errors.append(f"acceptance_criteria_status[{index}].id must be a non-empty string")
        if status not in allowed:
            errors.append(
                f"acceptance_criteria_status[{index}].status must be one of {sorted(allowed)}"
            )
