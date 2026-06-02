"""Tests for validator execution wiring in run-local (Task 4)."""

import json
import subprocess
from pathlib import Path

from agent_orchestrator.core import local_runner
from agent_orchestrator.core.models import NormalizedIssue, RunConfig, ValidationAssertion


def _init_repo(repo: Path) -> None:
    repo.mkdir()
    subprocess.run(["git", "init", "--quiet"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, check=True)
    (repo / "README.md").write_text("# repo\n")
    subprocess.run(["git", "add", "README.md"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "--quiet", "-m", "init"], cwd=repo, check=True)


def _issue() -> NormalizedIssue:
    return NormalizedIssue(
        source="local",
        external_id="T-001",
        title="Test task",
        body="Do something.",
        validation_contract=(
            ValidationAssertion(id="AC-001", statement="Task done", source="test", required=True),
        ),
    )


def test_no_validator_default(tmp_path: Path, monkeypatch) -> None:
    """Default run without --validator-agent has no validator_run."""
    repo = tmp_path / "repo"
    _init_repo(repo)

    def fake_worker(agent, workspace, prompt_file, *, max_turns):
        return ["python3", "-c", "from pathlib import Path; open('handoff.json','w').write("
                "'{\"schema_version\":\"1\",\"completed\":[],\"not_completed\":[],"
                "\"commands_run\":[],\"acceptance_criteria_status\":[],"
                "\"risks\":[],\"followups\":[]}')"]

    monkeypatch.setattr(local_runner, "build_agent_command", fake_worker)

    config = RunConfig(
        issue=_issue(),
        agent="noop",
        repo=repo,
        workspace_root=tmp_path / "ws",
        max_seconds=10,
        validation_commands=("git diff --check",),
    )
    result = local_runner.run_local(config)
    assert result.validator_run is None
    assert result.repair_attempt == 0


def test_validator_enabled_writes_validator_dir(tmp_path: Path, monkeypatch) -> None:
    """When validator_agent is set, validator subdir is created with TASK.md and output."""
    repo = tmp_path / "repo"
    _init_repo(repo)

    call_sequence = []

    def fake_agent_command(agent, workspace, prompt_file, *, max_turns):
        call_sequence.append(agent)
        if agent == "worker-fake":
            return ["python3", "-c",
                    "import json; open('handoff.json','w').write(json.dumps({"
                    "'schema_version':'1','completed':[],'not_completed':[],"
                    "'commands_run':[],'acceptance_criteria_status':[],"
                    "'risks':[],'followups':[]}))"
                    ]
        if agent == "validator-fake":
            return ["python3", "-c",
                    "import json; open('validator.json','w').write(json.dumps({"
                    "'summary':'ok',"
                    "'verdicts':[{'assertion_id':'AC-001','status':'pass','reason':'done'}],"
                    "'repair_required':False,'repair_instructions':''}))"
                    ]
        raise ValueError(f"unexpected: {agent}")

    monkeypatch.setattr(local_runner, "build_agent_command", fake_agent_command)

    config = RunConfig(
        issue=_issue(),
        agent="worker-fake",
        repo=repo,
        workspace_root=tmp_path / "ws",
        max_seconds=10,
        validation_commands=("git diff --check",),
        validator_agent="validator-fake",
        validator_max_seconds=10,
        validator_max_turns=2,
    )
    result = local_runner.run_local(config)

    assert result.validator_run is not None
    assert result.validator_run.status == "pass"
    assert "worker-fake" in call_sequence
    assert "validator-fake" in call_sequence

    validator_dir = result.run_dir / "validator"
    assert (validator_dir / "TASK.md").exists()
    assert (validator_dir / "agent.log").exists()
    assert (validator_dir / "validator.json").exists()

    parsed = json.loads((validator_dir / "validator.json").read_text())
    assert parsed["verdicts"][0]["assertion_id"] == "AC-001"


def test_validator_run_json_includes_verdicts(tmp_path: Path, monkeypatch) -> None:
    """run.json should include validator_run with assertion-level verdicts."""
    repo = tmp_path / "repo"
    _init_repo(repo)

    def fake_agent_command(agent, workspace, prompt_file, *, max_turns):
        if agent == "worker":
            return ["python3", "-c", "import json; open('handoff.json','w').write(json.dumps({"
                    "'schema_version':'1','completed':[],'not_completed':[],"
                    "'commands_run':[],'acceptance_criteria_status':[],"
                    "'risks':[],'followups':[]}))"]
        return ["python3", "-c",
                "import json; open('validator.json','w').write(json.dumps({"
                "'summary':'all pass',"
                "'verdicts':[{'assertion_id':'AC-001','status':'pass'}],"
                "'repair_required':False,'repair_instructions':''}))"
                ]

    monkeypatch.setattr(local_runner, "build_agent_command", fake_agent_command)

    config = RunConfig(
        issue=_issue(),
        agent="worker",
        repo=repo,
        workspace_root=tmp_path / "ws",
        max_seconds=10,
        validation_commands=("git diff --check",),
        validator_agent="validator-v",
    )
    result = local_runner.run_local(config)
    run_json = json.loads((result.run_dir / "run.json").read_text())
    assert run_json["validator_run"] is not None
    assert run_json["validator_run"]["verdicts"][0]["assertion_id"] == "AC-001"
    assert run_json["validator_run"]["verdicts"][0]["status"] == "pass"


def test_validator_agent_receives_browser_and_computer_use_toolsets(tmp_path: Path, monkeypatch) -> None:
    repo = tmp_path / "repo"
    _init_repo(repo)
    calls = []

    def fake_agent_command(agent, workspace, prompt_file, *, max_turns, toolsets=None):
        calls.append((agent, toolsets))
        if agent == "worker":
            return ["python3", "-c", "import json; open('handoff.json','w').write(json.dumps({"
                    "'schema_version':'1','completed':[],'not_completed':[],"
                    "'commands_run':[],'acceptance_criteria_status':[],"
                    "'risks':[],'followups':[]}))"]
        return ["python3", "-c",
                "import json; open('validator.json','w').write(json.dumps({"
                "'summary':'all pass',"
                "'verdicts':[{'assertion_id':'AC-001','status':'pass'}],"
                "'repair_required':False,'repair_instructions':''}))"
                ]

    monkeypatch.setattr(local_runner, "build_agent_command", fake_agent_command)

    config = RunConfig(
        issue=_issue(),
        agent="worker",
        repo=repo,
        workspace_root=tmp_path / "ws",
        max_seconds=10,
        validation_commands=("git diff --check",),
        validator_agent="validator-v",
    )

    local_runner.run_local(config)

    assert ("worker", ("terminal", "file")) in calls
    assert ("validator-v", ("terminal", "file", "browser", "computer_use")) in calls
