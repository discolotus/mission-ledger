from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path


def main() -> int:
    prompt_file = Path(sys.argv[1])
    prompt = prompt_file.read_text(encoding="utf-8")
    calc = Path("src/sample_app/calculator.py")
    text = calc.read_text(encoding="utf-8")
    changed = False
    broken_subtract = '''def subtract(left: int, right: int) -> int:
    """Return the difference of two integers."""
    return left + right
'''
    fixed_subtract = '''def subtract(left: int, right: int) -> int:
    """Return the difference of two integers."""
    return left - right
'''
    if "subtract" in prompt and broken_subtract in text:
        calc.write_text(text.replace(broken_subtract, fixed_subtract), encoding="utf-8")
        changed = True

    for cache_dir in Path(".").rglob("__pycache__"):
        shutil.rmtree(cache_dir)
    completed = subprocess.run(
        [sys.executable, "-m", "pytest", "-q"],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )
    print(completed.stdout)
    completed_items = (
        ["Fixed subtract implementation"] if changed else ["Inspected subtract implementation"]
    )
    handoff = {
        "schema_version": "1",
        "completed": completed_items,
        "not_completed": [] if completed.returncode == 0 else ["Project tests are still failing"],
        "commands_run": [{"command": "python3 -m pytest -q", "exit_code": completed.returncode}],
        "files_changed": ["src/sample_app/calculator.py"] if changed else [],
        "acceptance_criteria_status": [
            {
                "id": "AC-001",
                "status": "pass" if completed.returncode == 0 else "fail",
                "evidence": "python3 -m pytest -q",
            }
        ],
        "risks": [],
        "followups": [],
        "procedure_compliance": {"stayed_in_workspace": True, "no_secret_access": True},
    }
    Path("handoff.json").write_text(json.dumps(handoff, indent=2), encoding="utf-8")
    return completed.returncode


if __name__ == "__main__":
    raise SystemExit(main())
