#!/usr/bin/env python3
"""Turns a text into speech for the chat page."""

import base64

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

import tts_runtime

router = APIRouter()


def register_tts_routes(app_obj):
    @router.post("/v1/tts")
    async def tts(request: Request):
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001  not JSON: bad request, do not raise
            return JSONResponse(status_code=400, content={"error": "missing text"})
        text = body.get("text") if isinstance(body, dict) else None
        if not text:
            return JSONResponse(status_code=400, content={"error": "missing text"})
        language = body.get("language") if isinstance(body, dict) else None

        result = tts_runtime.synthesize(text, language) if language else tts_runtime.synthesize_mixed(text)
        if not result["ok"]:
            return JSONResponse(status_code=503, content={"error": result["error"]})
        parts = result.get("parts") or []
        if len(parts) > 1:
            # sound of different sample rates is never glued into one file: the page gets every file, in the order
            # the sentences were read, and plays them one after another
            return JSONResponse(content={"parts": [base64.b64encode(part).decode("ascii") for part in parts]})
        return Response(content=result["audio"], media_type=result["content_type"])

    app_obj.include_router(router)
