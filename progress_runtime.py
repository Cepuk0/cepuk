"""Short "what I am doing" lines for the chat page.

A chat job binds its own step list and the language of the talk to the worker thread; report() appends to the list,
so the page sees steps while the job runs. Outside a job report() does nothing. Steps live only in process memory:
the agent's memory keeps the rest.
"""
import threading
import time

_STEP_WORDS = {
    "ru": {"remember": "Вспоминаю…", "think": "Думаю…"},
    "de": {"remember": "Ich erinnere mich…", "think": "Ich denke nach…"},
    "en": {"remember": "Remembering…", "think": "Thinking…"},
}

_local = threading.local()


def bind(steps, language=None):
    _local.steps = steps
    _local.language = language if language in _STEP_WORDS else "ru"


def unbind():
    _local.steps = None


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
