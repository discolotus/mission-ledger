from pathlib import Path

from agent_orchestrator.core.local_runner import build_task_prompt
from agent_orchestrator.core.models import NormalizedIssue, RunConfig, ValidationAssertion


def test_task_prompt_includes_validation_contract(tmp_path: Path) -> None:
    issue = NormalizedIssue(
        source="local",
        external_id="LOCAL-1",
        title="Export CSV",
        body="Body",
        validation_contract=(
            ValidationAssertion(id="AC-001", statement="CSV has headers", source="task"),
        ),
    )
    config = RunConfig(issue=issue, agent="noop", repo=tmp_path, workspace_root=tmp_path)

    prompt = build_task_prompt(config, tmp_path / "workspace")

    assert "## Validation contract" in prompt
    assert "AC-001" in prompt
    assert "CSV has headers" in prompt


def test_task_prompt_requires_handoff_json(tmp_path: Path) -> None:
    issue = NormalizedIssue(source="local", external_id="LOCAL-1", title="Task", body="Body")
    config = RunConfig(issue=issue, agent="noop", repo=tmp_path, workspace_root=tmp_path)

    prompt = build_task_prompt(config, tmp_path / "workspace")

    assert "handoff.json" in prompt
    assert '"acceptance_criteria_status"' in prompt
    assert '"commands_run"' in prompt


def test_task_prompt_guides_worker_command_policy_and_uv_default(tmp_path: Path) -> None:
    issue = NormalizedIssue(source="local", external_id="LOCAL-1", title="Task", body="Body")
    config = RunConfig(issue=issue, agent="noop", repo=tmp_path, workspace_root=tmp_path)

    prompt = build_task_prompt(config, tmp_path / "workspace")

    assert "## Command policy" in prompt
    assert "Use `uv run` by default" in prompt
    assert "Allowed shell commands" in prompt
    assert "`uv run *`" in prompt
    assert "`uv venv`" in prompt
    assert "`uv pip install -e .`" in prompt
    assert "workspace-local `.venv`" in prompt
    assert "Do not install Python packages globally" in prompt
    assert "`git status --short`" in prompt
    assert "Ask for operator approval" in prompt


def test_task_prompt_hides_host_only_human_review_flag(tmp_path: Path) -> None:
    issue = NormalizedIssue(
        source="local",
        external_id="LOCAL-1",
        title="Tone review",
        body="Body",
        validation_contract=(
            ValidationAssertion(
                id="AC-001",
                statement="Tone feels calm",
                source="task",
                method="scrutiny",
                human_review_required=True,
            ),
        ),
    )
    config = RunConfig(issue=issue, agent="noop", repo=tmp_path, workspace_root=tmp_path)

    prompt = build_task_prompt(config, tmp_path / "workspace")

    assert "Tone feels calm" in prompt
    assert "human_review" not in prompt
