"""Tests for explicit tracker import as conversation-first mission drafts."""

from __future__ import annotations

import json

from agent_orchestrator import cli
from agent_orchestrator.core.models import MissionDiscussionPacket, NormalizedIssue, ValidationAssertion
from agent_orchestrator.core.planning import build_deterministic_plan, build_goal_from_discussion
from agent_orchestrator.issue_sources.github import discussion_packet_from_github_issue
from agent_orchestrator.issue_sources.linear import discussion_packet_from_linear_issue


def test_github_issue_import_becomes_needs_clarification_discussion_draft():
    issue = NormalizedIssue(
        source="github",
        external_id="#42",
        title="Add CSV export button",
        body="Users need a button to export the dashboard.",
        url="https://github.com/acme/app/issues/42",
        state="OPEN",
        labels=("enhancement", "needs-design"),
        repo="acme/app",
    )

    packet = discussion_packet_from_github_issue(issue, mission_id="csv-export")
    planned = build_deterministic_plan(
        build_goal_from_discussion(packet),
        mission_id=packet.mission_id,
        source="github_import:acme/app#42",
        discussion=packet,
    )

    assert packet.goal == "Add CSV export button"
    assert packet.provenance["source_type"] == "github_import"
    assert packet.provenance["source_ref"] == "github:acme/app#42"
    assert "enhancement" in packet.provenance["labels"]
    assert packet.publication_intent["canonical_source"] == "local_mission"
    assert packet.publication_intent["tracker_import_mode"] == "draft_only"
    assert packet.open_questions
    assert planned.plan.status == "needs_clarification"
    assert planned.plan.approved is False


def test_linear_issue_import_preserves_validation_contract_as_acceptance_candidates():
    issue = NormalizedIssue(
        source="linear",
        external_id="ENG-17",
        title="Harden checkout retry flow",
        body="Retry transient payment failures.\n\n- [ ] Retries stop after three attempts\n- [ ] Permanent failures are not retried",
        url="https://linear.app/acme/issue/ENG-17/harden-checkout-retry-flow",
        state="Todo",
        labels=("checkout",),
        priority=2,
        attachments=("https://example.com/spec",),
        validation_contract=(
            ValidationAssertion(id="A001", statement="Retries stop after three attempts", source="linear:ENG-17"),
            ValidationAssertion(id="A002", statement="Permanent failures are not retried", source="linear:ENG-17"),
        ),
    )

    packet = discussion_packet_from_linear_issue(issue, mission_id="checkout-retry")
    planned = build_deterministic_plan(
        build_goal_from_discussion(packet),
        validation_contract=issue.validation_contract,
        mission_id=packet.mission_id,
        source="linear_import:ENG-17",
        discussion=packet,
    )

    assert packet.provenance["source_type"] == "linear_import"
    assert packet.provenance["source_ref"] == "linear:ENG-17"
    assert packet.acceptance_criteria_candidates == (
        "Retries stop after three attempts",
        "Permanent failures are not retried",
    )
    assert packet.open_questions == ()
    assert planned.plan.status == "draft"
    assert planned.plan.approved is False


def test_plan_mission_cli_imports_github_issue_as_unapproved_draft(tmp_path, monkeypatch, capsys):
    class FakeGitHubClient:
        def __init__(self, repo: str):
            assert repo == "acme/app"

        def get_issue_discussion(self, number: int, *, mission_id: str) -> MissionDiscussionPacket:
            assert number == 42
            return MissionDiscussionPacket(
                mission_id=mission_id,
                goal="Add CSV export button",
                context_summary="Imported from GitHub for adaptation.",
                open_questions=("What acceptance criteria should govern this mission?",),
                publication_intent={"canonical_source": "local_mission", "tracker_import_mode": "draft_only"},
                provenance={"source_type": "github_import", "source_ref": "github:acme/app#42"},
            )

    monkeypatch.setattr(cli, "GitHubClient", FakeGitHubClient)
    mission_root = tmp_path / "_missions"

    code = cli.main([
        "plan-mission",
        "--github-issue",
        "acme/app#42",
        "--mission-id",
        "csv-export",
        "--mission-root",
        str(mission_root),
        "--write",
    ])

    assert code == 0
    assert json.loads(capsys.readouterr().out)["status"] == "needs_clarification"
    mission = json.loads((mission_root / "csv-export" / "mission.json").read_text())
    discussion = json.loads((mission_root / "csv-export" / "discussion.json").read_text())
    assert mission["status"] == "needs_clarification"
    assert mission["approved"] is False
    assert mission["source"] == "github_import:acme/app#42"
    assert discussion["provenance"]["source_type"] == "github_import"
