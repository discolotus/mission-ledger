from pathlib import Path

from agent_orchestrator.core.behavior import run_behavior_checks
from agent_orchestrator.core.models import BehaviorCheck


def test_behavior_runner_collects_declared_artifacts(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    run_dir = tmp_path / "run"
    command = "python3 -c \"from pathlib import Path; Path('out').mkdir(); Path('out/report.json').write_text('{\\\"ok\\\": true}')\""

    results, artifacts, manifest_path = run_behavior_checks(
        checks=(BehaviorCheck(name="export smoke", command=command, expected_artifacts=("out/report.json",)),),
        workspace=workspace,
        run_dir=run_dir,
    )

    assert results[0].status == "pass"
    assert results[0].exit_code == 0
    # Artifact now lives under behavior/artifacts/ with typed name
    artifacts_dir = run_dir / "behavior" / "artifacts"
    assert artifacts_dir.exists()
    captured_files = list(artifacts_dir.iterdir())
    assert len(captured_files) == 1
    assert captured_files[0].suffix == ".json"
    assert "export-smoke" in captured_files[0].name
    assert len(artifacts) == 2  # behavior log + collected artifact

    # Manifest is written
    assert manifest_path.exists()
    assert manifest_path.name == "behavior-artifacts.json"


def test_behavior_runner_fails_missing_artifact(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    run_dir = tmp_path / "run"

    results, _, manifest_path = run_behavior_checks(
        checks=(BehaviorCheck(name="missing", command="python3 -c 'print(123)'", expected_artifacts=("out/missing.png",)),),
        workspace=workspace,
        run_dir=run_dir,
    )

    assert results[0].status == "failed"
    assert results[0].missing_artifacts == ("out/missing.png",)

    # Missing artifact still has manifest entry
    import json
    data = json.loads(manifest_path.read_text())
    assert len(data["artifacts"]) == 1
    assert data["artifacts"][0]["capture_status"] == "missing"


def test_behavior_runner_records_timeout(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    run_dir = tmp_path / "run"

    results, _, manifest_path = run_behavior_checks(
        checks=(BehaviorCheck(name="slow", command="python3 -c 'import time; time.sleep(2)'", timeout_seconds=0.1),),
        workspace=workspace,
        run_dir=run_dir,
    )

    assert results[0].status == "timeout"
    assert results[0].timed_out is True
    # Manifest still written even on timeout
    assert manifest_path.exists()
