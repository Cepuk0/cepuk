#!/usr/bin/env python3
"""The short spoken phrases the page plays while an answer is being prepared."""

from urllib.parse import quote

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

import voice_fillers_runtime as fillers

router = APIRouter()


def register_voice_filler_routes(app_obj):
    @router.get("/v1/voice/filler")
    async def voice_filler(request: Request):
        group = request.query_params.get("group") or ""
        language = request.query_params.get("language") or ""

        if group not in fillers.PHRASES:
            return JSONResponse(status_code=400, content={"error": f"unknown filler group: {group}"})
        if language not in fillers.PHRASES[group]:
            return JSONResponse(status_code=400, content={"error": f"unknown filler language: {language}"})

        recent = fillers.parse_recent(request.query_params.get("recent") or "", group, language)
        phrase = fillers.pick(group, language, recent)
        result = fillers.audio_for(phrase, language)
        if not result["ok"]:
            return JSONResponse(status_code=503, content={"error": result["error"]})

        headers = {"X-Filler-Text": quote(phrase)}
        return Response(content=result["audio"], media_type=result["content_type"], headers=headers)

    app_obj.include_router(router)
