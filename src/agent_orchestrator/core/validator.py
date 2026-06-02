"""Parse and validate validator agent JSON output into host-owned models."""

from __future__ import annotations

import json
from pathlib import Path

from agent_orchestrator.core.models import AssertionVerdict, ValidationAssertion, ValidatorRun


def parse_validator_output(
    path: Path,
    assertions: tuple[ValidationAssertion, ...],
) -> ValidatorRun:
    """Convert validator-authored JSON at *path* into a host-owned ValidatorRun.

    - Malformed or missing JSON is not a pass; produces a failed run with errors.
    - Unknown assertion IDs are recorded as errors but raw output is preserved.
    - Required assertions missing from validator output are marked unknown.
    """
    known_ids = {a.id: a for a in assertions}
    errors: list[str] = []
    raw_output_path: Path | None = None

    if not path.exists():
        return ValidatorRun(
            status="failed",
            verdicts=(),
            errors=(f"validator output missing: {path}",),
        )

    raw_output_path = path

    try:
        data = json.loads(path.read_text())
    except json.JSONDecodeError as exc:
        return ValidatorRun(
            status="failed",
            verdicts=(),
            raw_output_path=raw_output_path,
            errors=(f"malformed JSON: {exc}",),
        )

    if not isinstance(data, dict):
        return ValidatorRun(
            status="failed",
            verdicts=(),
            raw_output_path=raw_output_path,
            errors=("validator output must be a JSON object",),
        )

    summary = str(data.get("summary", ""))
    repair_instructions = str(data.get("repair_instructions", ""))
    raw_verdicts = data.get("verdicts", [])

    if not isinstance(raw_verdicts, list):
        errors.append("verdicts must be a JSON array")
        raw_verdicts = []

    seen_ids: set[str] = set()
    verdicts: list[AssertionVerdict] = []

    for item in raw_verdicts:
        if not isinstance(item, dict):
            errors.append(f"verdict item must be an object, got: {type(item).__name__}")
            continue
        aid = item.get("assertion_id", "")
        if not isinstance(aid, str) or not aid:
            errors.append("verdict missing assertion_id")
            continue
        if aid not in known_ids:
            errors.append(f"unknown assertion ID: {aid}")
            continue
        status_raw = item.get("status", "unknown")
        if status_raw not in ("pass", "fail", "unknown"):
            errors.append(f"invalid verdict status for {aid}: {status_raw!r}")
            status_raw = "unknown"
        seen_ids.add(aid)
        assertion = known_ids[aid]
        verdicts.append(
            AssertionVerdict(
                assertion_id=aid,
                status=status_raw,  # type: ignore[arg-type]
                reason=str(item.get("reason", "")),
                evidence=str(item.get("evidence", "")),
                required=assertion.required,
            )
        )

    # Fill in missing assertions as unknown
    for aid, assertion in known_ids.items():
        if aid not in seen_ids:
            verdicts.append(
                AssertionVerdict(
                    assertion_id=aid,
                    status="unknown",
                    reason="not reported by validator",
                    required=assertion.required,
                )
            )

    any_fail = any(v.status == "fail" and v.required for v in verdicts)
    overall = "failed" if any_fail else "pass"
    repair_required = any_fail or bool(data.get("repair_required", False))

    return ValidatorRun(
        status=overall,  # type: ignore[arg-type]
        verdicts=tuple(verdicts),
        summary=summary,
        repair_required=repair_required,
        repair_instructions=repair_instructions,
        raw_output_path=raw_output_path,
        errors=tuple(errors),
    )
