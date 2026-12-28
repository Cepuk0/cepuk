#!/usr/bin/env python3
"""The /plan command: a request that is turned into actions, not into a talk."""

from typing import Any, Dict, Optional

import planner_runtime
from chat_response_runtime import chat_response
from main_time_runtime import defer_session_summary_update
from memory_runtime import add_episode, update_session_summary_if_needed
from plan_answer_runtime import answer_plan


def handle_explicit_chat_plan_command(
    *,
    cmd: Optional[str],
    payload: str,
    raw_msg: str,
    project: str,
    user_id: str,
    session_id: str,
    cpath: str,
    req,
    debug_obj: Optional[Dict[str, Any]],
):
    """The answer to /plan, or None when the message is not this command."""
    if cmd != "plan":
        return None

    debug = debug_obj if getattr(req, "debug", False) else None
    reply, actions, meta = planner_runtime.plan_message(project, user_id, session_id, cpath, payload or "")
    if actions:
        return answer_plan(
            project=project, user_id=user_id, session_id=session_id, cpath=cpath, raw_msg=raw_msg,
            reply=reply, actions=actions, meta=meta, source="slash_plan", debug=debug)[0]

    add_episode(project, "assistant", reply, session_id, user_id, cpath)
    defer_session_summary_update(update_session_summary_if_needed, project, session_id, user_id, cpath)
    return chat_response(reply=reply, context_path=cpath, debug=debug)
