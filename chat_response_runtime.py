#!/usr/bin/env python3
"""Builds the answer object of the chat, the same way everywhere."""

from typing import Any, Dict, List, Optional

from api_models import ChatAutoResponse


def chat_response(
    *,
    reply: str,
    answer: Optional[str] = None,
    mode: str = "chat",
    needs_approval: bool = False,
    action_set_id: Optional[int] = None,
    actions: Optional[List[Dict[str, Any]]] = None,
    tool_calls: Optional[List[Dict[str, Any]]] = None,
    memory_writes: Optional[Dict[str, Any]] = None,
    context_path: str = "base",
    debug: Optional[Dict[str, Any]] = None,
) -> ChatAutoResponse:
    return ChatAutoResponse(
        reply=reply,
        answer=reply if answer is None else answer,
        mode=mode,
        needs_approval=needs_approval,
        action_set_id=action_set_id,
        actions=actions or [],
        tool_calls=tool_calls or [],
        memory_writes=memory_writes or {},
        context_path=context_path,
        debug=debug,
    )
