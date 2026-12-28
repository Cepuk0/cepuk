#!/usr/bin/env python3
"""What the person hears about a plan of actions, and whether it waits for a yes.

One road for every plan, whoever made it: the trust policy says whether the plan waits for a
«да». A plan that waits is stored and asked about in plain words; a plan that only looks runs
at once and is answered with what it found.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple

import chat_honesty_runtime as honesty
import sandbox_policy_runtime as policy
import trash_runtime
from action_execution_runtime import run_action_set
import made_files_runtime
from action_format_runtime import format_human_reply, format_shown_reply
from action_runtime import save_action_set
from action_status_runtime import close_earlier_plans
from api_models import ChatAutoResponse
from chat_response_runtime import chat_response
from context_runtime import conversation_language
from core_context import project_dir
from main_time_runtime import defer_session_summary_update
from memory_runtime import add_episode, update_session_summary_if_needed


def look_at(
    *,
    project: str,
    user_id: str,
    session_id: str,
    cpath: str,
    raw_msg: str,
    actions: List[Dict[str, Any]],
) -> Optional[List[Dict[str, Any]]]:
    """The calls of a plan that only looks, run on the spot; None when it has to wait for a yes."""
    if not actions or policy.plan_needs_approval(actions, project):
        return None
    action_set_id = save_action_set(
        project, session_id, user_id, cpath, raw_msg, "", False, actions,
        status="pending", meta={"source": "look"})
    return run_action_set(project, action_set_id)


def answer_shown(
    *,
    project: str,
    user_id: str,
    session_id: str,
    cpath: str,
    raw_msg: str,
    tool_calls: List[Dict[str, Any]],
    debug: Optional[Dict[str, Any]] = None,
) -> ChatAutoResponse:
    """The answer that puts what was found before the person, word for word."""
    said = format_shown_reply(tool_calls, conversation_language(project, raw_msg, user_id, session_id, cpath))
    add_episode(project, "assistant", said, session_id, user_id, cpath)
    defer_session_summary_update(update_session_summary_if_needed, project, session_id, user_id, cpath)
    return chat_response(reply=said, tool_calls=tool_calls, context_path=cpath, debug=debug)


def _written_over(project: str, actions: List[Dict[str, Any]]) -> List[str]:
    """The files of the person that are already there and that the plan would write anew."""
    files = project_dir(project) / "files"
    paths = [str((a.get("args") or {}).get("path") or "") for a in actions if a.get("name") == "write_file"]
    return [path for path in dict.fromkeys(paths) if path and (files / path).is_file()]


def answer_plan(
    *,
    project: str,
    user_id: str,
    session_id: str,
    cpath: str,
    raw_msg: str,
    reply: str,
    actions: List[Dict[str, Any]],
    meta: Optional[Dict[str, Any]] = None,
    source: str,
    debug: Optional[Dict[str, Any]] = None,
    left: Sequence[str] = (),
) -> Tuple[ChatAutoResponse, Any]:
    """The answer to a plan and the id of the episode it was written to. `left`: files that were
    meant too and need a question of their own."""
    language = conversation_language(project, raw_msg, user_id, session_id, cpath)
    actions, more_left, refused = trash_runtime.instead_of_deleting(project, user_id, actions)
    why_not = format_shown_reply(refused, language) if refused else ""
    if why_not and not actions:
        episode_id = add_episode(project, "assistant", why_not, session_id, user_id, cpath)
        defer_session_summary_update(update_session_summary_if_needed, project, session_id, user_id, cpath)
        return chat_response(reply=why_not, tool_calls=refused, context_path=cpath, debug=debug), episode_id
    waits = policy.plan_needs_approval(actions, project)
    # A plan that waits has changed nothing: the words must not say it is already running.
    question = format_human_reply(
        None, honesty.sanitize_unexecuted_claim(reply, language), actions, cpath, language,
        replaced=_written_over(project, actions), left=[*left, *more_left])
    question = "\n".join(part for part in (why_not, question) if part)
    action_set_id = save_action_set(
        project, session_id, user_id, cpath, raw_msg, question, waits, actions,
        status="pending", meta=dict(meta or {}, source=source))

    tool_calls: List[Dict[str, Any]] = []
    if waits:
        close_earlier_plans(project, session_id, user_id, cpath, action_set_id)
    else:
        tool_calls = run_action_set(project, action_set_id)
    said = question if waits else made_files_runtime.with_the_place(
        project, tool_calls, format_shown_reply(tool_calls, language), language)

    episode_id = add_episode(project, "assistant", said, session_id, user_id, cpath)
    defer_session_summary_update(update_session_summary_if_needed, project, session_id, user_id, cpath)
    return chat_response(
        reply=said,
        mode="plan" if waits else "chat",
        needs_approval=waits,
        action_set_id=action_set_id,
        actions=actions if waits else [],
        tool_calls=tool_calls,
        context_path=cpath,
        debug=debug,
    ), episode_id
