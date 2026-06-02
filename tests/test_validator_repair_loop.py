"""Tests for the one bounded repair attempt (Task 6)."""

import json
import subprocess
from pathlib import Path

from agent_orchestrator.core import local_runner
from agent_orchestrator.core.models import NormalizedIssue, RunConfig, ValidationAssertion


def _init_repo(repo: Path) -> None:
    repo.mkdir()
    subprocess.run(["git", "init", "--quiet"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.email", "t@t.com"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "T"], cwd=repo, check=True)
    (repo / "r.md").write_text("r\n")
    subprocess.run(["git", "add", "r.md"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "--quiet", "-m", "i"], cwd=repo, check=True)


def _issue() -> NormalizedIssue:
    return NormalizedIssue(
        source="local",
        external_id="R-01",
        title="t",
        body="b",
        validation_contract=(
            ValidationAssertion(id="AC-001", statement="s", source="t", required=True),
        ),
    )


def _handoff_cmd() -> list[str]:
    hj = '{"schema_version":"1","completed":[],"not_completed":[],"commands_run":[],"acceptance_criteria_status":[],"risks":[],"followups":[]}'
    return ["python3", "-c", f"open('handoff.json','w').write('{hj}')"]


def test_repair_attempted_when_validator_fails(tmp_path: Path, monkeypatch) -> None:
    """When validator fails and repair enabled, repair dir is created."""
    repo = tmp_path / "repo"
    _init_repo(repo)
    call_log: list[str] = []

    def fake(agent, workspace, prompt_file, *, max_turns):
        call_log.append(agent)
        if agent == "worker":
            return _handoff_cmd()
        if agent == "validator":
            # First call: fail. Second call (post-repair): pass.
            if call_log.count("validator") == 1:
                payload = {"summary": "fail", "verdicts": [{"assertion_id": "AC-001", "status": "fail", "reason": "missing"}], "repair_required": True, "repair_instructions": "add it"}
            else:
                payload = {"summary": "ok", "verdicts": [{"assertion_id": "AC-001", "status": "pass", "reason": "done"}], "repair_required": False, "repair_instructions": ""}
            return ["python3", "-c", f"import json; open('validator.json','w').write(json.dumps({payload!r}))"]
        raise ValueError(f"unexpected agent: {agent}")

    monkeypatch.setattr(local_runner, "build_agent_command", fake)

    config = RunConfig(
        issue=_issue(),
        agent="worker",
        repo=repo,
        workspace_root=tmp_path / "ws",
        max_seconds=10,
        validation_commands=("git diff --check",),
        validator_agent="validator",
        repair_on_validator_fail=True,
    )
    result = local_runner.run_local(config)

    assert result.repair_attempt == 1
    assert result.repair_run_id == result.run_dir.name
    assert (result.run_dir / "repair" / "agent.log").exists()
    assert (result.run_dir / "validator-post-repair" / "validator.json").exists()
    # Final status from post-repair validator pass
    assert result.validator_run is not None
    assert result.validator_run.status == "pass"
    assert result.status == "pass"


def test_no_repair_when_disabled(tmp_path: Path, monkeypatch) -> None:
    """When repair_on_validator_fail is False, no repair is attempted."""
    repo = tmp_path / "repo"
    _init_repo(repo)
    call_log: list[str] = []

    def fake(agent, workspace, prompt_file, *, max_turns):
        call_log.append(agent)
        if agent == "worker":
            return _handoff_cmd()
        payload = {"summary": "fail", "verdicts": [{"assertion_id": "AC-001", "status": "fail", "reason": "missing"}], "repair_required": True, "repair_instructions": "add it"}
        return ["python3", "-c", f"import json; open('validator.json','w').write(json.dumps({payload!r}))"]

    monkeypatch.setattr(local_runner, "build_agent_command", fake)

    config = RunConfig(
        issue=_issue(),
        agent="worker",
        repo=repo,
        workspace_root=tmp_path / "ws",
        max_seconds=10,
        validation_commands=("git diff --check",),
        validator_agent="validator",
        repair_on_validator_fail=False,
    )
    result = local_runner.run_local(config)

    assert result.repair_attempt == 0
    assert not (result.run_dir / "repair").exists()
    assert result.status == "failed"


def test_no_second_repair_attempted(tmp_path: Path, monkeypatch) -> None:
    """Even when post-repair validator fails, no second repair is attempted."""
    repo = tmp_path / "repo"
    _init_repo(repo)
    call_log: list[str] = []

    def fake(agent, workspace, prompt_file, *, max_turns):
        call_log.append(agent)
        if agent == "worker":
            return _handoff_cmd()
        # Always fail
        payload = {"summary": "still failing", "verdicts": [{"assertion_id": "AC-001", "status": "fail", "reason": "still missing"}], "repair_required": True, "repair_instructions": "try again"}
        return ["python3", "-c", f"import json; open('validator.json','w').write(json.dumps({payload!r}))"]

    monkeypatch.setattr(local_runner, "build_agent_command", fake)

    config = RunConfig(
        issue=_issue(),
        agent="worker",
        repo=repo,
        workspace_root=tmp_path / "ws",
        max_seconds=10,
        validation_commands=("git diff --check",),
        validator_agent="validator",
        repair_on_validator_fail=True,
    )
    result = local_runner.run_local(config)

    # Only one repair attempt
    assert result.repair_attempt == 1
    # No validator-post-repair-2 dir
    assert not (result.run_dir / "validator-post-repair-2").exists()
    # Still failed after one repair
    assert result.status == "failed"
    # worker called twice (original + repair), validator called twice (pre + post)
    assert call_log.count("worker") == 2
    assert call_log.count("validator") == 2


def test_repair_evidence_contains_all_phases(tmp_path: Path, monkeypatch) -> None:
    """Evidence markdown references repair and validator phases."""
    repo = tmp_path / "repo"
    _init_repo(repo)
    call_log: list[str] = []

    def fake(agent, workspace, prompt_file, *, max_turns):
        call_log.append(agent)
        if agent == "worker":
            return _handoff_cmd()
        if call_log.count("validator") == 1:
            payload = {"summary": "fail", "verdicts": [{"assertion_id": "AC-001", "status": "fail", "reason": "missing"}], "repair_required": True, "repair_instructions": "add it"}
        else:
            payload = {"summary": "ok", "verdicts": [{"assertion_id": "AC-001", "status": "pass"}], "repair_required": False, "repair_instructions": ""}
        return ["python3", "-c", f"import json; open('validator.json','w').write(json.dumps({payload!r}))"]

    monkeypatch.setattr(local_runner, "build_agent_command", fake)

    config = RunConfig(
        issue=_issue(),
        agent="worker",
        repo=repo,
        workspace_root=tmp_path / "ws",
        max_seconds=10,
        validation_commands=("git diff --check",),
        validator_agent="validator",
        repair_on_validator_fail=True,
    )
    result = local_runner.run_local(config)
    evidence = (result.run_dir / "evidence.md").read_text()

    assert "Repair attempt" in evidence
    assert "## Validator verdicts" in evidence
    assert "pass" in evidence
