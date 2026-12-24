"""
The /home page, its per-card endpoint and its JSON API.

Only GET is registered here: the page shows what the owners report right now and changes
nothing, so a POST answers 405 by itself. The blocks are the work of `home_cards_runtime`
and the page is drawn by `home_page_runtime`; this module adds no wording of its own. The
/home page answers at once with the skeleton of every card and never reads a source itself;
each card of the page then reads its own block from GET /v1/home/card/<key>. The language is
the header first, else the stored preference, else the language of the household, as the owner
of the language decides. Nothing here asks the model and nothing writes an episode.
The weather page reads only the weather owner — its block and the hours of today — and
never asks the robot or the other sources, because a weather page has no business with them.
"""
from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse

from foundation_runtime import DEFAULT_PROJECT

import home_cards_runtime
import home_page_runtime
import weather_runtime

router = APIRouter()


def _page_project(project: Optional[str]) -> str:
    return str(project or "").strip() or DEFAULT_PROJECT


def register_home_routes(app_obj: Any) -> Any:
    @router.get("/home", response_class=HTMLResponse)
    def page(request: Request, project: Optional[str] = None) -> HTMLResponse:
        name = _page_project(project)
        language = home_page_runtime.page_language(name, request.headers.get("accept-language"),
                                                   request.query_params.get("lang"),
                                                   request.cookies.get(home_page_runtime.LANGUAGE_COOKIE))
        return HTMLResponse(home_page_runtime.render_home_skeleton({"language": language}))

    @router.get("/v1/home/card/{key}")
    def card(request: Request, key: str, project: Optional[str] = None) -> JSONResponse:
        name = _page_project(project)
        language = home_page_runtime.page_language(name, request.headers.get("accept-language"),
                                                   request.query_params.get("lang"),
                                                   request.cookies.get(home_page_runtime.LANGUAGE_COOKIE))
        block = home_cards_runtime.card(key, project=name, language=language)
        if block is None:
            return JSONResponse(status_code=404, content={"ok": False, "card": key})
        return JSONResponse(block)

    @router.get("/home/api")
    def api(request: Request, project: Optional[str] = None) -> JSONResponse:
        name = _page_project(project)
        language = home_page_runtime.page_language(name, request.headers.get("accept-language"),
                                                   request.query_params.get("lang"),
                                                   request.cookies.get(home_page_runtime.LANGUAGE_COOKIE))
        blocks = home_cards_runtime.cards(name, language=language)
        return JSONResponse({
            "ok": True,
            "language": language,
            "cards": blocks,
            "generatedAt": blocks.get("generatedAt"),
        })

    @router.get("/weather", response_class=HTMLResponse)
    def weather_page(request: Request, project: Optional[str] = None) -> HTMLResponse:
        name = _page_project(project)
        language = home_page_runtime.page_language(name, request.headers.get("accept-language"),
                                                   request.query_params.get("lang"),
                                                   request.cookies.get(home_page_runtime.LANGUAGE_COOKIE))
        read_at = home_cards_runtime.now()
        weather = home_cards_runtime.weather_card(name, language, read_at)
        forecast = weather_runtime.forecast(project=name)
        return HTMLResponse(home_page_runtime.render_weather_page({
            "language": language,
            "weather": weather,
            "hours": forecast.get("hours") or [],
            "generatedAt": read_at.astimezone(home_cards_runtime.BERLIN).isoformat(),
        }))

    app_obj.include_router(router)
    return router
