"""Another computer of the home shows its screen to a phone (computer_screen_runtime.py): what its program asks for under
/computer/, and the page of the phone under /computers."""
from __future__ import annotations

import json
import re
from typing import Any, Dict
from urllib.parse import urlsplit

from fastapi import APIRouter, FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, JSONResponse, Response

import computer_page_runtime
import computer_screen_runtime as screens
import home_page_runtime
import network_way_runtime
import phone_access_runtime as phones
import phone_app_runtime
from foundation_runtime import _p

router = APIRouter()
_HEADERS = {"Cache-Control": "no-store", "Referrer-Policy": "same-origin", "X-Frame-Options": "DENY"}
_NO = {"error": "unknown device"}


async def _body(request: Request, most: int) -> bytes:
    data = bytearray()
    async for some in request.stream():
        data += some
        if len(data) > most:
            return b""
    return bytes(data)


async def _said(request: Request, most: int = 4000) -> Dict[str, Any]:
    try:
        said = json.loads(await _body(request, most))
    except ValueError:
        return {}
    return said if isinstance(said, dict) else {}


def _home(request: Request) -> str:
    """The address the browser came by, as its page says it; only when it names the same host as the request."""
    said, host = request.query_params.get("home", ""), request.headers.get("host", "")
    if not re.fullmatch(r"https?://[A-Za-z0-9.\-]+(:\d{1,5})?", said) or urlsplit(said).hostname != urlsplit("//" + host).hostname:
        return ""
    return said


def _encrypted(request: Request) -> bool:
    """Whether the caller came by https, as a server in between says it. Good for the picture of the ways, never for a right."""
    return request.url.scheme == "https" or request.headers.get("x-forwarded-proto", "").split(",")[0].strip() == "https"


def register_computer_routes(app: FastAPI) -> None:
    # ---------------------------------------------- the program on the computer

    @router.get("/computer/program.ps1")
    def program() -> Response:
        return Response(b"\xef\xbb\xbf" + screens.PROGRAM.read_bytes(), media_type="application/octet-stream", headers=_HEADERS)

    @router.get("/computer/Cepuk-Computer.cmd")
    def starter(request: Request) -> Response:
        home = _home(request)
        if not home:
            return JSONResponse({"error": "no address"}, status_code=400)
        return Response(screens.starter(home), media_type="application/octet-stream", headers={**_HEADERS, "Content-Disposition": 'attachment; filename="Cepuk-Computer.cmd"'})

    @router.post("/computer/hello")
    async def hello(request: Request) -> Any:
        said = await _said(request)
        told = screens.hello(request.headers.get(screens.HEADER, ""), str(said.get("name") or ""), said.get("code") is True, str(said.get("state") or ""), phones.address_of(request.scope), str(said.get("kind") or ""), _encrypted(request))
        return told if told is not None else JSONResponse(_NO, status_code=403)

    @router.post("/computer/picture")
    async def picture(request: Request) -> Any:
        more = screens.take_picture(request.headers.get(screens.HEADER, ""), await _body(request, screens.MOST_PICTURE))
        return more if more is not None else JSONResponse(_NO, status_code=403)

    @router.post("/computer/deeds")
    def deeds(request: Request) -> Any:
        told = screens.deeds(request.headers.get(screens.HEADER, ""))
        return told if told is not None else JSONResponse(_NO, status_code=403)

    @router.post("/computer/told")
    async def told(request: Request) -> Any:
        return {"ok": screens.take_told(request.headers.get(screens.HEADER, ""), await _said(request, screens.MOST_TOLD))}

    @router.post("/computer/grant")
    async def grant(request: Request) -> Any:
        said, key = await _said(request), request.headers.get(screens.HEADER, "")
        if said.get("hold") is True:
            return {"ok": screens.hold_all(key)}
        return {"ok": screens.grant(key, str(said.get("id") or ""), said.get("yes") is True)}

    @router.post("/computer/forget")
    def forget(request: Request) -> Any:
        screens.forget_viewers(request.headers.get(screens.HEADER, ""))
        return {"ok": True}

    # ---------------------------------------------- the phone

    @router.get("/computers")
    def page(request: Request) -> HTMLResponse:
        language = home_page_runtime.page_language(_p(None), request.headers.get("accept-language"), request.query_params.get("lang"),
                                                   request.cookies.get(home_page_runtime.LANGUAGE_COOKIE))
        return HTMLResponse(computer_page_runtime.page(language, "Windows" in request.headers.get("user-agent", "")), headers=_HEADERS)

    @router.get("/computers/list")
    def mine(request: Request) -> Any:
        own, address, agent = phones.settings.home_address(), phones.address_of(request.scope), request.headers.get("user-agent", "")
        me = phone_app_runtime.known_at(address, agent)
        # The other phones are named only where this list stands open anyway (routes/phone_routes.py).
        apps = phone_app_runtime.phones() if phones.open_to_all() or phones.at_this_computer(request.scope) else []
        name = next((one["name"] for one in apps if one["id"] == me), "") or phones.kind_of(agent)
        return {"computers": [{**{key: value for key, value in one.items() if key != "address"}, "way": network_way_runtime.of(one["address"], own)}
                              for one in screens.computers(request.cookies.get(screens.COOKIE, ""))],
                "offers": screens.offers(request.cookies.get(screens.COOKIE, "")),
                "me": {"name": name, "safe": _encrypted(request), "way": network_way_runtime.of(address, own)},
                "phones": [{"name": one["name"], "seen": int(float(one.get("seen") or 0))} for one in apps if one["id"] != me][:6]}

    @router.post("/computers/pair")
    async def pair(request: Request) -> Any:
        key = screens.pair(str((await _said(request)).get("code") or ""), request.cookies.get(screens.COOKIE, ""), phones.kind_of(request.headers.get("user-agent", "")))
        if not key:
            return JSONResponse({"error": "wrong code"}, status_code=403)
        answer = JSONResponse({"ok": True})
        answer.set_cookie(screens.COOKIE, key, max_age=phones.KEY_DAYS * 86400, httponly=True, samesite="strict", path="/computers")
        return answer

    @router.post("/computers/prove/{name}")
    async def prove(name: str, request: Request) -> Any:
        """The first time the device itself is asked: its password, or a code from its screen. What was typed is written nowhere."""
        said = await _said(request)
        key, why = await run_in_threadpool(screens.prove, name, said, request.cookies.get(screens.COOKIE, ""), phones.kind_of(request.headers.get("user-agent", "")))
        if not key:
            return JSONResponse({"why": why}, status_code=200 if why == "shown" else 403)
        answer = JSONResponse({"ok": True})
        answer.set_cookie(screens.COOKIE, key, max_age=phones.KEY_DAYS * 86400, httponly=True, samesite="strict", path="/computers")
        return answer

    @router.post("/computers/challenge")
    def challenge(request: Request) -> Any:
        told = screens.challenge(request.cookies.get(screens.COOKIE, ""))
        return told if told else JSONResponse(_NO, status_code=403)

    @router.post("/computers/unlock")
    async def unlock(request: Request) -> Any:
        said = await _said(request)
        why = await run_in_threadpool(screens.unlock, request.cookies.get(screens.COOKIE, ""), str(said.get("signature") or ""), str(said.get("public") or ""))
        return {"ok": not why, "why": why}

    @router.post("/computers/{computer}/wake")
    def wake(computer: str, request: Request) -> Any:
        return {"ok": screens.wake(request.cookies.get(screens.COOKIE, ""), computer)}

    @router.post("/computers/{computer}/look")
    def look(computer: str, request: Request) -> Any:
        seen = screens.look(request.cookies.get(screens.COOKIE, ""), computer)
        if seen is None:
            return JSONResponse(_NO, status_code=403)
        headers = {**_HEADERS, "X-Cepuk-State": seen["state"] or "here", "X-Cepuk-Number": str(seen["number"]),
                   "X-Cepuk-Control": "1" if seen["control"] else "", "X-Cepuk-Answer": seen["answer"]}
        if not seen["picture"]:
            return Response(status_code=204, headers=headers)
        return Response(seen["picture"], media_type="image/jpeg", headers=headers)

    @router.post("/computers/{computer}/control")
    def control(computer: str, request: Request) -> Any:
        return {"ok": screens.ask_control(request.cookies.get(screens.COOKIE, ""), computer)}

    @router.post("/computers/{computer}/act")
    async def act(computer: str, request: Request) -> Any:
        said = await _said(request)
        done = await run_in_threadpool(screens.act, request.cookies.get(screens.COOKIE, ""), computer, said)
        return {"ok": True} if done else JSONResponse(_NO, status_code=403)

    @router.post("/computers/{computer}/work")
    async def work(computer: str, request: Request) -> Any:
        said = await _said(request, 12000)
        return await run_in_threadpool(screens.work, request.cookies.get(screens.COOKIE, ""), computer, said)

    @router.post("/computers/{computer}/stop")
    def stop(computer: str, request: Request) -> Any:
        return {"ok": screens.stop(request.cookies.get(screens.COOKIE, ""), computer)}

    @router.post("/computers/{computer}/leave")
    def leave(computer: str, request: Request) -> Any:
        return {"ok": screens.leave(request.cookies.get(screens.COOKIE, ""), computer)}

    app.include_router(router)
