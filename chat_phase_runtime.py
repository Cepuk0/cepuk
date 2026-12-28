#!/usr/bin/env python3
"""The steps a message goes through once it is stored: commands, the answer to a waiting plan, then
the model.
"""

from __future__ import annotations

from typing import Any, Dict

from chat_deterministic_runtime import handle_deterministic_chat_command
from chat_exec_runtime import handle_chat_exec_command
from chat_llm_runtime import handle_llm_chat_phase
from chat_response_runtime import chat_response
import consent_runtime
import memory_request_runtime
from action_status_runtime import has_open_action_set
from chat_plan_runtime import handle_explicit_chat_plan_command
from action_format_runtime import format_human_reply
from context_runtime import conversation_language
import shopping_list_runtime as shopping_list
import small_model_runtime
import notes_runtime as notes_gate


# A one-word greeting is a person turning to conversation, not a content-free filler:
# it must reach the model even while a confirmation still waits («привет» at the
# greeting budget asks the model exactly once, and a re-ask would mean zero calls).
GREETING_WORDS = {
    "привет", "приветик", "приветики", "здравствуй", "здравствуйте", "здарова",
    "хай", "hello", "hi", "hey", "hallo",
}


# An interjection carries nothing of its own — it is the person hesitating over a plan
# that still waits. Anything else (a path, a word of content) is an answer of its own
# and must leave the pending plan to its own life («sell/winter_boots» is
# not «ну»). Consent words are deliberately absent: «да»/«нет» answer the confirmation.
FILLER_WORDS = {"ну", "хм", "ой", "блин", "а", "эх", "тц", "мм", "ну-ка", "так"}


def only_greets(message: Any) -> bool:
    words = str(message or "").split()
    return len(words) == 1 and words[0].lower().strip("!?.,;:«»\"'") in GREETING_WORDS


def _reask_pending_on_short_reply(*, project, session_id, user_id, cpath, raw_msg, cmd, req, debug_obj):
    """A single interjection («ну», «хм», «блин») while a FRESH plan still waits for «да» is
    neither consent nor refusal: the honest answer re-asks the same plan instead of dropping
    it and chattering. A real request of its own reached a gate above, so by the time we are
    here the message is just a filler; no new plan is made (needs_approval stays False), the
    pending one is simply put in front of the person again.
    A greeting is not that filler — it is a request for conversation, so it passes to the
    model even while the plan waits. A word with content (a path, a noun) is an answer of
    its own and is never taken for hesitation. A plan older than the answer
    window of the list dialogue (PENDING_ANSWER_SECONDS) is closed business: it answers
    nothing at all, whatever the person writes."""
    if cmd is not None:
        return None
    text = " ".join(str(raw_msg or "").split())
    if not text or "?" in raw_msg or len(text.split()) != 1:
        return None
    word = text.lower().strip("!?.,;:«»\"'")
    if only_greets(raw_msg) or word not in FILLER_WORDS:
        return None
    import json

    import consent_runtime
    import action_status_runtime
    from action_runtime import load_action_set

    if consent_runtime.classify_consent(raw_msg) != "other":
        return None
    pending_id = action_status_runtime.get_last_executable_action_set_id(
        project, session_id, user_id, cpath)
    if not pending_id:
        return None
    try:
        row = load_action_set(project, pending_id)
    except Exception:
        return None
    try:
        actions = json.loads(row["actions_json"] or "[]")
    except Exception:
        actions = []
    language = conversation_language(project, raw_msg, user_id, session_id, cpath)
    reply = format_human_reply(pending_id, str(row["reply"] or ""), actions, cpath, language)
    return chat_response(
        reply=reply,
        mode="chat",
        needs_approval=False,
        action_set_id=pending_id,
        actions=[],
        tool_calls=[],
        memory_writes={"source": "pending_reask"},
        context_path=cpath,
        debug=debug_obj if bool(req.debug) else None,
    )


def run_chat_phase_chain(
    *,
    req: Any,
    app_obj: Any,
    project: str,
    session_id: str,
    user_id: str,
    cpath: str,
    raw_msg: str,
    cmd: str | None,
    payload: str,
    stats_for: Any,
    semantic_writeback: Any,
    own_skills: str = "",
    hand_over: Any = None,
) -> Any:
    debug_obj: Dict[str, Any] = {}

    notes_resp = notes_gate.handle_notes_request(raw_msg, project, user_id, session_id, cpath)
    if notes_resp is not None:
        return notes_resp

    # The answer of a pending row of the list code is read by the one reader before any
    # other phase: the same reader dispatches by the kind of the row, so 'да' and 'нет'
    # answer the question of the list in the language of the person instead of the plan
    # command, and a message of its own forgets the open question.
    if shopping_list._pending_clear_row(project, user_id, session_id=session_id) is not None:
        language = conversation_language(project, raw_msg, user_id, session_id, cpath)
        answered = shopping_list.apply_shopping_confirmation(
            project, user_id, payload or raw_msg, session_id=session_id, language=language,
        )
        if answered.get("handled"):
            return chat_response(
                reply=str(answered.get("reply") or ""),
                mode="chat",
                needs_approval=False,
                actions=[],
                tool_calls=[],
                memory_writes={
                    "source": "shopping_list",
                    "action": answered.get("kind") or "",
                    "applied": bool(answered.get("applied")),
                    "removed": answered.get("removed") or [],
                    "action_set_id": answered.get("action_set_id"),
                    "executor_called": False,
                    "human_confirmation_required": False,
                },
                context_path=cpath,
                debug=debug_obj if bool(req.debug) else None,
            )

    # A plain «да»/«нет» right after Cepuk asked whether to forget something answers that
    # question and nothing else.
    if cmd in (None, "exec", "cancel"):
        language = conversation_language(project, raw_msg, user_id, session_id, cpath)
        memory_answer = memory_request_runtime.answer_waiting_question(
            project, session_id, user_id, cpath, payload or raw_msg, language, cmd=cmd)
        if memory_answer["handled"]:
            return chat_response(
                reply=memory_answer["reply"],
                mode="chat",
                needs_approval=False,
                actions=[],
                tool_calls=[],
                memory_writes={"source": "memory", "forgotten": memory_answer["forgotten"]},
                context_path=cpath,
                debug=debug_obj if bool(req.debug) else None,
            )

    # With no plan open, a plain «да» or «нет» answers what Cepuk said last («хочешь рецепт?»),
    # and only the model knows what that was.
    if (cmd in ("exec", "cancel") and str(raw_msg).strip().lower() not in ("exec", "execute", "cancel")
            and consent_runtime.classify_consent(raw_msg) != "other"
            and not has_open_action_set(project, session_id, user_id, cpath)):
        cmd = None

    _deterministic_resp = handle_deterministic_chat_command(
        cmd=cmd,
        payload=payload,
        raw_msg=raw_msg,
        project=project,
        user_id=user_id,
        session_id=session_id,
        cpath=cpath,
        stats_for=stats_for,
    )
    if _deterministic_resp is not None:
        return _deterministic_resp

    _exec_resp = handle_chat_exec_command(
        cmd=cmd,
        payload=payload,
        project=project,
        user_id=user_id,
        session_id=session_id,
        cpath=cpath,
        req_debug=bool(req.debug),
        debug_obj=debug_obj,
        raw_msg=raw_msg,
    )
    if _exec_resp is not None:
        return _exec_resp

    _explicit_plan_resp = handle_explicit_chat_plan_command(
        cmd=cmd,
        payload=payload,
        raw_msg=raw_msg,
        project=project,
        user_id=user_id,
        session_id=session_id,
        cpath=cpath,
        req=req,
        debug_obj=debug_obj,
    )
    if _explicit_plan_resp is not None:
        return _explicit_plan_resp

    # On a processor the model has read the message once already; a second question costs a minute.
    _ask_no_more = (lambda _prompt: None) if small_model_runtime.active() and not shopping_list._pending_clear_row(
        project, user_id, session_id) else None
    _shopping_resp = shopping_list.handle_shopping_request(raw_msg, project, user_id, session_id, cpath,
                                                           llm_call=_ask_no_more)
    if _shopping_resp is not None:
        return _shopping_resp

    _reask_resp = _reask_pending_on_short_reply(
        project=project,
        session_id=session_id,
        user_id=user_id,
        cpath=cpath,
        raw_msg=raw_msg,
        cmd=cmd,
        req=req,
        debug_obj=debug_obj,
    )
    if _reask_resp is not None:
        return _reask_resp

    return handle_llm_chat_phase(
        raw_msg=raw_msg,
        project=project,
        user_id=user_id,
        session_id=session_id,
        cpath=cpath,
        req_debug=bool(req.debug),
        debug_obj=debug_obj,
        app=app_obj,
        semantic_writeback=semantic_writeback,
        defer_memory_writes=True,
        ui_language=getattr(req, "ui_language", None),
        own_skills=own_skills,
        hand_over=hand_over,
    )
