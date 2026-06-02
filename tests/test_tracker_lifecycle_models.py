from agent_orchestrator.issue_sources.lifecycle import TrackerLifecycle, TrackerMutationResult


class FakeLifecycle:
    def __init__(self) -> None:
        self.calls = []

    def fetch(self, issue_id: str):
        self.calls.append(("fetch", issue_id))
        return {"id": issue_id}

    def claim(self, issue_id: str, *, assignee: str | None = None) -> TrackerMutationResult:
        self.calls.append(("claim", issue_id, assignee))
        return TrackerMutationResult(status="success", action="claim", external_url="fake://issue/1", message="claimed")

    def publish_evidence(self, issue_id: str, evidence: str, *, run_result=None) -> TrackerMutationResult:
        return TrackerMutationResult(status="success", action="publish_evidence", message=evidence)

    def move_to_review(self, issue_id: str, *, run_result=None) -> TrackerMutationResult:
        return TrackerMutationResult(status="skipped", action="move_to_review", message="not configured")

    def close_done(self, issue_id: str, *, run_result=None) -> TrackerMutationResult:
        return TrackerMutationResult(status="blocked_by_policy", action="close_done", errors=("missing proof",))


def test_tracker_mutation_result_serializes() -> None:
    result = TrackerMutationResult(status="failed", action="publish_evidence", external_url="u", message="m", errors=("e",))
    data = result.to_json()
    assert data == {"status": "failed", "action": "publish_evidence", "external_url": "u", "message": "m", "errors": ["e"]}
    assert TrackerMutationResult.from_json(data) == result


def test_fake_lifecycle_satisfies_protocol() -> None:
    lifecycle = FakeLifecycle()
    assert isinstance(lifecycle, TrackerLifecycle)
    assert lifecycle.fetch("ISS-1") == {"id": "ISS-1"}
    assert lifecycle.claim("ISS-1", assignee="me").status == "success"
    assert lifecycle.close_done("ISS-1").status == "blocked_by_policy"
