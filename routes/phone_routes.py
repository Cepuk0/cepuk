"""The page with the code for a phone. Only the screen of the computer itself shows it and changes something there; what a
phone without a key sees comes from the door (phone_access_runtime.py)."""
from __future__ import annotations

from urllib.parse import parse_qs

from fastapi import APIRouter, FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, RedirectResponse

import home_page_runtime
import phone_access_runtime as phones
import phone_page_runtime
from foundation_runtime import _p

router = APIRouter()
_HEADERS = {"Cache-Control": "no-store", "Referrer-Policy": "same-origin", "X-Frame-Options": "DENY"}


def _language(request: Request) -> str:
    return home_page_runtime.page_language(_p(None), request.headers.get("accept-language"), request.query_params.get("lang"),
                                           request.cookies.get(home_page_runtime.LANGUAGE_COOKIE))


def _away(request: Request) -> HTMLResponse:
    return HTMLResponse(phone_page_runtime.nothing_here(_language(request)), status_code=403, headers=_HEADERS)


def register_phone_routes(app: FastAPI) -> None:
    @router.get(phones.PATH)
    def page(request: Request, trouble: str = "") -> HTMLResponse:
        if not phones.at_this_computer(request.scope):
            return _away(request)
        return HTMLResponse(phone_page_runtime.for_the_computer(_language(request), trouble if trouble in ("busy", "no_network") else ""), headers=_HEADERS)

    @router.get(phones.PATH + "/seen")
    def seen(request: Request):
        return phones.arrived() if phones.at_this_computer(request.scope) else _away(request)

    @router.post(phones.PATH + "/do")
    async def do(request: Request):
        if not phones.at_this_computer(request.scope):
            return _away(request)
        asked = {name: values[0] for name, values in parse_qs((await request.body()).decode("utf-8", "replace")).items()}
        action, device, trouble = asked.get("action"), asked.get("device", ""), ""
        if action == "open":
            trouble = await run_in_threadpool(phones.open_door)
        elif action == "close":
            await run_in_threadpool(phones.close_door)
        elif action == "forget":
            phones.change(device)
        elif action in ("control", "hold"):
            phones.change(device, computer=action == "control")
        return RedirectResponse(phones.PATH + (f"?trouble={trouble}" if trouble else ""), status_code=303)

    app.include_router(router)
