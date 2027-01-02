#!/usr/bin/env python3
"""Answers the time, the date and the day of the week, and updates the summary of a talk later.

The answer to a clear time question comes from the clock, not from the model, so it does not wait
for one: `now_time_context` in the language of the message. The summary of the session is
remembered and written after the reply has been formed, never in the path that forms it.
"""

import os
import re
import threading
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import speed_journal_runtime
import tts_runtime

# One remembered update per conversation: the last defers for a conversation wins,
# the insertion order of the conversations is kept. A key is
# (project, session_id, user_id, context_path), the value is the update function.
_PENDING_SUMMARY_UPDATES: dict = {}
_PENDING_LOCK = threading.Lock()
_QUEUE_EVENT = threading.Event()
_WORKER_STOP = threading.Event()
_WORKER_STARTED = False
_WORKER_THREAD = None
# The window that lets a burst of defers for the same conversation settle into one entry.
_SETTLE_SECONDS = 0.15
_WORDS_FOLLOW_SECONDS = 4.0   # after an upload: longer than a phone needs to send the words of the clip
_HOLD_UNTIL = 0.0


def defer_session_summary_update(update_session_summary_if_needed, project, session_id,
                                 user_id, context_path, words_follow: bool = False) -> None:
    """Remember the session-summary update to run after the reply, not inside it.

    `words_follow`: a clip was just heard and its words arrive as a message of their own in a moment. Work begun
    in that gap would keep the model busy exactly when the person asks, so the worker holds back for it."""
    global _HOLD_UNTIL
    if update_session_summary_if_needed is None:
        return
    key = (project, session_id, user_id, context_path)
    if words_follow:
        _HOLD_UNTIL = time.monotonic() + _WORDS_FOLLOW_SECONDS
    with _PENDING_LOCK:
        _PENDING_SUMMARY_UPDATES[key] = update_session_summary_if_needed
    _QUEUE_EVENT.set()


def pending_session_summary_updates() -> list:
    with _PENDING_LOCK:
        return [(update, *key) for key, update in _PENDING_SUMMARY_UPDATES.items()]


def _take_pending_item(exclude=None):
    with _PENDING_LOCK:
        for key, update in _PENDING_SUMMARY_UPDATES.items():
            if key == exclude:
                continue
            _PENDING_SUMMARY_UPDATES.pop(key)
            return update, key
    return None


def flush_pending_session_summary_updates(exclude=None) -> int:
    """Run the remembered updates. Called after a reply, outside the fast path.

    `exclude` names the conversation whose remembered update must stay in the queue for
    the worker: a reply path never runs the update remembered for its own conversation."""
    ran = 0
    while True:
        item = _take_pending_item(exclude)
        if item is None:
            break
        update, key = item
        update(*key)
        ran += 1
    return ran


def start_session_summary_worker() -> None:
    """Start the background worker that runs the remembered updates, once."""
    global _WORKER_STARTED, _WORKER_THREAD
    with _PENDING_LOCK:
        if _WORKER_STARTED:
            return
        _WORKER_STARTED = True
    _WORKER_STOP.clear()
    _WORKER_THREAD = threading.Thread(
        target=_summary_worker_loop, name="session-summary-worker", daemon=True)
    _WORKER_THREAD.start()


def stop_session_summary_worker() -> None:
    """Stop the worker, wait for it, and empty the queue so nothing leaks into the next test.

    Only a running thread is joined: a worker never started, or one already finished, must not
    raise on `join`.
    """
    global _WORKER_STARTED, _WORKER_THREAD
    _WORKER_STOP.set()
    _QUEUE_EVENT.set()
    with _PENDING_LOCK:
        _WORKER_STARTED = False
    thread = _WORKER_THREAD
    if thread is not None and thread is not threading.current_thread() and thread.is_alive():
        thread.join(timeout=2.0)
    _WORKER_THREAD = None
    with _PENDING_LOCK:
        _PENDING_SUMMARY_UPDATES.clear()


def _run_in_background(update, key) -> None:
    """One remembered update: its model call waits until no answer is being formed."""
    project, _, user_id, _ = key
    speed_journal_runtime.bind_speed_request(project, user_id or "", background=True)
    try:
        update(*key)
    except Exception:  # noqa: BLE001  one bad update must not kill the worker
        pass
    finally:
        speed_journal_runtime.release_speed_request()


def flush_pending_behind_the_talk() -> None:
    """The remembered updates after an upload: the words of the clip are asked about at once, so these leave the model to that answer.
    A running worker takes them itself once the words had their moment."""
    if _WORKER_STARTED:
        return
    while (item := _take_pending_item()) is not None:
        _run_in_background(*item)


def _summary_worker_loop() -> None:
    while not _WORKER_STOP.is_set():
        _QUEUE_EVENT.wait()
        if _WORKER_STOP.is_set():
            break
        # The last defers for a conversation wins: a burst settles before the worker takes it.
        _WORKER_STOP.wait(_SETTLE_SECONDS)
        while not _WORKER_STOP.is_set() and (left := _HOLD_UNTIL - time.monotonic()) > 0:
            _WORKER_STOP.wait(left)
        while True:
            item = _take_pending_item()
            if item is None:
                break
            update, key = item
            _run_in_background(update, key)
        _QUEUE_EVENT.clear()


# The words of a bare question about the clock or the date of now. One word more («how long does an
# egg take», «what time is it in Tokyo») makes it another question, and the model answers it.
_CLOCK_WORDS = frozenset(
    "сколько сейчас времени время который час какое какой какая число дата дату день дня недели "
    "сегодня сегодняшнее сегодняшняя у нас там на часах и а ну ка же мне скажи подскажи пожалуйста "
    "привет слушай это "
    "wie spät ist es uhrzeit die aktuelle welche welcher welches welchen wochentag datum tag haben wir "
    "heute jetzt gerade denn bitte sag mir und der das den hallo hey "
    "what time is it now the current date day of week today's today please tell me and s hi hello "
    "cepuk".split())


def _is_time_question(msg: str) -> bool:
    s = (msg or '').strip().lower()
    if not s or not set(re.findall(r"[^\W_]+", s)) <= _CLOCK_WORDS:
        return False
    # RU/DE/EN minimal set
    keys = (
        'сколько сейчас времени', 'сколько времени', 'который час', 'время сейчас',
        'wie spät', 'uhrzeit',
        'what time', 'current time',
    )
    return any(k in s for k in keys) or _is_date_day_question(s)


# The date and the day of the week are asked by whole words: the asking word directly
# (with a short filler) before the word it asks about. A phrase that only names a day
# («а на четверг?», «und morgen?») or a day of something of a person («какой у тебя день
# рождения», «what the day of the delivery») is not a question about the date, so such a
# phrase stays on the path that owns it.
_ASK_FILLERS = {'ru': 1, 'de': 1, 'en': 2}
_ASK_WORDS = {
    'ru': ('какое', 'какой', 'какая', 'который'),
    'de': ('welcher', 'welches', 'welche', 'welchem'),
    'en': ('what', 'which'),
}
_ASKED_WORDS = {
    'ru': ('число', 'дата', 'дату', 'день', 'дня', 'день недели'),
    'de': ('datum', 'datums', 'tag', 'tage', 'wochentag', 'tag der woche'),
    'en': ('date', 'day', 'day of the week'),
}
_DATE_DAY_PATTERNS = {
    lang: re.compile(
        r"\b(?:" + "|".join(re.escape(w) for w in words) + r")"
        + r"(?:\s+\w+){0," + str(_ASK_FILLERS[lang]) + r"}\s+"
        + r"(?:" + "|".join(re.escape(w) for w in _ASKED_WORDS[lang]) + r")\b"
    )
    for lang, words in _ASK_WORDS.items()
}


def _is_date_day_question(s: str) -> bool:
    return any(p.search(s or '') for p in _DATE_DAY_PATTERNS.values())


_WEEKDAYS = {
    'ru': ('понедельник', 'вторник', 'среда', 'четверг', 'пятница', 'суббота', 'воскресенье'),
    'de': ('Montag', 'Dienstag', 'Mittwoch', 'Donnerstag', 'Freitag', 'Samstag', 'Sonntag'),
    'en': ('Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'),
}
_OPENING = {'ru': 'Сегодня {date}, {day}.', 'de': 'Heute ist der {date}, {day}.', 'en': 'Today is {date}, {day}.'}


def _day_from_context(t: dict):
    """The day the person is in, as the time context reports it (the answer must match the
    clock the gate already answers from)."""
    iso_local = str(t.get('iso_local') or '')
    try:
        return datetime.fromisoformat(iso_local)
    except ValueError:
        pass
    try:
        return datetime.fromtimestamp(int(t.get('ts_unix')), tz=ZoneInfo(str(t.get('tz_name'))))
    except Exception:
        return datetime.now()


def _format_date_reply(t: dict, language: str) -> str:
    # deterministic, no LLM
    lang = language if language in _WEEKDAYS else 'en'
    day = _day_from_context(t)
    return _OPENING[lang].format(date=day.strftime('%d.%m.%Y'), day=_WEEKDAYS[lang][day.weekday()])


# The clock the gate answers with is deterministic, but the sentence around it is not: a
# person who asks in German gets a German answer, and a page that speaks German (ui_language)
# is not answered in Russian either. The place is named in the language of the answer: a place
# already written in that alphabet is used as it is, a Cyrillic one through its label for this
# language (the owner's own place, configurable like the timezone and the place themselves).
# The label is written in the alphabet of its own language: an umlaut inside an English answer
# would make the language detector read the whole answer as German.
_TIME_HEAD = {
    'de': 'Jetzt ist es {time} Uhr {place}({zone}).',
    'en': 'It is {time} {place}({zone}).',
}
_PLACE_LABEL_ENV = {'de': 'AGENT_CORE_OWNER_PLACE_DE', 'en': 'AGENT_CORE_OWNER_PLACE_EN'}


def _answer_language(raw_msg: str, ui_language=None) -> str:
    """The language the time answer is owed in: the words of the message, else the interface."""
    sign = tts_runtime._own_sign(str(raw_msg or ''))
    if sign in _TIME_HEAD or sign == 'ru':
        return sign
    lang = str(ui_language or '').strip().lower()[:2]
    return lang if lang in _TIME_HEAD else 'ru'


def _owner_place_label(language: str, t: dict) -> str:
    """The place in the alphabet of the answer: a label from the environment when the
    place itself is Cyrillic, the place as it is otherwise. With no place set — nothing."""
    place = str(t.get('owner_place') or '')
    if not place or language == 'ru':
        return place
    if tts_runtime._own_sign(place) != 'ru':
        return place + ' '
    env = _PLACE_LABEL_ENV.get(language)
    label = os.environ.get(env, '').strip() if env else ''
    return (label or place) + ' '


def _format_time_reply(t: dict, language: str = 'ru') -> str:
    # deterministic, no LLM
    iso_local = t.get('iso_local','')
    iso_utc = t.get('iso_utc','')
    tz_name = t.get('tz_name','')
    tz_offset = t.get('tz_offset','')
    if t.get('owner_local'):
        if language not in _TIME_HEAD:
            return f"Сейчас {t['owner_local']}."
        tz = str(t.get('owner_timezone') or tz_name)
        return _TIME_HEAD[language].format(
            time=_day_from_context(t).strftime('%H:%M'),
            place=_owner_place_label(language, t),
            zone=tz if tz == 'UTC' else f'{tz}, UTC{tz_offset}',
        )
    return (
        f"Server runtime time (local {tz_name} {tz_offset}): {iso_local}\n"
        f"Server runtime time (UTC): {iso_utc}"
    )

def handle_natural_time_question(
    *,
    raw_msg: str,
    project: str,
    user_id: str,
    session_id: str,
    cpath: str,
    now_time_context,
    chat_response,
    add_episode,
    update_session_summary_if_needed,
    ui_language=None,
):
    """
    Handle natural language time question before normal user episode write.
    Preserves existing chat_auto behavior.

    The reply is formed without a model call: the answer is the deterministic
    format of `now_time_context` — the clock, or the date and the day of the week
    when that is what the words of the message ask for. So the session-summary update
    is only remembered here and runs after the reply, on the next request that can
    afford it.
    """
    if not _is_time_question(raw_msg):
        return None

    t = now_time_context()
    s = (raw_msg or '').strip().lower()
    if _is_date_day_question(s):
        reply = _format_date_reply(t, tts_runtime.guess_language(s))
    else:
        reply = _format_time_reply(t, _answer_language(raw_msg, ui_language))
    add_episode(project, "assistant", reply, session_id, user_id, cpath)
    defer_session_summary_update(update_session_summary_if_needed, project, session_id, user_id, cpath)

    return chat_response(
        reply=reply,
        mode="chat",
        needs_approval=False,
        actions=[],
        tool_calls=[],
        memory_writes={"notes_written": []},
        context_path=cpath,
        debug=None,
    )

