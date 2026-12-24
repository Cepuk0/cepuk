#!/usr/bin/env python3
"""The plan that waits for an answer, in a form for programs."""

import json

from fastapi import APIRouter

from action_runtime import load_action_set
from action_status_runtime import get_last_executable_action_set_id
from foundation_runtime import _cpath

router = APIRouter()


@router.get("/v1/status_json")
def status_json(
    project: str = "agent_core",
    user_id: str = "default",
    session_id: str = "default",
    context_path: str = "base",
):
    """
    Machine-readable status for UI.
    Keeps /v1/status text endpoint untouched.
    """
    pid = get_last_executable_action_set_id(project, session_id, user_id, context_path)
    if not pid:
        return {
            "ok": True,
            "has_pending": False,
            "action_set_id": None,
            "context_path": _cpath(context_path),
        }

    row = load_action_set(project, int(pid))
    actions_json = row["actions_json"] if "actions_json" in row.keys() else "[]"
    meta_json = row["meta_json"] if "meta_json" in row.keys() else "{}"

    try:
        actions = json.loads(actions_json) if actions_json else []
    except Exception:
        actions = []

    try:
        meta = json.loads(meta_json) if meta_json else {}
    except Exception:
        meta = {}

    return {
        "ok": True,
        "has_pending": True,
        "action_set_id": int(row["id"]),
        "status": row["status"],
        "needs_approval": bool(row["needs_approval"]),
        "context_path": row["context_path"],
        "user_message": row["user_message"],
        "reply": row["reply"],
        "actions": actions,
        "meta": meta,
    }


def register_status_json_routes(app_obj):
    app_obj.include_router(router)
