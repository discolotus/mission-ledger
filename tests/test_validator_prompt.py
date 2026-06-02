"""Tests for build_validator_prompt."""

import json
from dataclasses import replace
from pathlib import Path

from agent_orchestrator.core.models import (
    Artifact,
    Handoff,
    NormalizedIssue,
    RunResult,
    ValidationAssertion,
)
from agent_orchestrator.core.validator_prompt import build_validator_prompt


def _make_result(tmp_path: Path, with_handoff: bool = False) -> RunResult:
    run_dir = tmp_path / "run_dir"
    run_dir.mkdir()
    # Create expected artifact files
    (run_dir / "diff.patch").write_text("diff --git a/f.py b/f.py\n")
    (run_dir / "agent.log").write_text("agent output\n")
    (run_dir / "validation.log").write_text("validation output\n")
    (run_dir / "status.txt").write_text("M f.py\n")

    handoff = None
    if with_handoff:
        handoff_path = run_dir / "handoff.json"
        handoff_path.write_text(json.dumps({"schema_version": "1"}))
        handoff = Handoff(path=handoff_path, present=True, valid=True)

    issue = NormalizedIssue(
        source="github",
        external_id="GH-42",
        title="Add CSV export",
        body="## Acceptance Criteria\n- [ ] CSV works",
        url="https://github.com/org/repo/issues/42",
        validation_contract=(
            ValidationAssertion(
                id="AC-001",
                statement="CSV export works",
                source="gh:42",
                required=True,
                method="scrutiny",
                evidence=("diff.patch shows exporter implementation",),
                applicable_feature_task_ids=("F001",),
            ),
            ValidationAssertion(id="AC-002", statement="Tests pass", source="gh:42", required=False),
        ),
    )
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    return RunResult(
        issue=issue,
        agent="scripted",
        status="pass",
        workspace=workspace,
        run_dir=run_dir,
        branch="runner/gh-42",
        base_sha="abc123",
        head_sha="def456",
        command=("python3", "agent.py"),
        agent_exit_code=0,
        timed_out=False,
        validation={"git diff --check": 0},
        diff_stat="1 file changed",
        changed_files=("f.py",),
        handoff=handoff,
        mission_id="mission-csv-export",
        milestone_id="M001",
        feature_task_id="F001",
    )


def test_prompt_contains_issue_section(tmp_path: Path) -> None:
    result = _make_result(tmp_path)
    validator_dir = tmp_path / "validator"
    validator_dir.mkdir()
    prompt = build_validator_prompt(result, validator_dir)
    assert "GH-42" in prompt
    assert "Add CSV export" in prompt
    assert "https://github.com/org/repo/issues/42" in prompt


def test_prompt_contains_assertions(tmp_path: Path) -> None:
    result = _make_result(tmp_path)
    validator_dir = tmp_path / "validator"
    validator_dir.mkdir()
    prompt = build_validator_prompt(result, validator_dir)
    assert "AC-001" in prompt
    assert "CSV export works" in prompt
    assert "AC-002" in prompt
    assert "Tests pass" in prompt
    assert "required" in prompt
    assert "optional" in prompt
    assert "method: scrutiny" in prompt
    assert "feature tasks: `F001`" in prompt
    assert "diff.patch shows exporter implementation" in prompt


def test_prompt_contains_mission_context_and_independent_evidence_instruction(tmp_path: Path) -> None:
    result = _make_result(tmp_path)
    validator_dir = tmp_path / "validator"
    validator_dir.mkdir()
    prompt = build_validator_prompt(result, validator_dir)
    assert "Mission: `mission-csv-export`" in prompt
    assert "Milestone: `M001`" in prompt
    assert "Feature task: `F001`" in prompt
    assert "Do not pass an assertion based only on the worker handoff" in prompt


def test_prompt_contains_artifact_paths(tmp_path: Path) -> None:
    result = _make_result(tmp_path)
    validator_dir = tmp_path / "validator"
    validator_dir.mkdir()
    prompt = build_validator_prompt(result, validator_dir)
    assert "diff.patch" in prompt
    assert "agent.log" in prompt
    assert "validation.log" in prompt
    assert "status.txt" in prompt


def test_prompt_requires_validator_json(tmp_path: Path) -> None:
    result = _make_result(tmp_path)
    validator_dir = tmp_path / "validator"
    validator_dir.mkdir()
    prompt = build_validator_prompt(result, validator_dir)
    assert "validator.json" in prompt
    assert '"pass"' in prompt or "pass" in prompt
    assert '"fail"' in prompt or "fail" in prompt
    assert "repair_required" in prompt


def test_prompt_shows_handoff_when_present(tmp_path: Path) -> None:
    result = _make_result(tmp_path, with_handoff=True)
    validator_dir = tmp_path / "validator"
    validator_dir.mkdir()
    prompt = build_validator_prompt(result, validator_dir)
    assert "handoff.json" in prompt


def test_prompt_shows_missing_handoff(tmp_path: Path) -> None:
    result = _make_result(tmp_path, with_handoff=False)
    validator_dir = tmp_path / "validator"
    validator_dir.mkdir()
    prompt = build_validator_prompt(result, validator_dir)
    assert "not present" in prompt


def test_prompt_contains_guardrails(tmp_path: Path) -> None:
    result = _make_result(tmp_path)
    validator_dir = tmp_path / "validator"
    validator_dir.mkdir()
    prompt = build_validator_prompt(result, validator_dir)
    assert "Do not modify source files" in prompt
    assert "Hard guardrails" in prompt


def test_prompt_hides_host_only_human_review_flag(tmp_path: Path) -> None:
    result = _make_result(tmp_path)
    assertion = result.issue.validation_contract[0]
    result = replace(
        result,
        issue=replace(
            result.issue,
            validation_contract=(
                ValidationAssertion(
                    id=assertion.id,
                    statement=assertion.statement,
                    source=assertion.source,
                    required=assertion.required,
                    method=assertion.method,
                    evidence=assertion.evidence,
                    applicable_feature_task_ids=assertion.applicable_feature_task_ids,
                    human_review_required=True,
                ),
            ),
        ),
    )
    validator_dir = tmp_path / "validator"
    validator_dir.mkdir()

    prompt = build_validator_prompt(result, validator_dir)

    assert "method: scrutiny" in prompt
    assert "human_review" not in prompt


def test_prompt_guides_validator_uv_venv_dependency_setup(tmp_path: Path) -> None:
    result = _make_result(tmp_path)
    validator_dir = tmp_path / "validator"
    validator_dir.mkdir()

    prompt = build_validator_prompt(result, validator_dir)

    assert "## Environment setup" in prompt
    assert "workspace-local `.venv`" in prompt
    assert "`uv venv`" in prompt
    assert "`uv pip install -e .`" in prompt
    assert "Do not use `npm`, `npx`, or Node package installation" in prompt
    assert "uv run pytest -q" in prompt
    assert "uv run python -m compileall -q src tests" in prompt
    assert "Do not install Python packages globally" in prompt
    assert "Do not modify source files" in prompt
