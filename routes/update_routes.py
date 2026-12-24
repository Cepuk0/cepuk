#!/usr/bin/env python3
"""The version and the updates in the settings behind the gear.

GET /update/state tells what is installed and what is on offer; POST /update does one of the
actions the chat skill ``core_update`` knows and answers with the words for the person and the new
state. Both block (a download takes a while), so they are plain functions the server runs in a
thread of its own.
"""
from __future__ import annotations

from typing import Any, Dict, Literal

from fastapi import APIRouter, FastAPI, Request
from pydantic import BaseModel

import home_page_runtime
import update_runtime
from foundation_runtime import _p

router = APIRouter()


class UpdateRequest(BaseModel):
    action: Literal["check", "install", "rollback", "auto_on", "auto_off"]


def _language(request: Request) -> str:
    return home_page_runtime.page_language(
        _p(None), request.headers.get("accept-language"), request.query_params.get("lang"),
        request.cookies.get(home_page_runtime.LANGUAGE_COOKIE))


def register_update_routes(app: FastAPI) -> None:
    @router.get("/update/state")
    def update_state(request: Request) -> Dict[str, Any]:
        return update_runtime.page_state(_language(request))

    @router.post("/update")
    def update_action(request: Request, asked: UpdateRequest) -> Dict[str, Any]:
        language = _language(request)
        said = update_runtime.act(asked.action, {"language": language}, language)
        return {"message": said, "state": update_runtime.page_state(language)}

    app.include_router(router)
