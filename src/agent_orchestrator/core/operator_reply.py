"""Non-interactive operator reply command support."""

from __future__ import annotations

import shlex
import subprocess
from collections.abc import Callable


def build_operator_reply_callable(command: str | None) -> Callable[[str], str] | None:
    """Build a reply function that sends chat messages to a command on stdin."""

    if command is None:
        return None
    argv = shlex.split(command)
    if not argv:
        raise ValueError("--operator-reply-command must not be empty")

    def reply(message: str) -> str:
        try:
            completed = subprocess.run(
                argv,
                input=message,
                text=True,
                capture_output=True,
                check=False,
            )
        except FileNotFoundError as exc:
            raise RuntimeError(
                f"operator reply command executable not found: {argv[0]}"
            ) from exc
        if completed.returncode != 0:
            details = (completed.stderr or completed.stdout).strip()
            if not details:
                details = f"exit {completed.returncode}"
            raise RuntimeError(f"operator reply command failed: {details}")
        return completed.stdout.strip()

    return reply
