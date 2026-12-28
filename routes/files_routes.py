#!/usr/bin/env python3
"""Hands a file of the person to the browser, which saves it like any other download or shows it when it is a page, and
starts a program in the closed Python."""

from pathlib import Path
from typing import List

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

import program_run_runtime
from foundation_runtime import DEFAULT_PROJECT
from infra.tool_runtime import _get_root, own_name, safe_join

router = APIRouter()

# A page is somebody's program. The sandbox gives it an origin of its own, so that it cannot speak as the person to
# Cepuk, and it reaches nothing outside itself.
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


@router.get("/v1/files/download")
def download_file(path: str = "", project: str = DEFAULT_PROJECT, show: bool = False):
    file = _file(project, path)
    if show and file.suffix.lower() in (".html", ".htm"):
        return FileResponse(file, media_type="text/html; charset=utf-8", headers={
            "Content-Security-Policy": _ALONE, "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store"})
    return FileResponse(file, filename=file.name, media_type="application/octet-stream",
                        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"})


def register_files_routes(app) -> None:
    app.include_router(router)
