#!/usr/bin/env python3
"""Cepuk on the phones and tablets of the home.

Cepuk has no password, so it listens only to its own computer. For the phones a second door is opened, at the address of
this computer in the home network. Whoever comes through it needs a key, and a device gets one only with the code that
stands on the screen of the computer, once and for a few minutes. The first door stays as it is, and so does a home whose
settings let the whole network in (``http.host``): nothing is asked there."""
from __future__ import annotations

import contextvars
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import socket
import threading
import time
from http.cookies import CookieError, SimpleCookie
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs

import cepuk_service_runtime as service
import cepuk_settings_runtime as settings
import made_pages_runtime

log = logging.getLogger(__name__)

STATE_FILE = "phones.json"
COOKIE = "cepuk_device"
KEY_DAYS = 400  # longer no browser keeps it
LETTERS = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"  # none that looks like another one
CODE_LENGTH, CODE_SECONDS, CODE_TRIES = 8, 600, 10
MOST_DEVICES = 30
LOOK_EVERY = 20  # seconds; the router may give this computer another address
PATH = "/phone"
FROM_ELSEWHERE = ("x-forwarded-for", "forwarded", "x-real-ip", "cf-connecting-ip")

_LOCK = threading.RLock()
_DOOR_LOCK = threading.RLock()  # of its own: a request at the door may wait for the other one while the door is being shut
_PHONE: contextvars.ContextVar[Optional[Dict[str, Any]]] = contextvars.ContextVar("cepuk_phone", default=None)
_code: Dict[str, Any] = {}
_door: Dict[str, Any] = {}
_watch: Dict[str, Any] = {}
_came: Dict[str, float] = {}  # when somebody from the network was last at the door


# ------------------------------------------------------------------ what is kept

def _file():
    return service.run_dir() / STATE_FILE


def _read() -> Dict[str, Any]:
    try:
        state = json.loads(_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return state if isinstance(state, dict) else {}


def _write(state: Dict[str, Any]) -> None:
    path = _file()
    path.parent.mkdir(parents=True, exist_ok=True)
    draft = path.with_name(path.name + ".tmp")
    with os.fdopen(os.open(draft, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as file:
        json.dump(state, file, ensure_ascii=False)
    os.replace(draft, path)


def wanted() -> bool:
    return _read().get("open") is True


def open_to_all() -> bool:
    """The settings of this home let the whole network in already, without any key."""
    return settings.listens_at() not in ("127.0.0.1", "localhost", "::1")


def devices() -> List[Dict[str, Any]]:
    """Without the prints of their keys."""
    return [{key: value for key, value in one.items() if key != "print"} for one in _read().get("devices") or []]


def _print(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def known(key: str) -> Optional[Dict[str, Any]]:
    """The device this key belongs to."""
    if not key:
        return None
    with _LOCK:
        state, mine = _read(), _print(key)
        one = next((one for one in state.get("devices") or [] if hmac.compare_digest(str(one.get("print")), mine)), None)
        if one and time.time() - float(one.get("seen") or 0) > 3600:
            one["seen"] = int(time.time())
            _write(state)
    return one


def change(device: str, computer: Optional[bool] = None) -> bool:
    """Whether a device may control the computer; without a word about it the device is forgotten."""
    with _LOCK:
        state = _read()
        mine = [one for one in state.get("devices") or [] if one.get("id") == device]
        if computer is None:
            state["devices"] = [one for one in state.get("devices") or [] if one.get("id") != device]
        for one in mine:
            one["computer"] = bool(computer)
        if mine:
            _write(state)
    return bool(mine)


# ------------------------------------------------------------------ the code on the screen

def new_code() -> str:
    with _LOCK:
        _code.update(code="".join(secrets.choice(LETTERS) for _ in range(CODE_LENGTH)), until=time.monotonic() + CODE_SECONDS, left=CODE_TRIES)
        return _code["code"]


def arrived() -> Dict[str, Any]:
    """For the page with the code: whether any phone got as far as the door since the code was made, and how many devices are known."""
    since = _code.get("until", time.monotonic()) - CODE_SECONDS
    return {"came": _came.get("at", -1.0) >= since if _code else True, "devices": len(devices())}


def join(said: str, about: str = "") -> str:
    """A key for the device that knows the code of the screen, "" for every other one. A code works once."""
    said = re.sub(r"[\W_]", "", str(said)).upper()
    with _LOCK:
        if not _code or time.monotonic() > _code["until"] or _code["left"] <= 0:
            return ""
        _code["left"] -= 1
        if not hmac.compare_digest(said.encode(), _code["code"].encode()):
            return ""
        _code.clear()
        key, state, now = secrets.token_urlsafe(32), _read(), int(time.time())
        others = sorted(state.get("devices") or [], key=lambda one: one.get("seen") or 0)[-(MOST_DEVICES - 1):]
        state["devices"] = [*others, {"id": secrets.token_hex(6), "name": kind_of(about), "print": _print(key), "added": now, "seen": now, "computer": False}]
        _write(state)
    return key


def kind_of(agent: str) -> str:
    """What the browser says it runs on, for the list of the devices."""
    # An Android calls itself «Linux; Android 10», so the order here counts, not the one in the text.
    name = next((name for name in ("iPhone", "iPad", "Android", "Windows", "Macintosh", "Linux") if name in str(agent)), "?")
    return "Android (Tablet)" if name == "Android" and "Mobile" not in agent else name.replace("Macintosh", "Mac")


# ------------------------------------------------------------------ who is asking

def asking() -> Optional[Dict[str, Any]]:
    """The device whose request is being answered, None at the computer itself."""
    return _PHONE.get()


def may_control() -> bool:
    phone = asking()
    return phone is None or phone.get("computer") is True


def at_this_computer(scope: Dict[str, Any]) -> bool:
    """Whether a request comes from the screen of this computer: not from the network, and not handed on by another server."""
    client, server = (scope.get("client") or ("",))[0], (scope.get("server") or ("",))[0]
    handed_on = any(name.decode("latin-1").lower() in FROM_ELSEWHERE for name, _ in scope.get("headers") or [])
    return asking() is None and not handed_on and (client in ("127.0.0.1", "::1") or bool(client) and client == server)


def address_of(scope: Dict[str, Any]) -> str:
    """Where a request comes from, as a server in between says it. Good for a picture of the home, never for a right."""
    headers = {name.decode("latin-1").lower(): value.decode("latin-1") for name, value in scope.get("headers") or []}
    return (headers.get("x-real-ip") or headers.get("x-forwarded-for", "").split(",")[0]).strip()[:45] or (scope.get("client") or ("",))[0]


class Door:
    """Stands before the whole program on the second door. ASGI, so that streamed answers pass through untouched."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            if scope["type"] == "websocket":
                await receive()
                await send({"type": "websocket.close", "code": 1008})
            return
        path, method = scope["path"], scope["method"]
        if at_this_computer(scope):
            await self.app(scope, receive, send)
            return
        _came["at"] = time.monotonic()
        headers = {name.decode("latin-1").lower(): value.decode("latin-1") for name, value in scope["headers"]}
        phone = known(_key_in(headers.get("cookie", "")))
        # The secret of a made page opens nothing but the few things that page may do (routes/files_routes.py).
        if phone or method in ("POST", "OPTIONS") and path.startswith(made_pages_runtime.ADDRESS):
            token = _PHONE.set(phone or {"id": "", "computer": False})
            try:
                if path == PATH and phone:
                    await _answer(send, 303, "", {"location": "/"})
                else:
                    await self.app(scope, receive, _with_key(send, _key_in(headers.get("cookie", ""))) if phone and path == "/" else send)
            finally:
                _PHONE.reset(token)
        elif path.startswith("/computer/"):  # the program of another computer: it has a key of its own (computer_screen_runtime.py)
            token = _PHONE.set({"id": "", "computer": False})
            try:
                await self.app(scope, receive, send)
            finally:
                _PHONE.reset(token)
        elif path == PATH + "/app.apk" and method == "GET":  # the app is no secret; what it may see it gets only with a key
            await self.app(scope, receive, send)
        elif path == PATH and method == "GET":
            await _answer(send, 200, _page_for_a_phone(headers))
        elif path == PATH + "/join" and method == "POST":
            await self._join(headers, receive, send)
        elif method == "GET" and "text/html" in headers.get("accept", ""):
            await _answer(send, 303, "", {"location": PATH})
        else:
            await _answer(send, 401, '{"error": "unknown device"}', {"content-type": "application/json"})

    @staticmethod
    async def _join(headers: Dict[str, str], receive, send) -> None:
        import browser_guard_runtime

        body, more = b"", True
        while more and len(body) < 2000:
            part = await receive()
            body, more = body + part.get("body", b""), part.get("more_body", False)
        foreign = browser_guard_runtime.from_foreign_page(headers)
        key = "" if foreign else join((parse_qs(body.decode("utf-8", "replace")).get("code") or [""])[0], headers.get("user-agent", ""))
        if key:
            await _answer(send, 303, "", {"location": "/", "set-cookie": _cookie(key)})
        else:
            await _answer(send, 403, _page_for_a_phone(headers, wrong=True))


def _key_in(cookie: str) -> str:
    try:
        found = SimpleCookie(cookie).get(COOKIE)
    except CookieError:
        return ""
    return found.value if found else ""


def _cookie(key: str) -> str:
    return f"{COOKIE}={key}; Path=/; Max-Age={KEY_DAYS * 86400}; HttpOnly; SameSite=Lax"


def _with_key(send, key: str):
    """The key is given anew whenever the chat is opened, so that a phone in use never loses it."""
    async def sending(message) -> None:
        if message["type"] == "http.response.start":
            message = {**message, "headers": [*message.get("headers", []), (b"set-cookie", _cookie(key).encode())]}
        await send(message)
    return sending


async def _answer(send, status: int, body: str, more: Optional[Dict[str, str]] = None) -> None:
    raw = body.encode("utf-8")
    headers = {"content-type": "text/html; charset=utf-8", "cache-control": "no-store", "content-length": str(len(raw)),
               "content-security-policy": "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'",
               # With no-referrer a browser hides where the form comes from, and our own page would count as a foreign one.
               "referrer-policy": "same-origin", **(more or {})}
    await send({"type": "http.response.start", "status": status, "headers": [(name.encode(), value.encode("latin-1")) for name, value in headers.items()]})
    await send({"type": "http.response.body", "body": raw})


# ------------------------------------------------------------------ the door itself

def address() -> str:
    """Where the phones reach Cepuk, "" while the door is shut."""
    return f"http://{_door['host']}:{_door['port']}" if _door and _door["thread"].is_alive() else ""


def _shut() -> None:
    if _door:
        _door["server"].should_exit = True
        _door["thread"].join(8)
        _door.clear()


def _run(server) -> None:
    server.run()


def _serve() -> str:
    """The door at the present address of this computer; "" when it is open, or else why not: "no_network", "busy"."""
    import uvicorn

    import main

    with _DOOR_LOCK:
        host, port = settings.home_address(), settings.http_port()
        if address() and (_door["host"], _door["port"]) == (host, port):
            return ""
        _shut()
        if not host:
            return "no_network"
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            if os.name != "nt":
                probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                probe.bind((host, port))
            except OSError:
                return "busy"
        server = uvicorn.Server(uvicorn.Config(Door(main.app), host=host, port=port, lifespan="off", log_level="warning", proxy_headers=False,
                                               server_header=False, timeout_graceful_shutdown=2))
        thread = threading.Thread(target=_run, args=(server,), name="cepuk-phones", daemon=True)
        thread.start()
        until = time.monotonic() + 8
        while not server.started and thread.is_alive() and time.monotonic() < until:
            time.sleep(0.05)
        if not server.started:
            server.should_exit = True
            return "busy"
        _door.update(host=host, port=port, server=server, thread=thread)
        log.info("the door for phones is open at %s", address())
        return ""


def _look_after_it(stop: threading.Event) -> None:
    while not stop.wait(LOOK_EVERY):
        with _DOOR_LOCK:  # else it could open again what is being closed just now
            if wanted() and not open_to_all():
                _serve()


def _keep_watch() -> None:
    if not _watch or _watch["stop"].is_set() or not _watch["thread"].is_alive():
        stop = threading.Event()
        _watch.update(stop=stop, thread=threading.Thread(target=_look_after_it, args=(stop,), name="cepuk-phones-watch", daemon=True))
        _watch["thread"].start()


def open_door() -> str:
    """Let the phones of the home come, from now on and after every start. "" or why it did not work."""
    if open_to_all():
        return ""
    trouble = _serve()
    if trouble != "busy" or wanted():  # a home that had it open gets it back as soon as the port is free
        with _LOCK:
            _write({**_read(), "open": True})
        _keep_watch()
    return trouble


def close_door() -> None:
    """No phone comes any more; those that are known stay known for the next time."""
    with _LOCK:
        _write({**_read(), "open": False})
        _code.clear()
    stop_phone_door()


def stop_phone_door() -> None:
    """Shut it without a word about the next start."""
    with _DOOR_LOCK:
        if _watch:
            _watch["stop"].set()
        _shut()


def start_phone_door() -> None:
    """At the start of the program. The start does not wait for it."""
    if wanted() and not open_to_all():
        threading.Thread(target=open_door, name="cepuk-phones-start", daemon=True).start()


# ------------------------------------------------------------------ the page of a phone that has no key

def _page_for_a_phone(headers: Dict[str, str], wrong: bool = False) -> str:
    import phone_page_runtime

    host = headers.get("host", "")
    home = f"http://{host}" if re.fullmatch(r"[A-Za-z0-9.\-]+(:\d+)?|\[[0-9A-Fa-f:]+\](:\d+)?", host) else ""
    return phone_page_runtime.for_a_phone(headers.get("accept-language", ""), wrong, headers.get("user-agent", ""), home)
