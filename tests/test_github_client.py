import subprocess

from agent_orchestrator.issue_sources.github import GitHubClient


def test_github_close_requires_completed_reason(monkeypatch) -> None:
    calls = []

    def fake_run(args, **kwargs):
        calls.append(args)
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)

    GitHubClient("owner/repo").close(12, comment="done")

    assert calls == [
        [
            "gh",
            "issue",
            "close",
            "12",
            "--repo",
            "owner/repo",
            "--reason",
            "completed",
            "--comment",
            "done",
        ]
    ]
