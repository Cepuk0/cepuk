#!/usr/bin/env python3
"""A closed Python: runs a program that the model wrote where it can do no harm.

It is the real Python, built for WebAssembly, inside wasmtime: the same on Windows, Mac and Linux, without rights of an
administrator. A program there sees one folder and nothing else of the computer. It has no network, cannot start other
programs, and is stopped when it takes too much time, memory or room on the disk.

The closed Python is loaded once from the internet when it is needed for the first time. What was loaded is
compared with a check sum in this file before anything in it runs."""
from __future__ import annotations

import functools
import hashlib
import importlib.metadata
import json
import logging
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from pathlib import Path
from typing import Any, Callable, Dict, List

import progress_runtime

log = logging.getLogger(__name__)

ADDRESS = "https://github.com/brettcannon/cpython-wasi-build/releases/download/v3.14.11/python-3.14.11-wasi_sdk-24.zip"
CHECK_SUM = "b14b2a33a64ab8b48cc21ab0fcc87d6164de8b60edb174d75a031ccea5112a81"
MEGABYTES = 14
ROOM = Path(__file__).resolve().parent / "closed_room"
PROGRAM = Path(__file__).resolve().with_name("closed_python_child_runtime.py")
LIBRARIES = ("openpyxl", "et_xmlfile", "pypdf", "tzdata")  # only such as need nothing but Python itself

SECONDS = 60
MEMORY = 512 * 2 ** 20
MOST_BYTES = 200 * 2 ** 20  # in the folder of the program
MOST_WORDS = 2 * 2 ** 20  # printed by it

TIME, SIZE, BROKEN = "time", "size", "broken"
CANNOT = "The closed Python cannot be had on this computer"
NO_DISK = "There is too little room on the disk for the closed Python"
NOT_LOADED = "The closed Python could not be loaded, perhaps there is no internet"
_LOCK = threading.Lock()


class NoRoom(Exception):
    """There is no closed Python here, and it could not be got."""


# ------------------------------------------------------------------ the closed Python itself

def _home() -> Path:
    import foundation_runtime
    from infra.db import project_dir

    return project_dir(foundation_runtime.DEFAULT_PROJECT) / "workshop" / "python"


@functools.lru_cache(maxsize=1)
def _name() -> str:
    """Changes with everything it is made of, so that an update makes a new one. Found out once: a busy Windows may refuse
    a file for a moment, the version of a library is then None, and the closed Python would seem to be gone."""
    for _ in range(20):
        versions = {name: importlib.metadata.version(name.replace("_", "-")) for name in ("wasmtime", *LIBRARIES)}
        if all(versions.values()):
            made_of = [CHECK_SUM, *(f"{name} {version}" for name, version in versions.items()),
                       *(path.read_text(encoding="utf-8") for path in sorted(ROOM.glob("*.py")))]
            return hashlib.sha256("\n".join(made_of).encode()).hexdigest()[:16]
        time.sleep(0.1)
    raise OSError(f"the versions of the libraries cannot be read: {versions}")


def _place() -> Path:
    return _home() / _name()


def possible() -> bool:
    """Whether this computer can have one: the library that carries it is not made for every processor."""
    try:
        import wasmtime  # noqa: F401
        return True
    except Exception:  # noqa: BLE001 - a missing part of the system raises something else than ImportError
        return False


def ready() -> bool:
    try:
        return possible() and (_place() / "ready").is_file()
    except OSError:
        return False


def _loaded(target: Path, address: str = ADDRESS, check_sum: str = CHECK_SUM) -> None:
    import httpx

    digest = hashlib.sha256()
    with httpx.stream("GET", address, timeout=60, follow_redirects=True) as answer, open(target, "wb") as file:
        answer.raise_for_status()
        for part in answer.iter_bytes():
            digest.update(part)
            file.write(part)
    if digest.hexdigest() != check_sum:
        log.warning("what was loaded is not what was expected: %s", digest.hexdigest())
        raise NoRoom(NOT_LOADED)


def make_ready(load: Callable[[Path], None] = _loaded) -> None:
    """Get the closed Python, once. NoRoom when that is impossible here or now."""
    with _LOCK:
        if ready():
            return
        if not possible():
            raise NoRoom(CANNOT)
        place, home = _place(), _home()
        home.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(home).free < 500 * 2 ** 20:
            raise NoRoom(NO_DISK)
        for old in home.iterdir():  # of an earlier version, or a beginning that was broken off
            shutil.rmtree(old, ignore_errors=True) if old.is_dir() else old.unlink()
        new = home / "new"
        new.mkdir()
        try:
            load(new / "python.zip")
            with zipfile.ZipFile(new / "python.zip") as packed:
                packed.extractall(new)
            (new / "python.zip").unlink()
            for name in LIBRARIES:
                shutil.copytree(Path(__import__(name).__file__).parent, new / "more" / name,
                                ignore=shutil.ignore_patterns("__pycache__", "tests"))
            shutil.copytree(ROOM, new / "room", ignore=shutil.ignore_patterns("__pycache__"))
            shutil.copy(new / "room" / "zlib.py", new / "more" / "zlib.py")
            done = _child({"do": "build", "place": str(new)}, 600)
            if done.get("why"):
                log.warning("the closed Python does not run on this computer: %s", done.get("told"))
                raise NoRoom(CANNOT)
            (new / "ready").write_text("1", encoding="ascii")
            new.rename(place)
        except NoRoom:
            raise
        except Exception as error:  # noqa: BLE001 - no internet, a full disk
            log.warning("the closed Python could not be got: %r", error)
            raise NoRoom(NOT_LOADED) from error
        finally:
            shutil.rmtree(new, ignore_errors=True)


# ------------------------------------------------------------------ running a program

def run(folder: Path, program: str = "program.py", seconds: int = SECONDS, memory: int = MEMORY, typed: str = "") -> Dict[str, Any]:
    """Run `program` in `folder`, the only place it can write to. `typed` is what its input() gets, line by line.

    Returns "ok", "code", "out" and "err" as text, and "why" when it was stopped: TIME, SIZE or BROKEN."""
    for _ in range(10):  # it was there when the work began: a single look that finds nothing proves nothing
        if ready():
            break
        log.warning("the closed Python is not where it was: the library that carries it: %s", possible())
        time.sleep(0.3)
    else:
        raise NoRoom(CANNOT)
    with tempfile.TemporaryDirectory(prefix="cepuk-closed-") as aside:
        done = _child({"do": "run", "place": str(_place()), "folder": str(folder), "aside": aside, "program": program,
                       "seconds": seconds, "memory": memory, "typed": typed}, seconds + 20)
        said = {}
        for name in ("out", "err"):
            path = Path(aside) / name
            said[name] = path.read_bytes()[:MOST_WORDS].decode("utf-8", "replace") if path.is_file() else ""
    return {"ok": not done.get("why") and done.get("code") == 0, "code": done.get("code"), "why": done.get("why") or "", **said}


def _child(order: Dict[str, Any], seconds: float) -> Dict[str, Any]:
    """In a process of its own: whatever happens there, Cepuk goes on."""
    began, said = time.monotonic(), json.dumps(order).encode("ascii")
    try:
        with subprocess.Popen([sys.executable, "-B", str(PROGRAM)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as child:
            while True:
                try:
                    return json.loads(child.communicate(said, timeout=0.5)[0].decode("ascii"))
                except subprocess.TimeoutExpired:
                    said = None  # it has it already
                    if time.monotonic() - began > seconds or progress_runtime.stopped():
                        child.kill()
                        return {"why": TIME}
    except (OSError, ValueError) as error:
        log.warning("the closed Python ended badly after %.1f s: %r", time.monotonic() - began, error)
        return {"why": BROKEN, "told": repr(error)}
