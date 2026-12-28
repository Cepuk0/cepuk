#!/usr/bin/env python3
"""Whether the small icon of Cepuk stands on top of the screen, and the program that shows it.

The icon (``floating_icon_window_runtime.py``) is a program of its own, because a window needs the
main thread. The server starts it with one line of JSON and keeps that line open: when the server
ends, in whatever way, the icon ends too. It is off until somebody at this very computer switches
it on in the settings behind the gear. For now it exists on Windows only.
"""
from __future__ import annotations

import ipaddress
import json
import logging
import os
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, Optional

import action_status_runtime
import cepuk_service_runtime as service
import foundation_runtime
import infra.db as dbi
import install_script_runtime as setup
import update_install_runtime as files

PROGRAM = "floating_icon_window_runtime.py"
STATE_FILE = "icon.json"
PLACE_FILE = "icon_place.json"
LOG_FILE = "icon.log"
TALK = "chat"  # the talk of the chat page, which the icon carries on
ROOM_NEEDED = 1024 ** 3  # below this Cepuk soon cannot keep anything any more

log = logging.getLogger(__name__)
_ICON: Dict[str, Optional["subprocess.Popen[bytes]"]] = {"program": None}


def possible() -> bool:
    return os.name == "nt"


def wanted() -> bool:
    return files.read_json(service.run_dir() / STATE_FILE).get("on") is True


def _running() -> bool:
    return _ICON["program"] is not None and _ICON["program"].poll() is None


def _given() -> Dict[str, str]:
    return {"url": service.url(), "user": foundation_runtime.OWNER_USER_ID,
            "language": service.person_language(),
            "state_file": str(service.run_dir() / STATE_FILE),
            "place_file": str(service.run_dir() / PLACE_FILE)}


def start_floating_icon() -> None:
    """With the server: the icon comes back if it was there."""
    if not possible() or not wanted() or _running():
        return
    try:
        with open(service.run_dir() / LOG_FILE, "wb") as said:
            program = subprocess.Popen(
                [sys.executable, str(service.ROOT / PROGRAM)], cwd=str(Path.home()),
                stdin=subprocess.PIPE, stdout=said, stderr=said,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        program.stdin.write(json.dumps(_given()).encode("ascii") + b"\n")
        program.stdin.flush()
    except OSError:
        log.exception("the icon on the screen did not start")  # Cepuk himself works without it
        return
    _ICON["program"] = program


def stop_floating_icon() -> None:
    program = _ICON["program"]
    if program is None:
        return
    _ICON["program"] = None
    try:
        program.stdin.close()
    except OSError:
        pass  # it was already gone
    try:
        program.wait(timeout=3)
    except subprocess.TimeoutExpired:
        program.kill()
        program.wait(timeout=3)


def switch(on: bool) -> None:
    files.write_json(service.run_dir() / STATE_FILE, {"on": bool(on)})
    stop_floating_icon()
    start_floating_icon()


def at_this_computer(address: Optional[str]) -> bool:
    """The icon belongs to the screen of this computer; a phone in the house has no say in it."""
    try:
        return ipaddress.ip_address(address or "").is_loopback
    except ValueError:
        return False


def may_look(address: Optional[str]) -> bool:
    """Only the person at this screen opens the eye, in the bubble of the icon; a request alone does not."""
    return (possible() and wanted() and at_this_computer(address)
            and files.read_json(service.run_dir() / PLACE_FILE).get("look") is True)


def page_state(address: Optional[str]) -> Dict[str, bool]:
    return {"possible": possible() and at_this_computer(address), "on": wanted()}


# ------------------------------------------------------------------ what the drop in the icon tells

def question_waits(user: str) -> bool:
    """Whether a plan still waits for a yes or no and the person has not talked on since."""
    project = foundation_runtime._p(None)
    waiting = action_status_runtime.get_last_executable_action_set_id(project, TALK, user, None)
    if waiting is None:
        return False
    conn = dbi.db_conn(project)
    try:
        asked = conn.execute("SELECT user_message FROM action_sets WHERE id=?", (waiting,)).fetchone()
        last = conn.execute("SELECT content FROM episodes WHERE role='user' AND user_id=? "
                            "ORDER BY id DESC LIMIT 1", (foundation_runtime._uid(user),)).fetchone()
    finally:
        conn.close()
    return bool(asked and last and asked[0].strip() == last[0].strip())


def _model_answers(address: str) -> bool:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(address + "/api/version", timeout=3):
            return True
    except urllib.error.HTTPError:
        return True  # another kind of server, but one is there
    except (OSError, ValueError):
        return False


def trouble() -> Dict[str, Any]:
    """What keeps Cepuk from working, "" when nothing does, and whether he can mend it himself."""
    address = setup.model_address()
    if not _model_answers(address):
        return {"trouble": "model",
                "can_help": not setup.is_remote(address) and bool(setup.find_ollama())}
    if shutil.disk_usage(service.ROOT).free < ROOM_NEEDED:
        return {"trouble": "room", "can_help": False}
    return {"trouble": "", "can_help": False}


def mend() -> None:
    """The program of the model is started again, if that is what is missing."""
    found = trouble()
    if found["trouble"] == "model" and found["can_help"]:
        setup.start_ollama(setup.find_ollama())
