from __future__ import annotations

import json
import sys
from pathlib import Path


def main() -> int:
    prompt_file = Path(sys.argv[1])
    prompt = prompt_file.read_text(encoding="utf-8")
    Path("agent_observed_prompt.md").write_text(prompt, encoding="utf-8")
    handoff = {
        "schema_version": "1",
        "completed": ["Inspected the Pomodoro feature task prompt."],
        "not_completed": [],
        "commands_run": [{"command": "prompt_context_worker", "exit_code": 0}],
        "files_changed": [],
        "acceptance_criteria_status": [
            {
                "id": "A001",
                "status": "pass",
                "evidence": "scripted smoke worker completed",
            }
        ],
        "risks": [],
        "followups": [],
        "procedure_compliance": {"stayed_in_workspace": True, "no_secret_access": True},
    }
    Path("handoff.json").write_text(json.dumps(handoff, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
