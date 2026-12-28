#!/usr/bin/env python3
"""The switch for the icon on top of the screen, in the settings behind the gear."""
from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, FastAPI, HTTPException, Request
from pydantic import BaseModel

import floating_icon_runtime

router = APIRouter()


class IconRequest(BaseModel):
    on: bool


def _address(request: Request) -> str:
    return request.client.host if request.client else ""


def register_floating_icon_routes(app: FastAPI) -> None:
    @router.get("/icon/state")
    def icon_state(request: Request) -> Dict[str, bool]:
        return floating_icon_runtime.page_state(_address(request))

    @router.post("/icon")
    def icon_switch(request: Request, asked: IconRequest) -> Dict[str, bool]:
        if not floating_icon_runtime.page_state(_address(request))["possible"]:
            raise HTTPException(status_code=409)
        floating_icon_runtime.switch(asked.on)
        return floating_icon_runtime.page_state(_address(request))

    @router.get("/icon/mood")
    def icon_mood(request: Request, user: str = "") -> Dict[str, Any]:
        if not floating_icon_runtime.at_this_computer(_address(request)):
            raise HTTPException(status_code=403)
        return {"question": floating_icon_runtime.question_waits(user),
                **floating_icon_runtime.trouble()}

    @router.post("/icon/mend")
    def icon_mend(request: Request) -> Dict[str, Any]:
        if not floating_icon_runtime.at_this_computer(_address(request)):
            raise HTTPException(status_code=403)
        floating_icon_runtime.mend()
        return {"ok": True}

    app.include_router(router)
