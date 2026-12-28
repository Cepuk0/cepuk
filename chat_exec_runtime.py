#!/usr/bin/env python3
"""Runs the plan that waits after the person has agreed to it. It never makes a plan of its own."""

import re
from typing import Any, Dict, Optional

import action_status_runtime
from action_execution_runtime import run_action_set
import made_files_runtime
from action_format_runtime import format_human_exec_reply
from chat_response_runtime import chat_response
import consent_runtime
from context_runtime import conversation_language
from main_time_runtime import defer_session_summary_update
from memory_runtime import add_episode, update_session_summary_if_needed

# A plain «да» with no plan behind it: the person said a short word of consent, not a slash
# command, so the answer says in their words that nothing waits (the plan ran out of its
# answer window, or there was none).
_NO_PENDING_HUMAN = {
    "ru": ("Одобрять нечего: плана, который ждёт твоего «да», сейчас нет. "
           "Скажи словами, что сделать — я сначала предложу план."),
    "de": ("Es gibt gerade nichts zu bestätigen: Kein Plan wartet auf dein «Ja». "
           "Sag mir einfach, was ich tun soll — ich schlage zuerst einen Plan vor."),
    "en": ("There is nothing to approve: no plan is waiting for your “yes” right now. "
           "Just tell me what to do — I will suggest a plan first."),
}


def _no_pending_reply(raw_msg: Optional[str], language: str = "ru") -> str:
    """What to say when nothing waits: human words to a word of consent, the service line to `/exec`."""
    text = str(raw_msg or "").strip()
    if text and not text.startswith("/") and consent_runtime.classify_consent(text) == "yes":
        return _NO_PENDING_HUMAN.get(language, _NO_PENDING_HUMAN["en"])
    return "No pending plan to execute."


def handle_chat_exec_command(
    *,
    cmd: Optional[str],
    payload: str,
    project: str,
    user_id: str,
    session_id: str,
    cpath: str,
    req_debug: bool,
    debug_obj: Optional[Dict[str, Any]],
    raw_msg: Optional[str] = None,
):
    """
    Return ChatAutoResponse when /exec was handled, else None.

    Safety:
    - only runs when cmd == "exec"
    - uses existing pending/planned action_set id
    - does not create new action_set
    """
    if cmd != "exec":
        return None

    # A late «да» must close what stayed open past the answer window, not run it.
    action_status_runtime.close_stale_action_sets(project)

    exec_id = None
    p = (payload or "").strip()
    if p:
        m = re.search(r"\d+", p)
        if m:
            try:
                exec_id = int(m.group(0))
            except Exception:
                exec_id = None

    if exec_id is None:
        exec_id = action_status_runtime.get_last_executable_action_set_id(project, session_id, user_id, cpath)

    if not exec_id:
        reply = _no_pending_reply(raw_msg, conversation_language(project, raw_msg or "", user_id, session_id, cpath))
        add_episode(project, "assistant", reply, session_id, user_id, cpath)
        defer_session_summary_update(update_session_summary_if_needed, project, session_id, user_id, cpath)
        return chat_response(
            reply=reply,
            mode="chat",
            needs_approval=False,
            actions=[],
            tool_calls=[],
            memory_writes={},
            context_path=cpath,
        )

    tool_calls = run_action_set(
        project,
        exec_id,
        approval_context={
            "confirmed": True,
            "source": "chat_exec_command",
            "user_id": user_id,
        },
    )

    language_hint = (payload or "") if any(ch.isalpha() for ch in (payload or "")) else ""
    language = conversation_language(project, language_hint, user_id, session_id, cpath)
    human_reply = made_files_runtime.with_the_place(
        project, tool_calls, format_human_exec_reply(tool_calls, language), language)

    add_episode(project, "assistant", human_reply, session_id, user_id, cpath)

    defer_session_summary_update(update_session_summary_if_needed, project, session_id, user_id, cpath)

    return chat_response(
        reply=human_reply,
        mode="chat",
        needs_approval=False,
        action_set_id=exec_id,
        actions=[],
        tool_calls=tool_calls,
        memory_writes={},
        context_path=cpath,
        debug=debug_obj if req_debug else None,
    )
