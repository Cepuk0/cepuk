"""The page with the code for a phone. Only the screen of the computer itself shows it and changes something there; what a
phone without a key sees comes from the door (phone_access_runtime.py)."""
from __future__ import annotations

from urllib.parse import parse_qs

from fastapi import APIRouter, FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse

import home_page_runtime
import phone_access_runtime as phones
import phone_app_runtime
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
        if not phones.at_this_computer(request.scope) and not phones.open_to_all():  # open to all it shows no code
            return _away(request)
        return HTMLResponse(phone_page_runtime.for_the_computer(_language(request), trouble if trouble in ("busy", "no_network") else ""), headers=_HEADERS)

    @router.get(phones.PATH + "/seen")
    def seen(request: Request):
        return phones.arrived() if phones.at_this_computer(request.scope) else _away(request)

    @router.post(phones.PATH + "/do")
    async def do(request: Request):
        here = phones.at_this_computer(request.scope)
        if not here and not phones.open_to_all():
            return _away(request)
        asked = {name: values[0] for name, values in parse_qs((await request.body()).decode("utf-8", "replace")).items()}
        action, device, trouble = asked.get("action"), asked.get("device", ""), ""
        if action in ("helper_on", "helper_off", "app_forget"):
            phone_app_runtime.change(device, None if action == "app_forget" else action == "helper_on")
        elif not here:  # where the whole home may do everything, the way in is still changed at the computer only
            return _away(request)
        elif action == "open":
            trouble = await run_in_threadpool(phones.open_door)
        elif action == "close":
            await run_in_threadpool(phones.close_door)
        elif action == "forget":
            phones.change(device)
        elif action in ("control", "hold"):
            phones.change(device, computer=action == "control")
        return RedirectResponse(phones.PATH + (f"?trouble={trouble}" if trouble else ""), status_code=303)

    @router.get(phone_app_runtime.PATH)
    def app_page(request: Request) -> HTMLResponse:
        return HTMLResponse(phone_app_runtime.page(_language(request), request.headers.get("user-agent", ""), str(request.base_url).rstrip("/"), phones.open_to_all()), headers=_HEADERS)

    @router.get(phone_app_runtime.FILE)
    def app_file():
        if not phone_app_runtime.there():
            return JSONResponse({"error": "no app here"}, status_code=404)
        return FileResponse(phone_app_runtime.APK, media_type="application/vnd.android.package-archive", filename="cepuk.apk", headers={"Cache-Control": "no-store"})

    @router.get(phone_app_runtime.BEFORE_FILE)
    def app_before():
        if "before" not in phone_app_runtime.version():
            return JSONResponse({"error": "no app here"}, status_code=404)
        return FileResponse(phone_app_runtime.BEFORE, media_type="application/vnd.android.package-archive", filename="cepuk_before.apk", headers={"Cache-Control": "no-store"})

    @router.get(phone_app_runtime.PATH + "/version")
    def app_version():
        return phone_app_runtime.version()

    @router.get(phone_app_runtime.PATH + "/hello")
    def app_hello(request: Request):
        return {**phone_app_runtime.version(), "helper": phone_app_runtime.helper_allowed(request.headers.get(phone_app_runtime.HEADER, ""), phones.address_of(request.scope))}

    app.include_router(router)
