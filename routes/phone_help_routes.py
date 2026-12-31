"""Where the Cepuk app of a phone asks for its next step (phone_help_runtime.py) and sends big files (phone_files_runtime.py)."""
from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, BackgroundTasks, Body, FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from starlette.requests import ClientDisconnect

import phone_app_runtime
import phone_files_runtime
import phone_help_runtime
import phone_places_runtime

router = APIRouter()


def register_phone_help_routes(app: FastAPI) -> None:
    @router.post("/v1/phone_help/step")
    def step(request: Request, after: BackgroundTasks, asked: Dict[str, Any] = Body(...)) -> Any:
        if not phone_app_runtime.helper_allowed(request.headers.get(phone_app_runtime.HEADER, "")):
            return JSONResponse({"error": "the helper is switched off for this phone"}, status_code=423)
        after.add_task(phone_places_runtime.keep_waiting)
        return phone_help_runtime.step(asked)

    @router.post("/v1/phone_help/stop")
    def stop(after: BackgroundTasks, asked: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
        after.add_task(phone_places_runtime.keep_waiting)
        if asked.get("why"):
            phone_help_runtime.came_to_nothing(asked)
        else:
            phone_help_runtime.stopped_by_the_person(str(asked.get("id") or ""))
        return {"ok": True}

    @router.get("/v1/phone_files")
    def arrived(id: str = "", all: int = 0) -> Dict[str, Any]:
        if not id:
            return {"have": 0}  # asked about no file
        try:
            return {"have": phone_files_runtime.arrived(id, all)}
        except phone_files_runtime.Refused as error:
            raise HTTPException(status_code=413, detail=str(error)) from error

    @router.post("/v1/phone_files")
    async def piece(request: Request, id: str, name: str, at: int, all: int, user: str = "") -> Dict[str, Any]:
        data = bytearray()
        try:
            async for some in request.stream():
                data += some
                if len(data) > phone_files_runtime.MOST_A_PIECE:
                    raise HTTPException(status_code=413, detail="no fitting piece")
        except ClientDisconnect:
            pass  # the line broke in the middle: what came is kept
        try:
            return await run_in_threadpool(phone_files_runtime.take, id, name, at, all, bytes(data), user)
        except phone_files_runtime.Refused as error:
            raise HTTPException(status_code=413, detail=str(error)) from error

    app.include_router(router)
