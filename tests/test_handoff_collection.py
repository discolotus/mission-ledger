import json
from pathlib import Path

from agent_orchestrator.core.evidence import generate_evidence
from agent_orchestrator.core.local_runner import collect_handoff
from agent_orchestrator.core.models import Handoff, NormalizedIssue, RunResult, ValidationAssertion


def test_collect_handoff_missing(tmp_path: Path) -> None:
    handoff = collect_handoff(tmp_path / "workspace", tmp_path / "run")

    assert handoff.present is False
    assert handoff.valid is False
    assert "missing" in handoff.errors[0].lower()


def test_collect_handoff_valid(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    run_dir = tmp_path / "run"
    workspace.mkdir()
    data = {
        "schema_version": "1",
        "completed": ["Done"],
        "not_completed": [],
        "commands_run": [{"command": "python3 -m pytest", "exit_code": 0}],
        "acceptance_criteria_status": [{"id": "AC-001", "status": "pass"}],
        "risks": [],
        "followups": [],
    }
    (workspace / "handoff.json").write_text(json.dumps(data))

    handoff = collect_handoff(workspace, run_dir)

    assert handoff.present is True
    assert handoff.valid is True
    assert handoff.path == run_dir / "handoff.json"
    assert handoff.data == data
    assert (run_dir / "handoff.json").exists()


def test_collect_handoff_invalid_schema(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    run_dir = tmp_path / "run"
    workspace.mkdir()
    (workspace / "handoff.json").write_text(json.dumps({"completed": ["Done"]}))

    handoff = collect_handoff(workspace, run_dir)

    assert handoff.present is True
    assert handoff.valid is False
    assert "missing required field: schema_version" in handoff.errors
    assert handoff.data == {"completed": ["Done"]}


def test_collect_handoff_invalid_json(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    run_dir = tmp_path / "run"
    workspace.mkdir()
    (workspace / "handoff.json").write_text("not-json")

    handoff = collect_handoff(workspace, run_dir)

    assert handoff.present is True
    assert handoff.valid is False
    assert "json" in handoff.errors[0].lower()


def test_evidence_includes_validation_contract_and_handoff(tmp_path: Path) -> None:
    issue = NormalizedIssue(
        source="local",
        external_id="LOCAL-1",
        title="Export CSV",
        body="Body",
        validation_contract=(ValidationAssertion(id="AC-001", statement="CSV has headers", source="task"),),
    )
    result = RunResult(
        issue=issue,
        agent="noop",
        status="pass",
        workspace=tmp_path / "workspace",
        run_dir=tmp_path / "run",
        branch="runner/local-1-noop",
        base_sha="abc",
        head_sha="def",
        command=("noop",),
        agent_exit_code=0,
        timed_out=False,
        validation={"git diff --check": 0},
        diff_stat="",
        changed_files=(),
        handoff=Handoff(path=tmp_path / "run" / "handoff.json", present=True, valid=True, data={"completed": ["Done"]}),
    )

    evidence = generate_evidence(result)

    assert "## Validation contract" in evidence
    assert "AC-001" in evidence
    assert "CSV has headers" in evidence
    assert "## Worker handoff" in evidence
    assert "Present: `True`" in evidence
    assert "Status: `valid`" in evidence
