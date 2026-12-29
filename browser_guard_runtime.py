#!/usr/bin/env python3
"""Keeps foreign web pages away from the Cepuk of this home.

Cepuk has no password: whoever reaches its address may talk to it. But any page somebody opens in
a browser can reach that address as well, so two things are refused before a route sees them:

* a request that changes something and was sent by a page of another site;
* a request for a host name this home does not know. Such a page lets its own name point to this
  computer and would then count as the same site.

Addresses, names without a dot and the usual endings of a home network are known. A name of one's
own, behind a proxy for example, goes into the settings: ``http.names``. A client that is no
browser says nothing about a page and is let through.
"""
from __future__ import annotations

import ipaddress
import socket
from typing import Dict
from urllib.parse import urlsplit

from starlette.requests import HTTPConnection
from starlette.responses import PlainTextResponse

import cepuk_settings_runtime

READING_METHODS = ("GET", "HEAD", "OPTIONS")
# A page that Cepuk made is shut off from it and counts as foreign. What it may ask for is opened by a secret of its
# own (made_pages_runtime.py), which no other page knows.
WITH_A_SECRET = "/v1/files/page/"
# What a router or the system hands out at home; nobody can register a site under these, except
# fritz.box, which belongs to the maker of the router, and ts.net, where each network has its own.
HOME_ENDINGS = (".localhost", ".local", ".lan", ".home", ".internal", ".localdomain",
                ".home.arpa", ".fritz.box", ".speedport.ip", ".ts.net")

TEXTS: Dict[str, Dict[str, str]] = {
    "foreign_page": {
        "ru": "Этот запрос прислала чужая страница, поэтому Cepuk его не выполнил.",
        "de": "Diese Anfrage kam von einer fremden Seite, deshalb hat Cepuk sie nicht ausgeführt.",
        "en": "This request came from a page of another site, so Cepuk did not carry it out."},
    "unknown_name": {
        "ru": "Cepuk не знает адреса {name}. Если это ваш адрес, впишите его в файл "
              "config/cepuk.yaml и откройте страницу снова:\n\nhttp:\n  names: [{name}]\n",
        "de": "Cepuk kennt die Adresse {name} nicht. Wenn es deine eigene ist, trage sie in "
              "die Datei config/cepuk.yaml ein und öffne die Seite neu:\n\n"
              "http:\n  names: [{name}]\n",
        "en": "Cepuk does not know the address {name}. If it is yours, write it into the file "
              "config/cepuk.yaml and open the page again:\n\nhttp:\n  names: [{name}]\n"},
}


def _host_name(address: str) -> str:
    """The bare name of ``Host`` or ``Origin``; "" when there is none."""
    try:
        name = urlsplit(address if "://" in address else f"//{address}").hostname
    except ValueError:
        return ""
    return (name or "").rstrip(".")


def is_home_name(name: str) -> bool:
    if "." not in name or name.endswith(HOME_ENDINGS):
        return True
    try:
        ipaddress.ip_address(name)
        return True
    except ValueError:
        return name == socket.getfqdn().lower() or name in cepuk_settings_runtime.http_names()


def from_foreign_page(headers) -> bool:
    """The browser itself says where a request comes from. An older one, or a page without https,
    sends only ``Origin``; "null" there is a page that hides where it is from."""
    site = headers.get("sec-fetch-site", "")
    if site in ("same-origin", "none"):
        return False
    origin = headers.get("origin", "")
    if not origin:
        return site == "cross-site"
    return _host_name(origin) != _host_name(headers.get("host", ""))


class BrowserGuard:
    """ASGI middleware, so that streamed answers pass through untouched."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            headers = HTTPConnection(scope).headers
            name = _host_name(headers.get("host", ""))
            refused = ("unknown_name" if not is_home_name(name) else
                       "foreign_page" if scope["method"] not in READING_METHODS
                       and not scope["path"].startswith(WITH_A_SECRET)
                       and from_foreign_page(headers) else "")
            if refused:
                words = TEXTS[refused]
                text = words.get(cepuk_settings_runtime.language(), words["en"]).format(name=name)
                await PlainTextResponse(text, status_code=403)(scope, receive, send)
                return
        await self.app(scope, receive, send)
