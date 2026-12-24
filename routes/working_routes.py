#!/usr/bin/env python3
"""Reads and writes the working notes of a project over HTTP."""

from fastapi import APIRouter

from api_models import WorkingGetRequest, WorkingSetRequest, WorkingResponse
from foundation_runtime import _p, load_yaml, save_working, working_path

router = APIRouter()


@router.post("/v1/working_get", response_model=WorkingResponse)
def working_get(req: WorkingGetRequest):
    w = load_yaml(working_path(req.project)) or {}
    return WorkingResponse(project=_p(req.project), working_memory=w)


@router.post("/v1/working_set", response_model=WorkingResponse)
def working_set(req: WorkingSetRequest):
    w = load_yaml(working_path(req.project)) or {}

    if req.task is not None:
        w["task"] = str(req.task)
    if req.state is not None:
        w["state"] = str(req.state)
    if req.constraints is not None:
        w["constraints"] = [str(x) for x in (req.constraints or [])]
    if req.next_steps is not None:
        w["next_steps"] = [str(x) for x in (req.next_steps or [])]

    save_working(req.project, w)
    return WorkingResponse(project=_p(req.project), working_memory=w)


def register_working_routes(app_obj):
    app_obj.include_router(router)
