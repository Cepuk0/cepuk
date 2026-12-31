#!/usr/bin/env python3
"""Big files from the phone of a person: a video comes in small pieces, for hours and over broken lines, and is put together here.

The app shares a file with Cepuk and sends piece after piece. Every answer says how much has arrived, so after a break it goes on
from there. A whole file lies among the files of the person, in the inbox of the day, and stands in the talk like any other upload."""
from __future__ import annotations

import datetime
import os
import re
import shutil
import threading
import time
from pathlib import Path
from typing import Any, Dict, Optional

import foundation_runtime
import memory_runtime
from infra.tools import _get_root

MOST_BYTES = 8 * 2 ** 30
MOST_A_PIECE = 4 * 2 ** 20
LEAVE_FREE = 10 * 2 ** 30
KEPT_DAYS = 14  # a file that never became whole
_LOCK = threading.Lock()


class Refused(ValueError):
    """This file cannot be taken; sending it again does not help."""


def _parts() -> Path:
    place = _get_root(foundation_runtime._p(None), "files") / "inbox" / ".pieces"
    place.mkdir(parents=True, exist_ok=True)
    return place


def _own_name(name: str) -> str:
    clean = re.sub(r"[^\w.\- ]", "_", name.replace("\\", "/").rsplit("/", 1)[-1]).strip(" .")[-100:].strip(" .")
    return clean or "file"


def _checked(mark: str, whole: int) -> None:
    if not re.fullmatch(r"[0-9a-f]{8,64}", mark):
        raise Refused("no such file")
    if not 0 < whole <= MOST_BYTES:
        raise Refused("too large")


def arrived(mark: str, whole: int) -> int:
    """How much of this file is here already."""
    _checked(mark, whole)
    if (_parts() / f"{mark}.whole").exists():
        return whole
    try:
        return (_parts() / f"{mark}.part").stat().st_size
    except OSError:
        return 0


def take(mark: str, name: str, at: int, whole: int, data: bytes, user: Optional[str] = None) -> Dict[str, Any]:
    """One piece, also a broken one: what came counts. A piece that does not follow what is here changes nothing."""
    _checked(mark, whole)
    if len(data) > MOST_A_PIECE or at < 0 or at + len(data) > whole:
        raise Refused("no fitting piece")
    with _LOCK:
        have = arrived(mark, whole)
        if have == whole or at != have:
            return {"have": have}
        place = _parts()
        if not at:
            _throw_away_old(place)
            if shutil.disk_usage(place).free < whole + LEAVE_FREE:
                raise Refused("no room")
        with open(place / f"{mark}.part", "ab") as part:
            part.write(data)
        have += len(data)
        if have < whole:
            return {"have": have}
        path = _put_away(place / f"{mark}.part", _own_name(name))
        (place / f"{mark}.whole").touch()  # the last answer may get lost: asked again, the file is here
    memory_runtime.add_episode(foundation_runtime._p(None), "user", f"[upload] {name[:200]} -> files:{path} ({whole} bytes)", foundation_runtime.DEFAULT_SESSION_ID,
                               user or foundation_runtime.OWNER_USER_ID, foundation_runtime.DEFAULT_CONTEXT_PATH)
    return {"have": whole, "path": path}


def _put_away(part: Path, name: str) -> str:
    root = _get_root(foundation_runtime._p(None), "files")
    day = root / "inbox" / datetime.date.today().isoformat()
    day.mkdir(parents=True, exist_ok=True)
    stem, end = os.path.splitext(name)
    to, number = day / name, 1
    while to.exists():
        number += 1
        to = day / f"{stem}_{number}{end}"
    os.replace(part, to)
    return to.relative_to(root).as_posix()


def _throw_away_old(place: Path) -> None:
    for one in place.iterdir():
        if one.suffix in (".part", ".whole") and time.time() - one.stat().st_mtime > KEPT_DAYS * 86400:
            one.unlink(missing_ok=True)
