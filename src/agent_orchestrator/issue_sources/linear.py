"""Linear issue source and lifecycle adapter.

This module intentionally uses only stdlib urllib so the v0 package has no hard runtime
HTTP dependency. Tokens come from LINEAR_API_KEY, never config files.
"""

from __future__ import annotations

import json
import os
import urllib.request
from dataclasses import dataclass
from typing import Any

from agent_orchestrator.core.models import MissionDiscussionPacket, NormalizedIssue
from agent_orchestrator.core.validation_contracts import extract_validation_contract
from agent_orchestrator.issue_sources.lifecycle import TrackerMutationResult

LINEAR_ENDPOINT = "https://api.linear.app/graphql"


class LinearError(RuntimeError):
    """Raised when Linear returns GraphQL or transport errors."""


def discussion_packet_from_linear_issue(issue: NormalizedIssue, *, mission_id: str) -> MissionDiscussionPacket:
    """Adapt a Linear issue into a draft-only mission discussion packet."""

    criteria = _acceptance_candidates(issue)
    return MissionDiscussionPacket(
        mission_id=mission_id,
        goal=issue.title,
        context_summary=_context_summary(issue),
        acceptance_criteria_candidates=criteria,
        open_questions=_clarification_questions(criteria),
        publication_intent={
            "canonical_source": "local_mission",
            "tracker_import_mode": "draft_only",
            "mirror_back_after_approval": True,
        },
        provenance={
            "source_type": "linear_import",
            "source_ref": f"linear:{issue.external_id}",
            "external_id": issue.external_id,
            "url": issue.url,
            "state": issue.state,
            "labels": list(issue.labels),
            "priority": issue.priority,
            "attachments": list(issue.attachments),
        },
    )


def _acceptance_candidates(issue: NormalizedIssue) -> tuple[str, ...]:
    if issue.validation_contract:
        return tuple(assertion.statement for assertion in issue.validation_contract)
    if issue.acceptance_criteria:
        return issue.acceptance_criteria
    return ()


def _clarification_questions(criteria: tuple[str, ...]) -> tuple[str, ...]:
    if criteria:
        return ()
    return (
        "What mission-level acceptance criteria should govern this imported tracker issue?",
        "What constraints, non-goals, and risk tolerance should the mission preserve?",
    )


def _context_summary(issue: NormalizedIssue) -> str:
    parts = [f"Imported Linear issue {issue.external_id}."]
    if issue.state:
        parts.append(f"State: {issue.state}.")
    if issue.priority is not None:
        parts.append(f"Priority: {issue.priority}.")
    if issue.labels:
        parts.append(f"Labels: {', '.join(issue.labels)}.")
    if issue.attachments:
        parts.append(f"Attachments: {', '.join(issue.attachments)}.")
    if issue.url:
        parts.append(f"URL: {issue.url}.")
    if issue.body.strip():
        parts.extend(["", issue.body.strip()])
    return "\n".join(parts)


@dataclass(frozen=True)
class LinearClient:
    api_key: str

    @classmethod
    def from_env(cls) -> "LinearClient":
        key = os.environ.get("LINEAR_API_KEY")
        if not key:
            raise LinearError("LINEAR_API_KEY is required for Linear operations")
        return cls(api_key=key)

    def graphql(self, query: str, variables: dict[str, object] | None = None) -> dict[str, object]:
        payload = json.dumps({"query": query, "variables": variables or {}}).encode()
        req = urllib.request.Request(
            LINEAR_ENDPOINT,
            data=payload,
            headers={
                "Content-Type": "application/json",
                "Authorization": self.api_key,
            },
        )
        with urllib.request.urlopen(req, timeout=30) as response:  # noqa: S310 - fixed HTTPS API
            data = json.load(response)
        if data.get("errors"):
            raise LinearError(json.dumps(data["errors"], indent=2))
        return data

    def get_issue(self, identifier: str) -> NormalizedIssue:
        query = """
        query($id: String!) {
          issue(id: $id) {
            identifier
            title
            description
            priority
            url
            state { name type }
            team { key }
            project { name slugId }
            labels { nodes { name } }
            attachments { nodes { url title } }
          }
        }
        """
        data = self.graphql(query, {"id": identifier})
        issue = data["data"]["issue"]  # type: ignore[index]
        if not issue:
            raise LinearError(f"Linear issue not found: {identifier}")
        labels = tuple(label["name"] for label in issue["labels"]["nodes"])
        attachments = tuple(node["url"] for node in issue["attachments"]["nodes"])
        body = issue.get("description") or ""
        title = issue["title"]
        return NormalizedIssue(
            source="linear",
            external_id=issue["identifier"],
            title=title,
            body=body,
            url=issue.get("url"),
            state=issue["state"]["name"] if issue.get("state") else None,
            labels=labels,
            priority=issue.get("priority"),
            attachments=attachments,
            validation_contract=extract_validation_contract(body, source=f"linear:{issue['identifier']}", title=title),
        )

    def get_issue_discussion(self, identifier: str, *, mission_id: str) -> MissionDiscussionPacket:
        """Fetch an issue and adapt it into a mission discussion draft."""

        return discussion_packet_from_linear_issue(self.get_issue(identifier), mission_id=mission_id)

    def comment(self, issue_uuid_or_identifier: str, body: str) -> str:
        issue_query = """
        query($id: String!) { issue(id: $id) { id url } }
        """
        issue_data = self.graphql(issue_query, {"id": issue_uuid_or_identifier})
        issue = issue_data["data"]["issue"]  # type: ignore[index]
        issue_id = issue["id"]
        mutation = """
        mutation($input: CommentCreateInput!) {
          commentCreate(input: $input) { success comment { id url } }
        }
        """
        data = self.graphql(mutation, {"input": {"issueId": issue_id, "body": body}})
        comment = data["data"]["commentCreate"]["comment"]  # type: ignore[index]
        return comment.get("url") or comment["id"]

    def update_state(self, issue_uuid_or_identifier: str, state_name: str) -> str:
        issue_query = """
        query($id: String!) { issue(id: $id) { id team { states { nodes { id name } } } } }
        """
        issue_data = self.graphql(issue_query, {"id": issue_uuid_or_identifier})
        issue = issue_data["data"]["issue"]  # type: ignore[index]
        state_id = None
        for state in issue["team"]["states"]["nodes"]:
            if str(state["name"]).lower() == state_name.lower():
                state_id = state["id"]
                break
        if not state_id:
            raise LinearError(f"Linear state not found: {state_name}")
        mutation = """
        mutation($id: String!, $input: IssueUpdateInput!) { issueUpdate(id: $id, input: $input) { success issue { url } } }
        """
        data = self.graphql(mutation, {"id": issue["id"], "input": {"stateId": state_id}})
        return data["data"]["issueUpdate"]["issue"]["url"]  # type: ignore[index]


@dataclass(frozen=True)
class LinearLifecycle:
    client: Any
    review_state: str = "In Review"
    done_state: str = "Done"

    def fetch(self, issue_id: str) -> NormalizedIssue:
        return self.client.get_issue(issue_id)

    def claim(self, issue_id: str, *, assignee: str | None = None) -> TrackerMutationResult:
        return TrackerMutationResult(status="skipped", action="claim", message="Linear claim is not configured in this slice")

    def publish_evidence(self, issue_id: str, evidence: str, *, run_result: Any | None = None) -> TrackerMutationResult:
        try:
            url = self.client.comment(issue_id, evidence)
            return TrackerMutationResult(status="success", action="publish_evidence", external_url=url, message="published Linear evidence comment")
        except Exception as exc:  # pragma: no cover - exercised through fakes
            return TrackerMutationResult(status="failed", action="publish_evidence", message="failed to publish Linear evidence", errors=(str(exc),))

    def move_to_review(self, issue_id: str, *, run_result: Any | None = None) -> TrackerMutationResult:
        return self._state(issue_id, self.review_state, "move_to_review")

    def close_done(self, issue_id: str, *, run_result: Any | None = None) -> TrackerMutationResult:
        return self._state(issue_id, self.done_state, "close_done")

    def _state(self, issue_id: str, state: str, action: str) -> TrackerMutationResult:
        try:
            if hasattr(self.client, "update_state"):
                url = self.client.update_state(issue_id, state)
            else:
                url = self.client.move_state(issue_id, state)
            return TrackerMutationResult(status="success", action=action, external_url=url, message=f"moved Linear issue to {state}")
        except Exception as exc:  # pragma: no cover - exercised through fakes
            return TrackerMutationResult(status="failed", action=action, message=f"failed to move Linear issue to {state}", errors=(str(exc),))
