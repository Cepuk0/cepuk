#!/usr/bin/env python3
"""Game mode: somebody wants to play, and the graphics card belongs to the game, not to Cepuk.

One button on the page: Cepuk asks Ollama to unload its models and does not call the model
again until the person is back, neither for an answer nor for work in the background. Without
the second half the first would be useless, because any background work would load the model
again in the middle of the game. The server keeps running: the page opens and shows the button
"I am back".

The mode exists only where Ollama holds the models. A server of one's own (the profile
``own_server``) may serve others too, so nothing is stopped there.

The state lives in ``projects/<project>/game_mode.json`` and survives a restart: whoever
restarts the computer for a game should not have to press the button twice.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests

import core_context
import foundation_runtime

STORE_FILE_NAME = "game_mode.json"
FREE_WAIT_SECONDS = 8.0

TEXTS: Dict[str, Dict[str, str]] = {
    "paused_reply": {
        "ru": "Я на паузе, чтобы не мешать игре: видеокарту я не занимаю. Это сообщение я не "
              "обработал. Нажмите «Я вернулся», и напишите его ещё раз.",
        "de": "Ich mache Pause, damit das Spiel ungestört läuft: Die Grafikkarte belege ich nicht. "
              "Diese Nachricht habe ich nicht bearbeitet. Klicken Sie auf «Ich bin zurück» und "
              "schreiben Sie sie noch einmal.",
        "en": "I am paused so your game runs undisturbed: I am not using the graphics card. I did "
              "not process this message. Press «I'm back» and send it again.",
    },
}


class GamePause(ConnectionError):
    """The model is unavailable on purpose: somebody is playing."""


def available() -> bool:
    """Can anything be freed from here: only an Ollama of this home, never another model server."""
    import model_profile_runtime

    return model_profile_runtime.active_profile().get("family") != "own_server"


def _store_path() -> Path:
    return core_context.project_dir(foundation_runtime._p(None)) / STORE_FILE_NAME


def is_on() -> bool:
    """Is the mode on. A broken or empty file means nobody is playing."""
    if not available():
        return False
    try:
        loaded = json.loads(_store_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(loaded, dict) and loaded.get("on") is True


def refuse_while_playing() -> None:
    """Stands before every call of the model: during a game it is not loaded."""
    if is_on():
        raise GamePause("game mode is on: the model stays unloaded")


def _save(on: bool) -> None:
    path = _store_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"on": bool(on)}) + "\n", encoding="utf-8")


def _servers() -> List[str]:
    """The addresses of Ollama: answers and the search in the memory may live on different ones."""
    import memory_embed_runtime
    from infra.tool_runtime import ollama_base_url

    urls = [ollama_base_url(), os.environ.get("AGENT_CORE_EMBED_URL", memory_embed_runtime.DEFAULT_EMBED_URL)]
    return list(dict.fromkeys(u.strip().rstrip("/") for u in urls if u.strip()))


def _loaded(url: str) -> Optional[List[str]]:
    """The models the server holds in memory; None when it did not answer."""
    try:
        response = requests.get(f"{url}/api/ps", timeout=3)
        response.raise_for_status()
        return [str(m.get("name") or m.get("model")) for m in (response.json().get("models") or [])]
    except requests.exceptions.ConnectionError:
        return []  # Ollama does not run: nobody occupies the memory
    except Exception:  # noqa: BLE001  an unreadable answer: do not promise that the memory is free
        return None


def free_memory(wait_seconds: float = FREE_WAIT_SECONDS) -> bool:
    """Ask for every model to be unloaded and wait until it is; True only when that was seen.

    The request is repeated: an answer begun before the button was pressed still holds the model,
    and a load that has just begun appears in the list later.
    """
    deadline = time.monotonic() + wait_seconds
    while True:
        free = True
        for url in _servers():
            models = _loaded(url)
            if models is None:
                free = False
            for model in models or []:
                free = False
                try:
                    requests.post(f"{url}/api/generate", json={"model": model, "keep_alive": 0}, timeout=3)
                except requests.exceptions.RequestException:
                    pass
        if free or time.monotonic() >= deadline:
            return free
        time.sleep(0.5)


def enter(wait_seconds: float = FREE_WAIT_SECONDS) -> Dict[str, Any]:
    """Somebody goes to play. First the ban, then the unloading, or the model would be back at once."""
    if not available():
        return {"ok": False, "on": False, "free": False}
    _save(True)
    return {"ok": True, "on": True, "free": free_memory(wait_seconds)}


def leave() -> Dict[str, Any]:
    """The person is back: the first question loads the model again."""
    if available():
        _save(False)
    return {"ok": True, "on": False, "free": False}


def paused_reply(language: str = "ru") -> str:
    row = TEXTS["paused_reply"]
    return row.get(language) or row["en"]
