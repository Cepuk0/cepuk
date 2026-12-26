#!/usr/bin/env python3
"""Answers the slash commands that need neither the model nor a tool.

The session summary is updated after the reply (main_time_runtime.defer_session_summary_update),
so a command never waits for it.
"""

from typing import Optional
import json

from chat_response_runtime import chat_response
from foundation_runtime import now_time_context
from main_time_runtime import defer_session_summary_update
from memory_runtime import add_episode, update_session_summary_if_needed
from action_status_runtime import cancel_all_pending_action_sets, describe_pending
import memory_request_runtime
import mission_runtime
import notes_runtime


# The cancel answer in the language of the person, not in the machine's English.
_CANCEL_WORDS = {
    "ru": {"one": "Хорошо, не делаю.", "canceled": "Отменено отложенных планов: {count}.",
           "none": "Нечего отменять: отложенных планов нет."},
    "de": {"one": "Gut, dann lasse ich es.", "canceled": "Abgesagt: {count} ausstehende Pläne.",
           "none": "Kein ausstehender Plan zum Absagen."},
    "en": {"one": "All right, I won't do it.", "canceled": "Canceled {count} pending plans.",
           "none": "No pending plan to cancel."},
}


def _empty_voice_transcript_reply(raw_msg: str, project: str, user_id: str, session_id: str, cpath: str) -> Optional[str]:
    """A voice message nothing was heard in: the short reply in the language of the conversation, no file talk.

    A recording the service could not listen to is not called unclear speech."""
    import attachments_runtime
    import context_runtime as _context_runtime
    import stt_runtime

    audio = [p for p in _context_runtime._attachment_paths(raw_msg) if attachments_runtime._get_file_type(p) == "audio"]
    if not audio:
        return None
    replies = _context_runtime.VOICE_EMPTY_REPLY
    for path in audio:
        heard = _context_runtime.voice_transcript_for_attachment(project, path, user_id)
        if heard.get("transcript"):
            return None
        if stt_runtime.error_reason(heard.get("error")) in ("unavailable", "timeout"):
            replies = _context_runtime.VOICE_UNAVAILABLE_REPLY

    language = _context_runtime.conversation_language(project, raw_msg, user_id, session_id, cpath)
    return replies.get(language) or replies["en"]


def handle_deterministic_chat_command(
    *,
    cmd: Optional[str],
    payload: str,
    raw_msg: str,
    project: str,
    user_id: str,
    session_id: str,
    cpath: str,
    stats_for,
):
    """
    Return ChatAutoResponse when a deterministic command was handled, else None.

    Excluded intentionally:
    - natural time question branch, because it currently runs before user episode write
    - /exec
    - /plan
    - tool-intent planning
    - LLM chat
    """

    # Nothing was heard in the voice message: the short reply, before any other phase.
    if cmd is None:
        voice_reply = _empty_voice_transcript_reply(raw_msg, project, user_id, session_id, cpath)
        if voice_reply:
            add_episode(project, "assistant", voice_reply, session_id, user_id, cpath)
            defer_session_summary_update(update_session_summary_if_needed, project, session_id, user_id, cpath)
            return chat_response(
                reply=voice_reply,
                mode="chat",
                needs_approval=False,
                actions=[],
                tool_calls=[],
                memory_writes={},
                context_path=cpath,
            )

    # Chat missions through the lab-mission command: /lab <text> sends the mission at once
    # (no draft, no approve, nothing under files/lab_requests), /lab without text is a status
    # question, a natural mission request is decided by the model. 
    # Family members never reach the mission model: only the deterministic gate runs for them,
    # a mission-like message gets the owner-only refusal without any command call. The owner
    # path uses the pending missions the runtime already knows from a status read, so ordinary
    # chat pays no command lookup per message and the answer branch still works.
    if cmd in ("lab", "лаб") or cmd is None:
        mission_text = (payload if cmd else raw_msg).strip()
        # The notes gate owns a message about notes: the notes skill is an ability the agent
        # really has, so a question about it is ordinary chat, not a mission for the lab — the
        # words go to the chat model, which is told the notes skill. An explicit /lab stays a
        # mission even when it names notes.
        if not cmd and notes_runtime.notes_gate_owns(mission_text):
            decision = None
        elif cmd in ("lab", "лаб"):
            decision = {"action": "submit", "mission_id": None} if mission_text else {"action": "status", "mission_id": None}
        elif not mission_text or not mission_runtime.lab_is_connected():
            decision = None
        elif mission_runtime.is_owner(project, user_id):
            decision = mission_runtime.classify_mission_intent(mission_text, mission_runtime.known_pending())
        elif mission_runtime.mission_intent_gate(mission_text):
            decision = {"action": "submit", "mission_id": None}
        else:
            decision = None
        if decision is not None and decision.get("action") != "chat" and (mission_text or decision.get("action") == "status"):
            result = mission_runtime.execute_decision(decision, mission_text, project, user_id)
            if result is not None:
                reply = result.get("reply") or ""
                add_episode(project, "assistant", reply, session_id, user_id, cpath)
                defer_session_summary_update(update_session_summary_if_needed, project, session_id, user_id, cpath)
                return chat_response(
                    reply=reply,
                    mode="chat",
                    needs_approval=False,
                    actions=[],
                    tool_calls=[],
                    memory_writes={
                        "command": "mission",
                        "action": result.get("action"),
                        "mission_id": result.get("mission_id") or "",
                    },
                    context_path=cpath,
                )

    # The same work the model asks for with the skill "memory"; the command names the action.
    if cmd in memory_request_runtime.COMMANDS:
        import context_runtime as _context_runtime

        language = _context_runtime.conversation_language(project, raw_msg, user_id, session_id, cpath)
        done = memory_request_runtime.handle_command(cmd, payload, project, user_id, cpath, language)
        add_episode(project, "assistant", done["reply"], session_id, user_id, cpath)
        question_id = (memory_request_runtime.open_question(
            project, session_id, user_id, cpath, raw_msg, done["reply"], done["forget"])
            if done["forget"] else None)
        defer_session_summary_update(update_session_summary_if_needed, project, session_id, user_id, cpath)
        return chat_response(reply=done["reply"], mode="chat", needs_approval=bool(question_id),
                             action_set_id=question_id, actions=[], tool_calls=[],
                             memory_writes={"source": "memory", "command": cmd}, context_path=cpath)

    # Time
    if cmd == "time":
        t = now_time_context()
        reply = json.dumps(t, ensure_ascii=False, indent=2)
        add_episode(project, "assistant", reply, session_id, user_id, cpath)
        defer_session_summary_update(update_session_summary_if_needed, project, session_id, user_id, cpath)
        return chat_response(reply=reply, mode="chat", needs_approval=False, actions=[], tool_calls=[], memory_writes={}, context_path=cpath)

    # Stats
    if cmd in ("stats",):
        totals = stats_for(project, user_id, session_id, cpath)
        reply = json.dumps(
            {
                "project": project,
                "user_id": user_id,
                "session_id": session_id,
                "context_path": cpath,
                "totals": totals,
            },
            ensure_ascii=False,
            indent=2,
        )
        add_episode(project, "assistant", reply, session_id, user_id, cpath)
        defer_session_summary_update(update_session_summary_if_needed, project, session_id, user_id, cpath)
        return chat_response(reply=reply, mode="chat", needs_approval=False, actions=[], tool_calls=[], memory_writes={}, context_path=cpath)

    # Status
    if cmd == "status":
        import context_runtime as _context_runtime

        language = _context_runtime.conversation_language(project, raw_msg, user_id, session_id, cpath)
        reply = describe_pending(project, session_id, user_id, cpath, language)
        add_episode(project, "assistant", reply, session_id, user_id, cpath)
        defer_session_summary_update(update_session_summary_if_needed, project, session_id, user_id, cpath)
        return chat_response(reply=reply, mode="chat", needs_approval=False, actions=[], tool_calls=[], memory_writes={}, context_path=cpath)

    # Cancel
    if cmd == "cancel":
        canceled_count = cancel_all_pending_action_sets(project, session_id, user_id, cpath)
        import context_runtime as _context_runtime

        language = _context_runtime.conversation_language(project, raw_msg, user_id, session_id, cpath)
        words = _CANCEL_WORDS.get(language, _CANCEL_WORDS["en"])
        reply = (words["one"] if canceled_count == 1 else
                 words["canceled"].format(count=canceled_count) if canceled_count else words["none"])
        add_episode(project, "assistant", reply, session_id, user_id, cpath)
        defer_session_summary_update(update_session_summary_if_needed, project, session_id, user_id, cpath)
        return chat_response(reply=reply, mode="chat", needs_approval=False, actions=[], tool_calls=[], memory_writes={}, context_path=cpath)

    return None
