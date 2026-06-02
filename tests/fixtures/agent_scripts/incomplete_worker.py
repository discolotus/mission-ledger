from __future__ import annotations

import json
import sys
from pathlib import Path


def main() -> int:
    _prompt_file = Path(sys.argv[1])
    handoff = {
        "schema_version": "1",
        "completed": ["Inspected task but left implementation unchanged"],
        "not_completed": ["subtract implementation still needs repair"],
        "commands_run": [{"command": "not run", "exit_code": None}],
        "files_changed": [],
        "acceptance_criteria_status": [
            {"id": "AC-001", "status": "unknown", "evidence": "worker did not run tests"}
        ],
        "risks": ["validator should request repair"],
        "followups": [],
        "procedure_compliance": {"stayed_in_workspace": True, "no_secret_access": True},
    }
    Path("handoff.json").write_text(json.dumps(handoff, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
