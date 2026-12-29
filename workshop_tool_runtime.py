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

import requests

import by_heart_runtime
import closed_python_runtime as closed
import context_runtime
import made_files_runtime
import made_formulas_runtime
import made_pages_runtime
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

TABLES = (".xlsx", ".xlsm", ".ods", ".csv")
PROGRAMS = (".py", ".html", ".htm")
A_FEW_LINES = 3

NO_FILE = "There is no such file"
NONE_NEEDED = ('. If the work needs no file of the person, send the same plan without "files". If the person wants the '
               'program itself, "makes" names it, like "count.py", and not what it would write')
NO_NAME = ('"makes" is empty, so the person hears an answer and gets no file. If the person wants a program, an app or another file, name it in '
           '"makes"; if the person only asks something, send the plan just as it is')
ONLY_WORDS = ('"makes" holds only the text {names}, and nothing of the person goes in. If the person wants a program, a script or an app to use, "makes" '
              'names that: "count.py" for a script, "app.html" for an app. If the person wants only this text, send the plan just as it is')
# A small model that is told of its plan sends the same once more, but asked only this it answers right.
WHERE_FROM = ("A person wrote: «{said}»\n\nNow {names} is to be made. Where do the values in it come from?\n"
              '"typed later": the person will type them in, bit by bit, on the phone, on a page or in a form.\n'
              '"named": the person has just named them, with their numbers or days, in the words above.\n'
              '"worked out": a program works them out, or knows them.\n'
              '"empty": the table itself is to be filled in, in Excel.\nAnswer with one of the four.')
FROM_WHERE = ["typed later", "named", "worked out", "empty"]
NOT_CHANGED = ('"makes" is empty, so {names} stays as it is and the person gets no file. If the person wants it changed or anything added to it, '
               'send the plan with "makes": {listed}; if the person only asks something about it, send the plan just as it is')
NOBODY_TRIED = ('nobody has run what you wrote into {name}. A program or a page is made in the workshop, where it is run and put right: '
                '{{"tool": "workshop", "args": {{"task": "the whole wish of the person", {files}"makes": {names}}}}}')

_RULE = (
    'workshop(task, files, makes) solves a task by a program, written, run and checked. Use it with '
    "mode plan for whatever is to be counted or found over many rows or several files, for turning files into others, "
    "and for every program, script or app the person wants: never write out more than a few lines of code yourself, untried. "
    '"task": the wish in the person\'s own words, with every number, name and rule from the talk, no wishes of yours, not how to write it. "files": the names of the '
    'person\'s files it needs. "makes": the files to get, named after this wish, ["report.xlsx"]; leave it out for a question, then '
    'the answer comes at once. It has no internet. An app or a form is one page, "app.html": it runs in the browser of any phone and '
    "computer and makes the Excel file of what is typed in by itself; a .py runs by a button in this talk. For an .exe or .apk the tools are missing here, nobody forbids it: say so and plan app.html in the same answer. "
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


def with_a_page(actions: List[Dict[str, Any]], said: str) -> List[Dict[str, Any]]:
    """A plan that makes only a table out of nothing makes the page instead that the values are typed into, when the person
    wants to do that: the page makes the table then, as often as it is wanted."""
    import infra.tool_runtime
    import small_model_runtime

    for action in actions:
        args = action["args"] if action["name"] == "workshop" else {}
        makes = listed(args.get("makes"))
        if not makes or listed(args.get("files")) or not all(name.lower().endswith(TABLES) for name in makes):
            continue
        form = {"type": "string", "enum": FROM_WHERE} if small_model_runtime.active() else None
        try:
            answer = infra.tool_runtime.ollama_chat([{"role": "user", "content": WHERE_FROM.format(said=said[:1500], names=", ".join(makes))}],
                                                    num_predict=20, temperature=0.0, form=form)
        except (requests.RequestException, KeyError, ValueError):
            continue  # the plan stands as it is
        if str(answer).strip(" \"'*\n").lower().startswith("typed"):
            action["args"] = {**args, "makes": [f"{Path(makes[0]).stem}.html"]}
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
    found += [one for path in found for one in made_pages_runtime.beside(path)]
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
    """A program or page that the model only wrote down, a new one or one from the workshop, said to the model; "" when
    there is none. `said`: the words of the talk: what stands there word for word is only to be saved."""
    from infra.tool_runtime import _get_root, safe_join

    if not closed.possible():
        return ""
    names, changed, started = [], False, []
    for action in actions:
        path, text = str(action["args"].get("path") or ""), str(action["args"].get("content") or "").strip()
        if action["name"] != "write_file" or Path(path).suffix.lower() not in PROGRAMS or text.count("\n") < A_FEW_LINES or text in said:
            continue
        try:
            place = safe_join(_get_root(project, "files"), path)
        except ValueError:
            continue
        if place.exists() and not _made_here(project, place):
            continue  # a change to what the person has
        names, changed = [*names, _name(path)], changed or place.exists()
        started += made_pages_runtime.programs_of(text)
    if not names:
        return ""
    makes = json.dumps([name for name in names if name not in started] or names, ensure_ascii=False)
    return NOBODY_TRIED.format(name=", ".join(names), names=makes, files=f'"files": {makes}, ' if changed else "")


def _made_here(project: str, path: Path) -> bool:
    """Whether it lies in one of the folders of the workshop."""
    from infra.tool_runtime import _get_root

    return (_get_root(project, "files") / FOLDER).resolve() in path.resolve().parent.parents


# ------------------------------------------------------------------ the work

def _that_belong(folder: Path, makes: List[str]) -> List[str]:
    """The files the person gets, and those they speak of: a page needs its pictures."""
    there = [path.relative_to(folder).as_posix() for path in sorted(folder.rglob("*"))
             if path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(folder.resolve())]
    wanted = [name for name in makes if name in there]
    programs = [name for name in workshop_runtime.beside_the_pages(folder, wanted) if name in there]
    # What such a program wrote here came out of an example, and the example is not the person's either.
    tried = {made_pages_runtime.DATA, *(one for one in there if programs and one.lower().endswith(workshop_runtime.NO_TEXT))} - set(makes)
    for name in wanted:  # grows while it is read
        if Path(name).suffix.lower() in _TEXT:
            text = (folder / name).read_text(encoding="utf-8", errors="replace")
            wanted += [one for one in there if one not in wanted and one not in tried and one != workshop_runtime.PROGRAM and one in text]
    return wanted[:workshop_runtime.MOST_KEPT]


def _put_aside(target: Path, names: Sequence[str], language: str) -> str:
    """Copies what is about to be replaced into a folder beside it, and the page with the data written into it; its name."""
    word, number = _WORDS.get(language, _WORDS["en"])["earlier"], 2
    aside = target.with_name(f"{target.name} ({word})")
    while aside.exists():
        aside, number = target.with_name(f"{target.name} ({word} {number})"), number + 1
    for name in names:
        (aside / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(target / name, aside / name)  # with its old time: whoever looks for the newest finds the new one
        made_pages_runtime.hand_over(target / name, aside / name)
    return aside.name


def _kept(project: str, folder: Path, makes: List[str], given: List[Path], program: str, language: str = "") -> Tuple[List[str], str]:
    """Puts the files into a folder of their own; returns where those lie that the person asked for. What the workshop made
    earlier stays in its place when it is changed, for a page is open on some phone there; the earlier version goes into a
    folder beside it, whose name is returned as well."""
    from infra.tool_runtime import _get_root

    root = _get_root(project, "files").resolve()
    stem, number = Path(makes[0]).stem.strip(" .")[:60] or "work", 2
    target = root / FOLDER / stem
    while target.exists():
        target, number = root / FOLDER / f"{stem} ({number})", number + 1
    same = next((path.parent for path in given if path.name == makes[0] and _made_here(project, path)), None)
    target = same or target
    target.mkdir(parents=True, exist_ok=True)
    companions = workshop_runtime.beside_the_pages(folder, makes)
    untouched = {path.name for path in given} - {*makes, *companions}
    belong = _that_belong(folder, makes)
    earlier = _put_aside(same, sorted({name for name in (*belong, workshop_runtime.PROGRAM, *(path.name for path in given if path.parent == same))
                                       if (same / name).is_file()}), language) if same else ""
    if same:
        (same / workshop_runtime.PROGRAM).unlink(missing_ok=True)
    for name in belong:
        if name not in untouched and (folder / name).stat().st_size <= workshop_runtime.MOST_FILE:
            (target / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(folder / name, target / name)
            made_formulas_runtime.with_results(target / name)
            if name in makes and name.lower().endswith(".py"):
                whole = (folder / name).read_text(encoding="utf-8", errors="replace")
                (target / name).write_text(workshop_runtime.stays_open(whole), encoding="utf-8", newline="\n")
            if name in makes and name.lower().endswith((".html", ".htm")) and name not in {path.name for path in given}:
                whole = (folder / name).read_text(encoding="utf-8", errors="replace")
                (target / name).write_text(made_pages_runtime.dressed(whole), encoding="utf-8")
    if program and not any(name.lower().endswith(".py") for name in (*makes, *companions)):
        (target / workshop_runtime.PROGRAM).write_text(program, encoding="utf-8")  # how it was counted can be read there
    return [(target / name).relative_to(root).as_posix() for name in makes if (target / name).is_file()], earlier


def _by_heart(folder: Path, done: Dict[str, Any], makes: Sequence[str], given: Sequence[Path], words: str) -> List[datetime.date]:
    """The dates that the model put into its program out of its memory."""
    own = [folder / name for name in makes if name.lower().endswith(".py") and (folder / name).is_file()]
    programs = [path.read_text(encoding="utf-8", errors="replace") for path in own] or [done["program"]]
    files = "\n".join(workshop_runtime.beginning(path, 2_000_000) for path in given)
    return by_heart_runtime.dates(programs, words, files, datetime.date.today())


def tool_workshop(project: str, task: str, files: Optional[List[str]] = None, makes: Optional[List[str]] = None, said: str = "",
                  language: str = "", before: Optional[List[str]] = None) -> str:
    """Does the work and tells in JSON what came out; ValueError when it could not even begin."""
    from infra.tool_runtime import _get_root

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
        paths, earlier = _kept(project, folder, done["made"], given, done["program"], language) if done["ok"] and makes else ([], "")
        for old, new in ((path, new) for path in given for new in paths if _name(new) == path.name):
            made_pages_runtime.hand_over(old, _get_root(project, "files") / new)
        by_heart = _by_heart(folder, done, makes, given, "\n".join([said or task, *(before or [])])) if done["ok"] else []
    words = done["words"][:MOST_WORDS]
    if done.get("partly"):
        words = _WORDS.get(language, _WORDS["en"])["partly"].format(name=", ".join(makes))
    if not makes:
        words = made_files_runtime.without_made_up_file(project, words, language)
    log.info("workshop: ok=%s after %d runs, %s", done["ok"], done["runs"], paths or "no file")
    return json.dumps({"ok": done["ok"], "words": words, "paths": paths, "earlier": earlier, "error": done["error"][:300], "runs": done["runs"],
                       "strange": done.get("strange") or [], "by_heart": [by_heart_runtime.written(one, language) for one in by_heart],
                       "stopped": bool(done.get("stopped"))}, ensure_ascii=False)


# ------------------------------------------------------------------ what the person hears

_WORDS = {
    "ru": {"earlier": "прежняя версия",
           "aside": "Новая версия стоит на месте прежней. Прежняя лежит рядом, в папке «{folder}».",
           "look": "посчитаю это программой в мастерской",
           "make": "сделаю в мастерской {names}: напишу программу, запущу её в закрытом месте и проверю",
           "load": "Для мастерской один раз загружу с github.com закрытый Python, {size} МБ",
           "strange": "Эти числа я не смог подтвердить расчётом, проверь их: {numbers}.",
           "by_heart": "Это я взял по памяти, а не из твоих слов или файлов, проверь, пожалуйста: {dates}.",
           "failed": "Не получилось. Попыток запустить программу: {runs}, верного результата нет, файлов я не оставил.",
           "error": "Последняя ошибка: {error}",
           "stopped": "Остановил работу в мастерской, файлов от неё не осталось.",
           "partly": "Готова только часть. Страница {name} работает: записывает, показывает и хранит твои записи. А файл из них она пока не делает, программа для "
                     "этого у меня не получилась, и кнопка файла скажет об этом. Записывать можно уже сейчас. Напиши «допиши файл к странице {name}», и я попробую ещё раз.",
           "smaller": "Попробуй дать мне задачу по частям, начиная с самой простой."},
    "de": {"earlier": "vorige Fassung",
           "aside": "Die neue Fassung steht an der Stelle der vorigen. Die vorige liegt daneben, im Ordner „{folder}“.",
           "look": "berechne das mit einem Programm in der Werkstatt",
           "make": "mache in der Werkstatt {names}: Ich schreibe ein Programm, starte es an einem abgeschlossenen Ort und prüfe es",
           "load": "Für die Werkstatt lade ich einmal ein abgeschlossenes Python von github.com, {size} MB",
           "strange": "Diese Zahlen konnte ich nicht durch eine Rechnung bestätigen, bitte prüfe sie: {numbers}.",
           "by_heart": "Das habe ich aus dem Gedächtnis genommen, nicht aus deinen Worten oder Dateien, bitte prüfe es: {dates}.",
           "failed": "Das ist mir nicht gelungen. Das Programm lief {runs} Mal, ein richtiges Ergebnis gibt es nicht, und Dateien habe ich keine hinterlassen.",
           "error": "Der letzte Fehler: {error}",
           "stopped": "Ich habe die Arbeit in der Werkstatt angehalten, Dateien sind davon keine geblieben.",
           "partly": "Nur ein Teil ist fertig. Die Seite {name} geht: Sie nimmt deine Einträge auf, zeigt und behält sie. Eine Datei macht sie daraus noch nicht, das "
                     "Programm dafür ist mir nicht gelungen, und der Knopf dafür sagt das auch. Eintragen kannst du schon jetzt. Schreib „ergänze die Datei in der Seite {name}“, dann versuche ich es noch einmal.",
           "smaller": "Gib mir die Aufgabe am besten in Teilen, mit dem einfachsten zuerst."},
    "en": {"earlier": "earlier version",
           "aside": "The new version is in the place of the earlier one. The earlier one lies beside it, in the folder “{folder}”.",
           "look": "count this with a program in the workshop",
           "make": "make {names} in the workshop: I write a program, run it in a closed place and check it",
           "load": "For the workshop I load a closed Python from github.com once, {size} MB",
           "strange": "I could not confirm these numbers by counting, please check them: {numbers}.",
           "by_heart": "I took this from memory, not from your words or files, please check it: {dates}.",
           "failed": "I did not manage it. The program ran {runs} times, there is no right result, and I left no files.",
           "error": "The last error: {error}",
           "stopped": "I stopped the work in the workshop, it left no files.",
           "partly": "Only a part is done. The page {name} works: it takes your entries, shows and keeps them. It does not make a file out of them yet, I did not manage "
                     "the program for that, and its button will say so. You can write in your entries already. Write “add the file to the page {name}” and I will try again.",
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
                            *([words["aside"].format(folder=done["earlier"])] if done.get("earlier") else []),
                            *([words["by_heart"].format(dates=", ".join(done["by_heart"]))] if done.get("by_heart") else [])])
    if done.get("stopped"):
        return words["stopped"]
    if done["words"]:
        return done["words"]  # it cannot be done here, and why
    return "\n".join([words["failed"].format(runs=done["runs"]), *([words["error"].format(error=done["error"])] if done["error"] else []),
                      words["smaller"]])
