"""Tests for validator verdict gating (Task 5)."""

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


def _issue(required: bool = True) -> NormalizedIssue:
    return NormalizedIssue(
        source="local",
        external_id="G-01",
        title="t",
        body="b",
        validation_contract=(
            ValidationAssertion(id="AC-001", statement="s", source="t", required=required),
        ),
    )


def _worker_script(handoff_json: str) -> str:
    escaped = handoff_json.replace("'", "\\'")
    return f"open('handoff.json','w').write('{escaped}')"


def _validator_script(verdicts: list[dict]) -> str:
    data = json.dumps({"summary": "test", "verdicts": verdicts, "repair_required": False, "repair_instructions": ""})
    escaped = data.replace("'", "\\'").replace('"', '\\"')
    return f'import json; open("validator.json","w").write("{escaped}")'


def _run(tmp_path: Path, monkeypatch, worker_cmd: list[str], validator_cmd: list[str],
         strict: bool = False, required: bool = True) -> object:
    repo = tmp_path / "repo"
    _init_repo(repo)

    def fake(agent, workspace, prompt_file, *, max_turns):
        if agent == "worker":
            return worker_cmd
        return validator_cmd

    monkeypatch.setattr(local_runner, "build_agent_command", fake)

    config = RunConfig(
        issue=_issue(required=required),
        agent="worker",
        repo=repo,
        workspace_root=tmp_path / "ws",
        max_seconds=10,
        validation_commands=("git diff --check",),
        validator_agent="validator",
        strict_validator=strict,
    )
    return local_runner.run_local(config)


def _noop_worker() -> list[str]:
    hj = '{"schema_version":"1","completed":[],"not_completed":[],"commands_run":[],"acceptance_criteria_status":[],"risks":[],"followups":[]}'
    return ["python3", "-c", f"open('handoff.json','w').write('{hj}')"]


def _verdict_cmd(status: str) -> list[str]:
    verdicts = [{"assertion_id": "AC-001", "status": status, "reason": "test"}]
    payload = json.dumps({"summary": "t", "verdicts": verdicts, "repair_required": status == "fail", "repair_instructions": "fix it"})
    return ["python3", "-c", f"import json; open('validator.json','w').write(json.dumps({json.loads(payload)!r}))"]


def test_required_assertion_pass(tmp_path: Path, monkeypatch) -> None:
    result = _run(tmp_path, monkeypatch, _noop_worker(), _verdict_cmd("pass"))
    assert result.status == "pass"


def test_required_assertion_fail_gates_run(tmp_path: Path, monkeypatch) -> None:
    result = _run(tmp_path, monkeypatch, _noop_worker(), _verdict_cmd("fail"))
    assert result.status == "failed"


def test_required_unknown_non_strict_is_pass(tmp_path: Path, monkeypatch) -> None:
    result = _run(tmp_path, monkeypatch, _noop_worker(), _verdict_cmd("unknown"), strict=False)
    assert result.status == "pass"


def test_required_unknown_strict_is_failed(tmp_path: Path, monkeypatch) -> None:
    result = _run(tmp_path, monkeypatch, _noop_worker(), _verdict_cmd("unknown"), strict=True)
    assert result.status == "failed"


def test_optional_fail_does_not_gate(tmp_path: Path, monkeypatch) -> None:
    result = _run(tmp_path, monkeypatch, _noop_worker(), _verdict_cmd("fail"), required=False)
    assert result.status == "pass"


def test_validator_verdict_in_evidence(tmp_path: Path, monkeypatch) -> None:
    result = _run(tmp_path, monkeypatch, _noop_worker(), _verdict_cmd("pass"))
    evidence = (result.run_dir / "evidence.md").read_text()
    assert "## Validator verdicts" in evidence
    assert "AC-001" in evidence
    assert "pass" in evidence
