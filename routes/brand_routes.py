#!/usr/bin/env python3
"""
The brand files of Cepuk and the HTTP types they are served with.

Only GET is registered here: the brand assets are read-only, so nothing is written and no
episode is recorded. The files live in `web/brand/` (icons, favicon, sounds, intro, font) and
in `web/brand/sounds/`; the video and the gif live in `docs/brand/` for the future README and
are not served. The type of every served file comes from `brand_content_type`, which knows
only the extensions of the brand assets; anything else answers 404. A name that leaves
`web/brand/` answers 404 as well — the path is checked with the owners of path safety
(`infra.tool_runtime.safe_join`, `_reject_relpath`), so the served file is always inside the
brand directory.

The install document `web/manifest.webmanifest` is served at `GET /manifest.webmanifest` with
the type a browser needs for an install (`application/manifest+json`); its values are the brand
identity owned by `brand_identity_runtime`.

The intro page is served rewritten: the font of the page must come from the local
`/brand/Quicksand.ttf` only, so every absolute address is dropped from the served body and a
link `О Cepuk` to the home page is added. The stored asset is local too (the splash iframe
loads it as it is), the rewrite additionally injects the local font face.
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response

from core_context import APP_ROOT
from infra.tool_runtime import safe_join

router = APIRouter()

BRAND_DIR = APP_ROOT / "web" / "brand"
BRAND_SOUNDS_DIR = BRAND_DIR / "sounds"
# The install document of the brand lives in `web/` itself, not under `web/brand/`.
WEB_DIR = APP_ROOT / "web"
MANIFEST_NAME = "manifest.webmanifest"

# A brand file asked for with a `?v=<build>` suffix may be cached hard: the address itself changes
# with every build. Any other address stays the same after an update, so the browser asks again
# each time and gets an empty 304 while the file is the one it already has.
STATIC_CACHE_CONTROL = "public, max-age=604800, immutable"
REVALIDATE_CACHE_CONTROL = "no-cache"

BRAND_TYPES = {
    ".png": "image/png",
    ".svg": "image/svg+xml",
    ".ico": "image/x-icon",
    ".ogg": "audio/ogg",
    ".mp3": "audio/mpeg",
    ".ttf": "font/ttf",
    ".html": "text/html",
    # splash.js is the shared splash module of the chat and the home page, served from web/brand
    ".js": "application/javascript",
    ".webmanifest": "application/manifest+json",
    # the little listener for the word «Cepuk» (web/brand/wake)
    ".mjs": "application/javascript",
    ".wasm": "application/wasm",
    ".onnx": "application/octet-stream",
    ".json": "application/json",
}

# The page must live locally: an absolute address is not allowed in what we serve.
_ABSOLUTE_URL = re.compile(r"https?://[^\s\"'<>)]*")
_EXTERNAL_LINK_TAG = re.compile(r"<link\b[^>]*href=[\"']https?://[^\"']*[\"'][^>]*>", re.I)

_LOCAL_FONT_FACE = "@font-face { font-family: Quicksand; src: url('/brand/Quicksand.ttf'); font-display: swap; }"
_HOME_LINK = '<a href="/home" lang="en">Cepuk</a>'


def brand_content_type(name: str) -> Optional[str]:
    """Type of a brand file by its extension; None for any other extension."""
    return BRAND_TYPES.get(Path(str(name)).suffix.lower())


def brand_page_root() -> Path:
    """The directory the brand files are served from."""
    return BRAND_DIR


def brand_sounds_root() -> Path:
    """The directory the interface sounds are served from."""
    return BRAND_SOUNDS_DIR


def brand_file(root: Path, name: str) -> Path:
    """Resolve a brand name inside `root`; anything outside it is not a brand file."""
    try:
        path = safe_join(root, str(name))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    content_type = brand_content_type(str(name))
    if content_type is None:
        raise HTTPException(status_code=404, detail=f"unknown brand type: {name}")
    if not path.is_file():
        raise HTTPException(status_code=404, detail=f"brand file not found: {name}")
    return path


def brand_response(root: Path, name: str, request: Optional[Request] = None) -> Response:
    """Bytes of a brand file with the type of its extension, header exactly the mapped type."""
    content = brand_file(root, name).read_bytes()
    etag = f'"{hashlib.sha256(content).hexdigest()[:32]}"'
    headers = {
        "Cache-Control": STATIC_CACHE_CONTROL if request and request.query_params.get("v")
        else REVALIDATE_CACHE_CONTROL,
        "ETag": etag,
    }
    known = [tag.strip().removeprefix("W/") for tag in
             (request.headers.get("if-none-match", "") if request else "").split(",")]
    if etag in known:
        return Response(status_code=304, headers=headers)
    return Response(content=content,
                    headers={"content-type": str(brand_content_type(str(name))), **headers})


def intro_html(text: str) -> str:
    """The intro page as it is served: local font only, no absolute address, a link home."""
    cleaned = _EXTERNAL_LINK_TAG.sub("", text)
    cleaned = _ABSOLUTE_URL.sub("", cleaned)
    head = ('<!DOCTYPE html>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            f"<style>{_LOCAL_FONT_FACE}</style>\n{_HOME_LINK}\n")
    return head + cleaned


def register_brand_routes(app_obj: Any) -> Any:
    # The sounds directory first: a name under it belongs to the sounds route, not to the
    # brand route that also sees the directory.
    @router.get("/brand/sounds/{name:path}")
    def sound(name: str, request: Request) -> Response:
        return brand_response(brand_sounds_root(), name, request)

    @router.get("/brand/{name:path}")
    def brand_file_route(name: str, request: Request) -> Response:
        return brand_response(brand_page_root(), name, request)

    @router.get("/manifest.webmanifest")
    def manifest(request: Request) -> Response:
        # The install document is a brand file of `web/`: the browser needs its own type to
        # install Cepuk, and the answer is the file on disk, not a copy built here.
        return brand_response(WEB_DIR, MANIFEST_NAME, request)

    @router.get("/intro")
    def intro() -> Response:
        asset = brand_page_root() / "cepuk_intro.html"
        if not asset.is_file():
            raise HTTPException(status_code=404, detail="intro page not found")
        text = asset.read_text(encoding="utf-8")
        return Response(content=intro_html(text), headers={"content-type": "text/html"})

    app_obj.include_router(router)
    return router
