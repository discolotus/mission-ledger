from __future__ import annotations

import json
import sys
from pathlib import Path


REQUIRED_SNIPPETS = (
    "Mission: `terminal-pomodoro-v1` — Build a terminal-based Pomodoro timer MVP",
    "Milestone: `M001` — Timer CLI foundation",
    "Feature task: `F001` — CLI exposes a pomodoro command with configurable work minutes, break minutes, and cycle count",
    "`A001` (required, method: behavior): CLI exposes a pomodoro command",
    "expected evidence: CLI smoke transcript or behavior-check log showing the command works.",
    "## Mission review checklist",
    "For `behavior` assertions, inspect behavior QA artifacts or run/log evidence",
    "For `static` assertions, prefer automated validation output",
    "For `scrutiny` assertions, inspect the relevant diff",
    "Do not pass an assertion based only on the worker handoff",
    "diff.patch",
    "agent.log",
    "validation.log",
    "handoff.json",
)


def main() -> int:
    prompt_file = Path(sys.argv[1])
    prompt = prompt_file.read_text(encoding="utf-8")
    missing = [snippet for snippet in REQUIRED_SNIPPETS if snippet not in prompt]
    payload = {
        "summary": "validator prompt contains mission context" if not missing else "validator prompt is missing context",
        "verdicts": [
            {
                "assertion_id": "A001",
                "status": "pass" if not missing else "fail",
                "reason": "checked persisted validator TASK.md prompt context",
                "evidence": "missing: " + ", ".join(missing) if missing else "all required snippets present",
            }
        ],
        "repair_required": bool(missing),
        "repair_instructions": "Add mission/milestone/feature context and independent-evidence instructions to validator prompt." if missing else "",
    }
    Path("validator.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(payload["summary"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
