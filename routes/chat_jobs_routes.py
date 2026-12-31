"""Long answers as jobs: the page starts one and asks for its progress."""

from typing import Optional

from fastapi import APIRouter, HTTPException, Request

import chat_jobs_runtime
import floating_icon_runtime
import foundation_runtime
from api_models import ChatAutoRequest

router = APIRouter()


class ChatJobRequest(ChatAutoRequest):
    window: Optional[int] = None  # from the small icon: the window the person works in, 0 while the eye is shut
    phone: bool = False  # from the Cepuk app of a phone, which can do work there
    computer: str = ""  # the computer whose screen is open on that phone: then the work is done there


@router.post("/v1/chat_jobs")
def create_chat_job(req: ChatJobRequest, request: Request):
    if req.window and not floating_icon_runtime.may_look(request.client.host if request.client else ""):
        req.window = None
    if req.phone and not (req.user_id or "").strip():
        req.user_id = foundation_runtime.OWNER_USER_ID  # as on the chat page: who names nobody is the owner
    return {"job_id": chat_jobs_runtime.start_job(req.model_dump())}


@router.get("/v1/chat_jobs/{job_id}")
def read_chat_job(job_id: str, after: int = 0):
    job = chat_jobs_runtime.get_job(job_id, after)
    if job is None:
        raise HTTPException(status_code=404, detail="unknown job")
    return job


@router.post("/v1/chat_jobs/{job_id}/stop")
def stop_chat_job(job_id: str):
    return {"stopped": chat_jobs_runtime.stop_job(job_id)}


def register_chat_jobs_routes(app_obj):
    app_obj.include_router(router)
