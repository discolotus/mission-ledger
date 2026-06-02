"""Tests for mission and milestone state transition guards."""

import pytest

from agent_orchestrator.core.mission.state import (
    InvalidTransitionError,
    transition_milestone_state,
    transition_mission_state,
)


def test_mission_happy_path_planned_to_passed():
    assert transition_mission_state("planned", "approve") == "approved"
    assert transition_mission_state("approved", "start") == "running"
    assert transition_mission_state("running", "validate") == "validating"
    assert transition_mission_state("validating", "pass") == "passed"


def test_mission_repair_cycle():
    assert transition_mission_state("validating", "fail") == "needs_repair"
    assert transition_mission_state("needs_repair", "retry") == "running"


def test_mission_block_transitions():
    assert transition_mission_state("running", "block") == "blocked"
    assert transition_mission_state("validating", "block") == "blocked"
    assert transition_mission_state("needs_repair", "block") == "blocked"


def test_mission_running_fail():
    assert transition_mission_state("running", "fail") == "needs_repair"


def test_mission_archive_from_any_state():
    for state in ("planned", "approved", "running", "validating", "needs_repair", "blocked", "passed", "failed"):
        assert transition_mission_state(state, "archive") == "archived"


def test_mission_archive_from_archived_is_illegal():
    with pytest.raises(InvalidTransitionError):
        transition_mission_state("archived", "archive")


def test_mission_illegal_transitions_raise():
    with pytest.raises(InvalidTransitionError, match="planned.*start"):
        transition_mission_state("planned", "start")
    with pytest.raises(InvalidTransitionError, match="passed.*approve"):
        transition_mission_state("passed", "approve")
    with pytest.raises(InvalidTransitionError):
        transition_mission_state("blocked", "pass")


def test_mission_transition_error_is_mission_state_error():
    from agent_orchestrator.core.mission.state import MissionStateError

    with pytest.raises(MissionStateError):
        transition_mission_state("planned", "pass")


def test_milestone_happy_path():
    assert transition_milestone_state("planned", "start") == "running"
    assert transition_milestone_state("running", "validate") == "validating"
    assert transition_milestone_state("validating", "pass") == "passed"
    assert transition_milestone_state("validating", "fail") == "needs_repair"
    assert transition_milestone_state("needs_repair", "retry") == "running"


def test_milestone_block():
    assert transition_milestone_state("running", "block") == "blocked"
    assert transition_milestone_state("validating", "block") == "blocked"


def test_milestone_archive():
    assert transition_milestone_state("running", "archive") == "archived"


def test_milestone_illegal_transition():
    with pytest.raises(InvalidTransitionError):
        transition_milestone_state("passed", "start")
    with pytest.raises(InvalidTransitionError):
        transition_milestone_state("planned", "pass")
