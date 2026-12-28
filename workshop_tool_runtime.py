#!/usr/bin/env python3
"""The tool workshop: takes a task from the talk into the workshop, and brings back the words and the files.

Without "makes" it is a question: a program counts the answer, nothing is kept, and the person reads it at once. With
"makes" the person gets files: they lie in a folder of their own under files/workshop, never in the place of others."""
from __future__ import annotations

import datetime
import json
import logging
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import by_heart_runtime
import closed_python_runtime as closed
import context_runtime
import made_files_runtime
import progress_runtime
import workshop_runtime
from main_parsing_runtime import listed

log = logging.getLogger(__name__)

FOLDER = "workshop"
MOST_WORDS = 8000  # the output of a tool is cut at 20000, and cut JSON is none
MOST_GIVEN = 30
# What no program written here can make: it takes a compiler, or a file of another maker.
NOT_MADE_HERE = (".exe", ".msi", ".apk", ".aab", ".ipa", ".dmg", ".deb", ".rpm", ".jar", ".dll")
_TEXT = (".html", ".htm", ".css", ".js", ".py", ".json", ".svg", ".md", ".txt", ".xml", ".bat", ".sh")

PROGRAMS = (".py", ".html", ".htm")
A_FEW_LINES = 3

NO_FILE = "There is no such file"
NONE_NEEDED = ('. If the work needs no file of the person, send the same plan without "files". If the person wants the '
               'program itself, "makes" names it, like "count.py", and not what it would write')
NO_NAME = ('"makes" is empty, so the person hears an answer and gets no file. If the person wants a program, an app or another file, name it in '
           '"makes"; if the person only asks something, send the plan just as it is')
ONLY_WORDS = ('"makes" holds only the text {names}, and nothing of the person goes in. If the person wants a program, a script or an app to use, "makes" '
              'names that: "count.py" for a script, "app.html" for an app. If the person wants only this text, send the plan just as it is')
NOT_CHANGED = ('"makes" is empty, so {names} stays as it is and the person gets no file. If the person wants it changed or anything added to it, '
               'send the plan with "makes": {listed}; if the person only asks something about it, send the plan just as it is')
NOBODY_TRIED = ('nobody has run what you wrote into {name}. A program or a page is made in the workshop, where it is run and put right: '
                '{{"tool": "workshop", "args": {{"task": "the whole wish of the person", "makes": ["{name}"]}}}}')

_RULE = (
    'workshop(task, files, makes) solves a task by a program, written, run and checked in a closed place. Use it with '
    "mode plan for whatever has to be counted, compared or found over many rows or several files, for turning files into others, "
    "and for every program, script or app the person wants: never write out more than a few lines of code yourself, untried. "
    '"task": the wish in the person\'s own words, with every number, name and rule from the talk, no wishes of yours, not how to write it. "files": the names of the '
    'person\'s files it needs. "makes": the files to get, named after this wish, ["report.xlsx"]; leave it out for a question, then '
    'the answer comes at once. It has no internet. An app is one page, "app.html": it runs in the browser of any phone and '
    "computer, a .py by a button in this talk. For an .exe or .apk the tools are missing here, nobody forbids it: say so in one sentence and plan app.html in the same answer. "
    "A simple table is make_table, which keeps every row: one row per person or month comes from the workshop. Words, ideas and small sums need no workshop.")


def model_rule() -> str:
    """What the model has to know about it; "" where there can be no workshop."""
    return _RULE if closed.possible() else ""


# ------------------------------------------------------------------ the arguments

def _name(said: str) -> str:
    return re.split(r"[\\/]", said.strip())[-1].strip()


def validate_workshop(args: Dict[str, Any]) -> Dict[str, Any]:
    """The arguments in one shape; ValueError says to the model what is wrong with them."""
    task = str(args.get("task") or "").strip()
    if not task:
        raise ValueError('workshop needs "task": the whole wish of the person in words')
    makes = list(dict.fromkeys(_name(one) for one in listed(args.get("makes"))))
    for name in makes:
        ending = Path(name).suffix.lower()
        if ending in NOT_MADE_HERE:
            raise ValueError(f'the workshop cannot make a {ending} file. Offer the person one page instead, "app.html", which runs on '
                             "the phone and on the computer, or say honestly that this is not possible")
        if not ending or not workshop_runtime.is_a_name(name):
            raise ValueError(f'"makes" holds names of files with their ending, such as "report.xlsx", and not "{name}"')
        if name.casefold() == workshop_runtime.PROGRAM:
            raise ValueError(f'choose another name than "{name}", one that tells what the program does')
    out = {"task": task, "files": [re.sub(r"^(?:\./)?(?:files:/*|files/)", "", one) for one in listed(args.get("files"))], "makes": makes,
           "said": str(args.get("said") or ""), "before": listed(args.get("before")), "language": str(args.get("language") or "")}
    return {key: value for key, value in out.items() if value}


def is_look(args: Dict[str, Any]) -> bool:
    """A question that can be answered now: nothing is kept and nothing is loaded for it."""
    return not (args or {}).get("makes") and closed.ready()


def with_the_talk(actions: List[Dict[str, Any]], said: str, language: str, talk: Sequence[Dict[str, str]] = ()) -> List[Dict[str, Any]]:
    """The words of the person go along, those before them in `talk`, and the files they brought: what the model leaves out can be read there."""
    before = [str(one.get("content") or "")[:600] for one in talk if one.get("role") == "user"][-3:-1]
    brought = [match.group(1).strip() for match in context_runtime.ATTACHMENT_MARKER_RE.finditer(said)]
    for action in actions:
        if action["name"] == "workshop":
            files = listed(action["args"].get("files"))
            files += [path for path in brought if _name(path).casefold() not in {_name(one).casefold() for one in files}]
            action["args"] = {**action["args"], **({"files": files} if files else {}), "said": said, "before": before, "language": language}
    return actions


def _given(project: str, files: List[str], makes: Sequence[str]) -> Tuple[List[Path], List[str]]:
    """The files of the person by the names that were said, and the names nothing was found for. One that is not there and
    has the name of what is to be made is no missing file: a small model lists it on both sides."""
    from infra.tools import _get_root, _persons_path

    root, found, missing = _get_root(project, "files"), [], []
    for said in files:
        try:
            path = _persons_path(project, root, made_files_runtime.place_of(project, said))
        except ValueError:
            missing.append(said)
            continue
        inside = [one for one in sorted(path.iterdir()) if one.is_file() and not one.name.startswith(".")] if path.is_dir() else []
        found += [path] if path.is_file() else inside
        if not path.is_file() and not inside:
            missing.append(said)
    new = {Path(name).stem.casefold() for name in makes}
    return list(dict.fromkeys(found))[:MOST_GIVEN], [name for name in missing if Path(_name(name)).stem.casefold() not in new]


def faults_of(project: str, args: Dict[str, Any]) -> str:
    """What the workshop could not begin with, said to the model; "" when it can."""
    from infra.tools import what_is_there

    missing = _given(project, args.get("files") or [], args.get("makes") or [])[1]
    if not missing:
        files = [_name(one) for one in args.get("files") or []]
        makes = args.get("makes") or []
        if makes and not files and all(name.lower().endswith((".txt", ".md")) for name in makes):
            return ONLY_WORDS.format(names=", ".join(makes))
        if makes or not all(name.lower().endswith(PROGRAMS) for name in files):
            return ""
        return NOT_CHANGED.format(names=", ".join(files), listed=json.dumps(files, ensure_ascii=False)) if files else NO_NAME
    there = what_is_there(project, missing[0])
    return f"{NO_FILE}: {', '.join(missing)}" + (f". What is there, in the folder {there}" if there else "") + NONE_NEEDED


def without_invented(project: str, plan: Dict[str, Any], spoken: str) -> str:
    """The same plan for a program without the files that nobody spoke of and that are not there; "" for any other plan.
    `spoken`: what the person said. A small model invents such a file, or puts the new program itself among the files that
    are there, and gives the work up when it hears that it is missing."""
    actions = plan.get("actions") if isinstance(plan.get("actions"), list) else []
    changed = []
    for action in actions:
        args = action.get("args") if isinstance(action, dict) and action.get("tool") == "workshop" else None
        if isinstance(args, dict) and listed(args.get("files")):
            files, makes = listed(args.get("files")), listed(args.get("makes"))
            missing = _given(project, files, makes)[1]
            makes = makes or [_name(one) for one in missing if one.lower().endswith(PROGRAMS)]
            if not any(name.lower().endswith(PROGRAMS) for name in makes) or any(Path(_name(one)).stem.casefold() in spoken.casefold() for one in missing):
                return ""
            action = {**action, "args": {**args, "files": [one for one in files if one not in missing], "makes": makes}}
        changed.append(action)
    return json.dumps({**plan, "actions": changed}, ensure_ascii=False) if changed != actions else ""


def only_a_name(wrong: str) -> bool:
    """Whether nothing is wrong with the plan but perhaps the names of what the person gets."""
    return wrong == NO_NAME or wrong.startswith(tuple(one.split("{")[0] for one in (ONLY_WORDS, NOT_CHANGED)))


def untried(project: str, actions: List[Dict[str, Any]], said: str) -> str:
    """A new program or page that the model only wrote down, said to the model; "" when there is none. `said`: the words
    of the talk: what stands there word for word is only to be saved."""
    from infra.tool_runtime import _get_root, safe_join

    if not closed.possible():
        return ""
    for action in actions:
        path, text = str(action["args"].get("path") or ""), str(action["args"].get("content") or "").strip()
        if action["name"] != "write_file" or Path(path).suffix.lower() not in PROGRAMS or text.count("\n") < A_FEW_LINES or text in said:
            continue
        try:
            if safe_join(_get_root(project, "files"), path).exists():
                continue  # a change to what the person has
        except ValueError:
            continue
        return NOBODY_TRIED.format(name=_name(path))
    return ""


# ------------------------------------------------------------------ the work

def _that_belong(folder: Path, makes: List[str]) -> List[str]:
    """The files the person gets, and those they speak of: a page needs its pictures."""
    there = [path.relative_to(folder).as_posix() for path in sorted(folder.rglob("*"))
             if path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(folder.resolve())]
    wanted = [name for name in makes if name in there]
    for name in wanted:  # grows while it is read
        if Path(name).suffix.lower() in _TEXT:
            text = (folder / name).read_text(encoding="utf-8", errors="replace")
            wanted += [one for one in there if one not in wanted and one != workshop_runtime.PROGRAM and one in text]
    return wanted[:workshop_runtime.MOST_KEPT]


def _kept(project: str, folder: Path, makes: List[str], given: List[Path], program: str) -> List[str]:
    """Puts the files into a folder of their own; returns where those lie that the person asked for."""
    from infra.tool_runtime import _get_root

    root = _get_root(project, "files").resolve()
    stem, number = Path(makes[0]).stem.strip(" .")[:60] or "work", 2
    target = root / FOLDER / stem
    while target.exists():
        target, number = root / FOLDER / f"{stem} ({number})", number + 1
    target.mkdir(parents=True)
    untouched = {path.name for path in given} - set(makes)
    for name in _that_belong(folder, makes):
        if name not in untouched and (folder / name).stat().st_size <= workshop_runtime.MOST_FILE:
            (target / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(folder / name, target / name)
            if name in makes and name.lower().endswith(".py"):
                whole = (folder / name).read_text(encoding="utf-8", errors="replace")
                (target / name).write_text(workshop_runtime.stays_open(whole), encoding="utf-8", newline="\n")
    if program and not any(name.lower().endswith(".py") for name in makes):
        (target / workshop_runtime.PROGRAM).write_text(program, encoding="utf-8")  # how it was counted can be read there
    return [(target / name).relative_to(root).as_posix() for name in makes if (target / name).is_file()]


def _by_heart(folder: Path, done: Dict[str, Any], makes: Sequence[str], given: Sequence[Path], words: str) -> List[datetime.date]:
    """The dates that the model put into its program out of its memory."""
    own = [folder / name for name in makes if name.lower().endswith(".py") and (folder / name).is_file()]
    programs = [path.read_text(encoding="utf-8", errors="replace") for path in own] or [done["program"]]
    files = "\n".join(workshop_runtime.beginning(path, 2_000_000) for path in given)
    return by_heart_runtime.dates(programs, words, files, datetime.date.today())


def tool_workshop(project: str, task: str, files: Optional[List[str]] = None, makes: Optional[List[str]] = None, said: str = "",
                  language: str = "", before: Optional[List[str]] = None) -> str:
    """Does the work and tells in JSON what came out; ValueError when it could not even begin."""
    given, missing = _given(project, files or [], makes or [])
    if missing:
        raise ValueError(NO_FILE)
    language, makes = language or progress_runtime.language(), makes or []
    if not closed.ready():
        progress_runtime.report_step("prepare")
        try:
            closed.make_ready()
        except closed.NoRoom as error:
            raise ValueError(str(error)) from error
    with tempfile.TemporaryDirectory(prefix="cepuk-workshop-") as name:
        folder = Path(name)
        with progress_runtime.stoppable():
            done = workshop_runtime.work(folder, said, task, given, makes, language, tell=progress_runtime.report_step, before=before or [])
        paths = _kept(project, folder, makes, given, done["program"]) if done["ok"] and makes else []
        by_heart = _by_heart(folder, done, makes, given, "\n".join([said or task, *(before or [])])) if done["ok"] else []
    words = done["words"][:MOST_WORDS]
    if not makes:
        words = made_files_runtime.without_made_up_file(project, words, language)
    log.info("workshop: ok=%s after %d runs, %s", done["ok"], done["runs"], paths or "no file")
    return json.dumps({"ok": done["ok"], "words": words, "paths": paths, "error": done["error"][:300], "runs": done["runs"],
                       "strange": done.get("strange") or [], "by_heart": [by_heart_runtime.written(one, language) for one in by_heart],
                       "stopped": bool(done.get("stopped"))}, ensure_ascii=False)


# ------------------------------------------------------------------ what the person hears

_WORDS = {
    "ru": {"look": "посчитаю это программой в мастерской",
           "make": "сделаю в мастерской {names}: напишу программу, запущу её в закрытом месте и проверю",
           "load": "Для мастерской один раз загружу с github.com закрытый Python, {size} МБ",
           "strange": "Эти числа я не смог подтвердить расчётом, проверь их: {numbers}.",
           "by_heart": "Это я взял по памяти, а не из твоих слов или файлов, проверь, пожалуйста: {dates}.",
           "failed": "Не получилось. Попыток запустить программу: {runs}, верного результата нет, файлов я не оставил.",
           "error": "Последняя ошибка: {error}",
           "stopped": "Остановил работу в мастерской, файлов от неё не осталось.",
           "smaller": "Попробуй дать мне задачу по частям, начиная с самой простой."},
    "de": {"look": "berechne das mit einem Programm in der Werkstatt",
           "make": "mache in der Werkstatt {names}: Ich schreibe ein Programm, starte es an einem abgeschlossenen Ort und prüfe es",
           "load": "Für die Werkstatt lade ich einmal ein abgeschlossenes Python von github.com, {size} MB",
           "strange": "Diese Zahlen konnte ich nicht durch eine Rechnung bestätigen, bitte prüfe sie: {numbers}.",
           "by_heart": "Das habe ich aus dem Gedächtnis genommen, nicht aus deinen Worten oder Dateien, bitte prüfe es: {dates}.",
           "failed": "Das ist mir nicht gelungen. Das Programm lief {runs} Mal, ein richtiges Ergebnis gibt es nicht, und Dateien habe ich keine hinterlassen.",
           "error": "Der letzte Fehler: {error}",
           "stopped": "Ich habe die Arbeit in der Werkstatt angehalten, Dateien sind davon keine geblieben.",
           "smaller": "Gib mir die Aufgabe am besten in Teilen, mit dem einfachsten zuerst."},
    "en": {"look": "count this with a program in the workshop",
           "make": "make {names} in the workshop: I write a program, run it in a closed place and check it",
           "load": "For the workshop I load a closed Python from github.com once, {size} MB",
           "strange": "I could not confirm these numbers by counting, please check them: {numbers}.",
           "by_heart": "I took this from memory, not from your words or files, please check it: {dates}.",
           "failed": "I did not manage it. The program ran {runs} times, there is no right result, and I left no files.",
           "error": "The last error: {error}",
           "stopped": "I stopped the work in the workshop, it left no files.",
           "smaller": "Try giving me the task in parts, the simplest one first."},
}


def will_do(args: Dict[str, Any], language: str) -> str:
    words = _WORDS.get(language, _WORDS["en"])
    makes = listed(args.get("makes"))
    what = words["make"].format(names=", ".join(makes)) if makes else words["look"]
    return what if closed.ready() else f"{what}. {words['load'].format(size=closed.MEGABYTES)}"


def was_done(output: Any, language: str) -> str:
    """What the workshop has to say to the person, and honestly so when nothing came out."""
    words, done = _WORDS.get(language, _WORDS["en"]), json.loads(str(output))
    if done["ok"]:
        return "\n\n".join([done["words"], *([words["strange"].format(numbers=", ".join(done["strange"]))] if done["strange"] else []),
                            *([words["by_heart"].format(dates=", ".join(done["by_heart"]))] if done.get("by_heart") else [])])
    if done.get("stopped"):
        return words["stopped"]
    if done["words"]:
        return done["words"]  # it cannot be done here, and why
    return "\n".join([words["failed"].format(runs=done["runs"]), *([words["error"].format(error=done["error"])] if done["error"] else []),
                      words["smaller"]])
