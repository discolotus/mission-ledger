from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path


def main() -> int:
    _prompt_file = Path(sys.argv[1])
    calc = Path("src/sample_app/calculator.py")
    source = calc.read_text(encoding="utf-8") if calc.exists() else ""
    fixed = "return left - right" in source
    for cache_dir in Path(".").rglob("__pycache__"):
        shutil.rmtree(cache_dir)
    tests = subprocess.run(
        [sys.executable, "-m", "pytest", "-q"],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )
    passed = fixed and tests.returncode == 0
    summary = (
        "standard project validator passed"
        if passed
        else "standard project validator found defects"
    )
    payload = {
        "summary": summary,
        "verdicts": [
            {
                "assertion_id": "AC-001",
                "status": "pass" if passed else "fail",
                "reason": "subtract is fixed and pytest passes" if passed else tests.stdout[-500:],
            }
        ],
        "repair_required": not passed,
        "repair_instructions": (
            "Fix src/sample_app/calculator.py so subtract returns left - right, then rerun pytest."
            if not passed
            else ""
        ),
    }
    Path("validator.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(payload["summary"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
