#!/usr/bin/env python3
"""Runs a stored action set: checks that it may run, then does its actions one by one."""

from __future__ import annotations

import json
from typing import Any, Dict, Optional

from fastapi import HTTPException

import progress_runtime
from action_format_runtime import _plain_word
from action_runtime import load_action_set, update_action_set_status
from tool_dispatch_runtime import execute_action


# Where a "yes" may come from: a word or command of the person in the chat.
TRUSTED_APPROVAL_SOURCES = frozenset({"chat_exec_command"})


def _row_value(row: Any, key: str, default: Any = None) -> Any:
    try:
        return row[key]
    except Exception:
        if isinstance(row, dict):
            return row.get(key, default)
        return default


def _validated_approval_context(approval_context: Optional[Dict[str, Any]]) -> Optional[Dict[str, str]]:
    if not isinstance(approval_context, dict) or approval_context.get("confirmed") is not True:
        return None
    source = str(approval_context.get("source") or "").strip()
    return {"confirmed": "true", "source": source} if source else None


def _require_trusted_approval_source(validated_approval: Optional[Dict[str, str]]) -> None:
    if validated_approval is None:
        return
    source = validated_approval.get("source") or ""
    if source not in TRUSTED_APPROVAL_SOURCES:
        raise HTTPException(status_code=409, detail=f"untrusted approval source for action_set: {source}")


def _require_executable_action_set(row: Any, *, approval_context: Optional[Dict[str, Any]]) -> None:
    status = str(_row_value(row, "status", "") or "").lower()
    if status not in ("pending", "planned"):
        raise HTTPException(status_code=409, detail=f"action_set not executable (status={status})")

    validated_approval = _validated_approval_context(approval_context)
    if int(_row_value(row, "needs_approval", 0) or 0) and validated_approval is None:
        raise HTTPException(
            status_code=409,
            detail="action_set requires explicit approval with confirmed=true and a non-empty source",
        )
    _require_trusted_approval_source(validated_approval)


def _report_action(action: Any) -> None:
    line = _plain_word(action if isinstance(action, dict) else {}, progress_runtime.language())
    progress_runtime.report(f"{line[:1].upper()}{line[1:]}…")


def run_action_set(
    project: str,
    action_set_id: int,
    *,
    approval_context: Optional[Dict[str, Any]] = None,
):
    """Run the actions in order and stop at the first failure.

    Returns the calls, each with its output or its error."""
    row = load_action_set(project, action_set_id)
    _require_executable_action_set(row, approval_context=approval_context)

    try:
        actions = json.loads(row["actions_json"] or "[]")
    except Exception:
        actions = []
    if not isinstance(actions, list):
        actions = []

    if actions:
        update_action_set_status(project, action_set_id, "running", needs_approval=0)

    tool_calls = []
    status = "done"
    agreed = str((approval_context or {}).get("user_id") or "")
    for index, action in enumerate(actions, 1):
        _report_action(action)
        try:
            tool_calls.append({"i": index, "action": action, "output": execute_action(project, action, agreed)})
        except Exception as exc:
            tool_calls.append({"i": index, "action": action, "error": str(exc)})
            status = "failed"
            break

    update_action_set_status(project, action_set_id, status, needs_approval=0)
    return tool_calls
