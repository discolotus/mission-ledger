"""GitHub issue source and publisher helpers via gh CLI."""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass

from agent_orchestrator.core.models import MissionDiscussionPacket, NormalizedIssue
from agent_orchestrator.core.validation_contracts import extract_validation_contract


class GitHubError(RuntimeError):
    """Raised when gh operations fail."""


def discussion_packet_from_github_issue(issue: NormalizedIssue, *, mission_id: str) -> MissionDiscussionPacket:
    """Adapt a GitHub issue into a draft-only mission discussion packet.

    Tracker imports are intentionally treated as ambiguous mission drafts: the
    imported issue contributes goal/context/acceptance hints, but local mission
    artifacts remain canonical and workers still require explicit approval.
    """

    repo = issue.repo or "unknown"
    source_ref = f"github:{repo}{issue.external_id}"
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
            "source_type": "github_import",
            "source_ref": source_ref,
            "external_id": issue.external_id,
            "url": issue.url,
            "repo": issue.repo,
            "state": issue.state,
            "labels": list(issue.labels),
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
    parts = [f"Imported GitHub issue {issue.external_id} from {issue.repo or 'unknown repository'}."]
    if issue.state:
        parts.append(f"State: {issue.state}.")
    if issue.labels:
        parts.append(f"Labels: {', '.join(issue.labels)}.")
    if issue.url:
        parts.append(f"URL: {issue.url}.")
    if issue.body.strip():
        parts.extend(["", issue.body.strip()])
    return "\n".join(parts)


@dataclass(frozen=True)
class GitHubClient:
    repo: str

    def _gh(self, args: list[str]) -> str:
        completed = subprocess.run(
            ["gh", *args],
            text=True,
            capture_output=True,
            check=False,
        )
        if completed.returncode != 0:
            raise GitHubError(completed.stderr.strip() or completed.stdout.strip())
        return completed.stdout

    def get_issue(self, number: int) -> NormalizedIssue:
        raw = self._gh(
            [
                "issue",
                "view",
                str(number),
                "--repo",
                self.repo,
                "--json",
                "number,title,body,url,state,labels",
            ]
        )
        data = json.loads(raw)
        body = data.get("body") or ""
        title = data["title"]
        return NormalizedIssue(
            source="github",
            external_id=f"#{data['number']}",
            title=title,
            body=body,
            url=data.get("url"),
            state=data.get("state"),
            labels=tuple(label["name"] for label in data.get("labels", [])),
            repo=self.repo,
            validation_contract=extract_validation_contract(
                body,
                source=f"github:{self.repo}#{data['number']}",
                title=title,
            ),
        )

    def get_issue_discussion(self, number: int, *, mission_id: str) -> MissionDiscussionPacket:
        """Fetch an issue and adapt it into a mission discussion draft."""

        return discussion_packet_from_github_issue(self.get_issue(number), mission_id=mission_id)

    def comment(self, number: int, body: str) -> None:
        self._gh(["issue", "comment", str(number), "--repo", self.repo, "--body", body])

    def close(self, number: int, *, comment: str | None = None) -> None:
        args = ["issue", "close", str(number), "--repo", self.repo, "--reason", "completed"]
        if comment:
            args.extend(["--comment", comment])
        self._gh(args)
