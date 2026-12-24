#!/usr/bin/env python3
"""The cards of the home page: weather, shopping, notes, the talk and the devices.

Every block is what one owner reports right now: the weather owner, the shopping list, the
robot program, the lab, the notes owner, the lines the chat has, and the blocks that are not
built yet. A block carries only its own failure, said in plain words of the language of the
page, and no card shows more than its own `PREVIEW_LINES` of content — what does not fit is
said to be there. Every block is read in a thread of its own and waits at most `CARD_TIMEOUTS`
of its own key: a source that stays silent longer carries the honest phrase of its silence and
lets the other cards through. The robot program is read at most once every
`ROBOT_CACHE_SECONDS`. The model is not asked here and no episode is written here.
"""

from __future__ import annotations

import re
import threading
import time
from datetime import datetime
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

import chat_honesty_runtime as honesty
import cepuk_report_runtime
import clothing_runtime as clothing
import core_context
import family_runtime as family
import memory_typed_runtime as typed_memory
import mission_runtime as mission
import notes_runtime as notes_owner
import shopping_list_runtime as shopping
import status_page_runtime as lab_owner
import weather_runtime as weather_owner

DEFAULT_PROJECT = "agent_core"
# The cards the core reads itself; a plugin hands its card in through sync_plugin_cards,
# which appends the plugin keys behind these.
_CORE_CARD_KEYS = ("weather", "shopping", "lab", "notes", "chat")
CARD_KEYS: tuple = _CORE_CARD_KEYS


def visible_card_keys() -> tuple:
    """The cards this home has: without a lab there is no lab card, not a card with an error."""
    return tuple(key for key in CARD_KEYS if key != "lab" or mission.lab_is_connected())


BERLIN = ZoneInfo(weather_owner.timezone())

# What one card can show: what is more than this stays behind the card, and the card says it.
PREVIEW_LINES = 5
NOTES_LINES = 3
# What a card may carry in all when a person opens its «Показать все»: the preview plus the rest
# of its own block — no more than this many lines, so one card never grows the page without end.
ALL_LINES = 30

# How long a card may wait for its source: the robot program has the 8 seconds the owner named;
# the other sources answer from files, caches and the weather program and wait for fewer.
DEFAULT_CARD_SECONDS = 5.0
CARD_TIMEOUTS: Dict[str, float] = {key: DEFAULT_CARD_SECONDS for key in CARD_KEYS}
# The weather card waits for the weather program at least as long as that program itself waits
# for the service (`REQUEST_TIMEOUT`) plus its own margin: a service that answers late must not
# turn the wall red while the weather page and the chat show the very same weather.
CARD_TIMEOUTS["weather"] = weather_owner.REQUEST_TIMEOUT + 3

# How long one successful read of the robot program is kept: a page that paints card after card
# asks the program once, not once per card. A block that reports a failure is never kept.
ROBOT_CACHE_SECONDS = 20.0
NO_ANSWERING_CARD = {
    "ru": "Робот не ответил",
    "de": "Der Roboter hat nicht geantwortet",
    "en": "The robot did not answer",
}

# The robot reads kept, by project and language: what was read, when it was read, and the block
# it made. A page of another language reads the program again, in its own words.
_ROBOT_CACHE: Dict[Any, Dict[str, Any]] = {}

# The home cards a plugin handed in: the reader of the block and the phrase of its silence.
# Filled by sync_plugin_cards — the core keeps no reader of a plugin card itself.
_PLUGIN_HANDLERS: Dict[str, Any] = {}
_PLUGIN_SILENT: Dict[str, Any] = {}


def sync_plugin_cards(cards: Dict[str, Dict[str, Any]]) -> None:
    """Attach the home cards the plugins contributed: their keys join the card list, their
    links, names and seconds join the tables of the page, and their handlers answer reads.
    An empty dict leaves only the core cards — a disabled plugin card is simply not asked."""
    global CARD_KEYS
    CARD_KEYS = _CORE_CARD_KEYS + tuple(cards)
    _PLUGIN_HANDLERS.clear()
    _PLUGIN_SILENT.clear()
    for key, entry in (cards or {}).items():
        _PLUGIN_HANDLERS[key] = entry["handler"]
        if entry.get("silent") is not None:
            _PLUGIN_SILENT[key] = entry["silent"]
        if entry.get("link"):
            CARD_LINKS[key] = entry["link"]
        CARD_TIMEOUTS[key] = float(entry["seconds"]) if entry.get("seconds") else DEFAULT_CARD_SECONDS
        for code, name in (entry.get("labels") or {}).items():
            PLACEHOLDER_LABELS.setdefault(str(code), {})[key] = name

# The page a card opens: a page that exists, or the home page for a card that has no page of its own yet.
CARD_LINKS = {
    "weather": "/weather",
    "shopping": "/home",
    "robot": "/places",
    "lab": "/status",
    "notes": "/notes",
    "chat": "/",
    "sell": "/sell/preview",
}

LANGUAGE_NAMES = {
    "ru": {"ru", "russian", "русский", "рус"},
    "de": {"de", "german", "deutsch", "deutscher"},
    "en": {"en", "english", "englisch"},
}

# The name of every card in the language of the page. The names match the wordbook the home page already uses for its cards.
PLACEHOLDER_LABELS = {
    "ru": {"weather": "Погода", "shopping": "Список покупок", "robot": "Робот", "lab": "Лаборатория",
           "notes": "Заметки", "chat": "Чат", "sell": "Продажа"},
    "de": {"weather": "Wetter", "shopping": "Einkaufsliste", "robot": "Roboter", "lab": "Labor",
           "notes": "Notizen", "chat": "Chat", "sell": "Verkauf"},
    "en": {"weather": "Weather", "shopping": "Shopping list", "robot": "Robot", "lab": "Lab",
           "notes": "Notes", "chat": "Chat", "sell": "Sale"},
}

WEATHER_LINES = {
    "ru": {"now": "Сейчас {t} °C", "today": "Сегодня {t} °C", "tomorrow": "Завтра {t} °C"},
    "de": {"now": "Jetzt {t} °C", "today": "Heute {t} °C", "tomorrow": "Morgen {t} °C"},
    "en": {"now": "Now {t} °C", "today": "Today {t} °C", "tomorrow": "Tomorrow {t} °C"},
}

# A running mission reports its piece: the card shows these numbers only when the mission gives them.
PIECE_LINES = {
    "ru": "кусок {part} из {total}",
    "de": "Teil {part} von {total}",
    "en": "piece {part} of {total}",
}

# The two human phrases the lab card is read with: the owner asked for plain words, not counters
# and state codes. The home page takes these words into its own wordbook, so its scripts read the
# same words the card itself puts in its lines.
LAB_WORDS = {
    "ru": {"now_doing": "Сейчас делает", "queued_count": "в очереди {n}"},
    "de": {"now_doing": "Jetzt", "queued_count": "in der Warteschlange: {n}"},
    "en": {"now_doing": "Now doing", "queued_count": "in the queue: {n}"},
}


def _mission_handle(value: Any) -> bool:
    """True for the machine's own handle of a mission: latin words joined by '-' or '_' and
    written as one word, the way a program names itself. A person never names a task that way,
    so such a name never reaches the wall as the name of the work."""
    name = str(value or "").strip()
    if not name or not name.isascii() or " " in name:
        return False
    return "-" in name or "_" in name


def _first_words(value: Any) -> str:
    """The first line of the owner's own words that says something."""
    for line in str(value or "").splitlines():
        if line.strip():
            return line.strip()
    return ""


# A heading of capitals with a colon opens the body of the order the mission was given with, not
# its name: two words of capitals, or one word long enough that no one writes it inside a name.
_GOAL_HEADING_RE = re.compile(r"\s+[A-ZА-ЯЁ][A-ZА-ЯЁ0-9]{3,}(?:\s+[A-ZА-ЯЁ][A-ZА-ЯЁ0-9]+)*\s*:")
# A bracket that names the mission to the machine and not to the person: it carries the mission id
# or the word for it — «(миссия m1117_2257 — сделай её теперь, с этой целью)».
_ID_BRACKET_RE = re.compile(
    r"[(\[][^()\[\]]*?(?:m\d+_\d+|ми?ссия|mission)[^()\[\]]*?[)\]]", re.IGNORECASE)
# The id of a mission is never part of its name, wherever the machine left it.
_MISSION_ID_RE = re.compile(r"\bm\d+_\d+(?:_\d+)?\b")


def _short_name(value: Any) -> str:
    """One short line out of the words a mission is named with: the whole order of the mentor is
    not a name.

    The laboratory wraps the name of a mission into the order it was given: the id in brackets and
    the owner's goal after a heading written in capitals. Both are cut — a heading of capitals with
    a colon starts the body, a bracket that carries an id or the word for «mission» names the
    mission to the machine and not to the person, and an id is never part of a name. What is left
    is the one line the owner reads; nothing is invented and nothing is cut from a plain name.
    """
    line = _first_words(value)
    line = _GOAL_HEADING_RE.split(line, maxsplit=1)[0]
    line = _ID_BRACKET_RE.sub(" ", line)
    line = _MISSION_ID_RE.sub(" ", line)
    return re.sub(r"\s+", " ", line).strip(" \t.,;:-–—")


# The words of a mission that come from the owner, not from the planner: they name the mission in
# the language the owner wrote in, and they are tried in this order.
_OWNER_WORD_FIELDS = ("understanding", "request", "text")


def _human_title(mission_row: Dict[str, Any], lang: str) -> str:
    """The name a person reads for a mission, in the language of the page and in no other.

    A mission carries the owner's own words — the understanding (what the owner wants), the
    request, the text of the order — and the title the planner wrote for the machine. A title
    written in the language of the page is the name of the mission, except a title written in
    English: the planner writes English titles for missions the owner asked in another language,
    and while the understanding of such a mission says something in another language its English
    title is the machine naming the work for the machine, not for the owner. Else the name is the
    first of the owner's words in the language of the page.

    An id and the program's own handle are never names, and neither are words of another
    language: with nothing the page can read the card has no name for the mission and says its
    state word instead. The name is one short line: the order the mission was given with is not
    its name."""
    title = str(mission_row.get("title") or "").strip()
    understanding = _first_words(mission_row.get("understanding"))
    title_is_name = bool(title) and not _mission_handle(title) and honesty.language_of(title) == lang
    if title_is_name and honesty.language_of(title) == "en" and understanding:
        title_is_name = honesty.language_of(understanding) == lang
    if title_is_name:
        return _short_name(title)
    for field in _OWNER_WORD_FIELDS:
        words = _first_words(mission_row.get(field))
        if words and honesty.language_of(words) == lang:
            return _short_name(words)
    return ""

def preferred_language(project: Optional[str] = None, accept_language: Optional[str] = None) -> Optional[str]:
    """The language the person decided for this project: the active preference first, the header
    of this visit only when no preference was stored. None when neither decides it, so the site
    that shows the page can use its own language instead of pretending a language was decided."""
    name = project or DEFAULT_PROJECT
    if core_context.project_db_path(name).is_file():
        for entry in typed_memory.list_preferences(name, status="active"):
            if str(entry.get("preference_key") or "").strip().lower() != "response_language":
                continue
            named = _named_language(entry.get("preference_value"))
            if named:
                return named
    return _language_from_header(accept_language)


def language_for(project: Optional[str] = None, accept_language: Optional[str] = None) -> str:
    """Language of the page: the active preference first, then the header of this visit, then English."""
    return honesty.template_language(preferred_language(project, accept_language) or "en")


def cards(
    project: Optional[str] = None,
    language: Optional[str] = None,
    accept_language: Optional[str] = None,
    now: Any = None,
) -> Dict[str, Any]:
    """Every block plus the time they were read at. Every source is read in a thread of its own
    and gets at most `CARD_TIMEOUTS` of its key: a source that stays silent longer does not hold
    up the other cards, it carries its own honest phrase instead."""
    lang = language or language_for(project, accept_language)
    dt = _to_dt(now)
    pending = {key: _start_read(key, project, lang, dt) for key in visible_card_keys()}
    result: Dict[str, Any] = {}
    for key, entry in pending.items():
        result[key] = _finish_read(entry)
    result["generatedAt"] = dt.astimezone(BERLIN).isoformat()
    return result


def card(
    key: str,
    project: Optional[str] = None,
    language: Optional[str] = None,
    now: Any = None,
    timeout: Optional[float] = None,
) -> Optional[Dict[str, Any]]:
    """The block of one card, with the time it was read at; None when no such card is named.
    `timeout` gives this one read another number of seconds than the cap of its own card."""
    if key not in visible_card_keys():
        return None
    lang = language or language_for(project, None)
    dt = _to_dt(now)
    block = _finish_read(_start_read(key, project, lang, dt, timeout))
    block["generatedAt"] = dt.astimezone(BERLIN).isoformat()
    return block


def now() -> datetime:
    """The moment the page asks for the cards: the time a card says it was read at, in Berlin."""
    return _to_dt(None)


def _start_read(key: str, project: Optional[str], language: str, dt: datetime,
                timeout: Optional[float] = None) -> Dict[str, Any]:
    """Begin reading one block in a thread of its own. A read nobody finishes waiting for dies
    with the process: it never holds up the cards that answer."""
    seconds = CARD_TIMEOUTS.get(key, DEFAULT_CARD_SECONDS) if timeout is None else float(timeout)
    box: Dict[str, Any] = {}
    done = threading.Event()

    def worker() -> None:
        try:
            box["value"] = _read_block(key, project, language, dt)
        except BaseException as exc:  # noqa: BLE001 - reported by the thread that waits for it
            box["error"] = exc
        done.set()

    threading.Thread(target=worker, name=f"home-card-{key}", daemon=True).start()
    return {"key": key, "language": language, "done": done, "box": box, "seconds": seconds}


def _finish_read(entry: Dict[str, Any]) -> Dict[str, Any]:
    """The block of a read begun by `_start_read`, or its own honest phrase when the read is
    still not home after the seconds this card was given."""
    if not entry["done"].wait(entry["seconds"]):
        return _silent_block(entry["key"], entry["language"])
    if "error" in entry["box"]:
        raise entry["box"]["error"]
    return entry["box"]["value"]


def _read_block(key: str, project: Optional[str], language: str, dt: datetime) -> Dict[str, Any]:
    if key in _PLUGIN_HANDLERS:
        return _PLUGIN_HANDLERS[key](project, language)
    if key == "weather":
        return weather_card(project, language, dt)
    if key == "shopping":
        return shopping_card(project, language)
    if key == "lab":
        return lab_card(project, language, dt)
    if key == "notes":
        return notes_card(project, language)
    return chat_card(project, language)


def _silent_block(key: str, language: str) -> Dict[str, Any]:
    """The block of a source that stayed silent past the seconds its own card was given: the
    frame, the fields of a read block, and the plain phrase of the silence in the page language."""
    block = card_frame(key, language)
    block["ok"] = False
    silent = _PLUGIN_SILENT.get(key)
    if silent is not None:
        block.update(silent(language))
    else:
        block["error"] = _plain_failure(language, None, key)
    return block


def card_frame(key: str, language: str) -> Dict[str, Any]:
    """The part every card carries: its accent, the page it opens, its name in the page language."""
    book = PLACEHOLDER_LABELS[honesty.template_language(language)]
    return {"ok": True, "error": "", "label": book[key], "accent": key, "link": CARD_LINKS[key]}


def weather_card(project: Optional[str], language: str, dt: datetime) -> Dict[str, Any]:
    """Now, today, tomorrow and what each person of the family should wear."""
    block: Dict[str, Any] = card_frame("weather", language)
    block.update({"now": "", "today": "", "tomorrow": "", "people": []})
    forecast = weather_owner.forecast(project=project or DEFAULT_PROJECT)
    if not forecast.get("ok"):
        block["ok"] = False
        if forecast.get("error") == weather_owner.CITY_NOT_SET:
            block["ask"] = True
            block["error"] = weather_owner.city_ask(honesty.template_language(language))
            return block
        block["error"] = clothing.failure_answer(forecast.get("error"), dt, language, source="weather")
        return block

    lines = WEATHER_LINES[honesty.template_language(language)]
    block["ok"] = True
    block["now"] = _weather_line(forecast.get("now"), "temperature_2m", lines["now"])
    days = [d for d in (forecast.get("days") or []) if isinstance(d, dict)]
    block["today"] = _weather_line(days[0] if days else None, "temperature_2m_max", lines["today"])
    block["tomorrow"] = _weather_line(days[1] if len(days) > 1 else None, "temperature_2m_max", lines["tomorrow"])

    members = family.members(project or DEFAULT_PROJECT)
    hour = _advice_hour(forecast)
    kinds = {key: family.person_kind(entry, dt.date()) for key, entry in members.items()}
    advice = clothing.advise(forecast, hour, hour, sorted(set(kinds.values())), language, BERLIN,
                             hour.date()) if hour else {}
    season_items = list(clothing.season_advice(dt, language)["items"]) if hour is None else []
    wordbook = clothing.words(language)
    bullet = str(wordbook["labels"].get("bullet") or "-")
    for key, kind in kinds.items():
        person = (advice.get("per_person") or {}).get(kind) or {}
        items = [str(item) for item in (person.get("layers") or []) if item]
        if not items:
            items = list(season_items)
            if kind == "baby":
                items.append(wordbook["baby_extra"])
        short = ", ".join(items)
        name = family.display_name(project or DEFAULT_PROJECT, key, language)
        full = f"{bullet} {name}: {short}."
        note = str(person.get("note") or "").strip()
        if note and note not in items:
            full = f"{full} {note}".strip()
        block["people"].append({"name": name, "short": short, "full": full})
    return block


def shopping_card(project: Optional[str], language: str) -> Dict[str, Any]:
    """The list as the shopping owner keeps it: at most `PREVIEW_LINES` of it, and the real count."""
    block: Dict[str, Any] = card_frame("shopping", language)
    block["items"] = []
    block["total"] = 0
    block["more"] = False
    block["rest"] = []
    try:
        entries = shopping.list_items(project or DEFAULT_PROJECT)
    except Exception as exc:  # noqa: BLE001 - the phrase stays inside this block only
        block["error"] = _plain_failure(language, exc, "shopping")
        return block
    block["ok"] = True
    block["total"] = len(entries)
    shown = entries[:PREVIEW_LINES]
    block["items"] = [
        {"item": str(entry.get("item") or ""), "added_by": str(entry.get("added_by") or "")}
        for entry in shown
    ]
    block["more"] = len(entries) > len(shown)
    # The lines the card opens for itself when the person asks for all: the words of this card,
    # the item and who added it, capped together with the preview at ALL_LINES.
    block["rest"] = [
        (f"{entry.get('item') or ''} ({entry.get('added_by')})"
         if entry.get("added_by") else str(entry.get("item") or ""))
        for entry in entries[PREVIEW_LINES:ALL_LINES]
    ]
    return block


def robot_cache_clear() -> None:
    """Forget the robot reads kept: used when the program behind a project changes."""
    _ROBOT_CACHE.clear()


def robot_cache_get(name: str, lang: str) -> Optional[Dict[str, Any]]:
    """The robot block kept for this project and language, while it is fresh; None when
    there is none. What was read stands for one language only: the block carries words, and
    a page of another language must read the program again in its own words."""
    cached = _ROBOT_CACHE.get((name, lang))
    if cached is not None and time.monotonic() - cached["read_at"] < ROBOT_CACHE_SECONDS:
        return dict(cached["block"])
    return None


def robot_cache_put(name: str, lang: str, block: Dict[str, Any], read_at: Optional[float] = None) -> None:
    """Keep a successful read of the robot program. `read_at` is the moment the read was
    begun (a monotonic clock): the keeping is measured from the begin of that read, so a
    slow read is not thrown away the moment after it finished."""
    moment = time.monotonic() if read_at is None else read_at
    _ROBOT_CACHE[(name, lang)] = {"read_at": moment, "block": dict(block)}


def robot_card(project: Optional[str], language: str) -> Dict[str, Any]:
    """What the robot plugin reports about the robot as it stands.

    The reading belongs to the robot plugin; this is its door for tests and the API. A
    robot plugin that is not attached answers with the honest phrase of its silence.
    """
    handler = _PLUGIN_HANDLERS.get("robot")
    if handler is not None:
        return handler(project, language)
    block = card_frame("robot", language)
    block.update({"state": "", "battery": None, "room": "", "problems": [], "line": ""})
    block["ok"] = False
    block["error"] = NO_ANSWERING_CARD[honesty.template_language(language)]
    return block


def lab_card(project: Optional[str], language: str, dt: datetime) -> Dict[str, Any]:
    """The lab as the lab owners group it: human titles, the time in Berlin, at most `PREVIEW_LINES` lines."""
    lang = honesty.template_language(language)
    block: Dict[str, Any] = card_frame("lab", language)
    block.update({"running": 0, "queued": 0, "needs_input": 0, "failed": 0, "done": 0, "done_today": 0,
                  "lines": [], "more": False, "rest": []})
    doc = lab_owner.cached_mission_status()
    if not doc.get("ok"):
        # The status owner keeps its own Russian words; a page in another language gets the phrase
        # of that language, so a card never mixes two languages.
        block["ok"] = False
        book = honesty.FAILURE_TEMPLATES[lang]
        prefix = mission.STATUS_FAILURE_PREFIX if lang == "ru" else book["sources"]["general"]
        block["error"] = mission.plain_failure_reply(prefix, doc.get("error"), lang)
        return block

    block["ok"] = True
    groups = lab_owner.status_groups(doc)
    piece = PIECE_LINES[lang]
    words = LAB_WORDS[lang]
    lines: List[str] = []
    running_rows = groups.get("running") or []
    queued_rows = groups.get("queued") or []
    # The plain words the owner asked for: what is being done now, and how many wait — not a
    # wall of counters. A queued mission is counted, and its title is named when the card shows it.
    current = _human_title(running_rows[0], lang) if running_rows else ""
    if current:
        lines.append(f"{words['now_doing']}: {current}")
    elif running_rows:
        # A running mission with no human name still says what the lab is doing: its own state word.
        state = str(running_rows[0].get("status_ru") or running_rows[0].get("status") or "").strip()
        if state:
            lines.append(f"{words['now_doing']}: {state}")
    if queued_rows:
        lines.append(words["queued_count"].format(n=len(queued_rows)))
    for group in lab_owner.GROUP_ORDER:
        block[group] = len(groups[group])
        for mission_row in groups[group]:
            label = str(mission_row.get("status_ru") or mission_row.get("status") or "")
            # The name of a mission is the human title the mission reports; an id is not a name.
            title = _human_title(mission_row, lang)
            time_part = lab_owner._home_time(mission_row.get("updatedAt"))
            line = f"{time_part} {title} — {label}".strip() if title else f"{time_part} — {label}".strip()
            part, total = mission_row.get("part"), mission_row.get("total")
            if part is not None and total:
                line = f"{line} ({piece.format(part=part, total=total)})"
            lines.append(line)
            if group == "done" and _same_day(mission_row.get("updatedAt"), dt):
                block["done_today"] += 1
    block["current"] = current
    block["queued"] = len(queued_rows)
    # The last thing that happened, in the words of the report owner: one line, not two.
    report_line = cepuk_report_runtime.card_line(project, language)
    all_lines = lines + ([report_line] if report_line else [])
    block["lines"] = all_lines[:PREVIEW_LINES]
    # The rest the card opens for itself, in the same lines: capped together with the preview at ALL_LINES.
    block["rest"] = all_lines[PREVIEW_LINES:ALL_LINES]
    block["more"] = len(all_lines) > len(block["lines"])
    return block


def notes_card(project: Optional[str], language: str) -> Dict[str, Any]:
    """The notes as the notes owner keeps them, newest first, at most `NOTES_LINES` of them."""
    block: Dict[str, Any] = card_frame("notes", language)
    block["notes"] = []
    block["more"] = False
    block["rest"] = []
    try:
        entries = notes_owner.list_notes(project or DEFAULT_PROJECT)
    except Exception as exc:  # noqa: BLE001 - the phrase stays inside this block only
        block["error"] = _plain_failure(language, exc, "notes")
        return block

    block["ok"] = True
    ordered = sorted(entries, key=_note_recency, reverse=True)
    newest = ordered[:NOTES_LINES]
    block["notes"] = [
        {"title": str(entry.get("title") or ""), "text": str(entry.get("text") or "")}
        for entry in newest
    ]
    # The titles the card opens for itself, newest first after the three it already shows.
    block["rest"] = [str(entry.get("title") or "") for entry in ordered[NOTES_LINES:ALL_LINES]]
    block["more"] = len(entries) > len(newest)
    return block


def _note_recency(entry: Dict[str, Any]):
    """What makes a note the newer one: the date the note says it was written, and its number
    when no date is given. The parts are kept apart so a number and a word are not compared."""
    ident = str(entry.get("id") or "")
    if ident.isdigit():
        return (str(entry.get("created_at") or ""), 0, int(ident))
    return (str(entry.get("created_at") or ""), 1, ident)


def chat_card(project: Optional[str], language: str) -> Dict[str, Any]:
    """The lines the chat has for this project, as its owner reads them. Reading the card marks
    nothing read: only the chat page marks a line read when a person reads it there."""
    block: Dict[str, Any] = card_frame("chat", language)
    block["lines"] = []
    block["count"] = 0
    block["more"] = False
    block["rest"] = []
    name = project or DEFAULT_PROJECT
    try:
        # The card shows the newest lines the chat has, read or not: an older unread line must
        # not push the newest stored line off the card.
        messages = cepuk_report_runtime.incoming_messages(name, language)
    except Exception as exc:  # noqa: BLE001 - the phrase stays inside this block only
        block["error"] = _plain_failure(language, exc, "chat")
        return block

    block["ok"] = True
    newest = messages[-PREVIEW_LINES:]
    block["lines"] = [str(message.get("text") or "") for message in newest]
    # The lines before the preview, oldest first, so opening the card continues the shown lines;
    # together with the preview the card carries at most ALL_LINES of them.
    block["rest"] = [str(message.get("text") or "") for message in messages[-ALL_LINES:-PREVIEW_LINES]]
    block["count"] = len(messages)
    block["more"] = block["count"] > len(block["lines"])
    return block


def _language_from_header(accept_language: Optional[str]) -> Optional[str]:
    """The best tag of the header that names one of the page languages."""
    best: Optional[str] = None
    best_quality = -1.0
    for part in str(accept_language or "").split(","):
        tag, _, quality = part.partition(";")
        tag = tag.strip().lower()
        if not tag:
            continue
        value = 1.0
        if quality:
            try:
                value = float(quality.split("=")[-1])
            except ValueError:
                value = 0.0
        base = tag.split("-")[0]
        if base in LANGUAGE_NAMES and value > best_quality:
            best, best_quality = base, value
    return best


def _named_language(value: Any) -> Optional[str]:
    raw = str(value or "").strip().lower()
    for code, names in LANGUAGE_NAMES.items():
        if raw in names:
            return code
    return honesty.language_of(str(value or "")) or None


def _to_dt(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=BERLIN)
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(float(value), BERLIN)
    return clothing.to_dt(value, BERLIN) or datetime.now(BERLIN)


def _same_day(value: Any, dt: datetime) -> bool:
    """The day a mission row names, read in the time of the page, against the day of the card."""
    other = clothing.to_dt(value, BERLIN)
    if other is None:
        return False
    return other.astimezone(BERLIN).date() == dt.astimezone(BERLIN).date()


def _advice_hour(forecast: Dict[str, Any]) -> Optional[datetime]:
    """The hour the card can read for a person: the hour the card shows as `now`, else the first
    hour of the forecast whose time is real. None when the forecast has no hour to read."""
    for hour in [forecast.get("now")] + list(forecast.get("hours") or []):
        if isinstance(hour, dict):
            parsed = clothing.to_dt(hour.get("time"), BERLIN)
            if parsed is not None:
                return parsed
    return None


def _weather_line(source: Any, field: str, template: str) -> str:
    if not isinstance(source, dict):
        return ""
    value = source.get(field)
    return template.format(t=str(value)) if value is not None else ""


def _plain_failure(language: str, error: Any, source: str) -> str:
    text = " ".join(str(error or "").split())
    return honesty.public_failure_phrase(language, honesty.source_of(text, language) or source)


def join_background_threads(timeout: float = 2.0) -> None:
    """Wait for this module's own still-running background threads; safe when there are none.

    Every thread this module starts has its target callable defined in this module, so a thread
    is joined exactly when its target comes from here. A finished thread or one started
    elsewhere is skipped, never joined, so an empty or already-drained state never raises. Threads
    a joined thread spawns are waited for too, until none of this module's threads are left or
    the timeout passes.
    """
    deadline = time.perf_counter() + max(0.0, float(timeout))
    while True:
        me = threading.current_thread()
        live = [t for t in threading.enumerate()
                if t is not me and t.is_alive()
                and getattr(getattr(t, "_target", None), "__module__", None) == __name__]
        if not live:
            return
        remaining = deadline - time.perf_counter()
        if remaining <= 0.0:
            return
        for t in live:
            t.join(timeout=remaining)


# The plugins hand their cards to this module through the plugin runtime; importing it
# here attaches the project's plugins once, before the first home page reads CARD_KEYS.
import plugin_runtime  # noqa: E402,F401  must run after every definition above
