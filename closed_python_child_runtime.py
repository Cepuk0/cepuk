#!/usr/bin/env python3
"""The process in which the closed Python runs, and the pages that are tried: see closed_python_runtime, which starts it. Nothing else imports this file.

It takes one order as JSON and answers with one line of JSON; whatever happens here, Cepuk goes on."""
from __future__ import annotations

import json
import os
import shutil
import sys
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Tuple

from closed_python_runtime import BROKEN, MEMORY, MOST_BYTES, MOST_WORDS, SIZE, TIME


def _engine() -> Any:
    import wasmtime

    config = wasmtime.Config()
    config.epoch_interruption = True
    return wasmtime.Engine(config)


def _build(order: Dict[str, Any]) -> Dict[str, Any]:
    """Turn it into the machine language of this processor, which takes a while, and read its library once."""
    import wasmtime

    place = Path(order["place"])
    engine = _engine()
    (place / "python.machine").write_bytes(wasmtime.Module.from_file(engine, str(place / "python.wasm")).serialize())
    (place / "python.wasm").unlink()
    (place / "work").mkdir()
    return _inside(place, ["-m", "compileall", "-q", "-x", "test|idlelib|tkinter", "/lib", "/more"], place / "work", place, 500, MEMORY,
                   may_change_itself=True)


def _inside(place: Path, words: List[str], folder: Path, aside: Path, seconds: float, memory: int,
            may_change_itself: bool = False, typed: str = "") -> Dict[str, Any]:
    (aside / "tmp").mkdir(exist_ok=True)
    (aside / "in").write_bytes(typed.encode("utf-8"))  # as it is: Windows would end each line with one sign more, and input() hand it on
    return _started(place / "python.machine", ["python", "-I", *([] if may_change_itself else ["-B"]), "-X", "utf8", *words],
                    {**{f"/{name}": (place / name, may_change_itself) for name in ("lib", "more", "room")}, "/tmp": (aside / "tmp", True), "/work": (folder, True)},
                    aside, seconds, memory)


def _page(order: Dict[str, Any]) -> Dict[str, Any]:
    """Try out a page: see page_trial_runtime. It can write nothing but its words."""
    import wasmtime

    machine, aside = Path(order["machine"]), Path(order["aside"])
    if not machine.is_file():
        new = aside / "machine"
        new.write_bytes(wasmtime.Module.from_file(_engine(), order["engine"]).serialize())
        shutil.copy(new, machine.with_suffix(".new"))
        os.replace(machine.with_suffix(".new"), machine)
    (aside / "in").write_bytes(b"")
    return _started(machine, ["qjs", "-m", "/work/trial.js"], {"/work": (Path(order["folder"]), False)}, aside, order["seconds"], order["memory"])


def _started(machine: Path, words: List[str], doors: Dict[str, Tuple[Path, bool]], aside: Path, seconds: float, memory: int) -> Dict[str, Any]:
    """`doors`: what it sees of the computer, by the name it has in there, and whether it may write to it."""
    import wasmtime

    engine = _engine()
    module = wasmtime.Module.deserialize_file(engine, str(machine))
    store = wasmtime.Store(engine)
    store.set_limits(memory_size=memory)
    store.set_epoch_deadline(1)
    world = wasmtime.WasiConfig()
    world.argv = words
    for name, (folder, may_write) in doors.items():
        world.preopen_dir(str(folder), name, may_write)
    world.stdin_file, world.stdout_file, world.stderr_file = (str(aside / name) for name in ("in", "out", "err"))
    store.set_wasi(world)
    linker = wasmtime.Linker(engine)
    linker.define_wasi()
    stopped: Dict[str, str] = {}
    over = threading.Event()

    def watch() -> None:
        end = time.monotonic() + seconds
        while not over.wait(0.3):
            words_said = sum(_size(aside / name) for name in ("out", "err"))
            if time.monotonic() > end or words_said > MOST_WORDS or sum(_held_by(doors[name][0]) for name in ("/work", "/tmp") if name in doors) > MOST_BYTES:
                stopped["why"] = TIME if time.monotonic() > end else SIZE
                engine.increment_epoch()
                if not over.wait(3.0):  # it sleeps, and hears nothing
                    _tell(stopped)
                return

    threading.Thread(target=watch, name="cepuk-closed-watch", daemon=True).start()
    try:
        linker.instantiate(store, module).exports(store)["_start"](store)
        code = 0
    except wasmtime.ExitTrap as end:
        code = end.code
    except (wasmtime.Trap, wasmtime.WasmtimeError) as error:
        return {"why": stopped.get("why") or BROKEN, "told": str(error)[-300:]}
    finally:
        over.set()
    return {"code": code}


def _size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def _held_by(folder: Path) -> int:
    return sum(_size(Path(here) / name) for here, _, names in os.walk(folder) for name in names)


def _tell(done: Dict[str, Any]) -> None:
    """The last word of this process, whatever still runs in it."""
    sys.stdout.write(json.dumps(done))
    sys.stdout.flush()
    os._exit(0)


def _main() -> None:
    order = json.loads(sys.stdin.buffer.read())
    try:
        done = _build(order) if order["do"] == "build" else _page(order) if order["do"] == "page" else _inside(
            Path(order["place"]), ["/room/start.py", order["program"]], Path(order["folder"]), Path(order["aside"]), order["seconds"], order["memory"],
            typed=order["typed"])
    except Exception as error:  # noqa: BLE001
        done = {"why": BROKEN, "told": repr(error)[-300:]}
    _tell(done)


if __name__ == "__main__":
    _main()
