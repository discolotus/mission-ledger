from pathlib import Path

from agent_orchestrator.core.models import (
    Handoff,
    NormalizedIssue,
    ValidationAssertion,
)


def test_validation_assertion_to_json() -> None:
    assertion = ValidationAssertion(
        id="AC-001",
        statement="Export button downloads a CSV file.",
        source="task.md:acceptance-criteria",
        required=True,
        method="behavior",
        status="untested",
    )

    assert assertion.to_json() == {
        "id": "AC-001",
        "statement": "Export button downloads a CSV file.",
        "source": "task.md:acceptance-criteria",
        "required": True,
        "method": "behavior",
        "status": "untested",
        "evidence": [],
    }


def test_normalized_issue_serializes_validation_contract() -> None:
    issue = NormalizedIssue(
        source="local",
        external_id="LOCAL-1",
        title="Export CSV",
        body="Body",
        validation_contract=(
            ValidationAssertion(id="AC-001", statement="Exports CSV", source="task", required=True),
        ),
    )

    data = issue.to_json()

    assert data["validation_contract"] == [
        {
            "id": "AC-001",
            "statement": "Exports CSV",
            "source": "task",
            "required": True,
            "method": "scrutiny",
            "status": "untested",
            "evidence": [],
        }
    ]


def test_handoff_to_json() -> None:
    handoff = Handoff(
        path=Path("/tmp/run/handoff.json"),
        present=True,
        valid=True,
        data={"completed": ["Added export"]},
        errors=(),
    )

    assert handoff.to_json()["present"] is True
    assert handoff.to_json()["valid"] is True
    assert handoff.to_json()["data"] == {"completed": ["Added export"]}
