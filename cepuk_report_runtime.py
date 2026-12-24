#!/usr/bin/env python3
"""
What the Cepuk tells the owner: one line for each thing that happened in the lab.

`cepuk_events` is owned here. One row per happened thing, the key is the event itself
(kind + mission id), so the same event read twice adds nothing. The human line is made once, at
the moment the event is written, in the language the owner decided, and it is stored in the row:
reading the report reads the stored line and never asks the model. The words the model gives for a
kind of happened thing are asked once and remembered, and they may not drop what the event
recorded. The machine text of an event never reaches the person: the honesty owner replaces it.
"""

from __future__ import annotations

import html as html_lib
import re
import threading
import time
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

import cepuk_settings_runtime
import chat_honesty_runtime as honesty
import core_context
import foundation_runtime
import infra.db as dbi
import weather_runtime
from infra.tool_runtime import ollama_chat
from main_parsing_runtime import parse_model_json

TABLE = "cepuk_events"
# The command that rolls accepted work out. The core knows none: a home that has one names it here
# (its private plugin does), and then the line of finished work carries it.
DEPLOY_PATH = ""
HAPPENED_KINDS = ("done", "failed", "needs_mentor", "plan_failed", "merge_failed", "question", "idle",
                 "check_green", "check_red")
BERLIN = ZoneInfo(weather_runtime.timezone())
NUM_PREDICT = 120

# The report answers the owner in about a second, so the model gets a shorter deadline than that
# wait, and the plain line of the frame stands when the model is slow or not there.
MODEL_ANSWER_SECONDS = 12.0
TEXT_COLUMN = "text"
READ_COLUMN = "read_at"
STATE_COLUMN = "state"
RESOLVED_AT_COLUMN = "resolved_at"
RESOLVED_BY_COLUMN = "resolved_by"
REPLACED_COLUMN = "replaced"
STATE_OPEN = "open"
STATE_RESOLVED = "resolved"
REPLACED_BY = "replaced"
SHOW_LIMIT = 5

# The kinds that call for the owner's attention, owned here: an alert of a kind lives until it is
# resolved (the mission moved on) or replaced (a newer alert stands in its place). `STUCK_KINDS` of
# the watch is its own, shorter list: the watch only asks the mentor about those.
ALERT_KINDS = ("failed", "plan_failed", "merge_failed", "needs_mentor", "question")

# A word that names a file or a directory instead of a thing a person would say out loud.
PATH_LIKE = re.compile(r"[/\\]|\.(?:py|json|md|yaml|lock|sqlite)$", re.IGNORECASE)
_TRAILING_PUNCT = ":;,.-–—…"

# The words the model gave for a kind of happened thing, remembered for the project that asked:
# the words belong to the language this project chose, so another project is asked in its own.
WORD_CACHE: Dict[Tuple[str, str, str], Dict[str, str]] = {}

# What the machine wrote about an event is never shown to a person.
MACHINE_MARKERS = re.compile(r"(?:\bERROR\b|exit code|traceback|stderr)", re.IGNORECASE)

WORD_PROTOCOL = (
    "You tell the owner of the lab what happened, in plain human words, in {lang} language. "
    'Answer with ONE JSON object only: {{"title": string, "what": string, "why": string}}. '
    "Use the words a person would say out loud: no error text, no machine paths, no tool names, "
    "no code words. Keep each field short."
)

# The frame is the fixed part of the line, the content is the words of the model.
IDLE_PHRASE = "Лаборатория свободна. Что дальше?"

FRAMES = {
    "ru": {
        "done": "Готово: {title}. Можно выкатывать{path}",
        "accepted": "Принято лабораторией: {title}. Наставник проверяет на копии перед выкаткой",
        "failed": "Застряло: {what}. Наставнику уже рассказали, он разбирается — тебе ничего не нужно делать.",
        "failed_why": "Застряло: {what} (причина: {why}). "
                      "Наставнику уже рассказали, он разбирается — тебе ничего не нужно делать.",
        "question": "Спрошу у хозяина: {what}?",
        "idle": IDLE_PHRASE,
    },
    "de": {
        "done": "Fertig: {title}. Kann ausgerollt werden{path}",
        "accepted": "Angenommen in der Werkstatt: {title}. Der Mentor prüft auf der Kopie vor dem Ausrollen",
        "failed": "Steckt fest: {what}. Der Mentor ist informiert und kümmert sich — du musst nichts tun.",
        "failed_why": "Steckt fest: {what} (Grund: {why}). "
                      "Der Mentor ist informiert und kümmert sich — du musst nichts tun.",
        "question": "Ich frage den Besitzer: {what}?",
        "idle": "Die Werkstatt ist frei. Was weiter?",
    },
    "en": {
        "done": "Done: {title}. Ready to deploy{path}",
        "accepted": "Accepted by the lab: {title}. The mentor checks on the copy before rollout",
        "failed": "Stuck: {what}. The mentor was told and is on it — nothing for you to do.",
        "failed_why": "Stuck: {what} (reason: {why}). "
                      "The mentor was told and is on it — nothing for you to do.",
        "question": "I ask the owner: {what}?",
        "idle": "The workshop is free. What next?",
    },
}

BLOCK_TEMPLATE = (
    '<div class="message agent">'
    '<div class="message-content">{text}</div>'
    '<div class="message-time">{shown}</div>'
    "</div>"
)


def _initialized_project(name: str) -> bool:
    """A project that was never initialized has no report to read and no report to write."""
    return core_context.project_db_path(name).is_file()


def ensure_cepuk_events_schema(project: Optional[str] = None) -> None:
    """The report table, created by its owner with the same write retry as the other project tables."""
    name = foundation_runtime._p(project)
    if not _initialized_project(name):
        return

    def _do():
        conn = dbi.db_conn(name)
        try:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS cepuk_events (
                    key TEXT PRIMARY KEY,
                    project TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    mission_id TEXT,
                    title TEXT NOT NULL,
                    why TEXT NOT NULL,
                    ts INTEGER NOT NULL,
                    text TEXT NOT NULL DEFAULT '',
                    read_at INTEGER,
                    state TEXT NOT NULL DEFAULT 'open',
                    resolved_at INTEGER,
                    resolved_by TEXT,
                    replaced INTEGER NOT NULL DEFAULT 0
                )
                """
            )
            cols = {row["name"] for row in conn.execute("PRAGMA table_info(cepuk_events)")}
            if TEXT_COLUMN not in cols:
                conn.execute("ALTER TABLE cepuk_events ADD COLUMN text TEXT NOT NULL DEFAULT ''")
            if READ_COLUMN not in cols:
                conn.execute("ALTER TABLE cepuk_events ADD COLUMN read_at INTEGER")
            if STATE_COLUMN not in cols:
                conn.execute("ALTER TABLE cepuk_events ADD COLUMN state TEXT NOT NULL DEFAULT 'open'")
            if RESOLVED_AT_COLUMN not in cols:
                conn.execute("ALTER TABLE cepuk_events ADD COLUMN resolved_at INTEGER")
            if RESOLVED_BY_COLUMN not in cols:
                conn.execute("ALTER TABLE cepuk_events ADD COLUMN resolved_by TEXT")
            if REPLACED_COLUMN not in cols:
                conn.execute("ALTER TABLE cepuk_events ADD COLUMN replaced INTEGER NOT NULL DEFAULT 0")
            conn.commit()
        finally:
            conn.close()

    dbi._db_write_retry(_do)


def event_key(event: Dict[str, Any]) -> str:
    """The key of the event: kind plus what it happened to. Repeating the event repeats the key."""
    kind = str((event or {}).get("kind") or "").strip().lower()
    which = str((event or {}).get("mission_id") or "").strip() or str((event or {}).get("title") or "").strip()
    return f"{kind}:{which}"


def _stamp(now: Any) -> int:
    if isinstance(now, datetime):
        return int(now.timestamp())
    if now is None or now == "":
        return int(time.time())
    try:
        return int(datetime.fromisoformat(str(now)).timestamp())
    except (TypeError, ValueError):
        return int(float(now))


def _path_like(word: str) -> bool:
    """True for a word that names a file or a directory: the owner is not shown those."""
    return bool(PATH_LIKE.search(str(word or "")))


def _without_paths(text: str) -> str:
    """The words of a line with every file path dropped, and the punctuation those left behind."""
    kept = [word for word in str(text or "").split() if not _path_like(word)]
    left = " ".join(kept).strip()
    while left and left[-1] in _TRAILING_PUNCT:
        left = left[:-1].rstrip()
    return left


def _plain(value: Any, lang: str) -> str:
    """The words of a field as a person reads them: machine text and file paths are replaced."""
    raw = str(value or "")
    text = _without_paths(honesty.strip_service_text(raw, lang))
    if not text or honesty.is_service_text(text) or MACHINE_MARKERS.search(text):
        return honesty.public_failure_phrase(lang, honesty.source_of(raw, lang))
    return text


def _human_cause(value: Any, lang: str) -> str:
    """The reason for a stuck thing as a person says it, or '' when nothing human is there.

    The recorded words decide: an empty reason, words the service already marks as its own text, a
    file path and the machine's error text are no reason for the owner — the line then says what
    stuck and nothing more, instead of naming a stand-in phrase as if it were the cause.
    """
    raw = str(value or "").strip()
    if not raw or honesty.is_service_text(raw):
        return ""
    text = _without_paths(honesty.strip_service_text(raw, lang))
    if not text or honesty.is_service_text(text) or MACHINE_MARKERS.search(text):
        return ""
    return text


def _field_words(value: Any, raw: Any, lang: str) -> str:
    """The words of a field as a person reads them, without dropping what the event recorded.

    The remembered words belong to the kind, so they may be the words of another event: they can
    only stand for this one when they are its own words or richer than them, else the words this
    event recorded stand.
    """
    given = _plain(value, lang) if str(value or "") else ""
    recorded = _plain(raw, lang) if str(raw or "") else ""
    if given and recorded and given == recorded:
        return given
    if given and (not recorded or len(given.split()) > len(recorded.split())):
        return given
    return recorded or given


def _kind_of(event: Dict[str, Any]) -> str:
    return str((event or {}).get("kind") or "").strip().lower()


def _given_line(event: Dict[str, Any]) -> Optional[str]:
    """The ready human line an event carries itself, or None when it carries none.

    A line the check wrote is the report's own words already: it stands verbatim, in
    every language, and no model is asked for it."""
    line = (event or {}).get("line")
    text = str(line) if line is not None else ""
    return text if text.strip() else None


def _deploy_allowed(event: Dict[str, Any]) -> bool:
    """The deploy line stands only for a mentor-verified mission while no unverified accepted one waits.

    A `done` event that does not name `verified` keeps the deploy line (the old wording), so a legacy
    frame is unchanged; the watch and `record_happened` always set both fields, so a real accepted
    mission never says it is ready. While any accepted-but-unverified mission is queued, `deploy_blocked`
    holds the deploy word back for the whole queue because everything rolls out at once.
    """
    verified = bool((event or {}).get("verified", True))
    blocked = bool((event or {}).get("deploy_blocked", False))
    return verified and not blocked


def _ask_model(event: Dict[str, Any], lang: str) -> Dict[str, str]:
    """Ask the model for its words, but not longer than the report can wait for an answer."""
    content = f"{_kind_of(event)} {str((event or {}).get('title') or '')} " \
              f"{str((event or {}).get('why') or '')}".strip()
    messages = [
        {"role": "system", "content": WORD_PROTOCOL.format(lang=lang)},
        {"role": "user", "content": content},
    ]
    answer: List[str] = []

    def _ask():
        try:
            answer.append(ollama_chat(messages, num_predict=NUM_PREDICT))
        except Exception:  # noqa: BLE001 - no answer within the deadline: the frame stands on its own words
            answer.append("")

    worker = threading.Thread(target=_ask, name=f"cepuk-words {lang}", daemon=True)
    worker.start()
    worker.join(MODEL_ANSWER_SECONDS)
    words = parse_model_json(answer[0] if answer else "")
    return words if isinstance(words, dict) else {}


def model_words(event: Dict[str, Any], language: Optional[str], project: Optional[str] = None) -> Dict[str, str]:
    """The words the model gives for a kind of happened thing: asked once per project and language,
    then remembered. A project is asked in the language its owner chose, so the words of another
    project - or of another language - do not stand for this one."""
    lang = honesty.template_language(language)
    key = (foundation_runtime._p(project), lang, _kind_of(event))
    if key in WORD_CACHE:
        return WORD_CACHE[key]
    words = _ask_model(event, lang)
    WORD_CACHE[key] = words
    return words


def _stuck_line(lang: str, what: str, cause: str) -> str:
    """The line for a stuck thing: the reason rides along only when it is words a person says."""
    if cause:
        return FRAMES[lang]["failed_why"].format(what=what, why=cause)
    return FRAMES[lang]["failed"].format(what=what)


def _deploy_tail() -> str:
    """The end of the line of finished work: the command of this home, when it has one."""
    return f": {DEPLOY_PATH}" if DEPLOY_PATH else ""


def template_line(event: Dict[str, Any], language: Optional[str]) -> str:
    """The line the frame alone gives, without the model: the words the event recorded."""
    given = _given_line(event)
    if given is not None:
        return given
    lang = honesty.template_language(language)
    kind = _kind_of(event)
    raw_title = str((event or {}).get("title") or "")
    raw_why = str((event or {}).get("why") or "")

    if kind == "idle":
        return FRAMES[lang]["idle"]
    if kind == "question":
        return FRAMES[lang]["question"].format(what=_plain(raw_title, lang))
    if kind == "done":
        if _deploy_allowed(event):
            return FRAMES[lang]["done"].format(title=_plain(raw_title, lang), path=_deploy_tail())
        return FRAMES[lang]["accepted"].format(title=_plain(raw_title, lang))
    return _stuck_line(lang, _plain(raw_title, lang), _human_cause(raw_why, lang))


def human_words(event: Dict[str, Any], language: Optional[str], project: Optional[str] = None) -> str:
    """One short human line for this event, in the language the owner decided.

    The frame is always in that language, even when the model answers in another one: the model
    gives the content, the language of the line is the language the chat chose. An event that
    carries its own finished line is the exception: it is shown verbatim and nothing is asked.
    """
    given = _given_line(event)
    if given is not None:
        return given
    lang = honesty.template_language(language)
    kind = _kind_of(event)
    if kind == "idle":
        return FRAMES[lang]["idle"]

    words = model_words(event, lang, project)
    if kind == "question":
        return FRAMES[lang]["question"].format(
            what=_field_words(words.get("what"), str((event or {}).get("title") or ""), lang)
        )

    raw_title = str((event or {}).get("title") or "")
    if kind == "done":
        title = _field_words(words.get("title"), raw_title, lang)
        if _deploy_allowed(event):
            return FRAMES[lang]["done"].format(title=title, path=_deploy_tail())
        return FRAMES[lang]["accepted"].format(title=title)

    raw_why = str((event or {}).get("why") or "")
    cause = _human_cause(words.get("why"), lang) or _human_cause(raw_why, lang)
    return _stuck_line(lang, _field_words(words.get("what"), raw_title, lang), cause)


def record_event(project: Optional[str], event: Dict[str, Any], now: Any = None) -> Optional[str]:
    """Store one happened thing once with its human line; an alert does not stack.

    The same event again replaces the line of the open row and grows `replaced`, and a new alert
    closes the older open alerts of this project with `resolved_by` = `replaced`: the owner reads
    one open alert at a time, the newest state of the lab. A row that was already resolved and
    happened again is opened again - the mission really sticks again.
    """
    kind = _kind_of(event)
    if kind not in HAPPENED_KINDS:
        return None
    name = foundation_runtime._p(project)
    if not _initialized_project(name):
        return None
    key = event_key(event)
    ts = _stamp(now)
    title = str((event or {}).get("title") or "")
    why = str((event or {}).get("why") or "")
    mission_id = str((event or {}).get("mission_id") or "")
    ensure_cepuk_events_schema(name)
    line = human_words(event, message_language(name), name)

    def _do():
        conn = dbi.db_conn(name)
        try:
            known = conn.execute("SELECT 1 FROM cepuk_events WHERE key = ?", (key,)).fetchone()
            if known is None:
                conn.execute(
                    "INSERT INTO cepuk_events (key, project, kind, mission_id, title, why, ts, text) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (key, name, kind, mission_id, title, why, ts, line),
                )
            else:
                conn.execute(
                    "UPDATE cepuk_events SET kind = ?, mission_id = ?, title = ?, why = ?, ts = ?, "
                    "text = ?, state = ?, resolved_at = NULL, resolved_by = NULL, "
                    "replaced = replaced + 1 WHERE key = ?",
                    (kind, mission_id, title, why, ts, line, STATE_OPEN, key),
                )
            if kind in ALERT_KINDS:
                older = conn.execute(
                    "SELECT key, kind FROM cepuk_events WHERE project = ? AND key <> ? AND state = ?",
                    (name, key, STATE_OPEN),
                ).fetchall()
                for other in older:
                    if str(other["kind"] or "") not in ALERT_KINDS:
                        continue
                    conn.execute(
                        "UPDATE cepuk_events SET state = ?, resolved_at = ?, resolved_by = ? "
                        "WHERE key = ? AND state = ?",
                        (STATE_RESOLVED, ts, REPLACED_BY, str(other["key"]), STATE_OPEN),
                    )
            conn.commit()
        finally:
            conn.close()

    dbi._db_write_retry(_do)
    return key


def resolve_alerts(project: Optional[str], mission_id: str, resolved_by: str,
                   now: Any = None) -> List[str]:
    """Close the open alerts this mission caused, once; the keys closed are the answer.

    A mission that moved on, or left the queue, stops being news: its open alerts are closed and
    disappear from what the owner has to read. An alert that is already resolved is left exactly as
    it is, so `resolved_at` keeps the moment it was first closed. No mission, no keys.
    """
    name = foundation_runtime._p(project)
    which = str(mission_id or "").strip()
    if not which or not _initialized_project(name):
        return []
    ensure_cepuk_events_schema(name)
    ts = _stamp(now)
    who = str(resolved_by or "").strip()
    closed: List[str] = []

    def _do():
        conn = dbi.db_conn(name)
        try:
            rows = conn.execute(
                "SELECT key, kind FROM cepuk_events WHERE project = ? AND mission_id = ? AND state = ? "
                "ORDER BY ts, key",
                (name, which, STATE_OPEN),
            ).fetchall()
            for row in rows:
                if str(row["kind"] or "") not in ALERT_KINDS:
                    continue
                cursor = conn.execute(
                    "UPDATE cepuk_events SET state = ?, resolved_at = ?, resolved_by = ? "
                    "WHERE key = ? AND state = ?",
                    (STATE_RESOLVED, ts, who, str(row["key"]), STATE_OPEN),
                )
                if cursor.rowcount:
                    closed.append(str(row["key"]))
            conn.commit()
        finally:
            conn.close()

    dbi._db_write_retry(_do)
    return closed


def record_happened(project: Optional[str], mission_row: Dict[str, Any],
                    deploy_blocked: Optional[bool] = None) -> Optional[str]:
    """One row of the lab status becomes one event, once. A row that has not happened is skipped.

    `verified` is read from the mentor's `verified_for_deploy` mark, the same way the status is read.
    `deploy_blocked` comes from the row unless the caller already worked out the whole queue and passes
    it in. Both ride on the event so the report line says the mentor is checking until every accepted
    mission is verified.
    """
    row = mission_row if isinstance(mission_row, dict) else {}
    kind = str(row.get("status") or row.get("kind") or "").strip().lower()
    if kind not in HAPPENED_KINDS:
        return None
    blocked = bool(row.get("deploy_blocked")) if deploy_blocked is None else bool(deploy_blocked)
    event = {
        "kind": kind,
        "mission_id": str(row.get("id") or row.get("mission_id") or ""),
        "title": str(row.get("title") or ""),
        "why": str(row.get("why") or row.get("error") or ""),
        "verified": bool(row.get("verified_for_deploy")),
        "deploy_blocked": blocked,
    }
    return record_event(project, event, now=row.get("updatedAt") or row.get("createdAt") or "")


def _row_event(row: Any) -> Dict[str, Any]:
    return {
        "kind": str(row["kind"] or ""),
        "mission_id": str(row["mission_id"] or ""),
        "title": str(row["title"] or ""),
        "why": str(row["why"] or ""),
    }


def _message_of(row: Any, lang: str) -> Dict[str, Any]:
    happened = datetime.fromtimestamp(int(row["ts"]), BERLIN)
    stored = str(row["text"] or "")
    return {
        "key": str(row["key"]),
        "text": stored or template_line(_row_event(row), lang),
        "time": happened.isoformat(),
        "shown": happened.strftime("%H:%M"),
        "read_at": row[READ_COLUMN],
        "state": str(row[STATE_COLUMN] or STATE_OPEN),
        "resolved_at": row[RESOLVED_AT_COLUMN],
        "resolved_by": row[RESOLVED_BY_COLUMN],
        "replaced": int(row[REPLACED_COLUMN] or 0),
    }


def _open_rows(rows: List[Any]) -> List[Any]:
    """The rows that still stand: an alert the owner has read the end of is no news to show."""
    return [row for row in rows if str(row[STATE_COLUMN] or STATE_OPEN) != STATE_RESOLVED]


def _stored_messages(project: str, lang: str, only_unread: bool = False,
                     limit: Optional[int] = None) -> List[Dict[str, Any]]:
    """The rows of this project as the owner reads them, in the order they happened.

    A resolved alert is not shown again: it stands in the table as the history of what happened,
    and `stored_keys` still knows it.
    """
    name = foundation_runtime._p(project)
    if not _initialized_project(name):
        return []
    ensure_cepuk_events_schema(name)

    conn = dbi.db_conn(name)
    try:
        rows = conn.execute(
            "SELECT key, kind, mission_id, title, why, ts, text, read_at, state, resolved_at, "
            "resolved_by, replaced FROM cepuk_events WHERE project = ? ORDER BY ts, key",
            (name,),
        ).fetchall()
    finally:
        conn.close()

    rows = _open_rows(list(rows))
    # The page is a window of the last lines: what is older than the window is not shown again.
    if limit is not None and limit > 0:
        rows = rows[-limit:]
    if only_unread:
        rows = [row for row in rows if row[READ_COLUMN] is None]
    return [_message_of(row, lang) for row in rows]


def stored_keys(project: Optional[str]) -> List[str]:
    """Every key this project has stored, in the order it happened."""
    name = foundation_runtime._p(project)
    if not _initialized_project(name):
        return []
    ensure_cepuk_events_schema(name)

    conn = dbi.db_conn(name)
    try:
        rows = conn.execute("SELECT key FROM cepuk_events WHERE project = ? ORDER BY ts, key", (name,)).fetchall()
    finally:
        conn.close()
    return [str(row["key"]) for row in rows]


def mark_read(project: Optional[str], keys: List[str], now: Any = None) -> List[str]:
    """Mark exactly these events as read by the owner; a key of another project is not touched."""
    name = foundation_runtime._p(project)
    wanted = [str(key) for key in (keys or []) if str(key)]
    if not wanted or not _initialized_project(name):
        return []
    ts = _stamp(now)
    ensure_cepuk_events_schema(name)
    marked: List[str] = []

    def _do():
        conn = dbi.db_conn(name)
        try:
            for key in wanted:
                cursor = conn.execute(
                    "UPDATE cepuk_events SET read_at = ? WHERE project = ? AND key = ?",
                    (ts, name, key),
                )
                if cursor.rowcount:
                    marked.append(key)
            conn.commit()
        finally:
            conn.close()

    dbi._db_write_retry(_do)
    return marked


def incoming_messages(project: Optional[str], language: Optional[str] = None) -> List[Dict[str, Any]]:
    """What the owner has to read: the stored line of each event, in the language the owner decided.

    `language` is the language of the visit, and a visit cannot decide the language of a message:
    the message keeps the language the chat chose for the owner.
    """
    name = foundation_runtime._p(project)
    return _stored_messages(name, message_language(name))


def show_messages(project: Optional[str], language: Optional[str] = None,
                  limit: int = SHOW_LIMIT) -> List[Dict[str, Any]]:
    """The last unread lines as the chat reads them, without marking anything read.

    The language of the visit does not decide the language of a message: the line is read in the
    language the owner chose.
    """
    name = foundation_runtime._p(project)
    return _stored_messages(name, message_language(name), only_unread=True, limit=limit)


def unread_messages(project: Optional[str], language: Optional[str] = None,
                    limit: int = SHOW_LIMIT) -> List[Dict[str, Any]]:
    """The newest unread lines, oldest first, and these same lines are marked read by this show."""
    name = foundation_runtime._p(project)
    messages = _stored_messages(name, message_language(name), only_unread=True, limit=limit)
    if messages:
        mark_read(name, [message["key"] for message in messages])
    return messages


def chat_messages_block(project: Optional[str], language: Optional[str]) -> str:
    """One block per message for the chat page, the text escaped as HTML."""
    messages = unread_messages(project, language)
    return "".join(
        BLOCK_TEMPLATE.format(text=html_lib.escape(message["text"]), shown=html_lib.escape(message["shown"]))
        for message in messages
    )


def card_line(project: Optional[str], language: Optional[str]) -> str:
    """The last happened thing as one line of the lab card: its time and what happened.

    The card shows the last line the report stored. Marking read belongs to the chat show, never
    to the card. The language of the page does not decide the language of the line: the line keeps
    the language the owner chose.
    """
    name = foundation_runtime._p(project)
    messages = _stored_messages(name, message_language(name))
    if not messages:
        return ""
    last = messages[-1]
    return f"{last['shown']} {last['text']}"


def message_language(project: Optional[str]) -> str:
    """The language of a message: what the chat chose for the owner, never the browser header.

    The active preference `response_language` is the choice; where nobody has chosen yet, the
    language of this home from the settings counts.
    """
    # The language is decided by its owner; imported inside the call so the two modules do not
    # import each other when the program starts. No header is given here, so only the choice of
    # the chat can decide it.
    import home_cards_runtime

    name = foundation_runtime._p(project)
    return honesty.template_language(home_cards_runtime.preferred_language(name) or cepuk_settings_runtime.language())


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
