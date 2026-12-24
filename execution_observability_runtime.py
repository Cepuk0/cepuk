#!/usr/bin/env python3
"""The journal of tool calls: what ran, how long it took, how it ended.

Only facts about the call are written — never file contents, prompts or tool output.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any, Dict, Optional


def _enabled() -> bool:
    return os.getenv("AGENT_EXEC_OBSERVABILITY", "1") == "1"


def _events_dir() -> Path:
    return Path(os.getenv("AGENT_EXEC_OBSERVABILITY_DIR", "logs/execution_events"))


def _short(value: Any, limit: int = 240) -> str:
    text = str(value or "")
    if len(text) > limit:
        return text[:limit] + "...[truncated]"
    return text


def _safe_arg_summary(args: Dict[str, Any]) -> Dict[str, Any]:
    """Only where a file action pointed: folders and paths, nothing written there."""
    return {key: _short(args[key])
            for key in ("mount", "src_mount", "dst_mount", "path", "src", "dst") if key in args}


def emit_execution_event(
    *,
    mode: str,
    project: str,
    tool_name: str,
    status: str,
    duration_ms: int,
    result_chars: int = 0,
    args: Optional[Dict[str, Any]] = None,
    error_type: Optional[str] = None,
    error_message: Optional[str] = None,
) -> None:
    if not _enabled():
        return

    event = {
        "ts_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "mode": mode,
        "project": project,
        "tool_name": tool_name,
        "arg_summary": _safe_arg_summary(args or {}),
        "duration_ms": int(duration_ms),
        "status": status,
        "result_chars": int(result_chars or 0),
    }

    if error_type:
        event["error_type"] = error_type
    if error_message:
        event["error_message"] = _short(error_message)

    root = _events_dir()
    root.mkdir(parents=True, exist_ok=True)
    path = root / (time.strftime("%Y-%m-%d", time.gmtime()) + ".jsonl")

    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")
