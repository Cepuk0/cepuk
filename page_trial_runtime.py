#!/usr/bin/env python3
"""A page that the workshop has written is opened and used before a person gets it: its fields are filled in, its buttons
pressed, and it is opened a second time.

No browser is needed for that. `web/page_trial.js` stands in for one, inside a small engine for JavaScript, in the same
kind of closed room as the programs (closed_python_runtime): the page sees nothing of the computer. The engine is loaded
once and compared with a check sum here. Where it cannot be had, or where the page uses something that the stand-in does
not know, nothing is said about the page: a page is never blamed for what is missing here."""
from __future__ import annotations

import functools
import json
import logging
import re
import shutil
import tempfile
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import closed_python_runtime as closed
import made_pages_runtime

log = logging.getLogger(__name__)

ADDRESS = "https://github.com/quickjs-ng/quickjs/releases/download/v0.18.0/qjs-wasi.wasm"
CHECK_SUM = "2c218412cb8b17e46ee91bea7556ec38f5b9b6bd6312fddd3ceeed14aa71eaaa"
SECONDS = 20
MEMORY = 256 * 2 ** 20
LONGEST_PAGE = 400_000  # characters
_TRIAL = Path(__file__).resolve().parent / "web" / "page_trial.js"
_NOT_AGAIN_SO_SOON = 900  # seconds, after it could not be loaded
_failed_at = float("-inf")

# What every browser has and the stand-in may lack. Such a name says nothing about the page.
_OF_BROWSERS = re.compile(
    r"(?:HTML|SVG|WebG|RTC|IDB|CSS|DOM|Media|Audio|Canvas|Performance|Text|Animation|XPath|XML|Web|Image|Offscreen|Speech|USB|Bluetooth|Gamepad|Payment|Push|Service|Shared|Touch|Window)[A-Z]\w*"
    r"|\w*(?:Event|Element|Observer|Node|List|Stream|Reader|Writer|Worker|Collection|Channel|Request|Response|Error|Headers|Range|Selection)"
    r"|navigation|locationbar|menubar|personalbar|scrollbars|statusbar|toolbar|external|styleMedia|scheduler|trustedTypes|indexedDB|createImageBitmap|webkitURL|customElements"
    r"|cookieStore|caches|show\w+|find|chrome|webkit\w+|moz\w+|documentPictureInPicture|launchQueue|viewport|WebAssembly|TextEncoder|TextDecoder|URLSearchParams|AbortController|AbortSignal"
    r"|queueMicrotask|performance|escape|unescape|credentialless|crossOriginIsolated|clientInformation|on\w+|screen\w+|getScreenDetails|moveTo|moveBy|resizeTo|resizeBy|Lock|LockManager")
_LACKING = re.compile(r"(\S+) is not defined")
_UNHANDLED = re.compile(r"^Possibly unhandled promise rejection: (.+)\n((?:[ \t]+at .*\n?)*)", re.M)


def _place() -> Path:
    return closed._home().with_name("page_trial") / CHECK_SUM[:16]


def _loaded(target: Path) -> None:
    closed._loaded(target, ADDRESS, CHECK_SUM)


def make_ready(load: Optional[Callable[[Path], None]] = None) -> bool:
    """Whether pages can be tried here. The engine is got once; without internet it just is not there."""
    global _failed_at
    engine = _place() / "engine.wasm"
    try:
        if not closed.possible():
            return False
        if engine.is_file():
            return True
        if time.monotonic() - _failed_at < _NOT_AGAIN_SO_SOON:
            return False
        engine.parent.mkdir(parents=True, exist_ok=True)
        new = engine.with_suffix(".new")
        (load or _loaded)(new)
        new.replace(engine)
        return True
    except Exception as error:  # noqa: BLE001 - no internet, a full disk: the page is then only read, as before
        log.warning("pages cannot be tried now: %r", error)
        _failed_at = time.monotonic()
        return False


def _once(given: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """What happened with the page, None when nothing can be said about it."""
    with tempfile.TemporaryDirectory(prefix="cepuk-page-") as name:
        aside, folder = Path(name), Path(name) / "work"
        folder.mkdir()
        shutil.copy(_TRIAL, folder / "trial.js")
        (folder / "given.json").write_text(json.dumps(given, ensure_ascii=False), encoding="utf-8")
        done = closed._child({"do": "page", "engine": str(_place() / "engine.wasm"), "machine": str(_place() / "engine.machine"), "folder": str(folder),
                              "aside": str(aside), "seconds": SECONDS, "memory": MEMORY}, SECONDS + 20)
        said = {one: (aside / one).read_bytes()[:closed.MOST_WORDS].decode("utf-8", "replace") if (aside / one).is_file() else "" for one in ("out", "err")}
    if done.get("why"):
        log.info("a page could not be tried: %s", done)
        return None
    try:
        told = json.loads(said["out"].strip().splitlines()[-1])
    except (ValueError, IndexError):
        log.warning("the trial of a page broke off: %s", said["err"][-300:])
        return None
    for what, where in _UNHANDLED.findall(said["err"]):
        line = re.search(r"<evalScript>:(\d+)", where)
        told["errors"].append({"at": None, "what": what, "line": int(line[1]) if line else 0})
    return told


@functools.lru_cache(maxsize=32)
def _tried(text: str, language: str) -> Optional[Dict[str, Any]]:
    """The page used by two people: one writes words into its fields, the other one numbers. What goes wrong with both is the page's own fault."""
    given = {"page": text, "language": language, "kept": {}}
    both = [_once({**given, "numbers": numbers}) for numbers in (False, True)]
    if None in both or any(one["unsure"] for one in both):
        log.info("nothing is said about this page: %s", [one and one["unsure"] for one in both])
        return None
    words, numbers = both
    theirs = {one["what"] for one in numbers["errors"]}
    found = {**words, "errors": [one for one in words["errors"] if one["what"] in theirs], "sent": [one["runs"][-1] for one in both if one["runs"]], "again": None}
    if words["kept"] or words["runs"] and words["starts"]:
        found["again"] = _once({**given, "numbers": False, "kept": words["kept"], "again": words["starts"]})
    return found


def tried(text: str, language: str = "en") -> Optional[Dict[str, Any]]:
    """None: nothing is known. Else "errors", "runs", "sent" (the last call of a program, for each of the two people), "deaf", …"""
    if len(text) > LONGEST_PAGE or not re.search(r"<script\b|\son[a-z]+\s*=", text, re.I) or not make_ready():
        return None
    return _tried(text, language)


_PAIRS = {")": "(", "]": "[", "}": "{"}
_IN_A_SCRIPT = re.compile(r"//[^\n]*|/\*.*?\*/|'(?:\\.|[^'\\\n])*'|\"(?:\\.|[^\"\\\n])*\"|[(){}\[\];`/]|\n", re.S)
_A_PATTERN = re.compile(r"/(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\n\[])+/\w*")
_WORDS_OF_A_TEXT = re.compile(r"(?:\\.|\$(?!\{)|[^`\\$])*", re.S)


def _begins(line: str) -> int:
    return len(line) - len(line.lstrip())


def _bracket(text: str, line: int) -> str:
    """Where a script that cannot be read has a bracket too few or too many. The engine only names the place where it gave up,
    and the bracket that is missing there was often opened far above it."""
    block = next((one for one in re.finditer(r"<script\b[^>]*>(.*?)</script", text, re.S | re.I)
                  if text.count("\n", 0, one.start(1)) < line <= text.count("\n", 0, one.end(1)) + 1), None)
    if not block:
        return ""
    script, lines = block[1], text.split("\n")
    opened: List[Any] = []  # (bracket, its line)
    crooked = 0  # the line of the first one whose closing bracket stands further left or right than that line begins
    at, now = 0, text.count("\n", 0, block.start(1)) + 1

    def shown(number: int) -> str:
        return f"line {number}: «{lines[number - 1].strip()[:200]}»"

    while True:
        if opened and opened[-1][0] == "`":
            words = _WORDS_OF_A_TEXT.match(script, at)
            now, at = now + words[0].count("\n"), words.end()
            if script.startswith("${", at):
                opened.append(("{", now))
                at += 2
            elif script.startswith("`", at):
                opened.pop()
                at += 1
            else:
                return f"The text that begins with ` in {shown(opened[-1][1])} has no ` at its end."
            continue
        found = _IN_A_SCRIPT.search(script, at)
        if not found:
            break
        sign, at = found[0], found.end()
        if sign == "/":
            pattern, before = _A_PATTERN.match(script, found.start()), script[max(0, found.start() - 200):found.start()].rstrip()
            if pattern and (not before or before[-1] in "(,=:[!&|?{};+" or re.search(r"\b(?:return|typeof|case)$", before)):
                at = pattern.end()
        elif sign in "([{`":
            opened.append((sign, now))
        elif sign in _PAIRS or sign == ";" and opened and opened[-1][0] in "([":
            if not opened:
                return f"There is one «{sign}» too many in {shown(now)}."
            bracket, above = opened[-1]
            if sign == ";" and re.search(r"\bfor\s*\(", lines[above - 1]):
                continue
            if sign == ";" or bracket != _PAIRS[sign]:
                closes = next(one for one, other in _PAIRS.items() if other == bracket)
                return (f"The «{bracket}» that was opened in {shown(crooked if crooked and bracket == '{' else above)} is still open there: a «{closes}» is missing before the «{sign}» in {shown(now)}."
                        + (f" Or that «{sign}» is one too many." if sign != ";" else ""))
            opened.pop()
            if sign == "}" and not crooked and lines[now - 1].lstrip().startswith("}") and _begins(lines[now - 1]) != _begins(lines[above - 1]):
                crooked = above
        now += sign.count("\n")
    if not opened:
        return ""
    return f"The «{opened[-1][0]}» that was opened in {shown(crooked if crooked and opened[-1][0] == '{' else opened[-1][1])} is never closed."


def _broken(told: Dict[str, Any], sure: bool) -> Optional[Dict[str, Any]]:
    """The first error of the page's script. `sure`: only such that no browser could take another way."""
    for one in told["errors"]:
        kind, missing = one["what"].split(":")[0], _LACKING.search(one["what"])
        if missing and _OF_BROWSERS.fullmatch(missing[1]):
            return None  # what comes after it may only come from it
        if re.search(r"not a function|not a constructor|not iterable|no setter|read-only|invalid 'instanceof'", one["what"]):
            continue  # it may be there in a browser
        if kind in (("ReferenceError", "SyntaxError") if sure else ("TypeError", "RangeError")):
            return one
    return None


def _too_early(lines: List[str], line: int) -> str:
    """The cause, when a script looks for a part of the page that is written below it."""
    ends = next((at for at, one in enumerate(lines[max(line - 1, 0):], max(line - 1, 0)) if re.search(r"</script\b", one, re.I)), len(lines))
    above = "\n".join(lines[max(line - 40, 0):line])
    for wanted in reversed(re.findall(r"(?:getElementById\(\s*|querySelector\(\s*)[\"'`]#?([\w-]+)[\"'`]", above)):
        if re.search(rf"\bid\s*=\s*[\"']?{re.escape(wanted)}\b", "\n".join(lines[ends + 1:])):
            return (f"The script runs before «{wanted}» is there, for that stands below the script in the page. Take this script out of its place, <script> and </script> "
                    "with it, and put it at the end, right before </body>. ")
    return ""


def wrong_in(text: str, name: str, told: Dict[str, Any], hint: bool = False) -> str:
    """What the model has to hear after the trial of its page. `hint`: what is only likely to be wrong."""
    broken = _broken(told, sure=not hint)
    if broken:
        lines = text.split("\n")
        at, line = broken["at"], broken["line"]
        code = f", line {line}: «{lines[line - 1].strip()[:200]}»" if 0 < line <= len(lines) else ""
        when = "While it was used" if at is None else f"When the button «{at}» was pressed" if at else "Already while it opened"
        if broken.get("unread"):
            bracket = _bracket(text, line)
            return f"{name} was opened, and nothing of its script can run: {broken['what']}{code}. {bracket + ' ' if bracket else ''}Put that right."
        return f"{name} was opened, filled in, and its buttons were pressed. {when}, its script broke off with {broken['what']}{code}. {_too_early(lines, line) if at == "" and "of null" in broken["what"] else ""}Put that right."
    if not hint:
        return ""
    if told["deaf"]:
        return f"{name} was opened and its buttons were pressed. Nothing listens to the button «{told['deaf'][0]}», so nothing happens when it is pressed. Connect it with what it is meant to do."
    if told["opened"]:
        return (f"{name} was opened, and it started {told['runs'][0]['program']} at once, before anybody had typed anything in. It must do that only when its button is pressed: "
                "take the call out of what happens on opening.")
    again = told["again"] if told["again"] and not told["again"]["unsure"] else None
    kept = json.dumps(told["kept"], ensure_ascii=False)
    lost = [one for one in told["shown"] if again and one in kept and one not in again["read"]]
    if lost and len(lost) == len(told["shown"]):
        return (f"{name} was opened, entries were typed in, and the page showed them: «{'», «'.join(lost)}». Then it was opened anew: they are still in localStorage, but the page "
                "does not show them, so the person takes them for lost. Let the script read them with localStorage.getItem and show them all once at its end as well, when the page opens.")
    if not told["runs"] or not told["starts"]:
        return ""
    program, entries = told["sent"][0]["program"], [made_pages_runtime._entries(one["data"]) for one in told["sent"]]
    if entries[0] and told["typed"] > len(entries[0]) and told["runs"][-1]["data"].startswith("["):
        return (f"{name} was opened and two entries were typed in one after the other, but only {len(entries[0])} arrived in {program}: {told['sent'][0]['data'][:300]} "
                "Every new entry has to be added to those before it, and it must always be possible to add one more.")
    empty = [key for key, value in (entries[0][-1].items() if entries[0] and isinstance(entries[0][-1], dict) else ()) if value is None
             and all(one and isinstance(one[-1], dict) and one[-1].get(key) is None for one in entries)]
    if empty:
        return (f"{name} was opened and every field was filled in, but «{empty[0]}» arrives in {program} without a value (null): {told['sent'][0]['data'][:300]} "
                "Look at how it is read out of its field.")
    if entries[0] and again:
        back = made_pages_runtime._entries(again["runs"][-1]["data"]) if again["runs"] else []
        if len(back) < len(entries[0]):
            return (f"{name} was opened, {len(entries[0])} entries were typed in, and then it was opened anew: "
                    + (f"only {len(back)} of them went to {program}. " if again["runs"] else f"the button «{told['starts'][0]}» no longer starts {program}. ")
                    + "Keep all entries in localStorage, read them again when the page opens, and let the button that makes the file be there from the beginning.")
    return ""


def cannot_run(text: str, name: str, told: Optional[Dict[str, Any]]) -> str:
    """What is wrong with a page whose script cannot even be read. It comes before all else: what it lacks can only be seen when it runs."""
    broken = _broken(told, sure=True) if told else None
    return wrong_in(text, name, told) if broken and broken.get("unread") else ""


def sends(told: Optional[Dict[str, Any]], program: str) -> List[str]:
    """What the page really hands to its program, once with words in its fields and once with numbers."""
    return list(dict.fromkeys(one["data"] for one in told["sent"] if one["program"].split("/")[-1] == program and made_pages_runtime._entries(one["data"]))) if told else []
