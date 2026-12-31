"""Short "what I am doing" lines for the chat page.

A chat job binds its own step list and the language of the talk to the worker thread; report() appends to the list,
so the page sees steps while the job runs. Outside a job report() does nothing. Steps live only in process memory:
the agent's memory keeps the rest.

Long work can be stopped by the person: it says so by stoppable(), asks stopped() between its steps, and calls what
takes long through unless_stopped().
"""
import contextlib
import json
import re
import threading
import time

_STEP_WORDS = {
    "ru": {"remember": "Вспоминаю…", "think": "Думаю…", "look": "Смотрю на окно…",
           "manual": "Смотрю в инструкцию…", "prepare": "Готовлю мастерскую…", "write": "Пишу программу…",
           "run": "Запускаю программу…", "check": "Проверяю результат…"},
    "de": {"remember": "Ich erinnere mich…", "think": "Ich denke nach…", "look": "Ich schaue auf das Fenster…",
           "manual": "Ich schaue in die Anleitung…", "prepare": "Ich richte die Werkstatt ein…",
           "write": "Ich schreibe das Programm…", "run": "Ich starte das Programm…", "check": "Ich prüfe das Ergebnis…"},
    "en": {"remember": "Remembering…", "think": "Thinking…", "look": "Looking at the window…",
           "manual": "Looking into the manual…", "prepare": "Setting up the workshop…", "write": "Writing the program…",
           "run": "Running the program…", "check": "Checking the result…"},
}

_local = threading.local()


class Stopped(Exception):
    """The person does not want the rest any more."""


class Stop:
    """The stop button of one job: whether there is anything to stop, and whether it was pressed."""

    def __init__(self):
        self.possible = False
        self.pressed = threading.Event()


def bind(steps, language=None, stop=None, draft=None):
    _local.draft = draft
    _local.writes = False
    _local.steps = steps
    _local.stop = stop
    _local.language = language if language in _STEP_WORDS else "ru"


def unbind():
    _local.steps = None
    _local.draft = None
    _local.stop = None
    _local.language = None  # the thread serves another person next


@contextlib.contextmanager
def stoppable():
    """While this lasts the person has a stop button."""
    stop = getattr(_local, "stop", None)
    if stop:
        stop.possible = True
    try:
        yield
    finally:
        if stop:
            stop.possible = False


def stopped() -> bool:
    stop = getattr(_local, "stop", None)
    return bool(stop) and stop.pressed.is_set()


def unless_stopped(work, *args, **kwargs):
    """What `work` returns. Stopped as soon as the person presses the button: nobody waits for the call, which goes on
    aside until it sees by its break_off() that it can end too."""
    stop = getattr(_local, "stop", None)
    if not stop:
        return work(*args, **kwargs)
    came, steps, tongue, draft = {}, _local.steps, language(), getattr(_local, "draft", None)

    def _aside():
        bind(steps, tongue, draft=draft)
        _local.break_off = stop.pressed
        try:
            came["back"] = work(*args, **kwargs)
        except BaseException as error:  # noqa: BLE001 - raised again where it is waited for
            came["error"] = error

    aside = threading.Thread(target=_aside, daemon=True)
    aside.start()
    while aside.is_alive():
        if stop.pressed.is_set():
            raise Stopped
        aside.join(0.3)
    if "error" in came:
        raise came["error"]
    return came["back"]


_REPLY = re.compile(r'"mode"\s*:\s*"chat".*?"reply"\s*:\s*"((?:[^"\\]|\\.)*)', re.S)


def reply_so_far(raw: str) -> str:
    """The words for the person in an answer of the model that is still being written; "" while there are none, and for
    a plan, which is shown only whole."""
    found = _REPLY.search(raw)
    if not found:
        plain = raw.lstrip()  # now and then a model simply talks, without the form
        return plain if len(plain) > 20 and plain[0] not in "{[`<" and '"mode"' not in plain else ""
    said = found.group(1)
    for less in (0, 1, 2, 3, 4, 5):  # a sign written as \\u00e4 may be only half there
        try:
            return json.loads(f'"{said[:len(said) - less]}"', strict=False)
        except ValueError:
            continue
    return ""


@contextlib.contextmanager
def showing_words():
    """While this lasts the person reads the answer as the model writes it. It is a draft: the program still looks
    it over, and what counts is the result of the job."""
    draft = getattr(_local, "draft", None)
    if draft is not None:
        draft["said"] = ""
        _local.writes = True
    try:
        yield
    finally:
        _local.writes = False


def words_wanted():
    """What to call with the text of the model so far, or None when nobody reads along."""
    draft = getattr(_local, "draft", None) if getattr(_local, "writes", False) else None

    def written(raw: str) -> None:
        draft["said"] = reply_so_far(raw)
    return written if draft is not None else None


def break_off():
    """The sign that a call made through unless_stopped() is of no use any more, None for every other call."""
    return getattr(_local, "break_off", None)


def language() -> str:
    """The language the lines of the running job are written in."""
    return getattr(_local, "language", None) or "ru"


def report(text: str) -> None:
    steps = getattr(_local, "steps", None)
    if steps is None:
        return
    steps.append({"i": len(steps) + 1, "ts": int(time.time()), "text": str(text)[:200]})


def report_step(step: str) -> None:
    """A line for one of the steps every answer goes through, in the language of the talk."""
    report(_STEP_WORDS[language()][step])
