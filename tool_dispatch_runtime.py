#!/usr/bin/env python3
"""Run one planned action: check it, call its tool once, write the fact to the journal."""

import inspect
import time
from typing import Any, Callable, Dict

from execution_observability_runtime import emit_execution_event
from foundation_runtime import MAX_TOOL_OUTPUT_CHARS
from tool_registry_runtime import tool_function
from tool_validation_runtime import normalize_action_schema, validate_action


def _call(fn: Callable, project: str, name: str, args: Dict[str, Any], user_id: str = "") -> str:
    """Call the tool with the arguments it knows; an unknown argument is ignored."""
    given = {**args, "project": project, "user_id": user_id}
    kwargs: Dict[str, Any] = {}
    for key, param in inspect.signature(fn).parameters.items():
        if key in given:
            kwargs[key] = given[key]
        elif param.default is inspect.Parameter.empty:
            raise ValueError(f"Missing required argument for {name}: {key}")
    return str(fn(**kwargs))[:MAX_TOOL_OUTPUT_CHARS]


def execute_action(project: str, action: Dict[str, Any], user_id: str = "") -> str:
    """The tool's answer as text. Any failure is journaled and raised to the caller.

    `user_id`: the person who said yes, "" when nobody was asked."""
    started = time.perf_counter()
    seen = normalize_action_schema(action) if isinstance(action, dict) else {}
    event: Dict[str, Any] = {
        "mode": "tool", "project": project,
        "tool_name": str(seen.get("name") or ""), "args": seen.get("args") or {},
    }
    try:
        name, args = validate_action(action)
        result = _call(tool_function(name), project, name, args, user_id)
    except Exception as exc:
        emit_execution_event(
            **event, status="error", duration_ms=int((time.perf_counter() - started) * 1000),
            error_type=type(exc).__name__, error_message=str(exc))
        raise
    emit_execution_event(
        **event, status="ok", duration_ms=int((time.perf_counter() - started) * 1000),
        result_chars=len(result))
    return result
