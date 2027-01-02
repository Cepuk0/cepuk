#!/usr/bin/env python3
"""The app for Android phones: every home gives it out itself, and one touch connects it to exactly this Cepuk.

The app is the same for everybody; what makes it the own one is the address of this home and, where phones come in by the
door (phone_access_runtime.py), the code from the screen of the computer. Both reach the app in a link of its own
(cepuk://join), and the app asks the person before it takes them."""
from __future__ import annotations

import json
import re
import threading
import time
from html import escape
from pathlib import Path
from typing import Any, Dict, List
from urllib.parse import quote, unquote_plus

from chat_honesty_runtime import template_language

PATH, FILE, BEFORE_FILE = "/phone/app", "/phone/app.apk", "/phone/app_before.apk"
PACKAGE = "de.cepuk.phone"
_AT = Path(__file__).resolve().parent / "web" / "phone"
APK, ABOUT = _AT / "cepuk.apk", _AT / "app.json"
BEFORE = _AT / "cepuk_before.apk"  # the version before with a higher number: Android puts no lower number over a higher one

WORDS: Dict[str, Dict[str, str]] = {
    "ru": {"title": "Приложение Cepuk", "why": "Чат, обзор и помощник, который помогает прямо в других приложениях, под одним значком. Приложение разговаривает только с этим Cepuk.",
           "get": "1. Скачать приложение", "get_hint": "Телефон предупредит, что файл не из магазина Google: это нормально, он пришёл с твоего компьютера. Открой скачанный файл и разреши установку.",
           "join": "2. Подключить приложение", "join_hint": "Вернись сюда после установки и нажми эту кнопку. Приложение покажет адрес и спросит, соединиться ли.",
           "late": "Код живёт 10 минут. Если он устарел, наведи камеру на новый код с экрана компьютера.",
           "need_code": "Чтобы подключить приложение, на компьютере открой в чате настройки, «Доступ», «Cepuk на телефоне» и наведи камеру на код.",
           "browser": "Без приложения, в браузере", "other": "Приложение есть только для Android. На этом устройстве открывай Cepuk в браузере.", "back": "К чату", "before": "Вернуть прежнюю версию {version}"},
    "de": {"title": "Die Cepuk-App", "why": "Chat, Übersicht und der Helfer, der auch in anderen Apps hilft, unter einem Symbol. Die App spricht nur mit diesem Cepuk.",
           "get": "1. App herunterladen", "get_hint": "Das Handy warnt, dass die Datei nicht aus dem Google-Store kommt: Das ist in Ordnung, sie kommt von deinem Computer. Öffne die Datei und erlaube die Installation.",
           "join": "2. App verbinden", "join_hint": "Komm nach der Installation hierher zurück und tippe auf diesen Knopf. Die App zeigt die Adresse und fragt, ob sie sich verbinden soll.",
           "late": "Der Code gilt 10 Minuten. Ist er abgelaufen, halte die Kamera auf einen neuen Code am Computer.",
           "need_code": "Zum Verbinden öffne am Computer im Chat die Einstellungen, „Zugriff“, „Cepuk auf dem Handy“ und halte die Kamera auf den Code.",
           "browser": "Ohne App, im Browser", "other": "Die App gibt es nur für Android. Auf diesem Gerät öffnest du Cepuk im Browser.", "back": "Zum Chat", "before": "Die vorige Version {version} zurückholen"},
    "en": {"title": "The Cepuk app", "why": "The chat, the overview and the helper that works inside other apps, under one icon. The app talks to this Cepuk only.",
           "get": "1. Download the app", "get_hint": "The phone warns that the file is not from the Google store: that is fine, it comes from your computer. Open the file and allow the installation.",
           "join": "2. Connect the app", "join_hint": "Come back here after the installation and touch this button. The app shows the address and asks whether to connect.",
           "late": "The code works for 10 minutes. If it is too old, point the camera at a new code on the computer.",
           "need_code": "To connect the app, open the settings of the chat on the computer, “Access”, “Cepuk on the phone”, and point the camera at the code.",
           "browser": "Without the app, in the browser", "other": "The app is for Android only. On this device open Cepuk in the browser.", "back": "To the chat", "before": "Get the previous version {version} back"},
}


# ------------------------------------------------------------------ which phones have the app

HEADER = "x-cepuk-app"  # «id;name», said by the app with everything it asks
STATE_FILE, MOST, SEEN_EVERY = "phone_apps.json", 30, 3600
_LOCK = threading.RLock()
_at: Dict[str, str] = {}  # id -> the address it was last seen at; only for the map of the devices


def _file() -> Path:
    import cepuk_service_runtime as service

    return service.run_dir() / STATE_FILE


def _read() -> Dict[str, Dict[str, Any]]:
    try:
        kept = json.loads(_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {key: one for key, one in kept.items() if isinstance(one, dict)} if isinstance(kept, dict) else {}


def _write(kept: Dict[str, Dict[str, Any]]) -> None:
    where = _file()
    where.parent.mkdir(parents=True, exist_ok=True)
    fresh = where.with_suffix(".new")
    fresh.write_text(json.dumps(kept, ensure_ascii=False, indent=1), encoding="utf-8")
    fresh.replace(where)


def helper_allowed(said: str, address: str = "") -> bool:
    """Notes the phone and tells whether the helper may work there. It is a switch of the home, no lock: what a phone may
    see at all is decided by the door. A phone that says nothing of itself is an older app."""
    key, _, name = str(said or "").partition(";")
    if not re.fullmatch(r"[0-9a-f]{16}", key):
        return True
    name = " ".join(re.sub(r"[^\w .,()+\-]", " ", unquote_plus(name)[:60]).split())[:40] or "Android"
    with _LOCK:
        kept, now = _read(), time.time()
        one = kept.get(key)
        if one is None and len(kept) >= MOST:  # the one that has been away longest makes room, never one that was switched off
            free = [k for k, v in kept.items() if v.get("helper", True)]
            if not free:
                return True
            del kept[min(free, key=lambda k: float(kept[k].get("seen") or 0))]
        if one is None or one.get("name") != name or now - float(one.get("seen") or 0) > SEEN_EVERY:
            kept[key] = {"name": name, "seen": now, "helper": (one or {}).get("helper", True)}
            _write(kept)
        if address:
            _at[key] = address
            for gone in set(_at) - set(kept):
                del _at[gone]
        return bool(kept[key].get("helper", True))


def known_at(address: str, agent: str) -> str:
    """The id of the phone whose app asks from there, "" when it cannot be told: a browser on the same phone is no app."""
    if "CepukApp/" not in str(agent):
        return ""
    with _LOCK:
        near = [key for key, at in _at.items() if at == address] or [one["id"] for one in phones() if str(one.get("name")) in agent]
    return near[0] if len(near) == 1 else ""


def phones() -> List[Dict[str, Any]]:
    return sorted(({"id": key, **one} for key, one in _read().items()), key=lambda one: -float(one.get("seen") or 0))


def change(key: str, helper: Any = None) -> bool:
    """Switches the helper of one phone on or off; without ``helper`` the phone leaves the list."""
    with _LOCK:
        kept = _read()
        if key not in kept:
            return False
        if helper is None:
            del kept[key]
        else:
            kept[key]["helper"] = bool(helper)
        _write(kept)
        return True


# ------------------------------------------------------------------ the app itself

def there() -> bool:
    return APK.is_file()


def version() -> Dict[str, Any]:
    """What lies here to be given out: {"code": 11, "name": "1.1"}, or nothing."""
    try:
        about = json.loads(ABOUT.read_text(encoding="utf-8")) if there() else {}
    except (OSError, ValueError):
        return {}
    if not isinstance(about, dict):
        return {}
    here = {"code": int(about.get("code") or 0), "name": str(about.get("name") or "")}
    before = about.get("before")
    if BEFORE.is_file() and isinstance(before, dict) and int(before.get("code") or 0) > here["code"]:
        here["before"] = {"code": int(before["code"]), "name": str(before.get("name") or "")}
    return here


def is_android(agent: str) -> bool:
    return "android" in str(agent or "").lower()


def link(home: str, code: str = "") -> str:
    """Opens the app and nothing else: without the app the browser stays where it is."""
    # An empty code is said too: app 1.3 takes a missing one for the word "null" and is turned away with it.
    return f"intent://join?home={quote(home, safe='')}&code={quote(code, safe='')}#Intent;scheme=cepuk;package={PACKAGE};end"


# The browser alone knows the address it came by: a server in between (https, another port) hides it from us.
TRUE_HOME = ("<script>{ const join = document.getElementById('join-app');"
             "if (join) join.href = join.getAttribute('href').replace(/home=[^&#]*/, () => 'home=' + encodeURIComponent(location.origin)); }</script>")


def steps(language: str, join: str) -> str:
    """The two buttons. ``join`` is the address of the second one; "" when a script puts it there."""
    words = WORDS[template_language(language)]
    return (f'<p>{escape(words["why"])}</p><p><a class="button main" id="get-app" href="{FILE}">{escape(words["get"])}</a></p><p class="soft">{escape(words["get_hint"])}</p>'
            f'<p><a class="button main" id="join-app" href="{escape(join)}">{escape(words["join"])}</a></p><p class="soft">{escape(words["join_hint"])}</p>{TRUE_HOME}')


def page(language: str, agent: str, home: str, open_to_all: bool) -> str:
    """For a phone that may look at this Cepuk already."""
    import phone_page_runtime

    words = WORDS[template_language(language)]
    if not is_android(agent) or not there():
        body = f'<p>{escape(words["other"])}</p>'
    elif open_to_all:
        body = steps(language, link(home))
    else:  # the key of the browser stays in the browser, so the app needs a code of its own
        body = (f'<p>{escape(words["why"])}</p><p><a class="button main" id="get-app" href="{FILE}">{escape(words["get"])}</a></p>'
                f'<p class="soft">{escape(words["get_hint"])}</p><p>{escape(words["need_code"])}</p>')
    before = version().get("before") if is_android(agent) else None
    if before:  # for the case that the new one does not even open
        body += f'<p class="soft"><a id="get-before" href="{BEFORE_FILE}">{escape(words["before"].replace("{version}", before["name"]))}</a></p>'
    return phone_page_runtime.whole(template_language(language), words["title"], f'<h1>{escape(words["title"])}</h1>{body}<p><a href="/">{escape(words["back"])}</a></p>')
