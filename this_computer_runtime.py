"""What Cepuk knows about the computer it lives on: system, memory, graphics card, free disk space
and what takes up the space in the home folder.

A person asks "is there still room on the computer?" and expects an answer, so the facts stand in
the prompt beside the clock. This module only looks, and nothing of it leaves the computer.
"""
from __future__ import annotations

import heapq
import os
import re
import shutil
import stat
import sys
import threading
import time
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple

import install_requirements_runtime
from core_context import APP_ROOT

_GB = 1024 ** 3
_SYSTEMS = {"windows": "Windows, build", "macos": "macOS"}


@lru_cache(maxsize=1)
def _hardware() -> List[str]:
    """What does not change while Cepuk runs; asking the graphics card takes a moment."""
    machine = install_requirements_runtime.detect_machine()
    name = install_requirements_runtime.card_name() or "name not known"
    if machine["unified"]:
        card = f"{name}, shares the memory of the computer"
    elif machine["vram_gb"]:
        card = f"{name}, {machine['vram_gb']:g} GB of its own memory"
    else:
        card = "none found that Cepuk could use"
    return [f"System: {_SYSTEMS.get(machine['os'], 'Linux')} {machine['version']}".strip(),
            f"Processor cores: {machine['cpu_cores']}",
            f"Memory (RAM): {machine['ram_gb']:g} GB in all",
            f"Graphics card: {card}"]


def _disks() -> List[str]:
    lines, seen = [], set()
    for name, place in (("System disk", Path(Path.home().anchor)), ("Disk of the personal files", Path.home()),
                        ("Disk of Cepuk", APP_ROOT)):
        try:
            device, disk = os.stat(place).st_dev, shutil.disk_usage(place)
        except OSError:
            continue
        if device not in seen:
            seen.add(device)
            # a small model reads «887 GB free of 931 GB» as 887 GB taken, so each number has its own word
            lines.append(f"{name}: free {disk.free / _GB:.0f} GB, used {(disk.total - disk.free) / _GB:.0f} GB, "
                         f"size {disk.total / _GB:.0f} GB")
    return lines


def facts() -> str:
    """The computer in a few lines, the free space as it is right now."""
    return "\n".join(_hardware() + _disks())


# ------------------------------------------------------------------ what takes up the space

_LOOK_SECONDS = 60.0
_NOT_ON_THIS_DISK = 0x1000 | 0x400000  # Windows: the file lies in the cloud, only its name is here
_PART = re.compile(r"-\d{5}-of-(\d{5})(?=\.\w+$)")  # a model in several files is of use only as a whole


def _taken(entry: os.stat_result) -> int:
    """The room a file really takes: a half-empty image of a disk or a cloud file is smaller than it says."""
    if getattr(entry, "st_file_attributes", 0) & _NOT_ON_THIS_DISK:
        return 0
    blocks = getattr(entry, "st_blocks", None)
    return entry.st_size if blocks is None else blocks * 512


def _is_link(entry: os.stat_result) -> bool:
    """A link leads somewhere else; on Windows a junction is one too, a OneDrive folder is not."""
    return stat.S_ISLNK(entry.st_mode) or bool(getattr(entry, "st_reparse_tag", 0) & 0x20000000)


class _Look:
    """One look through a folder: the sizes by name, the biggest files, and what stayed unseen."""

    def __init__(self, top: Path, seconds: float) -> None:
        self.top, self.end = str(top), time.monotonic() + seconds
        self.device = os.stat(top).st_dev
        self.sizes: Dict[str, Dict[str, int]] = {}  # folder -> folder in it ("" for its files) -> bytes
        self.files: List[Tuple[int, str]] = []
        self.in_parts: Dict[str, int] = {}  # the same for things that lie in several files
        self.shared: Set[str] = set()  # of these, the ones with a file that another folder has too
        self.unfinished: Set[str] = set()
        self.closed = 0
        self._twice: Set[Tuple[int, int]] = set()  # one file under several names takes its room once

    def _open(self, folder: str) -> List[Tuple[os.DirEntry, os.stat_result]]:
        found = []
        try:
            with os.scandir(folder) as entries:
                for entry in entries:
                    try:
                        found.append((entry, entry.stat(follow_symlinks=False)))
                    except OSError:
                        continue
        except OSError:
            self.closed += 1
        return found

    def _file(self, path: str, entry: os.stat_result) -> int:
        part = _PART.search(path)
        whole = f"{path[:part.start()]}{path[part.end():]} ({int(part[1])} files that belong together)" if part else ""
        if whole and entry.st_nlink > 1:
            self.shared.add(whole)
        if entry.st_nlink > 1:
            if (entry.st_dev, entry.st_ino) in self._twice:
                return 0
            self._twice.add((entry.st_dev, entry.st_ino))
        size = _taken(entry)
        if whole:
            self.in_parts[whole] = self.in_parts.get(whole, 0) + size
            return size
        (heapq.heappush if len(self.files) < 6 else heapq.heappushpop)(self.files, (size, path))
        return size

    def _is_folder(self, entry: os.stat_result) -> bool:
        # another disk or a network share does not fill this one; Windows gives no device here
        return stat.S_ISDIR(entry.st_mode) and entry.st_dev in (0, self.device)

    def run(self) -> None:
        folders = []
        for entry, about in self._open(self.top):
            if _is_link(about):
                continue
            if self._is_folder(about):
                folders.append(entry)
            elif stat.S_ISREG(about.st_mode):
                files = self.sizes.setdefault("", {"": 0})
                files[""] += self._file(entry.path, about)
        waiting = {folder.name: [(folder.path, "")] for folder in folders}
        while waiting and time.monotonic() < self.end:
            # in turns, so that one huge folder does not hide the rest; what is left over goes to the huge ones
            for name in list(waiting):
                now = time.monotonic()
                self._weigh(name, waiting[name], now + max(self.end - now, 0) / (len(waiting) + 1))
                if not waiting[name]:
                    del waiting[name]
        self.unfinished = set(waiting)

    def _weigh(self, name: str, waiting: List[Tuple[str, str]], until: float) -> None:
        sizes = self.sizes.setdefault(name, {"": 0})
        while waiting and time.monotonic() < until:
            folder, inside = waiting.pop()
            for entry, about in self._open(folder):
                if _is_link(about):
                    continue
                if self._is_folder(about):
                    waiting.append((entry.path, inside or entry.name))
                elif stat.S_ISREG(about.st_mode):
                    sizes[inside] = sizes.get(inside, 0) + self._file(entry.path, about)


def _size(number: int) -> str:
    return f"{number / _GB:.1f} GB" if number >= _GB / 10 else f"{number / 1024 ** 2:.0f} MB"


def what_takes_space(path: str = "", seconds: float = _LOOK_SECONDS) -> Dict[str, Any]:
    """The biggest folders and files of the home folder, or of a folder in it. Only names, sizes and dates:
    no file is opened and nothing is changed."""
    home = Path.home().resolve()
    top = (home / os.path.expanduser(str(path or "").strip() or ".")).resolve()
    if not top.is_relative_to(home):
        return {"ok": False, "error": "only the home folder and the folders in it can be looked through"}
    if not top.is_dir():
        return {"ok": False, "error": "there is no such folder in the home folder"}
    look = _Look(top, seconds)
    # A Mac asks on its screen whether Cepuk may look, and waits for as long as nobody answers.
    worker = threading.Thread(target=look.run, daemon=True)
    worker.start()
    worker.join(seconds + 15)
    if worker.is_alive():
        return {"ok": False, "error": "looking through the folders did not come to an end; perhaps the system "
                                      "asks on the screen of the computer whether Cepuk may look into them"}
    return {"ok": True, "text": _told(look, top, "" if top == home else top.relative_to(home).as_posix())}


def _in_use(top: Path) -> Set[str]:
    """What running programs hold open or were started with, below this folder. Only Linux tells it,
    and only about the programs of the same person."""
    below, used = f"{top}{os.sep}", set()
    for process in Path("/proc").glob("[0-9]*") if sys.platform == "linux" else ():
        named = []
        try:
            named += (process / "cmdline").read_text(errors="replace").split("\0")
            named += [line.split(None, 5)[-1] for line in (process / "maps").read_text(errors="replace").splitlines()]
            links = list((process / "fd").iterdir())
        except OSError:
            links = []  # the program of somebody else, or it has just ended
        for link in links:
            try:
                named.append(os.readlink(link))
            except OSError:
                continue  # closed in the meantime
        used.update(path[len(below):] for path in named if path.startswith(below))
    return used


def _changed(path: str) -> str:
    """When this file was last changed; nothing for a model of several files or one that has gone."""
    try:
        return f", changed {datetime.fromtimestamp(os.lstat(path).st_mtime):%Y-%m-%d}"
    except (OSError, ValueError, OverflowError):
        return ""


def _told(look: _Look, top: Path, name: str) -> str:
    totals = {folder: sum(inside.values()) for folder, inside in look.sizes.items()}
    lines = [f"{f'Folder {name}' if name else 'Home folder'}: {_size(sum(totals.values()))} in all"
             + (" (at least, the time was not enough for everything)" if look.unfinished else "")]
    named = set()  # the folders told below, as they stand in the paths
    for folder in heapq.nlargest(12, totals, key=totals.get):
        inside = {part: size for part, size in look.sizes[folder].items() if part and size >= _GB / 10}
        most = heapq.nlargest(4, inside, key=inside.get)
        named.update(f"{folder}/{part}" for part in most)
        parts = ", ".join(f"{part} {_size(inside[part])}" for part in most)
        lines.append(f"- {folder or 'files lying directly in it'}: "
                     + ("at least " if folder in look.unfinished else "") + _size(totals[folder])
                     + (f" (in it: {parts})" if parts else ""))
    if len(totals) > 12:
        lines.append(f"- {len(totals) - 12} more, all smaller")
    files = heapq.nlargest(8, look.files + [(size, path) for path, size in look.in_parts.items()])
    if files:
        lines.append("Biggest files: " + "; ".join(
            f"{Path(path).relative_to(top).as_posix()} {_size(size)}{_changed(path)}"
            + (", shares a file with another one" if path in look.shared else "") for size, path in files))
    used = _in_use(top)
    if used:
        wholes = {_PART.sub("", path) for path in used}
        busy = [path for path in (Path(path).relative_to(top).as_posix() for _, path in files)
                if re.sub(r" \(\d+ files that belong together\)$", "", path) in wholes]
        around = sorted(place for place in named if any(path.startswith(place + "/") for path in used)
                        and not any(path.startswith(place + "/") for path in busy))
        lines.append("Running programs work right now with: " + (", ".join(busy) or "none of these files")
                     + (f"; and with something in: {', '.join(around)}" if around else "")
                     + ". Never advise to delete that")
    if look.closed:
        lines.append(f"{look.closed} folders are closed to Cepuk and are not counted")
    lines += _disks()
    lines.append("Only names, sizes and dates were seen, no file was opened. They do not show whether something is "
                 "still needed" + ("" if used else ", and whether a program uses it right now was not seen")
                 + ": say what it looks like and what the person should check first. Programs also keep things they "
                 "work with in caches (models for speech, for example), so call nothing safe or free of risk; only "
                 "the trash is. Unasked, write no commands, neither rm nor one that cleans a cache. If the person "
                 "wants one certain file gone, call propose_trash for it, also when it is not named above: only the biggest "
                 "are named here, and propose_trash looks whether it is there. Its path is written from the "
                 "home folder; for a folder say how to remove it in the file manager.")
    return "\n".join(lines)
