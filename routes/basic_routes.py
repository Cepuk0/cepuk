#!/usr/bin/env python3
"""The chat page, the settings behind the gear, the health check and the version."""

import sqlite3
from typing import Optional

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse

import brand_identity_runtime
import build_version_runtime
import cepuk_report_runtime
import foundation_runtime
import home_page_runtime
import infra.db as dbi

# Read the new chat page content
with open("web/chat.html", encoding="utf-8") as f:
    NEW_CHAT_HTML = brand_identity_runtime.with_current_scripts(f.read())

# Where the chat page keeps the messages it was opened with: what the lab reported to the owner.
CHAT_MESSAGES_PLACEHOLDER = "<!-- Messages will be displayed here -->"

# Where the chat page takes its tab title and its brand links from: the brand identity owner.
BRAND_HEAD_PLACEHOLDER = brand_identity_runtime.HEAD_PLACEHOLDER

# Where the chat page shows the house of the center, the strip of the five cards with its data area,
# and the script that fills that data area from GET /home/api.
SECTIONS_PLACEHOLDER = "<!--sections-->"
SECTIONS_CSS_PLACEHOLDER = "/*sections css*/"
CARD_STRIP_PLACEHOLDER = "<!--card strip-->"
CARD_STRIP_SCRIPT_PLACEHOLDER = "<!--card strip script-->"

# Where the settings gear shows when we last deployed and what came in with it: the version block
# of the build_version_runtime owner, read at request time so the page never carries a stale version.
VERSION_BLOCK_PLACEHOLDER = "<!--version block-->"

router = APIRouter()

# How many of the person's own recent lines a freshly opened window shows. Not the whole history,
# only what a person returning after an absence is meant to catch up on.
RESUME_WINDOW = 3


@router.get("/healthz")
def healthz():
    return {"ok": True, "start_id": _start_id()}


@router.get("/version")
def version() -> JSONResponse:
    # The version an open page compares itself against: it must never come from a cache, or the
    # page would keep believing it is current and never offer the update.
    return JSONResponse(
        {"version": build_version_runtime.build_version()},
        headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"},
    )


@router.get("/chat/resume")
def chat_resume(
    project: Optional[str] = None,
    user: Optional[str] = None,
    after: Optional[str] = None,
) -> JSONResponse:
    """What the person is meant to catch up on when they open the window again.

    The window is the person's own conversation turns — ``user`` and ``assistant`` alike — never
    longer than the short window, oldest first. ``arrived`` are the ``assistant`` lines newer than
    the pointer this device sends (``after``): those are what was written while the window was
    closed, and they carry the note. When they fill the window they are shown alone; when there are
    fewer, the newest of the person's earlier lines fill the tail and carry no note. The server keeps
    no device state, so a device that is not seen again costs nothing, and another device of the same
    person reads the same lines as new because it carries its own pointer. ``files`` are the cards
    under an answer, as they stood there when it came.
    """
    import made_files_runtime
    import memory_runtime

    name = foundation_runtime._p(project)
    # The same normalization the writer used, so the filter matches the stored user_id.
    uid = foundation_runtime._uid(user)
    try:
        pointer = int(after)
    except (TypeError, ValueError):
        pointer = 0
    window_limit = max(int(RESUME_WINDOW), 1)
    arrived = []
    earlier = []
    conn = dbi.db_conn(name)
    try:
        # A wider candidate set, then the service lines are dropped and the short window is kept, so
        # internal turn records never stand in the place of the words a person came back to read.
        rows = conn.execute(
            "SELECT id, ts, role, content FROM episodes"
            " WHERE role IN ('assistant', 'user') AND user_id = ?"
            " ORDER BY id DESC LIMIT ?",
            (uid, window_limit * 20),
        ).fetchall()
        for row in rows:
            if len(arrived) >= window_limit:
                # The tail is already full of arrived lines: nothing older belongs to the window.
                break
            content = str(row["content"])
            if memory_runtime.is_service_episode(content):
                continue
            entry = {
                "id": int(row["id"]),
                "role": str(row["role"]),
                "text": content,
                "time": int(row["ts"]),
            }
            if entry["role"] == "assistant" and entry["id"] > pointer:
                entry["unread"] = True
                arrived.append(entry)
                continue
            entry["unread"] = False
            if len(earlier) < window_limit:
                earlier.append(entry)
    except sqlite3.OperationalError:
        arrived, earlier = [], []
    finally:
        conn.close()
    # Only what the window still has room for, and the whole thing in the order it happened.
    fill = earlier[: max(window_limit - len(arrived), 0)]
    messages = sorted(arrived + fill, key=lambda message: message["id"])
    asked = ""
    for message in messages:
        if message["role"] == "user":
            asked = message["text"]
        elif files := made_files_runtime.said_before(name, message["text"], asked):
            message["files"] = files  # the buttons under an answer are there again
    return JSONResponse(
        {"messages": messages},
        headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"},
    )


@router.get("/chat/unasked")
def chat_unasked(project: Optional[str] = None, user: Optional[str] = None, after: int = 0) -> JSONResponse:
    """What Cepuk wrote by himself after this line, for a chat that is already open."""
    import memory_runtime

    conn = dbi.db_conn(foundation_runtime._p(project))
    try:
        rows = conn.execute(
            "SELECT id, role, content AS text, ts AS time FROM episodes"
            " WHERE role = 'assistant' AND meta_text = ? AND user_id = ? AND id > ?"
            " ORDER BY id DESC LIMIT ?",
            (memory_runtime.UNASKED, foundation_runtime._uid(user), after, RESUME_WINDOW),
        ).fetchall()
    finally:
        conn.close()
    return JSONResponse({"messages": [dict(row) for row in reversed(rows)]},
                        headers={"Cache-Control": "no-store"})


@router.get("/", response_class=HTMLResponse)
def home(request: Request = None, project: Optional[str] = None) -> HTMLResponse:
    name = foundation_runtime._p(project)
    # The messages are read in the language the owner chose for the chat; the browser header does
    # not decide the language of a message.
    page = NEW_CHAT_HTML.replace(
        BRAND_HEAD_PLACEHOLDER,
        brand_identity_runtime.head(brand_identity_runtime.CHAT_PAGE),
    ).replace(
        CHAT_MESSAGES_PLACEHOLDER,
        CHAT_MESSAGES_PLACEHOLDER + cepuk_report_runtime.chat_messages_block(
            name, cepuk_report_runtime.message_language(name)
        ),
    )
    # The bar of the sections, the strip and its data come from the pages of the center: the words are the words of
    # the household or of this visit, the names and the targets of the cards are those of
    # home_cards_runtime.
    lang = home_page_runtime.page_language(
        name,
        getattr(request, "headers", {}).get("accept-language"),
        getattr(request, "query_params", {}).get("lang"),
        getattr(request, "cookies", {}).get(home_page_runtime.LANGUAGE_COOKIE),
    )
    page = page.replace('<html lang="ru">', '<html lang="%s">' % lang, 1)
    page = page.replace(SECTIONS_CSS_PLACEHOLDER, home_page_runtime.NAV_CSS).replace(
        SECTIONS_PLACEHOLDER, home_page_runtime.nav_html(lang, "chat")).replace(
        CARD_STRIP_PLACEHOLDER, home_page_runtime.card_strip_html(lang)
    ).replace(CARD_STRIP_SCRIPT_PLACEHOLDER, home_page_runtime.card_strip_script(lang)    ).replace(
        # The block of the version is the bottom of the settings gear and the one boundary of that
        # menu where the server adds its data: the state of the Mesh choice and of the trust mode
        # travel through it to the script of the page, which shows the card and the rows of the gear
        # in the owner's language.
        VERSION_BLOCK_PLACEHOLDER,
        build_version_runtime.settings_version_block(language=lang)
        + _mesh_state_html(name, lang)
        + _trust_state_html(name, lang)
        + _lab_question_state_html(name, lang)
        + _voice_state_html()
        + _game_state_html(),
    )
    return HTMLResponse(
        page,
        headers={
            "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
            "Pragma": "no-cache",
            "Expires": "0",
        },
    )


# The Mesh choice card of the chat and its row in the settings gear are static markup of the page:
# the words of the interface are the page's own, taken from its translation dictionary like every
# other setting label. Only the state belongs to the server: the owner's choice and the question of
# the card are the mesh_policy_runtime's, and the page route hands them to the script of the chat as
# hidden #mesh-state, so the card shows while the choice is unset and the gear repeats it. This
# helper lives below the page handlers, but the handlers only call it at request time.
def _mesh_state_html(project: str, language: str = "ru") -> str:
    """The current Mesh choice and the question of the card, for the script of the chat page.

    `language` is the page's language: the card's question is an interface label and reads itself
    in the language the page answers in, exactly like the other words the server adds here.
    """
    import html as html_lib

    import mesh_policy_runtime as mp

    return (
        '<div id="mesh-state" hidden data-choice="%s" data-question="%s"></div>'
        % (
            html_lib.escape(mp.mesh_choice(project), quote=True),
            html_lib.escape(mp.choice_question(language=language), quote=True),
        )
    )


# The trust-mode row of the settings gear and its choice card are static markup of the page, with
# their words taken from the page's own translation dictionary like the Mesh card. Only the state
# belongs to the server: the owner's trust mode and the question of the card are the trust_mode_runtime's,
# handed to the script of the chat as hidden #trust-state so the gear shows the current mode and the
# card explains each one in the language the page answers in.
def _trust_state_html(project: str, language: str = "ru") -> str:
    """The current trust mode and the question of the card, for the script of the chat page."""
    import html as html_lib
    import re

    import trust_mode_runtime as tm

    question = re.sub(r"\s+", " ", str(tm.question_text(language) or "")).strip()
    return (
        '<div id="trust-state" hidden data-mode="%s" data-question="%s"></div>'
        % (
            html_lib.escape(tm.trust_mode(project), quote=True),
            html_lib.escape(question, quote=True),
        )
    )


# The lab-question card is the same pinned frame as the Mesh card: the words of the card are the
# lab's own, taken from lab_question_runtime's FRAMES in the language the page answers in, while the
# interface of the buttons and of the send field is the page's own dictionary. Only the state belongs
# to the server: the question awaiting the owner (mission, question, its ask and its button labels)
# travels to the script of the chat as hidden #lab-question-state, so the card shows while a mission
# waits and the send posts back to this same page route.
def _lab_question_state_html(project: str, language: str = "ru") -> str:
    """The question a lab mission awaits from the owner, for the script of the chat page."""
    import html as html_lib
    import json as json_lib

    import lab_question_runtime

    row = lab_question_runtime.pending_question(project)
    if not row:
        return ""
    frame = lab_question_runtime.FRAMES.get(language) or lab_question_runtime.FRAMES["ru"]
    ask = frame["ask"].format(mission=row["mission"], question=row["question"])
    options = json_lib.dumps(list(row.get("options") or []), ensure_ascii=False)
    return (
        '<div id="lab-question-state" hidden data-mission="%s" data-question="%s" data-ask="%s"'
        ' data-options="%s"></div>'
        % (
            html_lib.escape(str(row["mission_id"]), quote=True),
            html_lib.escape(str(row["question"]), quote=True),
            html_lib.escape(ask, quote=True),
            html_lib.escape(options, quote=True),
        )
    )


def _voice_state_html() -> str:
    """Whether the services for hearing and speaking are set up: without them the page shows no
    voice buttons, because every press would end in an error."""
    import os

    ready = ["on" if os.environ.get(name, "").strip() else "off"
             for name in ("AGENT_CORE_STT_URL", "AGENT_CORE_TTS_URL")]
    return '<div id="voice-state" hidden data-hear="%s" data-speak="%s"></div>' % tuple(ready)


@router.post("/")
async def home_mesh_choice(request: Request, project: Optional[str] = None) -> JSONResponse:
    """The chat page saves the owner's Mesh choice and trust mode here — its own page route.

    The card's buttons POST the choice back to `/`; it is written through the owning runtime
    and read back on the next page load, so the page and the internal logic stay in step. The
    Mesh choice arrives as ``mesh_choice``, the trust mode as ``trust_mode``; an unknown value
    of either is refused with 400 and leaves the stored value untouched.
    """
    from urllib.parse import parse_qs

    import mesh_policy_runtime as mp
    import trust_mode_runtime as tm

    raw = (await request.body()).decode("utf-8", "replace")
    parsed = parse_qs(raw)
    name = foundation_runtime._p(project)
    if "trust_mode" in parsed:
        mode = (parsed.get("trust_mode") or [""])[0]
        try:
            tm.set_trust_mode(name, mode)
        except ValueError:
            return JSONResponse(status_code=400, content={"ok": False, "mode": mode})
        return JSONResponse({"ok": True, "mode": mode})
    if "game_mode" in parsed:
        import game_mode_runtime as gm
        from starlette.concurrency import run_in_threadpool

        asked = (parsed.get("game_mode") or [""])[0]
        if asked not in ("on", "off"):
            return JSONResponse(status_code=400, content={"ok": False, "game_mode": asked})
        # Freeing the card waits for the model server, so it runs off the event loop.
        return JSONResponse(await run_in_threadpool(gm.enter if asked == "on" else gm.leave))
    if "lab_mission_id" in parsed:
        import lab_question_runtime

        mission_id = (parsed.get("lab_mission_id") or [""])[0]
        answer = (parsed.get("lab_answer") or [""])[0]
        result = lab_question_runtime.answer_from_chat(name, mission_id, answer)
        return JSONResponse({"ok": bool(result.get("ok")), "reply": str(result.get("reply") or "")})
    field = (parsed.get("mesh_choice") or [""])[0]
    try:
        mp.set_mesh_choice(name, field)
    except ValueError:
        return JSONResponse(status_code=400, content={"ok": False, "choice": field})
    return JSONResponse({"ok": True, "choice": field})


@router.get("/v1/uninstall/info")
def uninstall_info(lang: Optional[str] = None) -> JSONResponse:
    """What the settings show for removing Cepuk: the two ways and the command to start.

    Nothing is removed from the browser, a server cannot delete itself.
    """
    import cepuk_settings_runtime
    import uninstall_runtime

    # An absent or unknown ?lang= falls back to the configured language of the installation.
    language = lang if lang in uninstall_runtime.LANGUAGES else cepuk_settings_runtime.language()
    return JSONResponse(
        {
            "language": language,
            "variants": uninstall_runtime.variant_labels(language),
            "command": uninstall_runtime.uninstall_command(),
        },
        headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"},
    )


def _start_id() -> str:
    """The id the installer gave to this very start, so it can tell our server from any other
    program answering on the port. Empty for every ordinary start."""
    import os

    return os.environ.get("CEPUK_START_ID", "")


def _game_state_html() -> str:
    """Whether the game button belongs on this machine and whether the pause is on, for the page."""
    import game_mode_runtime as gm

    if not gm.available():
        return ""
    return '<div id="game-state" hidden data-on="%s"></div>' % ("1" if gm.is_on() else "")


def register_basic_routes(app_obj):
    app_obj.include_router(router)
