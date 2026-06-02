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
    (repo / "README.md").write_text("# Harness repo\n")
    subprocess.run(["git", "add", "README.md"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "--quiet", "-m", "initial"], cwd=repo, check=True)


def test_full_validation_contract_and_handoff_artifact_loop(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """Run the local runner end-to-end and inspect the artifacts a PR would show."""

    repo = tmp_path / "harness-repo"
    workspace_root = tmp_path / "workspaces"
    _init_repo(repo)

    scripted_agent = tmp_path / "scripted_agent.py"
    scripted_agent.write_text(
        """
import json
from pathlib import Path

Path('feature.py').write_text('def export_csv():\\n    return "name,email,created_at\\\\n"\\n')
Path('handoff.json').write_text(json.dumps({
    'schema_version': '1',
    'completed': ['Added export_csv header-only implementation'],
    'not_completed': [],
    'commands_run': [
        {'command': 'python3 -c "import ast; ast.parse(open(\\\'feature.py\\\').read())"', 'exit_code': 0},
        {'command': 'git diff --check', 'exit_code': 0},
    ],
    'files_changed': ['feature.py'],
    'acceptance_criteria_status': [
        {'id': 'AC-001', 'status': 'pass', 'evidence': 'feature.py returns CSV headers'},
        {'id': 'AC-002', 'status': 'pass', 'evidence': 'py_compile succeeded'},
    ],
    'risks': [],
    'followups': [],
    'procedure_compliance': {
        'stayed_in_workspace': True,
        'no_secret_access': True,
    },
}, indent=2))
""".strip()
    )

    def fake_agent_command(agent: str, workspace: Path, prompt_file: Path, *, max_turns: int) -> list[str]:
        assert agent == "scripted"
        assert prompt_file.name == "TASK.md"
        return ["python3", str(scripted_agent)]

    monkeypatch.setattr(local_runner, "build_agent_command", fake_agent_command)

    issue = NormalizedIssue(
        source="github",
        external_id="GH-12",
        title="Add validation and handoff proof loop",
        body="""
## Acceptance Criteria
- [ ] Handoff JSON is copied into the run artifacts.
- [ ] Evidence shows the validation contract and handoff contents.
""".strip(),
        url="https://github.com/example-org/agent-orchestrator/pull/12",
        validation_contract=(
            ValidationAssertion(
                id="AC-001",
                statement="Handoff JSON is copied into the run artifacts.",
                source="github:pr-12",
            ),
            ValidationAssertion(
                id="AC-002",
                statement="Evidence shows the validation contract and handoff contents.",
                source="github:pr-12",
            ),
        ),
    )
    config = RunConfig(
        issue=issue,
        agent="scripted",
        repo=repo,
        workspace_root=workspace_root,
        max_seconds=10,
        validation_commands=(
            "python3 -c \"import ast; ast.parse(open('feature.py').read())\"",
            "git diff --check",
        ),
    )

    result = local_runner.run_local(config)

    assert result.status == "pass"
    assert result.handoff is not None
    assert result.handoff.present is True
    assert result.handoff.valid is True
    assert result.changed_files == ("feature.py", "handoff.json")

    expected_artifacts = {
        "TASK.md",
        "agent.log",
        "validation.log",
        "diff.patch",
        "status.txt",
        "handoff.json",
        "evidence.md",
        "run.json",
        "artifacts.json",
    }
    assert expected_artifacts.issubset({path.name for path in result.run_dir.iterdir()})

    task_prompt = (result.run_dir / "TASK.md").read_text()
    assert "## Validation contract" in task_prompt
    assert "AC-001" in task_prompt
    assert "## Required handoff" in task_prompt
    assert '"acceptance_criteria_status"' in task_prompt

    run_json = json.loads((result.run_dir / "run.json").read_text())
    assert run_json["issue"]["validation_contract"][0]["statement"] == (
        "Handoff JSON is copied into the run artifacts."
    )
    assert run_json["handoff"]["data"]["completed"] == [
        "Added export_csv header-only implementation"
    ]

    evidence = (result.run_dir / "evidence.md").read_text()
    assert "## Validation contract" in evidence
    assert "## Worker handoff" in evidence
    assert "## Handoff JSON" in evidence
    assert '"acceptance_criteria_status"' in evidence
    assert "Added export_csv header-only implementation" in evidence

    artifact_manifest = json.loads((result.run_dir / "artifacts.json").read_text())
    assert any(item["label"] == "Worker handoff" for item in artifact_manifest)
