#!/usr/bin/env python3
"""Reads the unchanging beginning of a long prompt once, so that the next answers start sooner.

The model for computers without a graphics card (Qwen3.5) cannot go back to any place in a text it
has read: it goes back only to a few saved places, and Ollama saves them near the END of each
request, behind the message that changes every time. So every message had about a thousand words
read again, though only the last lines were new: some nine seconds each time on a processor.

Here the shared beginning is sent once as a request of its own, in the quiet moment after an answer,
while the person reads it. The saved place then lies exactly where the new part starts. What is
shared is not declared by anybody: it is the beginning a prompt has in common with the last prompts
of its kind. Two beginnings are known in advance: the rules for understanding a message and, without
a graphics card, the rules of an answer. The first are read after the very first answer, so that the
first request to do something does not wait for them. If a prompt comes before its known beginning was
read, that beginning goes first by itself: it has to be read now anyway, and so it is kept. The prompts
themselves are not changed, so the answers stay what they were; if anything here fails, only time
is lost.
"""
from __future__ import annotations

import os
import threading
from contextlib import contextmanager
from typing import Any, Dict, Iterator, List, Optional

import requests

MODELS = ("qwen3.5",)
MIN_CHARS = 1500   # a shorter beginning is read quickly anyway
SPARE_CHARS = 1000  # so much more shared text is not worth another reading
KEEP = 6
QUIET_SECONDS = 3.0  # one message takes several calls, and none of them should wait for this
TIMEOUT = 600

_lock = threading.Lock()
_seen: Dict[str, List[str]] = {}
_done: Dict[str, List[str]] = {}
_useful: Dict[str, Dict[str, Any]] = {}  # what was read last of each kind, for a model loaded anew
_wanted: Dict[str, Dict[str, Any]] = {}
_calls = 0
_timer: Optional[threading.Timer] = None


def _loaded(url: str, model: str) -> bool:
    """A model that was unloaded in between has forgotten everything it had read."""
    models = requests.get(f"{url}/api/ps", timeout=3).json().get("models") or []
    return any(model in (m.get("name"), m.get("model")) for m in models)


def _beginning(text: str, earlier: List[str]) -> str:
    """The beginning shared with earlier prompts, up to the end of a line. Of nearly equal ones the
    shortest: what follows it (a list of files, a summary) has changed before and will again."""
    shared = [len(os.path.commonprefix([text, old])) for old in earlier]
    steady = min((n for n in shared if n > max(shared) - SPARE_CHARS), default=0)
    return text[:text.rfind("\n", 0, steady) + 1]


def _rules_of_understanding() -> str:
    import skills_registry_runtime

    return skills_registry_runtime.understanding_rules()


def _rules_of_an_answer() -> str:
    import small_model_runtime

    return small_model_runtime.talk_start() if small_model_runtime.active() else ""


def _note(url: str, payload: Dict[str, Any]) -> Optional[str]:
    """Remembers what this /api/chat request shares with the ones before it. Returns the kind whose
    known beginning is to be read right now, before the request itself."""
    model = str(payload.get("model") or "")
    messages = payload.get("messages") or []
    if not model.startswith(MODELS) or not messages or any(m.get("images") for m in messages):
        return
    role, text = str(messages[0].get("role")), str(messages[0].get("content") or "")
    if len(text) < MIN_CHARS:
        return
    options = payload.get("options") or {}

    def want(kind: str, role: str, start: str) -> None:
        # The same options as the real request: with others Ollama loads the model anew.
        _wanted[kind] = {"url": url, "start": start, "body": {
            "model": model, "prompt": f"<|im_start|>{role}\n{start}", "raw": True, "stream": False,
            "options": {**options, "num_predict": 1}, "keep_alive": payload.get("keep_alive", "30m")}}

    if not _seen:
        rules = _rules_of_understanding()
        if rules and not text.startswith(rules):
            want(f"{url} {model} user {options.get('num_ctx')}", "user", rules)
    kind = f"{url} {model} {role} {options.get('num_ctx')}"
    known = next((k for k in (_rules_of_understanding(), _rules_of_an_answer())
                  if len(k) >= MIN_CHARS and text.startswith(k)), "")
    now = bool(known) and not any(old.startswith(known) for old in _done.get(kind, []))
    if now:
        want(kind, role, known)
    seen = _seen.setdefault(kind, [])
    start = _beginning(text, seen)
    seen.append(text)
    del seen[:-KEEP]
    if now:
        return kind
    if len(start) < MIN_CHARS or any(
            text.startswith(old) and len(old) > len(start) - SPARE_CHARS for old in _done.get(kind, [])):
        return
    want(kind, role, start)


def _read_one(kind: str, want: Dict[str, Any]) -> bool:
    """Lets the model read one beginning; False when it did not work."""
    try:
        requests.post(f"{want['url']}/api/generate", json=want["body"], timeout=TIMEOUT).raise_for_status()
    except (requests.RequestException, ValueError):
        return False
    with _lock:
        read = _done.setdefault(kind, [])
        read.append(want["start"])
        del read[:-KEEP]
        _useful[kind] = want
    return True


def _read_wanted() -> None:
    """Runs in the quiet moment; a call of the model that starts meanwhile goes first."""
    import game_mode_runtime

    while True:
        with _lock:
            if _calls or not _wanted or game_mode_runtime.is_on():
                return
            kind, want = _wanted.popitem()
        try:
            if not _loaded(want["url"], want["body"]["model"]):
                return
        except (requests.RequestException, ValueError):
            return
        if not _read_one(kind, want):
            return


def stop_reading_ahead() -> None:
    """Drops what was planned for the quiet moment and waits for a reading already begun."""
    with _lock:
        _wanted.clear()
        timer = _timer
    if timer:
        timer.cancel()
        timer.join(2.0)


@contextmanager
def around(url: str, payload: Dict[str, Any]) -> Iterator[None]:
    """Stands around one call of the model and prepares the next ones once all is quiet."""
    global _calls, _timer
    try:
        still_there = not _done or _loaded(url, str(payload.get("model")))
    except (requests.RequestException, ValueError):
        still_there = False
    with _lock:
        _calls += 1
        if _timer:
            _timer.cancel()
        if not still_there:
            _done.clear()
            _wanted.update(_useful)
        kind = _note(url, payload)
        first = _wanted.pop(kind, None) if kind else None
    try:
        if first:
            _read_one(kind, first)
        yield
    finally:
        with _lock:
            _calls -= 1
            if _wanted and not _calls:
                _timer = threading.Timer(QUIET_SECONDS, _read_wanted)
                _timer.daemon = True
                _timer.start()
