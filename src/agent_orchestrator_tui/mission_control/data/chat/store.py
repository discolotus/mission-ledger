"""Operator chat persistence for Mission Control."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from agent_orchestrator_tui.mission_control.domain.models import CHAT_LOG_FILENAME, ChatMessage


def load_chat_messages(mission_dir: Path) -> list[ChatMessage]:
    path = mission_dir / CHAT_LOG_FILENAME
    if not path.exists():
        return []
    messages: list[ChatMessage] = []
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    for line in lines:
        if not line.strip():
            continue
        try:
            data = json.loads(line)
        except json.JSONDecodeError:
            messages.append(ChatMessage(role="note", content=line))
            continue
        if not isinstance(data, dict):
            continue
        content = str(data.get("content") or data.get("message") or "").strip()
        if not content:
            continue
        messages.append(
            ChatMessage(
                role=str(data.get("role") or "operator"),
                content=content,
                timestamp=str(data.get("timestamp") or data.get("created_at") or ""),
                kind=str(data.get("kind") or "message"),
            )
        )
    return messages


def append_chat_message(
    mission_root: Path,
    mission_id: str,
    content: str,
    *,
    role: str = "operator",
    kind: str = "guidance",
) -> ChatMessage:
    mission_dir = mission_root / mission_id
    mission_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "timestamp": datetime.now(UTC).isoformat(timespec="seconds"),
        "role": role,
        "kind": kind,
        "content": content,
    }
    with (mission_dir / CHAT_LOG_FILENAME).open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, sort_keys=True) + "\n")
    return ChatMessage(
        role=role,
        content=content,
        timestamp=payload["timestamp"],
        kind=kind,
    )
