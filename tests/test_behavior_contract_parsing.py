from agent_orchestrator.core.validation_contracts import extract_validation_contract


def test_behavior_marker_sets_behavior_method_and_cleans_statement() -> None:
    assertions = extract_validation_contract(
        """
# Task

## Acceptance Criteria
- [ ] [behavior] Export button downloads a CSV file.
- [ ] [screenshot] Preview page shows the generated chart.
- [ ] Unit parser handles empty rows.
""",
        source="task.md",
        title="CSV export",
    )

    assert assertions[0].method == "behavior"
    assert assertions[0].statement == "Export button downloads a CSV file."
    assert assertions[1].method == "behavior"
    assert assertions[1].statement == "Preview page shows the generated chart."
    assert assertions[2].method == "scrutiny"


def test_behavior_prefix_sets_behavior_method() -> None:
    assertions = extract_validation_contract(
        """
## Acceptance Criteria
- Behavior: User can create an account from the signup form.
""",
        source="issue.md",
    )

    assert assertions[0].method == "behavior"
    assert assertions[0].statement == "User can create an account from the signup form."
