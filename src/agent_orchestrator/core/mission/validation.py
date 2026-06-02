"""Mission milestone validation aggregation."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

from agent_orchestrator.core.models import AssertionVerdict


@dataclass(frozen=True)
class MilestoneVerdict:
    mission_id: str
    milestone_id: str
    status: str
    required_passed: tuple[str, ...] = ()
    required_failed: tuple[str, ...] = ()
    required_unknown: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()

    def to_json(self) -> dict[str, object]:
        return {
            "schema_version": "1",
            "mission_id": self.mission_id,
            "milestone_id": self.milestone_id,
            "status": self.status,
            "required_passed": list(self.required_passed),
            "required_failed": list(self.required_failed),
            "required_unknown": list(self.required_unknown),
            "warnings": list(self.warnings),
        }


def aggregate_milestone_verdict(
    *,
    mission_dir: Path,
    mission_id: str,
    milestone_id: str,
    required_assertion_ids: tuple[str, ...],
    run_json_paths: tuple[Path, ...],
    strict_unknown: bool = True,
) -> MilestoneVerdict:
    """Aggregate validator verdicts from feature run.json files and persist milestone-verdict.json."""

    latest: dict[str, AssertionVerdict] = {}
    warnings: list[str] = []
    for path in run_json_paths:
        if not path.exists():
            warnings.append(f"missing run json: {path}")
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        validator = data.get("validator_run") or {}
        for raw in validator.get("verdicts", []) if isinstance(validator, dict) else []:
            assertion_id = str(raw.get("assertion_id", ""))
            if assertion_id:
                latest[assertion_id] = AssertionVerdict(
                    assertion_id=assertion_id,
                    status=str(raw.get("status", "unknown")),  # type: ignore[arg-type]
                    reason=str(raw.get("reason", "")),
                    evidence=str(raw.get("evidence", "")),
                    required=bool(raw.get("required", True)),
                )

    passed: list[str] = []
    failed: list[str] = []
    unknown: list[str] = []
    for assertion_id in required_assertion_ids:
        verdict = latest.get(assertion_id)
        if verdict is None or verdict.status == "unknown":
            unknown.append(assertion_id)
        elif verdict.status == "fail":
            failed.append(assertion_id)
        elif verdict.status == "pass":
            passed.append(assertion_id)
        else:
            unknown.append(assertion_id)

    if failed:
        status = "needs_repair"
    elif unknown and strict_unknown:
        status = "blocked"
    else:
        status = "passed"
        if unknown:
            warnings.append("unknown required assertions ignored because strict mode is disabled")

    verdict = MilestoneVerdict(
        mission_id=mission_id,
        milestone_id=milestone_id,
        status=status,
        required_passed=tuple(passed),
        required_failed=tuple(failed),
        required_unknown=tuple(unknown),
        warnings=tuple(warnings),
    )
    _write_json(mission_dir / "milestone-verdict.json", verdict.to_json())
    _update_validation_contract_ledger(mission_dir, latest)
    return verdict


def _update_validation_contract_ledger(mission_dir: Path, latest: dict[str, AssertionVerdict]) -> None:
    """Write latest validator statuses/evidence into validation_contract.json."""

    if not latest:
        return
    path = mission_dir / "validation_contract.json"
    if not path.exists():
        return
    data = json.loads(path.read_text(encoding="utf-8"))
    assertions = data.get("assertions")
    if not isinstance(assertions, list):
        return
    changed = False
    for assertion in assertions:
        if not isinstance(assertion, dict):
            continue
        assertion_id = str(assertion.get("id", ""))
        verdict = latest.get(assertion_id)
        if verdict is None:
            continue
        assertion["status"] = verdict.status
        evidence = list(assertion.get("evidence", [])) if isinstance(assertion.get("evidence"), list) else []
        if verdict.evidence and verdict.evidence not in evidence:
            evidence.append(verdict.evidence)
        assertion["evidence"] = evidence
        assertion["latest_verdict"] = verdict.to_json()
        changed = True
    if changed:
        _write_json(path, data)


def _write_json(path: Path, data: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)
