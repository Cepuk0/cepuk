#!/usr/bin/env python3
"""Files that an answer brings: which ones the person can download, and whether a file it tells of is really there."""

from __future__ import annotations

import glob
import json
import re
import time
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

import cepuk_settings_runtime
import context_runtime
import infra.db as dbi
from chat_honesty_runtime import _A_FILE_NAME, _NOT_DONE, _SENTENCE_END, template_language
from infra.tool_runtime import _get_root, own_name, safe_join

MOST_FILES = 3000
MOST_CARDS = 6
# How long a file counts as the last one made.
LATELY = 24 * 3600

MAKES = {"write_file": "path", "make_table": "path", "move_file": "dst", "copy_file": "dst", "workshop": "makes"}

NOT_MADE = "it says that a file was made, but there is no such file: only an action makes one"
# Said of an answer that names such a file. Whether the answer tells it rightly the model judges, not a list of words.
NOT_THERE = ("(Note of the program, not of the person: there is no {names}, on this computer or on any other: it was never made or is gone. Answer the "
             "person anew with that in mind, in the same form. If your answer says so already, send it once more as it is.)")
# The same while a new plan for that file waits: starts like NOT_THERE, so it is told to the model the same way.
NOT_THERE_YET = ("(Note of the program, not of the person: there is no {names} yet: the last try failed, and the plan that waits makes it only after a yes of "
                 "the person. Answer the person anew with that in mind, in the same form. If your answer says so already, send it once more as it is.)")
NO_FILE_YET = {
    "ru": "Файла пока нет: я его ещё не сделал.",
    "de": "Die Datei gibt es noch nicht: Ich habe sie noch nicht erstellt.",
    "en": "There is no file yet: I have not made it.",
}
FILE_IS = {"ru": "Файл на компьютере:", "de": "Datei auf dem Computer:", "en": "File on the computer:"}
LIES_IN = {"ru": "Папка на компьютере:", "de": "Ordner auf dem Computer:", "en": "Folder on the computer:"}
# «The file is ready» without a name, after an earlier one was made: which of the two is meant only the words before
# tell, so both are said as they are.
NO_NEW_FILE = {
    "ru": "Нового файла пока нет. Последний, который я сделал: {name}.",
    "de": "Eine neue Datei gibt es noch nicht. Die letzte, die ich erstellt habe: {name}.",
    "en": "There is no new file yet. The last one I made: {name}.",
}

_FILE = re.compile(r"\bфайл\w*|\b(?:datei(?:en)?|files?|spreadsheet|workbook)\b|\b(?:excel|word|pdf)-?datei|\.(?:xlsx?|csv|docx?|pdf|txt|md|ods)\b", re.I)
_TABLE = re.compile(r"\bтаблиц\w*|\b(?:excel-?)?tabellen?\b|\btable\b", re.I)
_I_MADE = re.compile(
    r"(?<!ты )(?<!вы )(?<!он )(?<!она )\b(?:созда|сдела|подготови|сохрани|сгенерирова|записа|состави|сформирова)ла?\b"
    r"|\b(?:habe?|hab)\b.*\b(?:erstellt|angelegt|erzeugt|gespeichert|gemacht|vorbereitet|geschrieben)\b"
    r"|\b(?:i|i've)\b.*\b(?:created|made|saved|generated|prepared|written|built)\b", re.I)
_IS_READY = re.compile(
    r"^\W*(?:(?:твой|ваш|новый|готовый|твоя|ваша|новая|все|оба)\s+)?(?:excel[- ])?(?:файлы?|таблиц[аы])\b.{0,80}\b(?:готов|создан|сохран[её]н|сделан)[аоы]?\b"
    r"|^\W*(?:die|deine|ihre|eine)?\s*(?:neue\s+)?(?:excel-?)?(?:datei(?:en)?|tabellen?)\b.{0,80}\b(?:ist|sind|wurden?|liegt|liegen)\b.{0,80}\b(?:fertig|bereit|erstellt|gespeichert)\b"
    r"|^\W*(?:the|your|a)?\s*(?:new\s+)?(?:excel\s+)?(?:files?|tables?|spreadsheets?|workbooks?)\b.{0,80}\b(?:is|are|was|were|has been|have been)\b.{0,80}\b(?:ready|created|saved|generated)\b", re.I)
_IN_GENERAL = re.compile(
    r"\b(?:если|когда|чтобы|можно|нужно|надо|будет|будут|бы|обычно|автоматически|по умолчанию|wenn|falls|sobald|normalerweise|"
    r"automatisch|standardmäßig|if|when|once|should|could|would|will|usually|automatically|by default)\b|\bdu\b.*\bhast\b", re.I)
# A link to a place only the maker of the words knows.
_MADE_UP_LINK = re.compile(r"\]\((?:sandbox:|file:|attachment:|/mnt/|/home/|[A-Za-z]:\\)", re.I)


def _persons_files(project: str) -> Iterator[Path]:
    """The files of the person, without what the program keeps for itself."""
    root = _get_root(project, "files").resolve()
    folders, seen = [root], 0
    while folders and seen < MOST_FILES:
        try:
            inside = sorted(folders.pop(0).iterdir())
        except OSError:
            continue
        for path in inside:
            if path.name.startswith(".") or path.is_symlink() or own_name(project, path):
                continue
            if path.is_dir():
                folders.append(path)
            elif path.is_file():
                seen += 1
                yield path


def card(root: Path, path: Path) -> Dict[str, Any]:
    import program_run_runtime

    return {"name": path.name, "path": path.relative_to(root).as_posix(), "size": path.stat().st_size,
            **({"runs": True} if program_run_runtime.can_run(path) else {})}


def _made_by(project: str, calls: Any) -> List[Path]:
    """The files these steps of the program made or put somewhere, as far as they are there."""
    root, found = _get_root(project, "files"), []
    for call in calls or []:
        action = call.get("action") or {}
        if "error" in call or action.get("name") not in MAKES:
            continue
        names = [(action.get("args") or {}).get(MAKES[action["name"]])]
        try:
            if action["name"] in ("make_table", "workshop"):
                told = json.loads(call.get("output") or "{}")
                names = told.get("paths") or [told.get("path")]
            paths = [safe_join(root, str(name or "")) for name in names]
        except ValueError:
            continue
        found += [path for path in paths if path.is_file() and not own_name(project, path)]
    return found


def _at_its_place(path: Path, words: str) -> bool:
    """Whether words that name this file mean this one: a name said with a folder before it is the file in that folder."""
    before = re.findall(rf"(?:([^\s/\\`\"'«»()]+)[/\\])?(?<![\w.\-]){re.escape(path.name.casefold())}(?![\w\-]|\.\w)", words.casefold())
    return any(not folder or "." in folder or path.parent.name.casefold().endswith(folder) for folder in before)


def named_in(project: str, words: str) -> List[Path]:
    """The files of the person that these words name. Of two files with one name the newer one is meant."""
    words, named = words.casefold(), {}
    for path in _persons_files(project) if "." in words else ():
        name = path.name.casefold()
        if "." in name and name in words and re.search(rf"(?<![\w.\-]){re.escape(name)}(?![\w\-]|\.\w)", words) and _at_its_place(path, words):
            if name not in named or path.stat().st_mtime > named[name].stat().st_mtime:
                named[name] = path
    return list(named.values())


def files_of(project: str, result: Dict[str, Any], message: str) -> List[Dict[str, Any]]:
    """The files to put under an answer: those it made, and those of the person that it names."""
    root = _get_root(project, "files").resolve()
    found = _made_by(project, result.get("tool_calls"))
    reply = str(result.get("reply") or "").casefold()
    if not found and not result.get("needs_approval") and "." in reply:
        brought = {Path(match.group(1).strip()).name.casefold()
                   for match in context_runtime.ATTACHMENT_MARKER_RE.finditer(message or "")}
        found = [path for path in named_in(project, reply) if path.name.casefold() not in brought]
    cards = [card(root, path) for path in dict.fromkeys(found)]
    return cards if len(cards) <= MOST_CARDS else []


def _done_lately(project: str) -> List[Dict[str, Any]]:
    """The deeds of the last day, the newest first."""
    conn = dbi.db_conn(project)
    try:
        rows = conn.execute("SELECT actions_json FROM action_sets WHERE status='done' AND ts>=? ORDER BY id DESC LIMIT 200",
                            (time.time() - LATELY,)).fetchall()
    finally:
        conn.close()
    return [one for row in rows for one in reversed(json.loads(row["actions_json"] or "[]"))]


def never_came(project: str, reply: str) -> str:
    """What the model hears when its answer names a file that a plan of the last day was to make and that is not there;
    "" for any other answer. A plan that waits may speak of its file, unless a try at it has failed already."""
    conn = dbi.db_conn(project)
    try:
        rows = conn.execute("SELECT status, actions_json FROM action_sets WHERE ts>=? AND status IN ('done','failed','canceled','pending','planned')",
                            (time.time() - LATELY,)).fetchall()
    finally:
        conn.close()
    wished: Dict[bool, set] = {True: set(), False: set()}  # by whether the plan still waits
    for row in rows:
        for action in json.loads(row["actions_json"] or "[]"):
            names = (action.get("args") or {}).get(MAKES.get(action.get("name"), "")) or []
            wished[row["status"] in ("pending", "planned")] |= {Path(str(name)).name for name in ([names] if isinstance(names, str) else names)}
    missing = [name for name in sorted(wished[False]) if "." in name
               and re.search(rf"(?<![\w.\-]){re.escape(name.casefold())}(?![\w\-]|\.\w)", reply.casefold())]
    there = {path.name.casefold() for path in _persons_files(project)} if missing else set()
    missing = [name for name in missing if name.casefold() not in there]
    waits = [name for name in missing if name in wished[True]]
    return (NOT_THERE_YET if waits else NOT_THERE).format(names=", ".join(waits or missing)) if missing else ""


def already_continued(project: str) -> set:
    """The tables from which a new one was made: the talk has gone on with that one."""
    return {place_of(project, one["args"]["source"]) for one in _done_lately(project)
            if one.get("name") == "make_table" and (one.get("args") or {}).get("source")}


def last_made(project: str) -> Optional[Path]:
    """The file this program made last, when it is still there."""
    for action in _done_lately(project):
        made = _made_then(project, action)
        if made:
            return made
    return None


def place_of(project: str, said: str) -> str:
    """Where the file lies that a model names without its folder; as it was said when no file has that name."""
    root = _get_root(project, "files").resolve()
    try:
        if safe_join(root, said).is_file():
            return said
    except ValueError:
        return said
    same = [path for path in _persons_files(project) if path.name.casefold() == Path(said).name.casefold()]
    return max(same, key=lambda one: one.stat().st_mtime).relative_to(root).as_posix() if same else said


def newest_from(project: str, source: str) -> str:
    """The last table that was made from this one, or from one made from it; "" when there is none."""
    root, start = _get_root(project, "files").resolve(), place_of(project, source)
    newest = start
    for action in reversed(_done_lately(project)):
        if action.get("name") == "make_table" and place_of(project, str((action.get("args") or {}).get("source") or "?")) == newest:
            made = _made_then(project, action)
            newest = made.resolve().relative_to(root).as_posix() if made else newest
    return "" if newest == start else newest


def _made_then(project: str, action: Dict[str, Any]) -> Optional[Path]:
    """The file of one deed, as far as it is there."""
    root = _get_root(project, "files")
    if action.get("name") == "workshop":
        name = ((action.get("args") or {}).get("makes") or [""])[0]
        there = [one for one in root.glob(f"workshop/*/{glob.escape(name)}") if one.is_file()] if name else []
        return max(there, key=lambda one: one.stat().st_mtime) if there else None
    if action.get("name") in MAKES:
        try:
            path = safe_join(root, str((action.get("args") or {}).get(MAKES[action["name"]]) or ""))
            # A table never takes the place of another file: the second «sum.xlsx» is «sum (2).xlsx».
            beside = re.compile(re.escape(path.stem) + r"(?: \(\d+\))?" + re.escape(path.suffix), re.I)
            there = [one for one in path.parent.iterdir() if one.is_file() and beside.fullmatch(one.name)
                     and not own_name(project, one)]
        except (ValueError, OSError):
            return None
        if there:
            return max(there, key=lambda one: one.stat().st_mtime)
    return None


def not_made(project: str) -> str:
    """What is wrong with words about a file that this answer did not make, said to the model."""
    last = last_made(project)
    return NOT_MADE + (f". The last file that really was made is {last.name}, for an earlier wish: if the person asks "
                       "about that one, answer with its name; if they want a new file, use mode plan" if last else "")


def with_the_place(project: str, calls: Any, reply: str, language: Optional[str]) -> str:
    """The words about what was done, and where on this computer the made files lie."""
    made = list(dict.fromkeys(_made_by(project, calls)))
    folders = list(dict.fromkeys(path.parent for path in made))
    if not folders or len(folders) > MOST_CARDS:
        return reply
    if len(made) == 1:
        return f"{reply}\n\n{FILE_IS[template_language(language)]} {made[0]}"
    # With their names: what is said later about these files, and the buttons under an answer read again, go by them.
    return f"{reply}\n\n{LIES_IN[template_language(language)]} " + ", ".join(
        str(folder) + (f" ({', '.join(path.name for path in made if path.parent == folder)})" if len(made) <= MOST_CARDS else "")
        for folder in folders)


def said_before(project: str, reply: str, message: str) -> List[Dict[str, Any]]:
    """The files to put under an answer that is shown again, when the chat is opened anew."""
    import action_format_runtime  # it reads the tools, and they read this module

    return files_of(project, {"reply": reply, "needs_approval": action_format_runtime.asks_for_a_yes(reply)}, message)


def model_rule(project: str) -> str:
    """What the model knows of the file made last: where it is, and how the person comes to it."""
    last = last_made(project)
    if not last:
        return ""
    where = last.resolve().relative_to(_get_root(project, "files").resolve()).as_posix()
    said = f"The last file this program made: {where}. Under an answer that names a file by its name stand buttons to open or save it. "
    address = f"http://{cepuk_settings_runtime.home_address() or '(address of this computer)'}:{cepuk_settings_runtime.http_port()}"
    if cepuk_settings_runtime.http_host() in ("127.0.0.1", "localhost", "::1"):
        said += ("Only this computer reaches this program so far. For the phone, the person writes the line «http:» and below it «  host: 0.0.0.0» into config/cepuk.yaml, starts this "
                 f"program anew, and opens {address} in the browser of the phone, in the home network. The same talk with the same buttons is there.")
    else:
        said += (f"On the phone the person opens this same talk in the browser, in the home network at {address}, and taps the button there: "
                 "nothing has to be copied to the phone.")
    if last.suffix.lower() in (".html", ".htm"):
        said += (" This one is a page: it keeps its entries and makes its other files only when it is opened with that button. The file copied to a phone, by cable or by mail, can do neither, "
                 "so never advise that.")
    return said


def _is_made_up(project: str, sentence: str, table_shown: bool) -> bool:
    if _MADE_UP_LINK.search(sentence):
        return True
    names = _A_FILE_NAME.findall(sentence)
    if names and str(_get_root(project, "files")) in sentence:
        # It names the folder of Cepuk and a file that is not in it: a small model translates names, too.
        return not any(path.name.casefold().endswith(name.casefold()) and (
            path.name.casefold() != name.casefold() or _at_its_place(path, sentence)) for path in _persons_files(project) for name in names)
    if not (_FILE.search(sentence) or (_TABLE.search(sentence) and not table_shown)):
        return False
    if not (_I_MADE.search(sentence) or _IS_READY.search(sentence)) or _NOT_DONE.search(sentence) or _IN_GENERAL.search(sentence):
        return False
    if names:
        there = {path.name.casefold() for path in _persons_files(project)}
        return not any(any(one.endswith(name.casefold()) for one in there) for name in names)
    return True


def _sentences(text: str) -> List[str]:
    return [one for one in _SENTENCE_END.split(str(text or "")) if one.strip()]


def _shows_a_table(text: str) -> bool:
    return bool(re.search(r"^\s*\|?\s*:?-{3,}", str(text or ""), re.M))


def tells_of_no_file(project: str, text: str) -> bool:
    """True when the words tell of a file as made, and it is not there."""
    return any(_is_made_up(project, one, _shows_a_table(text)) for one in _sentences(text))


def without_made_up_file(project: str, text: str, language: Optional[str]) -> str:
    """The words without the file that is not there, and the truth in its place; other words stay as they are."""
    shown = _shows_a_table(text)
    wrong = [one for one in _sentences(text) if _is_made_up(project, one, shown)]
    if not wrong:
        return text
    rest = str(text)
    for one in wrong:
        rest = rest.replace(one, "", 1)
    rest = re.sub(r"\n{3,}", "\n\n", rest).strip()
    # A made up place inside Cepuk's own folder is a slip about a file that is there.
    own = str(_get_root(project, "files"))
    last = None if any((_A_FILE_NAME.search(one) or _MADE_UP_LINK.search(one)) and own not in one for one in wrong) else last_made(project)
    truth = NO_NEW_FILE[template_language(language)].format(name=last.name) if last else NO_FILE_YET[template_language(language)]
    return f"{truth} {rest}".strip()
