#!/usr/bin/env python3
"""Prepares a chat request: who asks, in which conversation, and whether it starts with a slash
command.
"""

from __future__ import annotations

from typing import Any, Dict

from core_context import project_dir
from foundation_runtime import _cpath, _p, _sid, _uid
from infra.project_layout import ensure_project_layout


def prepare_chat_request_context(req: Any, app_obj: Any) -> Dict[str, Any]:
    project = _p(req.project)

    pdir = project_dir(project)
    ensure_project_layout(pdir, brief={})

    raw_msg = req.message or ""

    import context_runtime as _context_runtime

    # The stored message must agree with what the page shows: a voice message carries the words the person spoke.
    stored_msg = _context_runtime.stored_user_message(project, raw_msg, _uid(req.user_id))

    # What the route decides on: the words the person wrote or spoke, not the attachment marker.
    decision_text = _context_runtime.words_for_decisions(project, raw_msg, _uid(req.user_id))

    return {
        "project": project,
        "session_id": _sid(req.session_id),
        "user_id": _uid(req.user_id),
        "cpath": _cpath(req.context_path),
        "raw_msg": raw_msg,
        "stored_msg": stored_msg,
        "decision_text": decision_text,
        # the language of the page: decides the answer when the turn itself has no language
        "ui_language": getattr(req, "ui_language", None),
    }


def parse_chat_command_context(raw_msg: str, command_runtime_module: Any) -> Dict[str, Any]:
    cmd, payload = command_runtime_module.parse_command(raw_msg)
    mapped = command_runtime_module.map_natural_command(cmd, raw_msg)
    cmd = mapped if mapped else cmd

    return {
        "cmd": cmd,
        "payload": payload,
    }
