from pathlib import Path

from agent_orchestrator import cli
from agent_orchestrator.core.models import Artifact, NormalizedIssue, RunResult
from agent_orchestrator.issue_sources.linear import LinearClient


class FakeClient:
    def __init__(self) -> None:
        self.comments = []
        self.states = []

    @classmethod
    def from_env(cls):
        return fake_client

    def get_issue(self, issue_id: str) -> NormalizedIssue:
        return NormalizedIssue(source="linear", external_id=issue_id, title="Issue", body="Body", url="https://linear/ISS-1")

    def comment(self, issue_id: str, body: str) -> str:
        self.comments.append((issue_id, body))
        return "https://linear/comment/1"

    def update_state(self, issue_id: str, state: str) -> str:
        self.states.append((issue_id, state))
        return "https://linear/ISS-1"


fake_client = FakeClient()


class FakeLinearClient(LinearClient):
    def graphql(self, query: str, variables: dict[str, object] | None = None) -> dict[str, object]:
        return {
            "data": {
                "issue": {
                    "identifier": "LIN-1",
                    "title": "Linear issue",
                    "description": "## Acceptance Criteria\n- Evidence is published before done\n",
                    "priority": 1,
                    "url": "https://linear/LIN-1",
                    "state": {"name": "Todo"},
                    "team": {"key": "ENG"},
                    "project": None,
                    "labels": {"nodes": [{"name": "ops"}]},
                    "attachments": {"nodes": []},
                }
            }
        }


def _run_result(tmp_path: Path, status: str = "pass") -> RunResult:
    run_dir = tmp_path / "run"
    run_dir.mkdir(exist_ok=True)
    evidence = run_dir / "evidence.md"
    evidence.write_text("proof")
    return RunResult(
        issue=NormalizedIssue(source="linear", external_id="ISS-1", title="Issue", body="Body"),
        agent="noop",
        status=status,  # type: ignore[arg-type]
        workspace=tmp_path / "ws",
        run_dir=run_dir,
        branch="b",
        base_sha="base",
        head_sha="head",
        command=("noop",),
        agent_exit_code=0,
        timed_out=False,
        validation={"true": 0 if status == "pass" else 1},
        diff_stat="",
        changed_files=(),
        artifacts=(Artifact("evidence", "Evidence", evidence),),
    )


def test_linear_client_extracts_validation_contract() -> None:
    issue = FakeLinearClient(api_key="fake").get_issue("LIN-1")

    assert issue.validation_contract
    assert issue.validation_contract[0].statement == "Evidence is published before done"
    assert issue.validation_contract[0].source == "linear:LIN-1"


def test_run_linear_publishes_and_moves_only_after_gates(monkeypatch, tmp_path: Path, capsys) -> None:
    fake_client.comments.clear()
    fake_client.states.clear()
    captured_configs = []
    monkeypatch.setattr(cli.LinearClient, "from_env", FakeClient.from_env)
    monkeypatch.setattr(cli, "run_local", lambda config: captured_configs.append(config) or _run_result(tmp_path))

    code = cli.main([
        "run-linear", "--issue-id", "ISS-1", "--agent", "noop", "--repo", str(tmp_path), "--workspace-root", str(tmp_path),
        "--validator-agent", "noop-validator", "--publish-evidence", "--move-to-review", "--close-done",
    ])

    assert code == 0
    assert captured_configs[0].validator_agent == "noop-validator"
    assert fake_client.comments
    assert fake_client.states == [("ISS-1", "In Review"), ("ISS-1", "Done")]
    out = capsys.readouterr().out
    assert "publish_evidence" in out


def test_run_linear_reports_policy_block(monkeypatch, tmp_path: Path, capsys) -> None:
    fake_client.comments.clear()
    fake_client.states.clear()
    monkeypatch.setattr(cli.LinearClient, "from_env", FakeClient.from_env)
    monkeypatch.setattr(cli, "run_local", lambda config: _run_result(tmp_path, status="failed"))

    code = cli.main([
        "run-linear", "--issue-id", "ISS-1", "--agent", "noop", "--repo", str(tmp_path), "--workspace-root", str(tmp_path),
        "--publish-evidence", "--move-to-review",
    ])

    assert code == 1
    assert fake_client.comments == []
    assert fake_client.states == []
    out = capsys.readouterr().out
    assert "blocked_by_policy" in out


def test_run_linear_blocks_done_without_successful_evidence_publish(monkeypatch, tmp_path: Path, capsys) -> None:
    fake_client.comments.clear()
    fake_client.states.clear()
    monkeypatch.setattr(cli.LinearClient, "from_env", FakeClient.from_env)
    monkeypatch.setattr(cli, "run_local", lambda config: _run_result(tmp_path))

    code = cli.main([
        "run-linear", "--issue-id", "ISS-1", "--agent", "noop", "--repo", str(tmp_path), "--workspace-root", str(tmp_path),
        "--close-done",
    ])

    assert code == 0
    assert fake_client.comments == []
    assert fake_client.states == []
    out = capsys.readouterr().out
    assert "evidence publication did not succeed" in out
