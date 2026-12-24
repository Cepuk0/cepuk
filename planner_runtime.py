#!/usr/bin/env python3
"""Turns the answer of the model into a plan of actions the core can run."""

from main_parsing_runtime import parse_model_json
from planner_action_normalization_runtime import _normalize_plan_actions


def _explicit_mount(message: str) -> str:
    """The folder root the person named in the message, or an empty string."""
    text = message.lower()
    for mount in ("app", "project", "files"):
        if any(form in text for form in (f"(mount {mount})", f"mount={mount}", f"из mount {mount}")):
            return mount
    return ""


def _materialize_plan_from_reply(reply_text: str, user_message: str = ""):
    """A plan the model wrote into its reply as JSON instead of returning it as actions."""
    obj = parse_model_json(reply_text)
    if not isinstance(obj, dict) or str(obj.get("mode") or "").strip().lower() != "plan":
        return None
    actions = _normalize_plan_actions(obj.get("actions") or [], user_message=user_message)
    return {
        "reply": obj.get("reply") or "",
        "needs_approval": True if actions else bool(obj.get("needs_approval")),
        "actions": actions,
        "meta": {"source": "materialized_reply_plan"},
    }


def postprocess_llm_plan_result(reply, needs, actions, meta, user_message: str, mode: str = "chat"):
    if actions:
        actions = _normalize_plan_actions(
            actions, user_message=user_message, explicit_mount=_explicit_mount(user_message))

    if not actions and isinstance(reply, str):
        found = _materialize_plan_from_reply(reply, user_message)
        if found:
            return ("plan", found["reply"], found["needs_approval"], found["actions"],
                    dict(meta or {}, **found["meta"]))

    return mode, reply, needs, actions, meta


def plan_message(project: str, user_id: str, session_id: str, context_path: str, message: str):
    """Plan of one message as (reply, actions, meta); no actions means the model just answered."""
    import llm_runtime

    mode, reply, needs, actions, meta = llm_runtime.llm_auto(
        project, user_id, session_id, context_path, message)
    mode, reply, needs, actions, meta = postprocess_llm_plan_result(
        reply, needs, actions, meta, user_message=message, mode=mode)
    return reply or "(no reply)", actions if mode == "plan" else [], meta
