"""Advisory harness subtraction audits over recorded run artifacts."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Mapping


@dataclass(frozen=True)
class AuditFinding:
    code: str
    severity: str
    message: str
    run_id: str | None = None

    def to_json(self) -> dict[str, object]:
        return {
            "code": self.code,
            "severity": self.severity,
            "message": self.message,
            "run_id": self.run_id,
        }


@dataclass(frozen=True)
class AuditReport:
    run_count: int
    findings: tuple[AuditFinding, ...]

    def to_json(self) -> dict[str, object]:
        return {
            "run_count": self.run_count,
            "findings": [finding.to_json() for finding in self.findings],
        }


def audit_runs(runs: Iterable[Mapping[str, object]]) -> AuditReport:
    """Return advisory findings for low-signal or mismatched harness settings."""

    findings: list[AuditFinding] = []
    run_count = 0
    for run in runs:
        run_count += 1
        run_id = str(run.get("run_id") or "")
        run_dir_value = run.get("run_dir")
        if not isinstance(run_dir_value, str):
            continue
        run_json = _load_run_json(Path(run_dir_value) / "run.json")
        if not run_json:
            findings.append(AuditFinding("missing-run-json", "warning", "run has no readable run.json", run_id))
            continue
        effective = run_json.get("effective_config")
        if not isinstance(effective, dict):
            continue
        validation_contract = _as_list(run_json.get("issue"), "validation_contract")
        required_assertions = [
            item
            for item in validation_contract
            if isinstance(item, dict) and item.get("required", True)
        ]
        validator_agent = effective.get("validator_agent") or effective.get("validation", {})
        if effective.get("validator_agent") and not required_assertions:
            findings.append(
                AuditFinding(
                    "validator-without-required-assertions",
                    "info",
                    "validator is configured but the run has no required validation assertions",
                    run_id,
                )
            )
        if effective.get("behavior_check_count", 0) and not _behavior_assertions(validation_contract):
            findings.append(
                AuditFinding(
                    "behavior-without-behavior-assertions",
                    "info",
                    "behavior checks ran without behavior-targeted assertions",
                    run_id,
                )
            )
        if effective.get("repair_enabled") and not effective.get("validator_agent"):
            findings.append(
                AuditFinding(
                    "repair-without-validator",
                    "warning",
                    "repair is enabled but no validator agent is configured to request repair",
                    run_id,
                )
            )
        if effective.get("artifact_delivery_target_count", 0) and not run_json.get("behavior_artifact_manifest_path"):
            findings.append(
                AuditFinding(
                    "delivery-without-behavior-artifacts",
                    "info",
                    "artifact delivery is configured but no behavior artifact manifest was produced",
                    run_id,
                )
            )
        if validator_agent and run_json.get("validator_run") is None:
            findings.append(
                AuditFinding(
                    "configured-validator-not-run",
                    "warning",
                    "effective config includes a validator but run.json has no validator output",
                    run_id,
                )
            )
    return AuditReport(run_count=run_count, findings=tuple(findings))


def render_audit_markdown(report: AuditReport) -> str:
    lines = ["# Harness Subtraction Audit", "", f"Runs inspected: `{report.run_count}`", ""]
    if not report.findings:
        lines.append("No low-signal harness settings detected.")
        return "\n".join(lines) + "\n"
    lines.extend(["| Severity | Code | Run | Message |", "|----------|------|-----|---------|"])
    for finding in report.findings:
        lines.append(
            f"| `{finding.severity}` | `{finding.code}` | `{finding.run_id or '-'}` | {finding.message} |"
        )
    return "\n".join(lines) + "\n"


def _load_run_json(path: Path) -> dict[str, object]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _as_list(container: object, key: str) -> list[object]:
    if isinstance(container, dict):
        value = container.get(key)
        return value if isinstance(value, list) else []
    if isinstance(container, list):
        return container
    return []


def _behavior_assertions(assertions: list[object]) -> bool:
    for item in assertions:
        if not isinstance(item, dict):
            continue
        method = str(item.get("method") or "").lower()
        statement = str(item.get("statement") or "").lower()
        if "behavior" in method or "ui" in method or "browser" in method:
            return True
        if any(term in statement for term in ("screenshot", "browser", "ui", "user-visible")):
            return True
    return False
