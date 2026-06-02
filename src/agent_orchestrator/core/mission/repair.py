"""Mission repair task rendering."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path


class RepairCapExceeded(ValueError):
    """Raised when configured repair caps would be exceeded."""


@dataclass(frozen=True)
class RepairTaskInput:
    mission_id: str
    milestone_id: str
    feature_task_id: str
    feature_task_path: Path
    changed_files: tuple[str, ...] = ()
    behavior_artifacts: tuple[str, ...] = ()
    validator_summary: str = ""
    failed_assertions: tuple[str, ...] = ()
    discovered_issue_ids: tuple[str, ...] = ()
    repair_instructions: str = ""


def render_repair_task(
    mission_dir: Path,
    repair: RepairTaskInput,
    *,
    feature_attempt_count: int,
    milestone_attempt_count: int,
    max_feature_attempts: int = 1,
    max_milestone_attempts: int = 3,
) -> Path:
    """Render a capped repair task markdown file under repair-tasks/."""

    if feature_attempt_count >= max_feature_attempts:
        raise RepairCapExceeded(f"feature repair cap exceeded for {repair.feature_task_id}")
    if milestone_attempt_count >= max_milestone_attempts:
        raise RepairCapExceeded(f"milestone repair cap exceeded for {repair.milestone_id}")

    attempt = feature_attempt_count + 1
    out_dir = mission_dir / "repair-tasks"
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"R{attempt:03d}-{_slug(repair.feature_task_id)}.md"
    original = repair.feature_task_path.read_text(encoding="utf-8") if repair.feature_task_path.exists() else "(original feature task missing)"

    path.write_text(
        f"""# Repair task R{attempt:03d}: {repair.feature_task_id}

Mission: `{repair.mission_id}`  
Milestone: `{repair.milestone_id}`  
Feature task: `{repair.feature_task_id}`

## Original feature task

```markdown
{original.strip()}
```

## Validator summary

{repair.validator_summary or '(no summary provided)'}

## Failed required assertions

{_bullets(repair.failed_assertions)}

## Source discovered issues

{_bullets(repair.discovered_issue_ids)}

## Changed files from latest run

{_bullets(repair.changed_files)}

## Behavior artifacts

{_bullets(repair.behavior_artifacts)}

## Repair instructions

{repair.repair_instructions or 'Address the failed assertions above with the smallest safe change.'}

## Acceptance criteria

- All failed required assertions listed above pass.
- Host validation commands pass.
- Any changed behavior has updated/captured behavior evidence.
- The repair stays scoped to the original feature task and does not merge or push.
""",
        encoding="utf-8",
    )
    return path


def _bullets(items: tuple[str, ...]) -> str:
    return "\n".join(f"- `{item}`" for item in items) if items else "- none"


def _slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "-", text).strip("-")[:80] or "feature"
