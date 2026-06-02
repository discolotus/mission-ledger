import json
from pathlib import Path

from agent_orchestrator.core.models import Artifact, ArtifactDelivery, BehaviorArtifact, BehaviorArtifactManifest, NormalizedIssue, RunResult
from agent_orchestrator.publishers.markdown import evidence_comment


def test_markdown_renders_delivery_status_and_preserves_local_path(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    manifest_path = run_dir / "behavior-artifacts.json"
    manifest = BehaviorArtifactManifest(
        schema_version="1",
        run_id="r",
        artifacts=(
            BehaviorArtifact(
                artifact_id="screen",
                run_id="r",
                kind="screenshot",
                media_type="image",
                capture_status="captured",
                label="Screen",
                canonical_path=str(run_dir / "screen.png"),
                delivery=(
                    ArtifactDelivery(target="linear", status="uploaded", url="https://linear/comment"),
                    ArtifactDelivery(target="optional-store", status="failed", error="offline"),
                ),
            ),
        ),
    )
    manifest_path.write_text(json.dumps(manifest.to_json()))
    result = RunResult(
        issue=NormalizedIssue(source="local", external_id="T", title="t", body="b"),
        agent="noop",
        status="pass",
        workspace=tmp_path,
        run_dir=run_dir,
        branch="b",
        base_sha="base",
        head_sha="head",
        command=("noop",),
        agent_exit_code=0,
        timed_out=False,
        validation={},
        diff_stat="",
        changed_files=(),
        artifacts=(Artifact("evidence", "Evidence", run_dir / "evidence.md"),),
        behavior_artifact_manifest_path=manifest_path,
    )
    text = evidence_comment(result)
    assert "linear `uploaded`" in text
    assert "optional-store `failed`" in text
    assert str(run_dir / "screen.png") in text
