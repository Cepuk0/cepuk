#!/usr/bin/env python3
"""The turn of the model: asks it, lets it look things up, and hands its answer or its plan on."""

from typing import Any, Dict, Optional

import action_status_runtime
import small_model_runtime
from chat_response_runtime import chat_response
from chat_honesty_runtime import (
    language_of,
    service_command_names,
    strip_model_text,
    strip_service_command_names,
    without_invented_file_deed,
)
from main_time_runtime import defer_session_summary_update
from memory_runtime import add_episode, update_session_summary_if_needed
from plan_answer_runtime import answer_plan, answer_shown, look_at


def _link_mesh_usage(project: str, meta: Optional[Dict[str, Any]], episode_id: Any) -> None:
    """Ties a mesh experience hint to the episode that was answered with it."""
    usage_id = str((meta or {}).get("mesh_usage_id") or "")
    if not usage_id or episode_id is None:
        return
    try:
        import mesh_utility_runtime

        mesh_utility_runtime.link_answer(project, usage_id, str(episode_id))
    except Exception:
        pass


def handle_llm_chat_phase(
    *,
    raw_msg: str,
    project: str,
    user_id: str,
    session_id: str,
    cpath: str,
    req_debug: bool,
    debug_obj: Optional[Dict[str, Any]],
    app,
    semantic_writeback,
    defer_memory_writes: bool = False,
    ui_language: Optional[str] = None,
    asked_to_act: str = "",
    own_skills: str = "",
    hand_over=None,
    done_already: str = "",
):
    """
    Final chat fallback.

    May create a pending action_set only if LLM/postprocess returns actions.
    Otherwise returns normal chat response.

    ``defer_memory_writes`` runs the semantic writeback (a second model call) off the reply
    in the background instead of inside it. A routed conversation is talked through first;
    extracting facts from it must not make the person wait, the way the session summary is
    already deferred. Default False keeps every existing caller synchronous.

    ``own_skills`` names what the program does itself and ``hand_over`` does it: when the model
    leaves the message to the program, its answer (or None, if there was nothing to do) comes
    from there.

    ``done_already`` is what the program said about the part of the message it has done: the
    model answers only the rest, and the person gets both in one answer.
    """
    import llm_runtime as _llm_runtime
    import planner_runtime as _planner_runtime

    def look(actions):
        """The model looks first and answers when it has seen what is there."""
        actions = _planner_runtime.postprocess_llm_plan_result("", False, actions, {}, raw_msg, "plan")[3]
        return look_at(project=project, user_id=user_id, session_id=session_id, cpath=cpath,
                       raw_msg=raw_msg, actions=actions)

    def ask(**extra):
        return _llm_runtime.llm_auto(
            project, user_id, session_id, cpath, raw_msg, app, ui_language=ui_language, look=look,
            **({"done_already": done_already} if done_already else {}), **extra)

    def whole(resp):
        """The answer with what the program did itself standing first."""
        if not done_already:
            return resp
        return resp.model_copy(update={
            "reply": f"{done_already}\n\n{resp.reply}".strip(), "answer": f"{done_already}\n\n{resp.answer}".strip()})

    offered = own_skills if hand_over is not None else ""
    mode, reply, needs, actions, meta = ask(
        **({"asked_to_act": asked_to_act} if asked_to_act else {}), **({"own_skills": offered} if offered else {}))
    if mode == "skill":
        done, asked_to_act, done_already = hand_over()
        if done is not None:
            return done
        # Nothing there for the program after all: now the model answers the person itself.
        mode, reply, needs, actions, meta = ask(**({"asked_to_act": asked_to_act} if asked_to_act else {}))

    looked = list((meta or {}).get("looked") or [])
    if mode == "show":
        # The person wanted to see it: it goes out as it is, past every reader of the model's words.
        return whole(answer_shown(
            project=project, user_id=user_id, session_id=session_id, cpath=cpath, raw_msg=raw_msg,
            tool_calls=looked, debug=debug_obj if req_debug else None))

    mode, reply, needs, actions, meta = _planner_runtime.postprocess_llm_plan_result(
        reply,
        needs,
        actions,
        meta,
        raw_msg,
        mode,
    )

    # An action the core does not have (meta «unsupported_actions»): if nothing runnable is
    # left, the reply says so instead of the model's «сделаю».
    unsupported = list((meta or {}).get("unsupported_actions") or [])
    if unsupported and not actions:
        lang = language_of(raw_msg)
        reply = {
            "de": "Das kann ich noch nicht: Mir fehlt dafür das Werkzeug, diese Bitte bleibt offen.",
            "en": "I can't do that yet: I have no tool for it, so this request stays undone.",
        }.get(lang, "Этого я пока не умею: мне нечем это сделать, эта просьба осталась невыполненной.")
        if debug_obj is not None:
            debug_obj["unsupported_actions"] = unsupported
        mode, needs = "chat", False

    if mode == "chat" and not looked and small_model_runtime.active():
        # After a «yes» to nothing a small model told of a file that it had put into the trash.
        reply = without_invented_file_deed(
            reply, language_of(raw_msg), lambda name: action_status_runtime.file_was_changed(project, name))

    # The right to disagree: when the model itself returns a «disagree» object, that
    # is a voice, not an action — the disagreement is written to the thinking journal and
    # nothing is planned or executed out of it; the person just hears the answer.
    disagree = (meta or {}).get("disagree")
    if isinstance(disagree, dict) and disagree:
        import cepuk_mentor_runtime as _cepuk_mentor_runtime

        _cepuk_mentor_runtime.log_disagreement(project, disagree)
        mode, needs, actions = "chat", False, []

    # The model's own words reach the person as the model said them: only a leaked traceback
    # or host:port address is cut out, never a rewording and never a failure phrase — the
    # tool-failure guard (strip_service_text) belongs to tool results, not to this reply.
    # A person is not shown internal service command names; the technical truth stays in debug.
    debug_obj = debug_obj if debug_obj is not None else {}
    model_text = str(reply or "")
    clean_text = strip_model_text(model_text, language_of(raw_msg), raw_msg)
    found = service_command_names(model_text)
    if clean_text != model_text or found:
        debug_obj["model_reply"] = model_text
        if found:
            debug_obj["service_command_names"] = found
        reply = strip_service_command_names(clean_text, language_of(raw_msg))

    # Facts mode provenance guard: a concrete detail about a family person that the
    # model was never given and did not mark itself gets the short mark and a journal
    # line. It runs before the episode write, so the mark reaches the person and memory.
    import answer_provenance_runtime as _answer_provenance_runtime

    reply = _answer_provenance_runtime.apply_provenance_check(
        reply, str((meta or {}).get("prompt_text") or ""), project, user_id, language_of(raw_msg),
        mode="reflect" if str(mode or "").strip().lower() == "reflect" else "facts")

    if str(mode or "").strip().lower() == "reflect":
        # Allowed drift: the whole answer carries the one banner instead of per-phrase
        # marks, and the idea itself goes to the journal so /mind can count reflections.
        hypothesis = str(reply or "").strip()
        reply = _answer_provenance_runtime.with_reflect_banner(reply, language_of(raw_msg))
        _answer_provenance_runtime.log_cases(project, [{"hypothesis": hypothesis}], mode="reflect")

    if mode != "chat" and actions:
        resp, episode_id = answer_plan(
            project=project, user_id=user_id, session_id=session_id, cpath=cpath, raw_msg=raw_msg,
            reply=reply, actions=actions, meta=meta, source="auto_llm_plan_from_chat",
            debug=debug_obj if req_debug else None)
        _link_mesh_usage(project, meta, episode_id)
        return whole(resp)

    # Nothing but the part that is done and told already: the person reads that part alone.
    reply = reply or ("" if done_already else "(no reply)")
    if (meta or {}).get("plan_waits"):
        action_status_runtime.wait_on(project, session_id, user_id, cpath)
    episode_id = add_episode(project, "assistant", reply or done_already, session_id, user_id, cpath)
    _link_mesh_usage(project, meta, episode_id)

    # What stands in a file is not something the person said about themselves.
    told = "" if looked else reply
    if defer_memory_writes:
        # The reply is already written and formed; the memory pass (the notes and owner
        # facts model calls) runs after it in the remembered FIFO queue and is journaled
        # as its own `memory_write` row, so a plain conversation never waits for it —
        # the way the session summary is already deferred.
        import semantic_writeback_runtime as _semantic_writeback_runtime

        memory_writes = {"notes_written": [], "background": True}
        _semantic_writeback_runtime.defer_semantic_writeback(project, user_id, cpath, raw_msg, told)
    else:
        memory_writes = {
            "notes_written": semantic_writeback(
                project,
                user_id,
                cpath,
                raw_msg,
                told,
            )
        }
    defer_session_summary_update(update_session_summary_if_needed, project, session_id, user_id, cpath)

    return whole(chat_response(
        reply=reply,
        mode="chat",
        needs_approval=False,
        action_set_id=None,
        actions=[],
        tool_calls=looked,
        memory_writes=memory_writes,
        context_path=cpath,
        debug=debug_obj if req_debug else None,
    ))
