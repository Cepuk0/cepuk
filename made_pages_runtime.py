#!/usr/bin/env python3
"""A page that Cepuk made is more than a picture of one: what the person writes into it stays, and a program beside it makes
real files out of that.

The page runs shut off from Cepuk, with an origin of its own, so it can neither speak as the person nor keep anything in
the browser. `web/page_bridge.js` goes in at its top and stands for the store of the browser: what the page puts there is
kept in a file beside it, for every device of the home alike. The same bridge gives it `cepuk.run(program, data)`. Each
page has a secret of its own, which opens nothing but this page's data and the programs in its folder."""
from __future__ import annotations

import hmac
import json
import os
import re
import secrets
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence
from urllib.parse import quote

ADDRESS = "/v1/files/page/"
DATA = "page.json"  # what the page hands to its program
MOST_KEPT = 5 * 2 ** 20  # characters, as a browser has it
_BRIDGE = Path(__file__).resolve().parent / "web" / "page_bridge.js"
_ONE_AT_A_TIME = threading.Lock()
_NEEDS_IT = re.compile(r"\b(?:local|session)Storage\b|\bcepuk\b")
_ITS_OWN = re.compile(r"\b(?:const|let|var|function|class)\s+cepuk\b(?!\s*=\s*(?:window|globalThis|self)\b)")
_RUNS = re.compile(r"\bcepuk\s*\??\.\s*run\s*(?:\?\.)?\(\s*[\"'`]([^\"'`\n]+)[\"'`]")
_SENDS = re.compile(_RUNS.pattern + r"\s*,")  # with something handed over
_REMARKS = re.compile(r"<!--.*?-->|/\*.*?\*/|(?<![:\w\"'`/\\])//[^\n]*", re.S)
_DATE_FIELD = re.compile(r"\btype\s*=\s*[\"'`]?date\b", re.I)
_LOCAL_DATE = re.compile(r"\btoLocaleDateString\b|\bDateTimeFormat\b")
_SHOWN = re.compile(r"\$\{[^{}]*\}|\.(?:textContent|innerText|innerHTML)\s*\+?=[^;\n]*")  # what only stands on the screen
_TO_NUMBER = re.compile(r"\b(?:parseFloat|parseInt|Number|valueAsNumber)\b|[=:(,]\s*\+\s*[\w$(]")
_DATE = re.compile(r"(\d{4})-(\d\d)-(\d\d)")
_WRITTEN_DATE = re.compile(r"(\d{1,2})[./](\d{1,2})[./](\d{4})")
_HEAD = re.compile(r"<head\b[^>]*>", re.I)
_BEFORE_ALL = re.compile(r"\s*(?:<!--.*?-->\s*)*(?:<!doctype[^>]*>)?\s*(?:<!--.*?-->\s*)*(?:<html\b[^>]*>)?", re.I | re.S)

_BUTTON = re.compile(r"<button\b|<input\b[^>]*\btype\s*=\s*[\"']?(?:button|submit)\b|createElement\(\s*[\"'`]button|role\s*=\s*[\"']button|<a\b[^>]*\bonclick", re.I)
_A_BUTTON = re.compile(r"<button\b[^>]*>", re.I)
_A_SCRIPT = re.compile(r"<script\b.*?</script\s*>", re.I | re.S)
_ANY_BUTTON = re.compile(r"[\"'`][^\"'`\n]*\bbutton\b[^\"'`\n]*[\"'`]|\.\s*(?:target|currentTarget|children|elements|forms)\b|\bclosest\(|getElementById\(\s*[^\"'`\s]|\bquerySelector(?:All)?\(\s*[^\"'`\s]", re.I)
_WRITES_DATA = re.compile(r"open\(\s*[\"']page\.json[\"']\s*,\s*(?:mode\s*=\s*)?[\"'][wax]|[\"']page\.json[\"']\s*\)\s*\.write_(?:text|bytes)")
_LOOKS = re.compile(r"<style\b|\sstyle\s*=|stylesheet|tailwind|\.style\b", re.I)
LOOK = """<style>
body{font:17px/1.5 system-ui,sans-serif;max-width:40rem;margin:0 auto;padding:16px;color:#1d2126;background:#fff}
label{display:block;margin:12px 0}
input,select,textarea{display:block;width:100%;box-sizing:border-box;font:inherit;padding:10px;border:1px solid #b5bcc5;border-radius:8px}
input[type=checkbox],input[type=radio]{display:inline-block;width:auto}
button{font:inherit;padding:12px 16px;margin:8px 8px 8px 0;border:0;border-radius:8px;background:#1f5fa8;color:#fff}
table{border-collapse:collapse;width:100%}
th,td{padding:8px;border-bottom:1px solid #d5dae0;text-align:left}
</style>
"""

WORDS = {
    "ru": {"wait": "Делаю файл…", "ready": "Готово.", "download": "Скачать", "failed": "Не получилось.",
           "away": "Cepuk сейчас недоступен.", "unsaved": "Ещё не сохранено: Cepuk сейчас недоступен. Не закрывай страницу, я попробую снова.",
           "full": "Не сохранено: у страницы слишком много данных.", "close": "Закрыть",
           "time": "Программа работала слишком долго, я её остановил.", "size": "Программа занимала слишком много места, я её остановил.",
           "empty": "Ни одна запись не попала в файл.",
           "gone": "Рядом с этой страницей нет программы {name}.", "changed": "Эти данные тем временем изменили на другом устройстве.", "anew": "Показать новые"},
    "de": {"wait": "Ich erstelle die Datei…", "ready": "Fertig.", "download": "Herunterladen:", "failed": "Das hat nicht geklappt.",
           "away": "Cepuk ist gerade nicht erreichbar.", "unsaved": "Noch nicht gespeichert: Cepuk ist gerade nicht erreichbar. Lass die Seite offen, ich versuche es wieder.",
           "full": "Nicht gespeichert: Die Seite hat zu viele Daten.", "close": "Schließen",
           "time": "Das Programm lief zu lange, ich habe es angehalten.", "size": "Das Programm brauchte zu viel Platz, ich habe es angehalten.",
           "empty": "Kein einziger Eintrag ist in der Datei angekommen.",
           "gone": "Neben dieser Seite liegt kein Programm {name}.", "changed": "Diese Daten wurden inzwischen auf einem anderen Gerät geändert.", "anew": "Neue anzeigen"},
    "en": {"wait": "Making the file…", "ready": "Ready.", "download": "Download", "failed": "That did not work.",
           "away": "Cepuk cannot be reached right now.", "unsaved": "Not saved yet: Cepuk cannot be reached right now. Leave the page open, I will try again.",
           "full": "Not saved: the page has too much data.", "close": "Close",
           "time": "The program ran too long, I stopped it.", "size": "The program took too much room, I stopped it.",
           "empty": "Not one entry has arrived in the file.",
           "gone": "There is no program {name} beside this page.", "changed": "This data was changed on another device in the meantime.", "anew": "Show the new data"},
}


def _store(page: Path) -> Path:
    return page.with_name(f".{page.name}.kept.json")


def _read(page: Path) -> Dict[str, Any]:
    """{"secret", "kept": {key: [value, how often it was changed]}}; empty when the page was never shown."""
    try:
        found = json.loads(_store(page).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) and found.get("secret") and isinstance(found.get("kept"), dict) else {}


def _write(page: Path, state: Dict[str, Any]) -> None:
    new = _store(page).with_suffix(".new")
    new.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    os.replace(new, _store(page))


def shown(page: Path, path: str, language: str) -> str:
    """The page as the browser gets it. One that keeps nothing and starts nothing stays as it is."""
    text = page.read_text(encoding="utf-8", errors="replace")
    if not _NEEDS_IT.search(text):
        return text
    with _ONE_AT_A_TIME:
        state = _read(page)
        if not state:
            state = {"secret": secrets.token_urlsafe(24), "kept": {}}
            _write(page, state)
    given = json.dumps({"address": ADDRESS, "path": path, "language": language, **state, "words": WORDS.get(language, WORDS["en"])}, ensure_ascii=False)
    # Inside a script nothing may look like its end, and these two are line ends for an older browser.
    given = given.replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    bridge = "<script>" + _BRIDGE.read_text(encoding="utf-8").replace("/*GIVEN*/null", given) + "</script>"
    at = (_HEAD.search(text) or _BEFORE_ALL.match(text)).end()
    return text[:at] + bridge + text[at:]


# Seen on 29.12.2026: a date asked for as text, «2026-08-03». Typed as people write it, 3.8.2026, the program beside the
# page left the entry out without a word. The field of the browser shows the date as at home and always sends the same form.
_FIELD = re.compile(r"<input\b(?:[^>\"']|\"[^\"]*\"|'[^']*')*>", re.I)
_TEXT_TYPE = re.compile(r"\stype\s*=\s*([\"']?)text\1(?=[\s/>])", re.I)
_SHOWS = re.compile(r"\splaceholder\s*=\s*[\"']?\D{0,8}(?:(\d{4}-\d\d-\d\d)|(\d\d:\d\d))(?=[\"'/>]|\s+[^\s\"'=]+=)", re.I)


def _own_kind(field: "re.Match[str]") -> str:
    text = field[0]
    seen = _SHOWS.search(text)
    if not seen or re.search(r"\stype\s*=", text, re.I) and not _TEXT_TYPE.search(text):
        return text
    kind = "date" if seen[1] else "time"
    return _TEXT_TYPE.sub(f' type="{kind}"', text, count=1) if _TEXT_TYPE.search(text) else f'{text[:6]} type="{kind}"{text[6:]}'


def dressed(text: str) -> str:
    """A new page with what a phone needs to show it at a readable size, and a plain look when it brought none of its own."""
    text = _FIELD.sub(_own_kind, text)
    small = text.lower()
    new = ("" if "charset" in small else '<meta charset="utf-8">\n') + (
        "" if re.search(r"name\s*=\s*[\"']?viewport", small) else '<meta name="viewport" content="width=device-width, initial-scale=1">\n') + ("" if _LOOKS.search(text) else LOOK)
    at = (_HEAD.search(text) or _BEFORE_ALL.match(text)).end()
    return ("" if "<!doctype" in small else "<!doctype html>\n") + text[:at] + ("\n" + new if new and at else new) + text[at:]


def may(page: Path, secret: str) -> bool:
    own = _read(page).get("secret", "")
    return bool(own) and hmac.compare_digest(own.encode(), str(secret).encode())


def keep(page: Path, key: str, value: Optional[str], seen: int) -> Dict[str, Any]:
    """One entry is kept, or taken away without a value. What another device changed since this page saw it is not written over."""
    with _ONE_AT_A_TIME:
        state = _read(page)
        kept = state["kept"]
        there, number = kept.get(key, [None, 0])
        if number == seen + 1 and there == value:
            return {"ok": True, "seen": number}  # it had arrived, only the answer got lost
        if number != seen:
            return {"ok": False, "why": "changed"}
        # An entry that was taken away leaves its number, so that an older page does not bring it back.
        if value is not None and sum(len(name) + len(one[0] or "") for name, one in kept.items() if name != key) + len(key) + len(value) > MOST_KEPT:
            return {"ok": False, "why": "full"}
        kept[key] = [value, number + 1]
        _write(page, state)
    return {"ok": True, "seen": number + 1}


def same(page: Path, seen: Dict[str, int]) -> bool:
    return {key: one[1] for key, one in _read(page)["kept"].items()} == seen


def run(project: str, root: Path, page: Path, program: str, data: str, language: str = "en") -> Dict[str, Any]:
    """The program beside the page works with what the page hands to it. An update may have taken the closed Python along: then it is got again."""
    import action_format_runtime
    import program_run_runtime

    beside = page.parent / re.split(r"[\\/]", program)[-1]
    if not beside.is_file() or beside.is_symlink() or beside.suffix.lower() != ".py":
        return {"ok": False, "said": "", "error": WORDS.get(language, WORDS["en"])["gone"].format(name=beside.name), "files": []}
    try:
        program_run_runtime.closed.make_ready()
    except program_run_runtime.closed.NoRoom as error:
        return {"ok": False, "said": "", "error": action_format_runtime.refusal(str(error), language), "files": []}
    done = program_run_runtime.run(project, root, beside, [], 0, {DATA: data})
    words = WORDS.get(language, WORDS["en"])
    error = done["error"] or ("input()" if done["asks"] else words.get(done["why"], done["why"]))
    if not error and (sent := _entries(data)) and _only_heads([root / one["path"] for one in done["files"]], sent):
        error = "\n".join([words["empty"], *done["said"].strip().splitlines()[-3:]])  # the program mostly says there why it left them out
    return {"ok": not error, "said": done["said"], "error": error,
            "files": [{"name": one["name"], "address": f"/v1/files/download?path={quote(one['path'], safe='')}"} for one in done["files"]]}


def _entries(data: str) -> List[Any]:
    """The entries in what a page sends: a list of them, or an object that holds one."""
    try:
        sent = json.loads(data)
    except ValueError:
        return []
    return next((one for one in ([sent, *sent.values()] if isinstance(sent, dict) else [sent]) if isinstance(one, list) and one), [])


def _only_heads(files: List[Path], entries: List[Any]) -> bool:
    """Whether tables came out, and none of them has more in it than one row of words that nobody typed in."""
    import made_formulas_runtime

    books = [book for one in files if one.suffix.lower() in made_formulas_runtime.TABLES and (book := made_formulas_runtime._book(one)) is not None]
    typed = re.sub(r'"(?:[^"\\]|\\.)*": ', "", json.dumps(entries, ensure_ascii=False))  # without the names of the values
    for sheet in (sheet for book in books for sheet in book.worksheets):
        rows = [cells for row in sheet.iter_rows(values_only=True) if (cells := [cell for cell in row if cell not in (None, "")])]
        if len(rows) > 1 or any(not isinstance(cell, str) or json.dumps(cell, ensure_ascii=False) in typed for row in rows for cell in row):
            return False
    return bool(books)


# ------------------------------------------------------------------ in the workshop

def _without_remarks(text: str) -> str:
    """The code that is really carried out: a call that stands in a remark starts nothing."""
    return _REMARKS.sub("", text)


def programs_of(text: str) -> List[str]:
    """The programs a page starts."""
    text = _without_remarks(text)
    return list(dict.fromkeys(_RUNS.findall(text)))


def names_in(example: str) -> List[str]:
    """How the entries of an example of page.json name their values."""
    try:
        data = json.loads(example)
    except ValueError:
        return []
    lists = [data, *data.values()] if isinstance(data, dict) else [data]
    return list(dict.fromkeys(str(key) for one in lists if isinstance(one, list) and one and isinstance(one[0], dict) for key in one[0]))


def _calls_nothing(text: str) -> str:
    """The name that an element of the page calls, and that no script in it has."""
    if re.search(r"<script[^>]*\ssrc\s*=", text, re.I):
        return ""  # it may come from there
    for name in re.findall(r"""\son[a-z]+\s*=\s*["']\s*(?:return\s+|await\s+)?([A-Za-z_$][\w$]*)\s*\(""", text):
        if name not in ("alert", "confirm", "prompt", "print", "open", "close", "fetch", "if", "for", "setTimeout", "function", "scrollTo", "focus") and not re.search(
                rf"function\s*\*?\s*{re.escape(name)}\s*\(|(?<![\w$]){re.escape(name)}\s*[=:](?!=)", text):
            return name
    return ""


def _deaf_button(text: str) -> str:
    """A button that nothing listens to, as it stands in the page. Where a script takes its buttons by a rule, nothing is said."""
    scripts = " ".join(_A_SCRIPT.findall(text))
    if re.search(r"<script[^>]*\ssrc\s*=", scripts, re.I) or _ANY_BUTTON.search(scripts):
        return ""
    for tag in _A_BUTTON.findall(_A_SCRIPT.sub(" ", text)):
        of_a_form = re.search(r"<form\b", text, re.I) and not re.search(r"type\s*=\s*[\"']?button\b", tag, re.I)
        names = " ".join(re.findall(r"\b(?:id|class|name|data-[\w-]+)\s*=\s*[\"']?([^\"'>]+)", tag, re.I)).split()
        if not of_a_form and not re.search(r"\son[a-z]+\s*=|\bdisabled\b|\bdata-", tag, re.I) and not any(
                re.search(rf"(?<![\w-]){re.escape(one)}(?![\w-])", scripts) for one in names):
            return tag
    return ""


def wrong_in(text: str, name: str, programs: Dict[str, str], wanted: bool = False) -> str:
    """What the model has to hear about the buttons of its page. `programs`: what lies beside it, by name; `wanted`: a file
    is to come out of what is typed in."""
    text = _without_remarks(text)
    waiting = [one for one, program in programs.items() if DATA in program]
    if _ITS_OWN.search(text):
        return f"In {name} you wrote a cepuk of your own, so its button starts nothing. Take that out and call the one that is there."
    makes = f"const done = await window.cepuk.run(\"{waiting[0]}\", rows);" if waiting and not programs_of(text) else ""
    missing = _calls_nothing(text)
    if missing:
        return (f"In {name} an element calls {missing}(), but no script in it has that function, so nothing happens when it is pressed. Write it into the script"
                + (f": async function {missing}() {{ {makes} }} This call is real and works in the finished page, so nothing is to be simulated." if makes else "."))
    if makes:
        return (f"Nothing in {name} starts {waiting[0]} yet. It needs a button, <button onclick=\"makeFile()\">…</button>, and in the script its function, both in one answer: "
                f"async function makeFile() {{ {makes} }} This call is real and works in the finished page, so nothing is to be simulated.")
    if wanted and not programs_of(text):
        return (f"The person wants to get a file, such as an Excel table, out of what is typed into {name}, and nothing makes it yet. Write the program table.py, which "
                f"reads {DATA} and makes that file, and let a button of {name} call await window.cepuk.run(\"table.py\", rows).")
    writes = next((one for one in programs_of(text) if _WRITES_DATA.search(programs.get(one, ""))), "")
    if writes:
        return (f"{writes} writes into {DATA}. That file only brings in what the person typed, and the page keeps its entries by itself: take the lines out of "
                f"{writes} that write it. What it makes is the file for the person, and nothing else.")
    silent = _deaf_button(text)
    if silent:
        does = f"async function makeFile() {{ const done = await window.cepuk.run(\"{programs_of(text)[0]}\", rows); }}" if programs_of(text) else ""
        return (f"In {name} the button {silent} does nothing when it is pressed: it has no onclick, and no script listens to it. Give it its onclick and the function for it"
                + (f". If it is the one that makes the file, that is {does} and this happens only when it is pressed, not when the page opens." if does else "."))
    deaf = [one for one in _SENDS.findall(text) if one in programs and one not in waiting]
    if deaf:
        return (f"{name} sends to {deaf[0]} what the person types in, but {deaf[0]} never opens {DATA}, so all of that is lost and made-up rows would come out. "
                f"Let {deaf[0]} read them, rows = json.load(open(\"{DATA}\", encoding=\"utf-8\")), and nothing else, and try it with a block ```json {DATA} beside it: "
                "an example in exactly the shape that the page sends.")
    return ""


def one_way(text: str) -> str:
    """Every date in the text written as a date field of a page sends it, so that two texts can be compared."""
    return _WRITTEN_DATE.sub(lambda one: f"{one[3]}-{int(one[2]):02}-{int(one[1]):02}", text)


def _forms(sends: Sequence[str]) -> Dict[str, List[Any]]:
    """By its name, every value that a page was seen to send."""
    found: Dict[str, List[Any]] = {}

    def go(one: Any) -> None:
        for name, value in one.items() if isinstance(one, dict) else (("", part) for part in one) if isinstance(one, list) else ():
            go(value) if isinstance(value, (dict, list)) else found.setdefault(name, []).append(value)

    for data in sends:
        go(json.loads(data))
    return found


def as_sent(example: str, page: Optional[str], sends: Sequence[str] = ()) -> str:
    """The example of page.json in the forms that a browser really sends, "" when it has them already. `page`: the text of
    the page, None when it is still to be written. What it was seen to send tells it best; without that, its fields do."""
    try:
        data = json.loads(example)
    except ValueError:
        return ""
    code = _without_remarks(page or "")
    fields = page is None or bool(_DATE_FIELD.search(code))
    local = not fields and bool(_LOCAL_DATE.search(_SHOWN.sub("", code))) and "toISOString" not in code
    text = bool(re.search(r"<(?:input|select|textarea)\b", code, re.I)) and not _TO_NUMBER.search(code)

    seen = _forms(sends)

    def sent(value: Any, name: str = "") -> Any:
        if isinstance(value, dict):
            return {key: sent(one, key) for key, one in value.items()}
        if isinstance(value, list):
            return [sent(one, name) for one in value]
        if name in seen and isinstance(value, (int, float)):
            return str(value) if not isinstance(value, bool) and all(isinstance(one, str) for one in seen[name]) else value
        if name in seen and isinstance(value, str) and (day := _DATE.fullmatch(value.strip())) and all(isinstance(one, str) and _DATE.fullmatch(one) for one in seen[name]):
            return value
        if isinstance(value, str) and fields and _WRITTEN_DATE.fullmatch(value.strip()):
            return one_way(value.strip())
        if isinstance(value, str) and local and (day := _DATE.fullmatch(value.strip())):
            return f"{day[3]}.{day[2]}.{day[1]}"
        return str(value) if text and isinstance(value, (int, float)) and not isinstance(value, bool) else value

    new = sent(data)
    return json.dumps(new, ensure_ascii=False, indent=1) if new != data else ""


def other_names(text: str, name: str, programs: Dict[str, str], example: str) -> str:
    """The model tried its program with an example of page.json that names the values otherwise than its page does. That is
    only a hint: a page can put its names together out of parts."""
    waiting = [one for one in programs_of(text) if DATA in programs.get(one, "")]
    strange = [one for one in names_in(example) if one not in text]
    if waiting and strange:
        return (f"In your example {DATA} an entry has the names {', '.join(strange[:6])}, and {name} never sends such names: {waiting[0]} would not find what the "
                f"person typed in. Let both use the same names, and try {waiting[0]} once more with an example as {name} sends it.")
    return ""


def one_button(text: str, name: str, programs: Dict[str, str]) -> str:
    """Where there is but one button to add an entry and to make the file, it changes its meaning, and after a reload the
    file cannot be made any more. Only a hint as well: a page can make its file by itself."""
    text = _without_remarks(text)
    waiting = [one for one in _SENDS.findall(text) if DATA in programs.get(one, "")]
    if waiting and re.search(r"<(?:input|textarea|select)\b", text, re.I) and len(_BUTTON.findall(text)) == 1:
        return (f"{name} has only one button, which would have to add an entry and to make the file as well: after a reload nobody could make the file. Put a second "
                f"<button type=\"button\"> into the HTML beside it, there from the beginning, that does nothing but call {waiting[0]}. The first one only adds an entry.")
    return ""


def beside(page: Path) -> List[Path]:
    """The programs of a page of the person, which have to go along when it is changed."""
    names = programs_of(page.read_text(encoding="utf-8", errors="replace")) if page.suffix.lower() in (".html", ".htm") else []
    return [one for name in names if (one := page.parent / Path(name).name).is_file() and not one.is_symlink()]


def what_it_keeps(page: Path) -> str:
    """How the data looks that the person has written into this page already."""
    kept = {key: one[0] for key, one in _read(page).get("kept", {}).items() if one[0] is not None}
    return "\n".join(f"{key}: {value[:400]}" for key, value in list(kept.items())[:8])


def hand_over(old: Path, new: Path) -> None:
    """The new version of a page begins with the data of the old one."""
    state = _read(old)
    if state.get("kept") and new.is_file() and not _store(new).exists():
        _write(new, {"secret": secrets.token_urlsafe(24), "kept": state["kept"]})
