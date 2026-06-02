from pathlib import Path

from agent_orchestrator.core.models import Artifact, NormalizedIssue, RunResult
from agent_orchestrator.publishers.markdown import evidence_comment


def test_evidence_comment_includes_artifacts(tmp_path: Path) -> None:
    issue = NormalizedIssue(source="local", external_id="LOCAL-1", title="Test", body="Body")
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
        changed_files=("README.md",),
        artifacts=(Artifact("screenshot", "Home page", url="https://example.com/home.png"),),
        notes="ok",
    )

    body = evidence_comment(result)

    assert "Agent run evidence: PASS" in body
    assert "README.md" in body
    assert "https://example.com/home.png" in body
