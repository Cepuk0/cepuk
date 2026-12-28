#!/usr/bin/env python3
"""
Cepuk page identity: the brand word, the title of every page, and the head links.

The brand name is written once here (`BRAND_NAME`); every served page builds its tab title
through `brand_title(page_name)` — `Cepuk · <page>` for a named page, the brand word alone for
the chat page — and puts `head_links()` (favicon + manifest + apple-touch-icon) in its head.
`head(page_name)` is the whole head block a page renders. `manifest()` is the document that the
file `web/manifest.webmanifest` holds and that GET /manifest.webmanifest serves with
`application/manifest+json`, so the phone installs Cepuk with its own icon.

The approved brand sign lives in `web/brand/` and is carried verbatim, never redrawn: the
`monogram` (the splash-ring C-with-drop mark), the `wordmark` ("Cepuk" with that mark as its
first letter) and the one-colour white-on-transparent `icon_mono` used as the Android 13+ themed
icon. A phone shows the sign without a dark square around it (owner, 26.12): the install manifest
offers the `icon_clear` circle with transparent corners under `purpose` "any", the `icon_full`
picture whose colour reaches every edge under "maskable" (the phone cuts its own shape out of it)
and this `icon_mono` under "monochrome"; `apple-touch-icon` gives iOS the 180px `icon_full`.

This module does not draw any page or any sign: each page owner passes the name it already uses
for its own page. The brand files themselves and their HTTP types belong to `routes.brand_routes`.
"""
from __future__ import annotations

import hashlib
import json
import re
from functools import lru_cache
from html import escape
from pathlib import Path
from typing import Any, Dict

import build_version_runtime
from core_context import APP_ROOT

BRAND_NAME = "Cepuk"
SEPARATOR = " \u00b7 "

# The chat page has no page name of its own: its title is the brand word alone.
CHAT_PAGE = ""

FAVICON_URL = "/brand/favicon.ico"
MANIFEST_URL = "/manifest.webmanifest"
APPLE_TOUCH_ICON_URL = "/brand/icon_full_180.png"
ICON_SMALL = "/brand/icon_app_32.png"

# The client half of the update banner: it reads this page's version and polls the server. The
# page does not load it as a file — a served page may load only the shared splash module as a
# script file and keeps everything else inline — so the same text is copied into the page.
UPDATE_JS_URL = "/brand/update.js"
UPDATE_JS_PATH = APP_ROOT / "web" / "brand" / "update.js"
_BRAND_SCRIPT_SRC = re.compile(r'src="(/brand/[a-z_]+\.js)"')

BRAND_COLOR = "#04060b"
START_URL = "/"

# The install icons, keyed by the standard fields src/sizes/type/purpose: a browser that cannot
# read the icon list ignores it, and the installed app then keeps its old launcher sign, so the
# dimensions are written the way the specification wants them ("<width>x<height>") next to the
# media type. "any" is shown as it is, so its corners are transparent; "maskable" is cut by the
# phone, so its colour fills the square and the sign stays inside the 80 % safe circle; the
# one-colour white-on-transparent icon_mono is the Android 13+ themed icon ("monochrome").
# Every `sizes` here equals the pixels of that file under web/brand/.
PNG_TYPE = "image/png"
ICON_ANY = {"src": "/brand/icon_clear.png", "sizes": "512x512", "type": PNG_TYPE}
ICON_ANY_192 = {"src": "/brand/icon_clear_192.png", "sizes": "192x192", "type": PNG_TYPE}
ICON_FULL = {"src": "/brand/icon_full.png", "sizes": "512x512", "type": PNG_TYPE}
ICON_FULL_192 = {"src": "/brand/icon_full_192.png", "sizes": "192x192", "type": PNG_TYPE}
ICON_MONO = {"src": "/brand/icon_mono.png", "sizes": "512x512", "type": PNG_TYPE}
MANIFEST_ICONS = (
    {**ICON_ANY_192, "purpose": "any"},
    {**ICON_ANY, "purpose": "any"},
    {**ICON_FULL_192, "purpose": "maskable"},
    {**ICON_FULL, "purpose": "maskable"},
    {**ICON_MONO, "purpose": "monochrome"},
)

MANIFEST_PATH = APP_ROOT / "web" / "manifest.webmanifest"

# The place in a page template where the brand head (title + links) is put by the page owner.
HEAD_PLACEHOLDER = "<!--brand head-->"


def brand_title(page: str) -> str:
    """The tab title of a page: brand word alone for the chat, `Cepuk · <page>` otherwise."""
    name = str(page or "").strip()
    return BRAND_NAME if not name else f"{BRAND_NAME}{SEPARATOR}{name}"


def head_links() -> str:
    """The three links every served page must carry: the favicon, the manifest, apple-touch-icon.

    The two brand images carry the build as a `?v=` suffix: the files themselves are cached for
    a long time (see `routes.brand_routes`), so without the version a phone would keep showing
    the old sign forever — this is what makes the new brand reach the home screen on its own.
    """
    version = build_version_runtime.build_version()
    return (
        f'<link rel="icon" href="{FAVICON_URL}?v={version}">\n'
        f'<link rel="manifest" href="{MANIFEST_URL}">\n'
        f'<link rel="apple-touch-icon" href="{APPLE_TOUCH_ICON_URL}?v={version}">'
    )


@lru_cache(maxsize=1)
def scripts_version() -> str:
    """A short mark of what the brand scripts and the film contain: it changes only with them."""
    digest = hashlib.sha256()
    for path in sorted((APP_ROOT / "web" / "brand").glob("*")):
        if path.suffix in (".js", ".html"):
            digest.update(path.name.encode("utf-8") + path.read_bytes())
    return digest.hexdigest()[:12]


def with_current_scripts(page: str) -> str:
    """The page with that mark in the address of every brand script it loads.

    A browser may still hold a script or the film of an earlier build and never ask for the old
    address again; a changed file therefore gets a new address (`splash.js` hands it to the film).
    """
    return _BRAND_SCRIPT_SRC.sub(lambda m: f'src="{m.group(1)}?v={scripts_version()}"', page)


def version_meta() -> str:
    """The meta a page carries so its client script knows which build it was served with."""
    version = build_version_runtime.build_version()
    return f'<meta name="cepuk-version" content="{version}">'


@lru_cache(maxsize=4)
def _update_js_text_at(path: str) -> str:
    try:
        return Path(path).read_text(encoding="utf-8")
    except OSError:
        return ""


def update_js_text() -> str:
    """The banner script as one text, read from `web/brand/update.js` and remembered per path.

    One text, two consumers: the page inlines it (a served page loads no script file except the
    shared splash module), and GET /brand/update.js serves the same file for a page that wants it
    as a file. A brand file that cannot be read costs the banner, never the page.
    """
    return _update_js_text_at(str(UPDATE_JS_PATH))


def update_script() -> str:
    """The update banner, inline in the page, with the name of the file it comes from."""
    js = update_js_text()
    if not js:
        return ""
    return f"<script>\n/* {UPDATE_JS_URL} */\n{js}\n</script>"


def head(page: str = "") -> str:
    """The head block a page renders: title, brand links, and the update-banner meta + script."""
    return (
        f"<title>{escape(brand_title(page))}</title>\n"
        f"{head_links()}\n"
        f"{version_meta()}\n"
        f"{update_script()}"
    )


def manifest() -> Dict[str, Any]:
    """The install document: app id and scope, name, three-purpose icons, dark colors, start page.

    `id` and `scope` are the root: the installed app is this one page tree, and without them a
    browser treats two installs as different apps, which is another way the sign stays old.
    """
    return {
        "id": START_URL,
        "name": BRAND_NAME,
        "short_name": BRAND_NAME,
        "start_url": START_URL,
        "scope": START_URL,
        "icons": [dict(entry) for entry in MANIFEST_ICONS],
        "background_color": BRAND_COLOR,
        "theme_color": BRAND_COLOR,
    }


def manifest_text() -> str:
    """The manifest as it is written in `web/manifest.webmanifest`."""
    return f"{json.dumps(manifest(), ensure_ascii=False, indent=2)}\n"


def read_manifest() -> Dict[str, Any]:
    """The manifest file as the browser reads it; the file is the answer, not this module."""
    return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
