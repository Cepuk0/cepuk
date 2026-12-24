#!/usr/bin/env python3
"""
The messages the owner has to read, as the chat page reads them.

The page itself is served by the chat route; this route answers for the same messages as JSON,
in the language the owner chose for the chat, so the chat can refresh without reloading the page.
A visit does not decide that language: the browser header is not the language of a message.
"""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

import cepuk_report_runtime
import foundation_runtime

router = APIRouter()


@router.get("/chat/incoming")
def incoming(request: Request = None, project: Optional[str] = None) -> JSONResponse:
    name = foundation_runtime._p(project)
    # The chat refresh reads the stored lines: at most the last unread, and the show that marks
    # read is the chat page itself, not this read.
    return JSONResponse(cepuk_report_runtime.show_messages(name, cepuk_report_runtime.message_language(name)))


def register_chat_messages_routes(app_obj) -> None:
    app_obj.include_router(router)
