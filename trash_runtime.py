"""Puts one file of the person into the trash of the computer, after their yes.

Never deletes: where the system has no trash for a file, the file stays where it is and the person
hears why. Everything is looked at twice, before the question and again after the yes: between the
two a file can be replaced, opened or grow.
"""
from __future__ import annotations

import os
import re
import secrets
import stat
import tempfile
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Tuple
from urllib.parse import quote

import computer_system_runtime as system
import this_computer_runtime as computer
from core_context import APP_ROOT, PROJECTS_ROOT, project_dir

NOT_OWNER = "Only the owner can have files put into the trash"
NOT_THERE = "There is no such file in the home folder"
NOT_FOUND = "No such file here, on the desktop, in downloads or beside them"
ONLY_MY_OWN = "Only files in the folder of Cepuk can be moved, and this one is not there"
NOT_THE_PERSONS = "Only the person's own files in the home folder can go to the trash"
A_FOLDER = "This is a folder, only single files go to the trash"
IN_PARTS = "This is one of several files that belong together"
IN_USE = "A program is working with this file right now"
CHANGED = "The file is not the same as at the question"
NO_TRASH = "There is no trash for this file"

_OF_PROGRAMS = ("appdata", "library", "snap")  # folders in the home folder that belong to programs
_HIDDEN = 0x2 | 0x4  # Windows: hidden, or a file of the system
_NAMES = 60


# ------------------------------------------------------------------ which file

def _home() -> Path:
    return Path.home().resolve()


def _persons_file(path: str) -> Tuple[Path, os.stat_result]:
    """The file behind a path as a person or a model writes it; ValueError when it is not one to touch."""
    home = _home()
    named = home / os.path.expanduser(str(path or "").strip() or ".")
    place = named.parent.resolve() / named.name  # a link itself is not followed
    if not place.is_relative_to(home) or place == home:
        raise ValueError(NOT_THE_PERSONS)
    parts = place.relative_to(home).parts
    if (any(part.startswith(".") for part in parts) or parts[0].lower() in _OF_PROGRAMS
            or any(place.is_relative_to(own.resolve()) for own in (APP_ROOT, PROJECTS_ROOT))):
        raise ValueError(NOT_THE_PERSONS)
    try:
        about = os.lstat(place)
        str(place).encode("utf-8")
    except (OSError, ValueError) as exc:
        raise ValueError(NOT_THERE) from exc
    if stat.S_ISDIR(about.st_mode):
        raise ValueError(A_FOLDER)
    attributes = getattr(about, "st_file_attributes", 0)
    if (computer._is_link(about) or not stat.S_ISREG(about.st_mode)
            or attributes & (_HIDDEN | computer._NOT_ON_THIS_DISK)):
        raise ValueError(NOT_THE_PERSONS)
    if computer._PART.search(place.name):
        raise ValueError(IN_PARTS)
    if _in_use(place):
        raise ValueError(IN_USE)
    return place, about


def _in_use(place: Path) -> bool:
    """Is a program working with it? Windows says so itself when the file is to be moved."""
    if system._system() == "macos":
        return bool(system._run(["/usr/sbin/lsof", "-t", "--", str(place)])[1])
    return place.name in computer._in_use(place.parent)


def offer(path: str) -> Dict[str, Any]:
    """What the plan has to know of the file, so that after the yes it is surely the same one."""
    place, about = _persons_file(path)
    return {"path": place.relative_to(_home()).as_posix(), "size": about.st_size,
            "changed": about.st_mtime_ns, "inode": about.st_ino}


def _folders() -> List[Path]:
    """The home folder and the folders a person sees in it; Windows may keep the desktop in OneDrive."""
    found = [_home()]
    for folder in found:
        if folder == _home() or (folder.parent == _home() and folder.name.lower().startswith("onedrive")):
            try:
                found += sorted(Path(entry.path) for entry in os.scandir(folder)
                                if entry.is_dir(follow_symlinks=False) and not entry.name.startswith(".")
                                and entry.name.lower() not in _OF_PROGRAMS)
            except OSError:
                continue
    return found


def offers(path: str) -> List[Dict[str, Any]]:
    """The file that is meant: the one at this path, else every file of exactly this name in the
    folders a person sees. A person says «from downloads», a model writes a folder of its own."""
    def same(name: str) -> str:
        return unicodedata.normalize("NFC", name).casefold()

    try:
        return [offer(path)]
    except ValueError as exc:
        refused = exc
    if str(refused) != NOT_THERE:
        raise refused
    name, cards = same(Path(str(path).strip()).name), []
    for folder in _folders():
        try:
            names = [entry for entry in os.listdir(folder) if same(entry) == name]
        except OSError:
            continue
        for entry in names:
            try:
                cards.append(offer(str(folder / entry)))
            except ValueError as exc:
                refused = exc
    if not cards:
        raise refused
    return cards


def _offers_said(path: str) -> List[Dict[str, Any]]:
    """A small model takes the word before the name for a part of it: «Bitte a.zip», «Leg a.zip»."""
    import small_model_runtime

    try:
        return offers(path)
    except ValueError as exc:
        folder, name = os.path.split(path)
        if str(exc) != NOT_THERE or " " not in name.strip() or not small_model_runtime.active():
            raise
        try:
            return offers(os.path.join(folder, name.split(None, 1)[1]))
        except ValueError:
            raise exc from None


def _names_a_trash(target: Any) -> bool:
    """Small models plan "into the trash" as a move to a folder they call so."""
    parts = [part.strip(" $.").casefold() for part in re.split(r"[/\\\\]", str(target or ""))]
    return any(part in ("bin", "recycle.bin") or part.startswith(("trash", "recycle", "корзин", "papierkorb"))
               for part in parts)


def instead_of_deleting(project: str, user_id: str, actions: List[Dict[str, Any]]) -> Tuple[
        List[Dict[str, Any]], List[str], List[Dict[str, Any]]]:
    """A plan that deletes what is not in Cepuk's folder means a file of the person. That one goes to
    the trash, or the person hears why not, before any question: nobody says yes to nothing.

    The plan as it can be done, the files that need a question of their own, and what is refused."""
    import mission_runtime

    if any(a.get("name") not in ("delete_file", "delete_dir", "move_file") or (a.get("args") or {}).get("mount", "files") != "files"
           for a in actions):
        return actions, [], []
    own = (project_dir(project) / "files").resolve()
    kept: List[Dict[str, Any]] = []
    cards: Dict[str, Dict[str, Any]] = {}
    refused: List[Dict[str, Any]] = []
    made = {(a.get("args") or {}).get("dst") for a in actions}
    for action in actions:
        args = action.get("args") or {}
        moves = action["name"] == "move_file"
        path = str(args.get("src" if moves else "path") or "").strip()
        place = own / path
        if place.is_relative_to(own) and (not path or ".." in place.parts or path in made
                                         or os.path.lexists(place)):
            kept.append(action)
            continue
        if moves and not _names_a_trash(args.get("dst")):
            refused.append({"action": {"name": "move_file", "args": {"path": path}}, "error": ONLY_MY_OWN})
            continue
        try:
            if not str(user_id or "").strip() or not mission_runtime.is_owner(project, user_id):
                raise ValueError(NOT_OWNER if len(Path(path).parts) > 1 else "Not a file")
            cards.update((card["path"], card) for card in _offers_said(path))
        except ValueError as exc:
            why = str(exc)
            if why == NOT_THERE:
                why = NOT_FOUND if action["name"] == "delete_file" else "Not a directory"
            refused.append({"action": action, "error": why})
    found = list(cards.values())
    return (kept + [{"name": "trash_file", "args": card} for card in found[:1]],
            [shown_path(card) for card in found[1:]], refused)


def names_near(path: str) -> str:
    """What lies in the nearest folder that exists, for a name that was not quite right."""
    home = _home()
    folder = (home / os.path.expanduser(str(path or "").strip() or ".")).resolve().parent
    while folder.is_relative_to(home) and not folder.is_dir():
        folder = folder.parent
    if not folder.is_relative_to(home) or any(part.startswith(".") for part in folder.relative_to(home).parts):
        return ""
    try:
        names = sorted(entry.name + ("/" if entry.is_dir() else "") for entry in folder.iterdir()
                       if not entry.name.startswith("."))
    except OSError:
        return ""
    more = f" and {len(names) - _NAMES} more" if len(names) > _NAMES else ""
    where = folder.relative_to(home).as_posix()
    return f"{'home folder' if where == '.' else where}: {', '.join(names[:_NAMES]) or 'empty'}{more}"


# ------------------------------------------------------------------ into the trash

def _linux_trash(place: Path) -> None:
    """The trash of the desktop as freedesktop.org describes it: the file, and beside it a note
    from where it came, so that the file manager can put it back."""
    data = os.environ.get("XDG_DATA_HOME") or ""
    trash = (Path(data) if os.path.isabs(data) else Path.home() / ".local" / "share") / "Trash"
    try:
        for folder in (trash / "files", trash / "info"):
            folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        if os.stat(trash / "files").st_dev != os.lstat(place).st_dev:
            raise ValueError(NO_TRASH)
        name, short = place.name, f"{place.stem[:50]}.{{}}{place.suffix[:9]}"
        if len(os.fsencode(name)) > 240:  # the note has a longer name than the file
            name = short.format(secrets.token_hex(3))
        while True:
            note = trash / "info" / f"{name}.trashinfo"
            try:
                if os.path.lexists(trash / "files" / name):
                    raise FileExistsError
                with open(note, "x", encoding="ascii") as handle:
                    handle.write(f"[Trash Info]\nPath={quote(str(place))}\n"
                                 f"DeletionDate={datetime.now():%Y-%m-%dT%H:%M:%S}\n")
                break
            except FileExistsError:
                name = short.format(secrets.token_hex(3))
        try:
            os.rename(place, trash / "files" / name)
        except OSError:
            note.unlink()
            raise
    except OSError as exc:
        raise ValueError(NO_TRASH) from exc


_MAC_TRASH = """ObjC.import('Foundation');
function run(argv) {
  const file = $.NSURL.fileURLWithPath(argv[0]);
  if (!$.NSFileManager.defaultManager.trashItemAtURLResultingItemURLError(file, null, null)) throw new Error('no');
}"""


def _mac_trash(place: Path) -> None:
    system._run(["osascript", "-l", "JavaScript", "-e", _MAC_TRASH, str(place)])
    if os.path.lexists(place):
        raise ValueError(NO_TRASH)


def _shell_delete(place: Path) -> int:
    """Asks Windows to move the file to its trash, without a window; 0 when it says it is done."""
    import ctypes
    from ctypes import wintypes

    class Operation(ctypes.Structure):
        _fields_ = [("window", wintypes.HWND), ("what", wintypes.UINT), ("source", ctypes.c_void_p),
                    ("target", ctypes.c_void_p), ("flags", wintypes.WORD), ("aborted", wintypes.BOOL),
                    ("names", ctypes.c_void_p), ("title", ctypes.c_void_p)]

    source = ctypes.create_unicode_buffer(f"{place}\0")  # a list of paths, closed by an empty one
    silent, no_question, undo, no_error = 0x4, 0x10, 0x40, 0x400
    order = Operation(None, 3, ctypes.addressof(source), None, silent | no_question | undo | no_error, 0, None, None)
    started = ctypes.windll.ole32.CoInitializeEx(None, 2) >= 0
    try:
        return ctypes.windll.shell32.SHFileOperationW(ctypes.byref(order)) or int(order.aborted)
    finally:
        if started:
            ctypes.windll.ole32.CoUninitialize()


def _lies_in_bin(place: Path, about: os.stat_result) -> bool:
    for found in Path(place.anchor, "$Recycle.Bin").glob("*/$R*"):
        try:
            if os.path.samestat(os.lstat(found), about):
                return True
        except OSError:
            continue
    return False


def _windows_trash(place: Path) -> None:
    """Windows deletes for good, without a word, what is too big for its trash. So the file gets a
    second name first, which is taken away only when the file is found in the trash."""
    about = os.lstat(place)
    net = Path(tempfile.gettempdir(), f"cepuk-{secrets.token_hex(8)}{place.suffix}")
    try:
        os.link(place, net)
    except OSError as exc:
        raise ValueError(NO_TRASH) from exc
    code = _shell_delete(place)
    if os.path.lexists(place):
        os.unlink(net)
        raise ValueError(IN_USE if code == 32 else NO_TRASH)
    if not _lies_in_bin(place, about):
        os.rename(net, place)
        raise ValueError(NO_TRASH)
    os.unlink(net)


def tool_trash_file(project: str, user_id: str, path: str, size: int, changed: int, inode: int) -> str:
    """`user_id` is who said yes, not who stands in the plan."""
    import mission_runtime

    if not str(user_id or "").strip() or not mission_runtime.is_owner(project, user_id):
        raise ValueError(NOT_OWNER)
    place, about = _persons_file(path)
    if (about.st_size, about.st_mtime_ns, about.st_ino) != (size, changed, inode):
        raise ValueError(CHANGED)
    {"windows": _windows_trash, "macos": _mac_trash, "linux": _linux_trash}[system._system()](place)
    return f"IN_TRASH {path}"


def validate_trash(args: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(args.get("path"), str) or not args["path"].strip():
        raise ValueError("Missing/invalid args.path")
    for key in ("size", "changed", "inode"):
        if type(args.get(key)) is not int:
            raise ValueError(CHANGED)  # a plan that does not say which file was shown
    return {key: args[key] for key in ("path", "size", "changed", "inode")}


# ------------------------------------------------------------------ in the words of the person

_WORDS = {
    "ru": ("уберу в корзину файл {file} ({size}, изменён {day})",
           "файл {file} теперь в корзине. Вернуть его можно оттуда; место освободится, когда корзину очистят"),
    "de": ("lege die Datei {file} in den Papierkorb ({size}, geändert am {day})",
           "die Datei {file} liegt jetzt im Papierkorb. Von dort lässt sie sich zurückholen; der Platz wird "
           "erst frei, wenn der Papierkorb geleert wird"),
    "en": ("move the file {file} to the trash ({size}, changed on {day})",
           "the file {file} is now in the trash. It can be put back from there; the space becomes free only "
           "when the trash is emptied"),
}
_UNITS: Dict[str, List[str]] = {"ru": ["Б", "КБ", "МБ", "ГБ"], "de": ["B", "KB", "MB", "GB"], "en": ["B", "KB", "MB", "GB"]}


def shown_path(args: Dict[str, Any]) -> str:
    """The whole path from the home folder; a sign nobody can see could make one name look like another."""
    return "".join(sign if sign.isprintable() else "?" for sign in str(args.get("path") or ""))


def _shown_size(number: int, lang: str) -> str:
    step = 0
    while number >= 1024 and step < 3:
        number, step = number / 1024, step + 1
    text = f"{number:.1f}" if step and number < 10 else f"{number:.0f}"
    return f"{text if lang == 'en' else text.replace('.', ',')} {_UNITS[lang][step]}"


def _told(args: Dict[str, Any], language: str, which: int) -> str:
    lang = language if language in _WORDS else "en"
    day = datetime.fromtimestamp(int(args.get("changed") or 0) / 1e9)
    return _WORDS[lang][which].format(
        file=shown_path(args), size=_shown_size(int(args.get("size") or 0), lang),
        day=f"{day:%Y-%m-%d}" if lang == "en" else f"{day:%d.%m.%Y}")


def will_do(args: Dict[str, Any], language: str) -> str:
    return _told(args, language, 0)


def was_done(args: Dict[str, Any], language: str) -> str:
    return _told(args, language, 1)
