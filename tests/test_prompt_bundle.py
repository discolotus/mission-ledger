from pathlib import Path

import pytest

from agent_orchestrator.core.config import ConfigError, load_orchestrator_config
from agent_orchestrator.core.evidence import generate_evidence
from agent_orchestrator.core.local_runner import build_task_prompt
from agent_orchestrator.core.mission.artifacts import write_mission_artifacts
from agent_orchestrator.core.models import NormalizedIssue, RunConfig, RunResult
from agent_orchestrator.core.planning import build_deterministic_plan, render_plan_markdown
from agent_orchestrator.core.prompt_bundle import ROLE_MAPPINGS, load_prompt_bundle
from agent_orchestrator.core.validator_prompt import build_validator_prompt


def _write_bundle(root: Path) -> None:
    root.mkdir()
    (root / "README.md").write_text("# Test bundle\n")
    required = {
        "orchestrator.md": "Coordinate mission.\n",
        "decomposition.md": "Split work.\n",
        "validation-contract.md": "Define assertions.\n",
        "worker-procedure.md": "# heading counts\n\n<!-- ignored -->\nDo work.\n",
        "handoff-procedure.md": "Write handoff.\n",
        "validator-scrutiny.md": "Inspect evidence.\n",
        "validator-behavior.md": "Check behavior.\n",
        "repair-strategy.md": "Repair narrowly.\n",
        "escalation-policy.md": "Escalate blockers.\n",
        "mission-control-summary.md": "Summarize status.\n",
    }
    for name, text in required.items():
        (root / name).write_text(text)


def _issue() -> NormalizedIssue:
    return NormalizedIssue(source="local", external_id="LOCAL-1", title="Task", body="Body")


def _result(tmp_path: Path, provenance: dict[str, object]) -> RunResult:
    return RunResult(
        issue=_issue(),
        agent="noop",
        status="pass",
        workspace=tmp_path / "workspace",
        run_dir=tmp_path / "run",
        branch="runner/local-1",
        base_sha="abc123",
        head_sha="def456",
        command=("true",),
        agent_exit_code=0,
        timed_out=False,
        validation={"git diff --check": 0},
        diff_stat="",
        changed_files=(),
        prompt_provenance=provenance,
    )


def test_prompt_bundle_loader_computes_stable_checksums_and_line_budget(tmp_path: Path) -> None:
    bundle_dir = tmp_path / "bundle"
    _write_bundle(bundle_dir)

    bundle = load_prompt_bundle(bundle_dir, bundle_id="test.bundle", version="2026-05-15", line_budget_target=2)
    provenance = bundle.to_provenance_json()

    assert provenance["id"] == "test.bundle"
    assert provenance["version"] == "2026-05-15"
    assert provenance["line_count"] == 11
    assert provenance["line_budget_target"] == 2
    assert provenance["line_budget_exceeded"] is True
    assert provenance["checksums"]["worker-procedure.md"].startswith("sha256:")
    assert len(provenance["checksums"]["worker-procedure.md"]) == len("sha256:") + 64
    assert provenance["role_mappings"]["worker"] == "worker-procedure.md"
    assert provenance == load_prompt_bundle(bundle_dir, bundle_id="test.bundle", version="2026-05-15", line_budget_target=2).to_provenance_json()


def test_default_mission_prompt_bundle_is_complete_and_under_budget() -> None:
    bundle_dir = Path(__file__).resolve().parents[1] / "prompts" / "mission"

    provenance = load_prompt_bundle(bundle_dir, bundle_id="mission", version="0").to_provenance_json()

    assert bundle_dir.exists()
    assert set(ROLE_MAPPINGS.values()).issubset(provenance["checksums"])
    assert set(ROLE_MAPPINGS) == set(provenance["role_mappings"])
    assert provenance["line_count"] > 0
    assert provenance["line_count"] <= provenance["line_budget_target"]
    assert provenance["line_budget_exceeded"] is False
    worker_policy = (bundle_dir / "worker-procedure.md").read_text()
    scrutiny_policy = (bundle_dir / "validator-scrutiny.md").read_text()
    behavior_policy = (bundle_dir / "validator-behavior.md").read_text()
    for policy in (worker_policy, scrutiny_policy, behavior_policy):
        assert "workspace-local `.venv`" in policy
        assert "uv venv" in policy
        assert "uv pip install" in policy
        assert "Do not install dependencies globally" in policy


def test_config_parses_prompt_bundle(tmp_path: Path) -> None:
    bundle_dir = tmp_path / "bundle"
    _write_bundle(bundle_dir)
    config_path = tmp_path / "orchestrator.json"
    config_path.write_text(
        '{"prompt_bundle":{"path":"bundle","id":"test.bundle","version":"v1","line_budget_target":123}}'
    )

    cfg = load_orchestrator_config(config_path)

    assert cfg.prompt_bundle.path == bundle_dir.resolve()
    assert cfg.prompt_bundle.id == "test.bundle"
    assert cfg.prompt_bundle.version == "v1"
    assert cfg.prompt_bundle.line_budget_target == 123
    assert cfg.to_json()["prompt_bundle"]["id"] == "test.bundle"
    assert cfg.effective_summary()["prompt_bundle"]["line_budget_target"] == 123


def test_config_rejects_missing_prompt_bundle_path(tmp_path: Path) -> None:
    config_path = tmp_path / "orchestrator.json"
    config_path.write_text('{"prompt_bundle":{"path":"missing","id":"test.bundle","version":"v1"}}')

    with pytest.raises(ConfigError, match="prompt bundle path does not exist"):
        load_orchestrator_config(config_path)


def test_config_rejects_incomplete_prompt_bundle(tmp_path: Path) -> None:
    bundle_dir = tmp_path / "bundle"
    bundle_dir.mkdir()
    (bundle_dir / "worker-procedure.md").write_text("Do work.\n")
    config_path = tmp_path / "orchestrator.json"
    config_path.write_text('{"prompt_bundle":{"path":"bundle","id":"test.bundle","version":"v1"}}')

    with pytest.raises(ConfigError, match="prompt bundle missing required files"):
        load_orchestrator_config(config_path)


def test_plan_markdown_and_artifacts_include_prompt_provenance(tmp_path: Path) -> None:
    provenance = {"id": "test.bundle", "version": "v1", "line_count": 11, "line_budget_target": 700, "line_budget_exceeded": False, "role_mappings": {"decomposition": "decomposition.md"}}
    planned = build_deterministic_plan(
        "# Build thing\n\n- [ ] It works\n",
        mission_id="mission-1",
        prompt_provenance=provenance,
    )

    markdown = render_plan_markdown(planned)
    mission_dir = write_mission_artifacts(tmp_path / "missions", planned)

    assert "## Prompt provenance" in markdown
    assert "test.bundle" in markdown
    assert "decomposition -> decomposition.md" in markdown
    assert (mission_dir / "prompt_provenance.json").exists()
    assert '"id": "test.bundle"' in (mission_dir / "mission.json").read_text()
    assert "## Prompt provenance" in (mission_dir / "plan.md").read_text()


def test_worker_prompt_includes_prompt_provenance(tmp_path: Path) -> None:
    provenance = {"id": "test.bundle", "version": "v1", "line_count": 3, "line_budget_target": 700, "line_budget_exceeded": False, "role_mappings": {"worker": "worker-procedure.md"}}
    config = RunConfig(issue=_issue(), agent="noop", repo=tmp_path, workspace_root=tmp_path, prompt_provenance=provenance)

    prompt = build_task_prompt(config, tmp_path / "workspace")

    assert "## Prompt provenance" in prompt
    assert "test.bundle" in prompt
    assert "v1" in prompt
    assert "3/700" in prompt
    assert "worker -> worker-procedure.md" in prompt


def test_validator_prompt_includes_prompt_provenance(tmp_path: Path) -> None:
    provenance = {"id": "test.bundle", "version": "v1", "line_count": 3, "line_budget_target": 700, "line_budget_exceeded": False, "role_mappings": {"validator": "validator-scrutiny.md"}}
    result = _result(tmp_path, provenance)

    prompt = build_validator_prompt(result, tmp_path / "validator")

    assert "## Prompt provenance" in prompt
    assert "test.bundle" in prompt
    assert "validator -> validator-scrutiny.md" in prompt
    assert "- Role: `scrutiny_validator`" in prompt
    assert "- Agent: `noop`" not in prompt


def test_evidence_includes_prompt_provenance(tmp_path: Path) -> None:
    provenance = {"id": "test.bundle", "version": "v1", "line_count": 3, "line_budget_target": 700, "line_budget_exceeded": False, "checksums": {"worker-procedure.md": "sha256:" + "a" * 64}}
    result = _result(tmp_path, provenance)

    evidence = generate_evidence(result)

    assert "## Prompt provenance" in evidence
    assert "test.bundle" in evidence
    assert "worker-procedure.md" in evidence
    assert "sha256:aaaaaaaaaaaa" in evidence
