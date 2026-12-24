"""
The routes of the wall panel: GET /panel and GET /panel/api, and the shopping row.

The page is drawn by `panel_runtime` and reads nothing itself, so the answer comes at once;
the script on the page then asks /panel/api and can refresh only the cards it names with
?cards=. The language follows the same decision as /home — what the person picked on this
visit, else the cookie of his device, else his stored preference, else the header — because
the panel is the same house speaking. Nothing here asks the model and nothing writes an
episode: the panel shows what the owners report right now.

The action row of a plugin card is not answered here: the plugin that gave the card registers
its own `/panel/<key>/preview` and `/panel/<key>/confirm` through the plugin runtime, and the
core panel neither names nor imports them. A house without that plugin simply has no such row.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse

from foundation_runtime import DEFAULT_PROJECT

import shopping_list_runtime

import home_cards_runtime
import home_page_runtime
import panel_runtime

router = APIRouter()


def _page_project(project: Optional[str]) -> str:
    return str(project or "").strip() or DEFAULT_PROJECT


async def _json_body(request: Request) -> Dict[str, Any]:
    """The JSON object of the request, or an empty one — a finger sends what the page says,
    and a half-empty body must meet a plain word, not a stack trace."""
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001  not JSON at all: answer in words, do not raise
        return {}
    return body if isinstance(body, dict) else {}


def register_panel_routes(app_obj: Any) -> Any:
    @router.get("/panel", response_class=HTMLResponse)
    def page(request: Request, project: Optional[str] = None) -> HTMLResponse:
        name = _page_project(project)
        language = home_page_runtime.page_language(name, request.headers.get("accept-language"),
                                                   request.query_params.get("lang"),
                                                   request.cookies.get(home_page_runtime.LANGUAGE_COOKIE))
        return HTMLResponse(panel_runtime.render_panel_page(language, project=name))

    @router.get("/panel/api")
    def api(request: Request, project: Optional[str] = None,
            cards: Optional[str] = None) -> JSONResponse:
        name = _page_project(project)
        language = home_page_runtime.page_language(name, request.headers.get("accept-language"),
                                                   request.query_params.get("lang"),
                                                   request.cookies.get(home_page_runtime.LANGUAGE_COOKIE))
        read_at = home_cards_runtime.now()
        blocks = panel_runtime.panel_blocks(name, language, read_at)
        if cards is not None:
            wanted = {key.strip() for key in cards.split(",") if key.strip()}
            blocks = {key: block for key, block in blocks.items() if key in wanted}
        return JSONResponse({
            "ok": True,
            "language": language,
            "generatedAt": read_at.astimezone(panel_runtime.BERLIN).isoformat(),
            "cards": blocks,
        })

    @router.post("/panel/shopping/add")
    async def shopping_add(request: Request, project: Optional[str] = None) -> JSONResponse:
        name = _page_project(project)
        body = await _json_body(request)
        item = str(body.get("item") or "").strip()
        user = str(body.get("user") or "").strip()
        if not item:
            return JSONResponse({"ok": False, "error": "Напиши, что добавить в список."})
        shopping_list_runtime.add_items(name, [item], user)
        return JSONResponse({"ok": True, "card": panel_runtime.shopping_block(name, language=None)})

    @router.post("/panel/shopping/done")
    async def shopping_done(request: Request, project: Optional[str] = None) -> JSONResponse:
        name = _page_project(project)
        body = await _json_body(request)
        item = str(body.get("item") or "").strip()
        user = str(body.get("user") or "").strip()
        if not item:
            return JSONResponse({"ok": False, "error": "Напиши, что куплено."})
        shopping_list_runtime.remove_items(name, [item], user)
        return JSONResponse({"ok": True, "card": panel_runtime.shopping_block(name, language=None)})

    app_obj.include_router(router)
    return router
