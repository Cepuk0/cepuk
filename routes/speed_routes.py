#!/usr/bin/env python3
"""The page that shows how fast the answers are.

GET /speed/api answers exactly the summary built by speed_summary_runtime: per path
count, median_seconds, p90_seconds, plus the 5 slowest answers sorted by seconds down.
GET /speed serves the same summary as a page for people, in the dress of the other pages.
Only GET is registered: POST answers 405. The page answers for the project the request
names, else for the project this run prepared (foundation_runtime._p). Nothing
here invents a home page: the card data is speed_summary_runtime.speed_card, and there is
no home card page in this project.
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse

from foundation_runtime import _p
import home_page_runtime
import speed_summary_runtime as summary

router = APIRouter()


def register_speed_routes(app_obj):
    @router.get("/speed/api")
    def speed_api(project: str = ""):
        data = summary.summary(_p(project))
        if data is None:
            return JSONResponse({"error": summary.PAGE_WORDS["en"]["no_data"]}, status_code=500)
        return JSONResponse(content=data)

    @router.get("/speed", response_class=HTMLResponse)
    def speed_page(request: Request, project: str = ""):
        prepared = _p(project)
        lang = home_page_runtime.page_language(prepared, request.headers.get("accept-language"),
                                               request.query_params.get("lang"),
                                               request.cookies.get(home_page_runtime.LANGUAGE_COOKIE))
        page = summary.render_speed_page(prepared, language=lang)
        if page is None:
            words = summary.PAGE_WORDS[lang]
            return HTMLResponse(home_page_runtime.document_page(
                words["title"], f'<section><p>{words["no_data"]}</p></section>', lang), status_code=500)
        return page

    app_obj.include_router(router)
