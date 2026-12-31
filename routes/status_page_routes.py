#!/usr/bin/env python3
"""The page that shows what a connected lab is doing. It only reads.

GET /status/api answers the grouped lab status built by status_page_runtime (the
same command through mission_runtime, the same honest errors). GET /status serves
the self-contained page for the owner's tablet and phone. Only GET is registered:
POST answers 405, there is no submit/answer/cancel route under /status, and the
status path never touches the chat path.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse

import foundation_runtime
import home_page_runtime
import status_page_runtime as sp
import weather_runtime

router = APIRouter()
MISSION_FIELDS = ("id", "status", "status_ru", "text", "createdAt", "updatedAt")


def _iso_now() -> str:
    return datetime.now(ZoneInfo(weather_runtime.timezone())).isoformat(timespec="seconds")


def _mission_json(mission: Dict[str, Any]) -> Dict[str, Any]:
    return {field: mission.get(field) for field in MISSION_FIELDS}


def _api_payload() -> Dict[str, Any]:
    doc = sp.cached_mission_status()
    groups = {group: [_mission_json(m) for m in sp.status_groups(doc)[group]] for group in sp.GROUP_ORDER}
    if not doc.get("ok"):
        return {
            "ok": False,
            "error": str(doc.get("error") or ""),
            "generatedAt": _iso_now(),
            "lab": {},
            "groups": groups,
        }
    return {
        "ok": True,
        "error": "",
        "generatedAt": _iso_now(),
        "lab": doc.get("lab", {}),
        "groups": groups,
    }


def register_status_page_routes(app_obj):
    @router.get("/status/api")
    def status_api():
        return JSONResponse(content=_api_payload())

    @router.get("/status", response_class=HTMLResponse)
    def status_page(request: Request):
        # The language of the household or of this visit; the house link of the center is put into the page.
        lang = home_page_runtime.page_language(
            foundation_runtime._p(request.query_params.get("project")),
            request.headers.get("accept-language"),
            request.query_params.get("lang"),
            request.cookies.get(home_page_runtime.LANGUAGE_COOKIE),
        )
        return home_page_runtime.insert_page_header(sp.render_status_page(_api_payload(), lang), lang, "lab")

    app_obj.include_router(router)
