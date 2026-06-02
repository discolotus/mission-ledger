"""Proof gates for tracker publishing and lifecycle mutation."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from agent_orchestrator.core.models import BehaviorArtifactManifest
from agent_orchestrator.core.run.models import RunResult
from agent_orchestrator.core.evidence import _load_manifest


@dataclass(frozen=True)
class ProofGateResult:
    allowed: bool
    reasons: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()

    @property
    def message(self) -> str:
        return "; ".join(self.reasons or self.warnings) or "allowed"

    def __bool__(self) -> bool:
        return self.allowed


def can_publish_evidence(run_result: RunResult) -> ProofGateResult:
    """Evidence may be published only for a passing run with an evidence file."""

    return _base_gate(run_result, require_validator=True, require_behavior=True, require_evidence=True)


def can_mark_review(run_result: RunResult) -> ProofGateResult:
    """Review transition requires the same proof as evidence publication."""

    return _base_gate(run_result, require_validator=True, require_behavior=True, require_evidence=True)


def can_close_done(
    run_result: RunResult,
    *,
    required_delivery_targets: tuple[str, ...] | None = None,
    optional_delivery_targets: tuple[str, ...] = (),
    require_publisher_delivery: bool = True,
) -> ProofGateResult:
    """Done transition additionally requires required publisher delivery to succeed."""

    base = _base_gate(run_result, require_validator=True, require_behavior=True, require_evidence=True)
    reasons = list(base.reasons)
    warnings = list(base.warnings)
    if require_publisher_delivery:
        manifest = _manifest_for(run_result)
        required = set(required_delivery_targets or ())
        optional = set(optional_delivery_targets)
        if manifest:
            for artifact in manifest.artifacts:
                for delivery in artifact.delivery:
                    if delivery.status != "failed":
                        continue
                    msg = f"artifact delivery failed for {artifact.artifact_id} to {delivery.target}: {delivery.error or 'failed'}"
                    if delivery.target in optional:
                        warnings.append(msg)
                    elif not required or delivery.target in required:
                        reasons.append(msg)
        elif required_delivery_targets:
            reasons.append("required artifact delivery manifest missing")
    return ProofGateResult(allowed=not reasons, reasons=tuple(reasons), warnings=tuple(warnings))


def _base_gate(
    run_result: RunResult,
    *,
    require_validator: bool,
    require_behavior: bool,
    require_evidence: bool,
) -> ProofGateResult:
    reasons: list[str] = []
    if run_result.status != "pass":
        reasons.append(f"run status is {run_result.status}, not pass")
    if any(code != 0 for code in run_result.validation.values()):
        reasons.append("host validation command failed")
    if require_validator:
        required_assertion_ids = {assertion.id for assertion in run_result.issue.validation_contract if assertion.required}
        if required_assertion_ids and run_result.validator_run is None:
            reasons.append("required validator verdicts are missing")
        elif run_result.validator_run is not None:
            if run_result.validator_run.status != "pass":
                reasons.append(f"validator run status is {run_result.validator_run.status}, not pass")
            verdicts_by_assertion = {verdict.assertion_id: verdict for verdict in run_result.validator_run.verdicts}
            for assertion_id in sorted(required_assertion_ids):
                verdict = verdicts_by_assertion.get(assertion_id)
                if verdict is None:
                    reasons.append(f"required validator verdict {assertion_id} is missing")
                elif verdict.status != "pass":
                    reasons.append(f"required validator verdict {assertion_id} is {verdict.status}")
            for verdict in run_result.validator_run.verdicts:
                if verdict.required and verdict.status != "pass":
                    reasons.append(f"required validator verdict {verdict.assertion_id} is {verdict.status}")
    if require_behavior and run_result.behavior_results:
        for behavior in run_result.behavior_results:
            if behavior.status != "pass":
                reasons.append(f"behavior check {behavior.name} is {behavior.status}")
    if require_evidence:
        evidence_path = _evidence_path(run_result)
        if evidence_path is None:
            reasons.append("evidence artifact is missing")
        elif not evidence_path.exists():
            reasons.append(f"evidence path does not exist: {evidence_path}")
    return ProofGateResult(allowed=not reasons, reasons=tuple(reasons))


def _evidence_path(run_result: RunResult) -> Path | None:
    for artifact in run_result.artifacts:
        if artifact.type == "evidence" and artifact.path is not None:
            return artifact.path
    candidate = run_result.run_dir / "evidence.md"
    return candidate if candidate.exists() else None


def _manifest_for(run_result: RunResult) -> BehaviorArtifactManifest | None:
    path = run_result.behavior_artifact_manifest_path
    if path and path.exists():
        try:
            return _load_manifest(path)
        except Exception:
            return None
    return None
