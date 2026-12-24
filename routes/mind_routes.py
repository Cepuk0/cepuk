"""
The /mind page and its JSON API: what Cepuk decided and what the mentor said.

The page shows only what cepuk_mentor_runtime really stored: the thinking journal with time,
what was done, why, and what it leaned on, plus the mentor channel answers in the order they
were written. The API returns the same data as JSON for the mentor. The language is
chosen the same way as on the other pages, and the
project is the one the request names, else the one this run prepared.
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

import cepuk_mentor_runtime
import home_page_runtime
from foundation_runtime import _p

router = APIRouter()

LOCAL_HOSTS = {"127.0.0.1", "::1"}


def register_mind_routes(app_obj):
    @router.get("/mind", response_class=HTMLResponse)
    def mind_page_route(request: Request, project: Optional[str] = None):
        p = _p(project)
        language = home_page_runtime.page_language(p, request.headers.get("accept-language"),
                                                   request.query_params.get("lang"),
                                                   request.cookies.get(home_page_runtime.LANGUAGE_COOKIE))
        return HTMLResponse(content=cepuk_mentor_runtime.mind_page(p, language))

    @router.get("/mind/api")
    def mind_api_route(request: Request, project: Optional[str] = None):
        p = _p(project)
        data = cepuk_mentor_runtime.mind_api(p)
        return JSONResponse(content=data)

    # The owner's «Проверить сейчас» button. A manual run does exactly what the
    # night one does — checks, history, decision journal — and sends the browser back
    # to /mind (303 so a refresh never re-submits the form).
    @router.post("/mind/check")
    def mind_check_route(project: Optional[str] = None):
        import self_check_runtime
        p = _p(project)
        result = self_check_runtime.run_checks(p, now=None)
        self_check_runtime.save_result(p, result)
        self_check_runtime.record_discrepancies(p, result)
        return RedirectResponse(url="/mind", status_code=303)

    # The mentor answers from outside; only the local host holding the mentor key may write.
    @router.post("/mind/mentor/answer")
    async def mind_mentor_answer_route(request: Request, project: Optional[str] = None):
        p = _p(project)
        key_path = cepuk_mentor_runtime.mentor_key_path(p)
        supplied = request.headers.get("x-mentor-key")
        host = request.client.host if request.client else None
        if (not key_path.is_file()
                or host not in LOCAL_HOSTS
                or supplied is None
                or supplied.strip() != key_path.read_text(encoding="utf-8").strip()):
            return JSONResponse(status_code=403, content={"error": "forbidden"})
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001  not JSON: nothing is stored
            return JSONResponse(status_code=400, content={"error": "invalid json"})
        row = cepuk_mentor_runtime.write_from_mentor(p, body if isinstance(body, dict) else {})
        if row is None:
            return JSONResponse(status_code=400, content={"error": "missing answer"})
        return JSONResponse(content={"ok": True, "row": row})

    # A route can be reached either as the route object or as its endpoint. The endpoint exposes
    # itself as its own endpoint so both shapes call the same handler.
    mind_page_route.endpoint = mind_page_route
    mind_api_route.endpoint = mind_api_route
    mind_check_route.endpoint = mind_check_route
    mind_mentor_answer_route.endpoint = mind_mentor_answer_route
    app_obj.include_router(router)
