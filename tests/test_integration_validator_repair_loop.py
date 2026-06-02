"""Integration proof: worker → validator fail → repair → validator pass pipeline."""

import json
import subprocess
from pathlib import Path

from agent_orchestrator.core import local_runner
from agent_orchestrator.core.models import NormalizedIssue, RunConfig, ValidationAssertion


def _init_repo(repo: Path) -> None:
    repo.mkdir()
    subprocess.run(["git", "init", "--quiet"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=repo, check=True)
    (repo / "README.md").write_text("# Integration test repo\n")
    subprocess.run(["git", "add", "README.md"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "--quiet", "-m", "initial"], cwd=repo, check=True)


def test_full_worker_validator_repair_pass_pipeline(tmp_path: Path, monkeypatch) -> None:
    """
    Full pipeline proof:
      1. Worker runs (produces handoff.json + feature.py).
      2. Validator 1st run: AC-001 pass, AC-002 fail → overall failed → repair triggered.
      3. Repair worker: writes updated feature.py + new handoff.
      4. Validator 2nd run: both pass → overall pass.
    Final run.json exposes assertion-level verdicts.
    Evidence markdown contains references to all phases.
    """
    repo = tmp_path / "repo"
    _init_repo(repo)
    workspace_root = tmp_path / "ws"

    issue = NormalizedIssue(
        source="github",
        external_id="INT-01",
        title="Add export with tests",
        body="Export CSV and add tests.",
        url="https://github.com/org/repo/issues/1",
        validation_contract=(
            ValidationAssertion(id="AC-001", statement="CSV export implemented", source="gh:1", required=True),
            ValidationAssertion(id="AC-002", statement="Tests present", source="gh:1", required=True),
        ),
    )

    # Scripted agents indexed by invocation order
    call_log: list[str] = []

    worker_handoff = json.dumps({
        "schema_version": "1",
        "completed": ["Added export_csv stub"],
        "not_completed": ["Tests not written yet"],
        "commands_run": [{"command": "python3 -c 'pass'", "exit_code": 0}],
        "files_changed": ["feature.py"],
        "acceptance_criteria_status": [
            {"id": "AC-001", "status": "pass", "evidence": "feature.py exists"},
            {"id": "AC-002", "status": "fail", "evidence": "no tests written"},
        ],
        "risks": [],
        "followups": ["add tests"],
    })

    repair_handoff = json.dumps({
        "schema_version": "1",
        "completed": ["Added export_csv stub", "Added tests"],
        "not_completed": [],
        "commands_run": [{"command": "python3 -m pytest test_feature.py", "exit_code": 0}],
        "files_changed": ["feature.py", "test_feature.py"],
        "acceptance_criteria_status": [
            {"id": "AC-001", "status": "pass", "evidence": "feature.py exists"},
            {"id": "AC-002", "status": "pass", "evidence": "test_feature.py added"},
        ],
        "risks": [],
        "followups": [],
    })

    validator_fail_output = json.dumps({
        "summary": "AC-001 ok but no tests found",
        "verdicts": [
            {"assertion_id": "AC-001", "status": "pass", "reason": "feature.py present", "evidence": "file exists"},
            {"assertion_id": "AC-002", "status": "fail", "reason": "no test files found", "evidence": "ls shows no test_*.py"},
        ],
        "repair_required": True,
        "repair_instructions": "Add test_feature.py with at least one test.",
    })

    validator_pass_output = json.dumps({
        "summary": "All assertions satisfied",
        "verdicts": [
            {"assertion_id": "AC-001", "status": "pass", "reason": "feature.py present"},
            {"assertion_id": "AC-002", "status": "pass", "reason": "test_feature.py added"},
        ],
        "repair_required": False,
        "repair_instructions": "",
    })

    def fake_agent_command(agent, workspace, prompt_file, *, max_turns):
        call_log.append(agent)
        if agent == "worker":
            worker_count = call_log.count("worker")
            if worker_count == 1:
                # Original worker: write feature.py + handoff
                script = (
                    f"from pathlib import Path; import json; "
                    f"Path('feature.py').write_text('def export_csv(): return []\\n'); "
                    f"Path('handoff.json').write_text({worker_handoff!r})"
                )
            else:
                # Repair worker: write test_feature.py + new handoff
                script = (
                    f"from pathlib import Path; import json; "
                    f"Path('test_feature.py').write_text('def test_export(): assert True\\n'); "
                    f"Path('handoff.json').write_text({repair_handoff!r})"
                )
            return ["python3", "-c", script]

        if agent == "validator":
            validator_count = call_log.count("validator")
            if validator_count == 1:
                output = validator_fail_output
            else:
                output = validator_pass_output
            return ["python3", "-c", f"open('validator.json','w').write({output!r})"]

        raise ValueError(f"unexpected agent: {agent}")

    monkeypatch.setattr(local_runner, "build_agent_command", fake_agent_command)

    config = RunConfig(
        issue=issue,
        agent="worker",
        repo=repo,
        workspace_root=workspace_root,
        max_seconds=15,
        validation_commands=("git diff --check",),
        validator_agent="validator",
        validator_max_seconds=10,
        validator_max_turns=3,
        repair_on_validator_fail=True,
    )

    result = local_runner.run_local(config)

    # --- Top-level assertions ---
    assert result.status == "pass", f"Expected pass but got {result.status}"
    assert result.repair_attempt == 1
    assert result.repair_run_id == result.run_dir.name

    # --- Validator run on result is the post-repair one ---
    assert result.validator_run is not None
    assert result.validator_run.status == "pass"
    assert len(result.validator_run.verdicts) == 2
    assert all(v.status == "pass" for v in result.validator_run.verdicts)

    # --- run.json exposes assertion-level verdicts ---
    run_json = json.loads((result.run_dir / "run.json").read_text())
    assert run_json["validator_run"] is not None
    assert run_json["repair_attempt"] == 1
    assert run_json["repair_run_id"] == result.run_dir.name
    verdicts = run_json["validator_run"]["verdicts"]
    assert len(verdicts) == 2
    verdict_map = {v["assertion_id"]: v["status"] for v in verdicts}
    assert verdict_map["AC-001"] == "pass"
    assert verdict_map["AC-002"] == "pass"

    # --- All expected phase directories exist ---
    assert (result.run_dir / "validator" / "TASK.md").exists()
    assert (result.run_dir / "validator" / "validator.json").exists()
    assert (result.run_dir / "validator" / "agent.log").exists()
    assert (result.run_dir / "repair" / "agent.log").exists()
    assert (result.run_dir / "validator-post-repair" / "validator.json").exists()

    # --- Original validator output was the fail ---
    orig_validator_output = json.loads((result.run_dir / "validator" / "validator.json").read_text())
    assert orig_validator_output["verdicts"][1]["status"] == "fail"
    assert orig_validator_output["verdicts"][1]["assertion_id"] == "AC-002"

    # --- Post-repair validator output is pass ---
    post_repair_output = json.loads((result.run_dir / "validator-post-repair" / "validator.json").read_text())
    assert all(v["status"] == "pass" for v in post_repair_output["verdicts"])

    # --- Evidence markdown contains all phases ---
    evidence = (result.run_dir / "evidence.md").read_text()
    assert "## Validator verdicts" in evidence
    assert "Repair attempt" in evidence
    assert "AC-001" in evidence
    assert "AC-002" in evidence

    # --- Agents called in correct order ---
    assert call_log == ["worker", "validator", "worker", "validator"]

    # --- Artifacts include repair and validator phases ---
    artifact_labels = {a["label"] for a in run_json["artifacts"]}
    assert "Repair agent log" in artifact_labels
    assert "Post-repair validator output" in artifact_labels
    assert "Validator output" in artifact_labels
