from agent_orchestrator.core.validation_contracts import extract_validation_contract


def test_extracts_acceptance_criteria_checklist() -> None:
    body = """
# Feature

## Acceptance Criteria
- [ ] Export button downloads CSV.
- [x] CSV includes headers.

## Notes
- Not a criterion.
"""

    assertions = extract_validation_contract(body, source="task.md")

    assert [item.id for item in assertions] == ["AC-001", "AC-002"]
    assert [item.statement for item in assertions] == [
        "Export button downloads CSV.",
        "CSV includes headers.",
    ]
    assert all(item.required for item in assertions)


def test_extracts_bullets_under_requirements_heading() -> None:
    body = """
## Requirements
- Must support JSON output.
- Must preserve existing text output.
"""

    assertions = extract_validation_contract(body, source="issue")

    assert [item.statement for item in assertions] == [
        "Must support JSON output.",
        "Must preserve existing text output.",
    ]


def test_falls_back_to_draft_assertion_when_no_criteria() -> None:
    body = "Fix the login redirect bug."

    assertions = extract_validation_contract(body, source="issue", title="Login redirect")

    assert len(assertions) == 1
    assert assertions[0].id == "AC-001"
    assert assertions[0].statement == "Complete the requested work: Login redirect"
    assert assertions[0].source == "issue:fallback"
    assert assertions[0].method == "scrutiny"


def test_infers_validation_methods_and_evidence_expectations() -> None:
    body = """
## Acceptance Criteria
- [ ] CLI exposes a pomodoro command with configurable work minutes, break minutes, and cycle count.
- [ ] Timer engine can run in fast/test mode using an injectable clock or tick callback so tests do not sleep.
- [ ] Automated tests cover phase transitions, formatting, argument validation, and pause/resume/quit behavior.
- [ ] README documents install/run/test commands and a short example session.
- [ ] User can pause, resume, and quit via keyboard-friendly controls or documented commands.
- [ ] Product manager signs off that the tone feels focused and calm.
"""

    assertions = extract_validation_contract(body, source="issue")

    assert [assertion.method for assertion in assertions] == [
        "behavior",
        "static",
        "static",
        "scrutiny",
        "behavior",
        "scrutiny",
    ]
    assert assertions[0].evidence == ("CLI smoke transcript or behavior-check log showing the command works.",)
    assert assertions[1].evidence == ("Automated test output proving the implementation works without wall-clock sleeps.",)
    assert assertions[3].evidence == ("Documentation diff plus rendered/readable install, run, and test instructions.",)


def test_legacy_manual_marker_is_stripped_without_generating_human_contract() -> None:
    assertions = extract_validation_contract(
        """
## Acceptance Criteria
- [ ] [human_review] CLI output feels pleasant to use.
""",
        source="issue",
    )

    assert assertions[0].method == "scrutiny"
    assert assertions[0].statement == "CLI output feels pleasant to use."
    assert assertions[0].human_review_required is True


def test_generated_contract_methods_do_not_reference_human_review() -> None:
    assertions = extract_validation_contract(
        """
## Acceptance Criteria
- [ ] Signup form creates a user account.
- [ ] README documents the setup flow.
- [ ] Unit parser handles empty rows.
""",
        source="issue",
    )

    assert "human_review" not in {assertion.method for assertion in assertions}


def test_human_review_is_separate_from_agent_visible_method() -> None:
    assertions = extract_validation_contract(
        """
## Acceptance Criteria
- [ ] [manual] Product manager signs off that the tone feels focused and calm.
""",
        source="issue",
    )

    assert assertions[0].method == "scrutiny"
    assert assertions[0].human_review_required is True
    assert assertions[0].to_agent_json() == {
        "id": "AC-001",
        "statement": "Product manager signs off that the tone feels focused and calm.",
        "source": "issue",
        "required": True,
        "method": "scrutiny",
        "status": "untested",
        "evidence": ["Code/documentation diff reviewed against the assertion."],
    }
