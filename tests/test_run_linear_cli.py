import json
from pathlib import Path

import pytest

from agent_orchestrator import cli
from agent_orchestrator.core.models import Artifact, NormalizedIssue, RunResult
from agent_orchestrator.issue_sources.linear import LinearClient, LinearError

pytestmark = pytest.mark.host_cli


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


class SequencedLinearClient(LinearClient):
    def __init__(self, responses: list[dict[str, object]]) -> None:
        super().__init__(api_key="fake")
        self.responses = responses
        self.calls: list[tuple[str, dict[str, object] | None]] = []

    def graphql(
        self, query: str, variables: dict[str, object] | None = None
    ) -> dict[str, object]:
        self.calls.append((query, variables))
        if not self.responses:
            raise AssertionError("unexpected Linear GraphQL call")
        return self.responses.pop(0)


class FakeHTTPResponse:
    def __init__(self, payload: dict[str, object]) -> None:
        self.payload = payload

    def __enter__(self) -> "FakeHTTPResponse":
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        return None

    def read(self) -> bytes:
        return json.dumps(self.payload).encode()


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


def test_linear_client_graphql_posts_auth_payload_and_reports_errors(monkeypatch) -> None:
    calls = []

    def fake_urlopen(request, timeout):  # type: ignore[no-untyped-def]
        calls.append((request, timeout))
        return FakeHTTPResponse({"errors": [{"message": "bad request"}]})

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)

    with pytest.raises(LinearError, match="bad request"):
        LinearClient(api_key="linear-key").graphql("query Test($id: String!)", {"id": "LIN-1"})

    request, timeout = calls[0]
    assert timeout == 30
    assert dict(request.header_items())["Authorization"] == "linear-key"
    assert json.loads(request.data.decode()) == {
        "query": "query Test($id: String!)",
        "variables": {"id": "LIN-1"},
    }


def test_linear_comment_resolves_issue_id_before_creating_comment() -> None:
    client = SequencedLinearClient(
        [
            {"data": {"issue": {"id": "issue-uuid", "url": "https://linear/LIN-1"}}},
            {
                "data": {
                    "commentCreate": {
                        "success": True,
                        "comment": {"id": "comment-uuid", "url": "https://linear/comment/1"},
                    }
                }
            },
        ]
    )

    url = client.comment("LIN-1", "Evidence body")

    assert url == "https://linear/comment/1"
    assert client.calls[0][1] == {"id": "LIN-1"}
    assert client.calls[1][1] == {
        "input": {"issueId": "issue-uuid", "body": "Evidence body"}
    }


def test_linear_update_state_resolves_state_case_insensitively() -> None:
    client = SequencedLinearClient(
        [
            {
                "data": {
                    "issue": {
                        "id": "issue-uuid",
                        "team": {
                            "states": {
                                "nodes": [
                                    {"id": "todo-state", "name": "Todo"},
                                    {"id": "review-state", "name": "Human Review"},
                                ]
                            }
                        },
                    }
                }
            },
            {
                "data": {
                    "issueUpdate": {
                        "success": True,
                        "issue": {"url": "https://linear/LIN-1"},
                    }
                }
            },
        ]
    )

    url = client.update_state("LIN-1", "human review")

    assert url == "https://linear/LIN-1"
    assert client.calls[1][1] == {
        "id": "issue-uuid",
        "input": {"stateId": "review-state"},
    }


def test_linear_update_state_reports_missing_state() -> None:
    client = SequencedLinearClient(
        [
            {
                "data": {
                    "issue": {
                        "id": "issue-uuid",
                        "team": {"states": {"nodes": [{"id": "todo-state", "name": "Todo"}]}},
                    }
                }
            }
        ]
    )

    with pytest.raises(LinearError, match="Linear state not found: Done"):
        client.update_state("LIN-1", "Done")


def test_run_linear_publishes_and_moves_only_after_gates(
    monkeypatch,
    tmp_path: Path,
    capsys,
) -> None:
    fake_client.comments.clear()
    fake_client.states.clear()
    captured_configs = []
    monkeypatch.setattr(cli.LinearClient, "from_env", FakeClient.from_env)
    monkeypatch.setattr(
        cli,
        "run_local",
        lambda config: captured_configs.append(config) or _run_result(tmp_path),
    )

    code = cli.main(
        [
            "run-linear",
            "--issue-id",
            "ISS-1",
            "--agent",
            "noop",
            "--repo",
            str(tmp_path),
            "--workspace-root",
            str(tmp_path),
            "--validator-agent",
            "noop-validator",
            "--publish-evidence",
            "--move-to-review",
            "--close-done",
        ]
    )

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

    code = cli.main(
        [
            "run-linear",
            "--issue-id",
            "ISS-1",
            "--agent",
            "noop",
            "--repo",
            str(tmp_path),
            "--workspace-root",
            str(tmp_path),
            "--publish-evidence",
            "--move-to-review",
        ]
    )

    assert code == 1
    assert fake_client.comments == []
    assert fake_client.states == []
    out = capsys.readouterr().out
    assert "blocked_by_policy" in out


def test_run_linear_blocks_done_without_successful_evidence_publish(
    monkeypatch,
    tmp_path: Path,
    capsys,
) -> None:
    fake_client.comments.clear()
    fake_client.states.clear()
    monkeypatch.setattr(cli.LinearClient, "from_env", FakeClient.from_env)
    monkeypatch.setattr(cli, "run_local", lambda config: _run_result(tmp_path))

    code = cli.main(
        [
            "run-linear",
            "--issue-id",
            "ISS-1",
            "--agent",
            "noop",
            "--repo",
            str(tmp_path),
            "--workspace-root",
            str(tmp_path),
            "--close-done",
        ]
    )

    assert code == 0
    assert fake_client.comments == []
    assert fake_client.states == []
    out = capsys.readouterr().out
    assert "evidence publication did not succeed" in out
