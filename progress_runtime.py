"""Short "what I am doing" lines for the chat page.

A chat job binds its own step list and the language of the talk to the worker thread; report() appends to the list,
so the page sees steps while the job runs. Outside a job report() does nothing. Steps live only in process memory:
the agent's memory keeps the rest.

Long work can be stopped by the person: it says so by stoppable(), asks stopped() between its steps, and calls what
takes long through unless_stopped().
"""
import contextlib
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


def bind(steps, language=None, stop=None):
    _local.steps = steps
    _local.stop = stop
    _local.language = language if language in _STEP_WORDS else "ru"


def unbind():
    _local.steps = None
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
    came, steps, tongue = {}, _local.steps, language()

    def _aside():
        bind(steps, tongue)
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
