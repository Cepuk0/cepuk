#!/usr/bin/env python3
"""Hands a file of the person to the browser, which saves it like any other download or shows it when it is a page, and
starts a program in the closed Python."""

import json
import re
from pathlib import Path
from typing import Any, Dict, List

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from pydantic import BaseModel

import home_page_runtime
import made_pages_runtime
import program_run_runtime
from foundation_runtime import DEFAULT_PROJECT
from infra.tool_runtime import _get_root, own_name, safe_join

router = APIRouter()

# A page is somebody's program. The sandbox gives it an origin of its own, so that it cannot speak as the person to
# Cepuk, and it reaches nothing outside itself but the few things that made_pages_runtime.py does for it.
_ALONE = ("sandbox allow-scripts allow-forms allow-modals allow-downloads; default-src 'none'; script-src 'unsafe-inline'; "
          "style-src 'unsafe-inline'; img-src data: blob:; media-src data: blob:; font-src data:; form-action 'none'; "
          "frame-ancestors 'none'; base-uri 'none'")


class ProgramRequest(BaseModel):
    path: str
    lines: List[str] = []  # what the person has written to it so far
    chance: int = 0


def _file(project: str, path: str) -> Path:
    try:
        file = safe_join(_get_root(project, "files"), path)
    except ValueError as error:
        raise HTTPException(status_code=404, detail="No such file") from error
    if not file.is_file() or own_name(project, file):
        raise HTTPException(status_code=404, detail="No such file")
    return file


@router.post("/v1/files/run")
def run_program(asked: ProgramRequest):
    file = _file(DEFAULT_PROJECT, asked.path)
    if not program_run_runtime.can_run(file):
        raise HTTPException(status_code=404, detail="No program that can be started here")
    return program_run_runtime.run(DEFAULT_PROJECT, _get_root(DEFAULT_PROJECT, "files"), file, asked.lines, asked.chance)


async def _asked_by_a_page(request: Request) -> Dict[str, Any]:
    """What a page asks for. It comes as plain text, for a page without an origin sends JSON only after asking first."""
    body = b""
    async for part in request.stream():
        body += part
        if len(body) > 4 * made_pages_runtime.MOST_KEPT:
            raise HTTPException(status_code=413, detail="Too much")
    try:
        asked = json.loads(body)
        page = _file(DEFAULT_PROJECT, str(asked["path"]))
    except (ValueError, KeyError, TypeError) as error:
        raise HTTPException(status_code=400, detail="Not understood") from error
    if not made_pages_runtime.may(page, asked.get("secret") or ""):
        raise HTTPException(status_code=403, detail="Not this page")
    return {**asked, "page": page}


def _to_the_page(answer: Dict[str, Any]) -> JSONResponse:
    # Whoever knows the secret may read the answer; a page that is shut off has no name that could stand here.
    return JSONResponse(answer, headers={"Access-Control-Allow-Origin": "*", "Cache-Control": "no-store"})


@router.post(made_pages_runtime.ADDRESS + "keep")
def keep_for_a_page(asked: Dict[str, Any] = Depends(_asked_by_a_page)):
    value = asked.get("value")
    return _to_the_page(made_pages_runtime.keep(asked["page"], str(asked.get("key")), None if value is None else str(value),
                                                int(asked.get("seen") or 0)))


@router.post(made_pages_runtime.ADDRESS + "same")
def same_for_a_page(asked: Dict[str, Any] = Depends(_asked_by_a_page)):
    return _to_the_page({"same": made_pages_runtime.same(asked["page"], asked.get("seen") or {})})


@router.post(made_pages_runtime.ADDRESS + "run")
def run_for_a_page(asked: Dict[str, Any] = Depends(_asked_by_a_page)):
    return _to_the_page(made_pages_runtime.run(DEFAULT_PROJECT, _get_root(DEFAULT_PROJECT, "files"), asked["page"],
                                               str(asked.get("program")), str(asked.get("data")), str(asked.get("language"))))


_PICTURES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}


@router.get("/v1/files/download")
def download_file(request: Request, path: str = "", project: str = DEFAULT_PROJECT, show: bool = False):
    file = _file(project, path)
    if show and file.suffix.lower() in (".html", ".htm"):
        host = re.sub(r"[^\w.:\[\]-]", "", request.headers.get("host", ""))
        language = home_page_runtime.page_language(project, request.headers.get("accept-language"),
                                                   cookie=request.cookies.get(home_page_runtime.LANGUAGE_COOKIE))
        return HTMLResponse(made_pages_runtime.shown(file, path, language), headers={
            "Content-Security-Policy": f"{_ALONE}; connect-src {host}{made_pages_runtime.ADDRESS}", "Referrer-Policy": "no-referrer",
            "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"})
    picture = _PICTURES.get(file.suffix.lower()) if show else None
    if picture:  # seen in the talk and opened large; anything else is only saved
        return FileResponse(file, media_type=picture, headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"})
    return FileResponse(file, filename=file.name, media_type="application/octet-stream",
                        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"})


def register_files_routes(app) -> None:
    app.include_router(router)
