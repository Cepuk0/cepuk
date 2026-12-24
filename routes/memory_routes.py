#!/usr/bin/env python3
"""Search in the notes over HTTP."""

from fastapi import APIRouter

from api_models import MemorySearchRequest, MemorySearchResponse
from foundation_runtime import _cpath, _p, semantic_retrieve

router = APIRouter()


@router.post("/v1/memory_search", response_model=MemorySearchResponse)
def memory_search(req: MemorySearchRequest):
    results = semantic_retrieve(
        _p(req.project),
        req.user_id,
        req.context_path,
        query=req.query,
        k=req.k,
        scope=req.scope,
    )
    return MemorySearchResponse(
        project=_p(req.project),
        query=req.query,
        context_path=_cpath(req.context_path),
        results=results,
    )


def register_memory_routes(app_obj):
    app_obj.include_router(router)
