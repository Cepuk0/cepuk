#!/usr/bin/env python3
"""A program that lies among the files is started from the talk: on a phone, and where the person has no Python.

It runs in the closed Python. When it asks for something, it ends there and the page shows its words with a line to
write in; with each answer it begins anew and gets all the lines written so far. So nothing waits here for a person,
and the same chance numbers come again, because each talk with a program has a number of its own for them."""
from __future__ import annotations

import hashlib
import re
import shutil
import tempfile
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

import closed_python_runtime as closed
import made_files_runtime
import made_formulas_runtime
import made_pages_runtime
import workshop_runtime

PLAYER = ".cepuk_player.py"
WANTS_MORE = 75
MOST_LINES, LONGEST_LINE = 300, 2000
MOST_SHOWN = 20000
_ONE_AT_A_TIME = threading.Lock()  # each may take half a gigabyte of memory

_BEGINS = '''import builtins, os, random, sys
os.remove(sys.argv[0])

def _asked(prompt=""):
    print(prompt, end="", flush=True)
    line = sys.stdin.readline()
    if not line:
        sys.stderr.flush()
        os._exit({more})
    print(line, end="")
    return line.rstrip("\\n")

builtins.input = _asked
random.seed({chance})
sys.argv = [{name!r}]
with open({name!r}, encoding="utf-8") as file:
    text = file.read()
exec(compile(text, {name!r}, "exec"), {{"__name__": "__main__", "__file__": {name!r}}})
'''


def can_run(path: Path) -> bool:
    """Whether the person can start it: not a program that a page beside it starts, for it waits for the data of the page."""
    return path.suffix.lower() == ".py" and closed.ready() and not any(
        path.name in made_pages_runtime.programs_of(page.read_text(encoding="utf-8", errors="replace")) for page in path.parent.glob("*.html"))


def _own_folder(root: Path, path: Path) -> Path:
    """Where the program keeps its files: a made one has a folder of its own already."""
    import workshop_tool_runtime

    made = root / workshop_tool_runtime.FOLDER
    return path.parent if made in path.parent.parents else made / path.stem


def _marks(folder: Path) -> Dict[str, str]:
    return {one.relative_to(folder).as_posix(): hashlib.sha256(one.read_bytes()).hexdigest() for one in sorted(folder.rglob("*"))
            if one.is_file() and not one.is_symlink() and "__pycache__" not in one.parts and one.stat().st_size <= workshop_runtime.MOST_FILE}


def _beside_it(project: str, path: Path, own: Path, words: str) -> List[Path]:
    """The files it may need: those in its own folder, and those of the person that it or the person names."""
    near = [one for one in sorted(own.iterdir()) if one.is_file() and not one.is_symlink() and not one.name.startswith(".")] if own.is_dir() else []
    names = {one.name.casefold() for one in near}
    far = [one for one in made_files_runtime.named_in(project, words) if one.name.casefold() not in names | {path.name.casefold()}]
    return [one for one in (*near, *far) if one != path and one.stat().st_size <= workshop_runtime.MOST_FILE]


def _kept(own: Path, folder: Path, before: Dict[str, str], program: str) -> List[Path]:
    """What it wrote goes into its folder under the names it gave, as it would on a computer: there it finds it next time."""
    new = [name for name, mark in _marks(folder).items() if before.get(name) != mark and name != program and not Path(name).name.startswith(".")]
    for name in new[:workshop_runtime.MOST_KEPT]:
        (own / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(folder / name, own / name)
        made_formulas_runtime.with_results(own / name)
    return [own / name for name in new[:workshop_runtime.MOST_KEPT]]


def run(project: str, root: Path, path: Path, lines: List[str], chance: int, brought: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """One start with the lines written so far. "said": its words with those lines; "asks": it waits for the next one;
    "why": why it ended badly, with "error" as Python tells it; "files": what it made. `brought`: texts that lie there
    for this start only, by the names of their files."""
    typed = "".join(re.sub(r"[\r\n]+", " ", line)[:LONGEST_LINE] + "\n" for line in lines[:MOST_LINES])
    own, root = _own_folder(root.resolve(), path), root.resolve()
    with _ONE_AT_A_TIME, tempfile.TemporaryDirectory(prefix="cepuk-program-") as name:
        folder = Path(name)
        workshop_runtime.put_in(path, folder)
        text = (folder / path.name).read_text(encoding="utf-8", errors="replace")
        for one in _beside_it(project, path, own, f"{text}\n{typed}"):
            workshop_runtime.put_in(one, folder)
        for own_name, brought_text in (brought or {}).items():
            (folder / own_name).write_text(brought_text, encoding="utf-8")
        before = _marks(folder)
        (folder / PLAYER).write_text(_BEGINS.format(more=WANTS_MORE, chance=int(chance), name=path.name), encoding="utf-8")
        ran = closed.run(folder, PLAYER, typed=typed)
        asks = ran["code"] == WANTS_MORE and not ran["why"]
        for own_name in brought or {}:  # it was only lent to the program: what became of it is no result
            (folder / own_name).unlink(missing_ok=True)
        files = _kept(own, folder, before, path.name) if ran["ok"] else []
    error = "" if ran["ok"] or asks else next((line for line in reversed(ran["err"].splitlines()) if re.match(r"\w+(?:\.\w+)*: ", line)), "")
    return {"said": ran["out"][-MOST_SHOWN:], "asks": asks, "why": "" if ran["ok"] or asks else ran["why"] or "error", "error": error[:300],
            "files": [made_files_runtime.card(root, one) for one in files]}
