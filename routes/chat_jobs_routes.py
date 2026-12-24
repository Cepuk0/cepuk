"""Long answers as jobs: the page starts one and asks for its progress."""

from fastapi import APIRouter, HTTPException

import chat_jobs_runtime
from api_models import ChatAutoRequest

router = APIRouter()


@router.post("/v1/chat_jobs")
def create_chat_job(req: ChatAutoRequest):
    return {"job_id": chat_jobs_runtime.start_job(req.model_dump())}


@router.get("/v1/chat_jobs/{job_id}")
def read_chat_job(job_id: str, after: int = 0):
    job = chat_jobs_runtime.get_job(job_id, after)
    if job is None:
        raise HTTPException(status_code=404, detail="unknown job")
    return job


def register_chat_jobs_routes(app_obj):
    app_obj.include_router(router)
