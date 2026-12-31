#!/usr/bin/env python3
"""What Cepuk knows of an app or a site on the phone: which press shows what.

In a place where Cepuk has never been, it offers to look around for a minute: it opens the menus and main pages, goes
back, and keeps what it saw. The next time the way is known. What it sees while working is added.

Kept are only the names the app itself has given to its buttons and menus, chosen by the model; whatever it does not
clearly name so, a chat, an article, a person, is dropped. On the tour nothing is typed and nothing is pressed that does
more than open a page. The map belongs to the home and says nothing about who was where."""
from __future__ import annotations

import difflib
import json
import logging
import os
import re
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

import consent_runtime
import infra.tool_runtime

log = logging.getLogger(__name__)

MOST_PRESSES, MOST_SECONDS = 12, 120
FIRST, DEEPER = 8, 2  # so many presses on the first page, and on each page behind it
MOST_PLACES, MOST_WAYS, MOST_NAMES, LONGEST = 80, 30, 12, 48
FEWEST = 3  # with fewer things to press the page is still loading, or a question stands before it
MOST_WAITS = 3

_HOST = re.compile(r"^(?:https?://)?((?:[\w-]+\.)+[a-z]{2,})(?:[/?#]\S*)?$", re.I)
_LOCK = threading.Lock()
MOST_WAITING = 20
_waiting: List[Tuple[str, List[List[Any]], bool]] = []
_NUMBERS = {"type": "object", "properties": {"numbers": {"type": "array", "items": {"type": "integer"}}}, "required": ["numbers"]}
_MAY = {"type": "object", "properties": {"says": {"type": "string", "enum": ["yes", "later", "never", "other"]}}, "required": ["says"]}

# What a press on the tour would do. A first tour pressed «Sprachmodus», and a program of others listened to the room (30.12.).
_SHOWS = ("opens a menu", "shows another page of the app")
_STARTS = ("starts to listen or to speak: a voice mode, dictation, a call", "opens the camera, the photos or the files, or records",
           "switches a mode on or off, such as incognito or dark", "begins, sends, buys, changes or deletes something", "opens a single chat, article, person or picture",
           "leaves the app, signs in or out", "not clear")
_PRESS = {"type": "object", "properties": {"press": {"type": "string", "enum": [*_SHOWS, *_STARTS]}}, "required": ["press"]}
_NEVER = re.compile(r"voice|speech|sprach(?!e\b|en\b)|sprech|diktier|dictat|mikro|micro|kamera|camera|anruf|\bcalls?\b|aufnahm|aufnehm|record|in[ck]ognito|privat(?:er|e) (?:tab|modus)|голос|микрофон|камер|звон|запис|инкогнито|\blive\b", re.I)

OFFER = {"ru": "В «{place}» я впервые. Дашь мне минуту-две осмотреться? Запомню, что где, и потом буду помогать быстрее.",
         "de": "In „{place}“ bin ich zum ersten Mal. Gibst du mir ein, zwei Minuten zum Umsehen? Ich merke mir, wo was ist, und helfe dir dann schneller.",
         "en": "I am in “{place}” for the first time. May I look around for a minute or two? I will remember what is where and help you faster later."}
WHICH = {"ru": "Уточню: {names}?", "de": "Welche App meinst du: {names}?", "en": "Which app do you mean: {names}?"}
OR = {"ru": " или ", "de": " oder ", "en": " or "}
LOOKS = {"ru": "Осматриваюсь: «{name}»", "de": "Ich sehe mich um: „{name}“", "en": "Looking around: “{name}”"}
LOOKS_BACK = {"ru": "Осматриваюсь, возвращаюсь", "de": "Ich sehe mich um und gehe zurück", "en": "Looking around, going back"}


def answered(said: str) -> Dict[str, Any]:
    """The JSON of an answer, also when the model has put it into a frame of ```json."""
    return json.loads(said[said.index("{"):said.rindex("}") + 1])


def place_of(app: str, parts: List[Dict[str, Any]], apps: str) -> str:
    """The site in a browser, else the app; "" for the home screen and the system, which are no place to learn."""
    for part in parts[:12]:
        host = _HOST.match(part["text"].strip()) if part["kind"] == "field" else None
        if host:
            return host[1].lower().removeprefix("www.")
    return app if app in apps.split(", ") else ""


# ------------------------------------------------------------------ the map

def _book() -> Any:
    import core_context
    import foundation_runtime

    return core_context.project_dir(foundation_runtime._p(None)) / "phone_places.json"


def _all() -> Dict[str, Dict[str, Any]]:
    try:
        kept = json.loads(_book().read_text(encoding="utf-8"))
        return {str(place): one for place, one in kept.items() if isinstance(one, dict) and isinstance(one.get("ways"), list)}
    except (OSError, ValueError, AttributeError):
        return {}


def is_new(place: str) -> bool:
    return bool(place) and not _all().get(place, {}).get("asked")


def been_in(most: int = 8) -> List[str]:
    """The apps Cepuk has been in, the last ones first: the ear knows their names from then on."""
    return [place for place in reversed(_all()) if "." not in place][:most]


def sound_alike(name: str, apps: str) -> List[str]:
    """Other apps of the phone whose names sound like this one, as long as Cepuk has not been in it: «Cloud» is easily heard for a name close to it."""
    every, said = apps.split(", "), name.lower()
    if name not in every or name in _all():
        return []
    return [one for one in dict.fromkeys(every) if one != name and not set(one.lower().split()) & set(said.split()) and said not in one.lower() and one.lower() not in said
            and difflib.SequenceMatcher(None, one.lower(), said).ratio() >= 0.7][:2]


def known(place: str) -> str:
    """The map as the model reads it beside the screen."""
    lines = []
    for way in _all().get(place, {}).get("ways", []) if place else []:
        via, press, shows = way
        lines.append(f"- {'the first page' if not press else (f'«{via}», then ' if via else '') + f'«{press}»'} shows: {', '.join(shows)}")
    return "\n".join(lines)


def _write(place: str, ways: List[List[Any]], asked: bool) -> None:
    with _LOCK:
        kept = _all()
        old = kept.pop(place, {"ways": []})
        fresh = {(via, press): [via, press, shows] for via, press, shows in old["ways"]}
        for via, press, shows in ways:
            fresh.pop((via, press), None)
            fresh[(via, press)] = [via, press, shows]
        kept[place] = {"asked": bool(old.get("asked")) or asked, "ways": list(fresh.values())[-MOST_WAYS:]}
        for name in list(kept)[:-MOST_PLACES]:
            del kept[name]
        book = _book()
        try:
            new = book.with_suffix(".new")
            new.write_text(json.dumps(kept, ensure_ascii=False), encoding="utf-8")
            os.replace(new, book)
        except OSError as error:
            log.warning("the map of a place was not kept: %s", type(error).__name__)


def not_wanted(place: str) -> None:
    """The person said no to looking around: it is not offered here again."""
    _write(place, [], True)


def _numbers(asked: str, most: int) -> List[int]:
    try:
        said = answered(infra.tool_runtime.ollama_chat([{"role": "user", "content": asked}], form=_NUMBERS, temperature=0.0, think=False, num_predict=400))
        return [one for one in dict.fromkeys(said["numbers"]) if isinstance(one, int) and 0 <= one < most]
    except (OSError, RuntimeError, ValueError, KeyError, TypeError) as error:
        log.warning("no choice for the map: %s", type(error).__name__)
        return []


def keep(place: str, ways: List[List[Any]], toured: bool = False) -> None:
    """Only what the model names as the app's own words goes to the disk; without its answer nothing does."""
    ways = [[way[0].split(" / ")[0], way[1].split(" / ")[0], *way[2:]] for way in ways]
    names = list(dict.fromkeys(name for way in ways for name in (way[0], way[1], *way[2]) if name))[:150]
    screens = "\n\n".join("A screen from top to bottom: " + " | ".join(way[3]) for way in ways if len(way) > 3)[:9000]
    own = set()
    if names:
        chosen = _numbers(
            f"Somebody looked around in «{place}» on their phone.\n{screens}\n\nThese words could be pressed there:\n" + "\n".join(f"[{number}] {name}" for number, name in enumerate(names))
            + "\n\nWhich of them did the maker of the app write, so that everybody sees the same there: names of menus, tabs, functions, categories and settings? «My account» or «Meine Bestellungen» "
            "is such a name too. Leave out everything that belongs to this person or to others: names of people, chats, companies in a list, titles of articles and adverts, messages, addresses, "
            "amounts, numbers, dates, and every line below a heading such as «Recent», «Pinned», «Zuletzt verwendet», whatever it sounds like. "
            'When in doubt leave it out. Answer with JSON: {"numbers": [...]}', len(names))
        own = {names[number] for number in chosen}
    clean = []
    for via, press, shows, *_ in ways:
        shows = [name for name in shows if name in own][:MOST_NAMES]
        if shows and (not press or press in own) and (not via or via in own):
            clean.append([via, press, shows])
    if clean or toured:
        _write(place, clean, toured)


def keep_later(place: str, ways: List[List[Any]], toured: bool = False) -> None:
    """The person does not wait for this: the route sends the answer first and calls ``keep_waiting`` behind it."""
    if place and (ways or toured):
        with _LOCK:
            _waiting.append((place, ways, toured))
            del _waiting[:-MOST_WAITING]


def keep_waiting() -> None:
    while True:
        with _LOCK:
            if not _waiting:
                return
            work = _waiting.pop(0)
        keep(*work)


# ------------------------------------------------------------------ what a screen offers

def _name(part: Dict[str, Any]) -> str:
    return part["label"] or part["text"]


def names_on(parts: List[Dict[str, Any]]) -> List[str]:
    """What can be pressed here by name; long lines and those with an address or a number are contents."""
    return list(dict.fromkeys(name for part in parts if part["press"] and part["kind"] in ("button", "entry", "image", "option", "switch")
                              for name in [_name(part)] if 1 < len(name) <= LONGEST and "@" not in name and not re.search(r"\d{3}", name)))


def _around(parts: List[Dict[str, Any]]) -> List[str]:
    """The screen from top to bottom, with its headings: «Zuletzt verwendet» tells what the lines below it are. Never written down."""
    return [_name(part).split(" / ")[0][:LONGEST] for part in parts if _name(part) and not part["secret"] and part["kind"] != "field"][:60]


def _heads(names: List[str]) -> List[str]:
    """«Sort by / First name»: behind the stroke stands what this person has set."""
    return list(dict.fromkeys(name.split(" / ")[0] for name in names))[:3 * MOST_NAMES]


def filled(parts: List[Dict[str, Any]]) -> bool:
    """Something is written here already: going to and fro could lose it. The address of the browser is no such thing."""
    return any(part["kind"] == "field" and (part["full"] or part["text"] and not _HOST.match(part["text"].strip())) for part in parts)


def seen_after(via: str, press: str, before: List[str], parts: List[Dict[str, Any]]) -> Optional[List[Any]]:
    shows = _heads([name for name in names_on(parts) if name not in before and name != press])
    return [via, press, shows, _around(parts)] if shows else None


# ------------------------------------------------------------------ the tour

def may_look(place: str, language: str, answer: str) -> str:
    """"yes", "later", "never", or "other": the person did not answer the offer but said what they want."""
    said = consent_runtime.classify_consent(answer)
    if said != "other":
        return {"yes": "yes", "no": "never"}[said]
    asked = (f"A helper on a phone asks the person: {OFFER[language].format(place=place)}\nThe person answers: {json.dumps(answer[:300], ensure_ascii=False)}\n\n"
             "What does the person say?\n- yes: it may look around now, in whatever words.\n- later: not now, no time, first the work.\n- never: it shall not do that.\n"
             '- other: no answer to this question, but a wish or a question of its own.\nAnswer with JSON: {"says": "yes", "later", "never" or "other"}')
    try:
        said = answered(infra.tool_runtime.ollama_chat([{"role": "user", "content": asked}], form=_MAY, temperature=0.0, think=False)).get("says")
    except (OSError, RuntimeError, ValueError, AttributeError):
        said = ""
    return said if said in ("yes", "later", "never") else "other"


def begin(place: str, first: bool = True) -> Dict[str, Any]:
    return {"place": place, "pages": [], "pressed": "", "ways": [], "presses": 0, "since": time.monotonic(), "waits": 0, "lost": 0, "leaving": 0, "first": first}


def only_shows(place: str, app: str, screen: str, part: Dict[str, Any]) -> bool:
    """Whether this press may be made only to see what is behind it: stricter than in a work the person has ordered."""
    if _NEVER.search(f"{part['label']} {part['text']}"):
        return False
    asked = (f"On a phone, in «{place}», somebody only wants to look what is where, and is about to press {part['kind']} «{_name(part)}». The screen of {app}:\n{screen}\n\n"
             "What does this press do? Choose one:\n" + "\n".join(f"- {one}" for one in (*_SHOWS, *_STARTS)) + '\nAnswer with JSON: {"press": "the chosen line"}')
    try:
        return answered(infra.tool_runtime.ollama_chat([{"role": "user", "content": asked}], form=_PRESS, temperature=0.0, think=False)).get("press") in _SHOWS
    except (OSError, RuntimeError, ValueError, AttributeError):
        return False


def _choose(tour: Dict[str, Any], app: str, screen: str, parts: List[Dict[str, Any]], most: int) -> List[str]:
    deeper = bool(tour["pages"])
    chosen = _numbers(
        f"You look around in «{tour['place']}» on a phone to learn what is where. Nothing may be changed. The screen of {app}:\n{screen}\n\n"
        f"Choose at most {most} parts that are worth opening "
        + ("here: only menus of this page, such as three dots, «Weitere Optionen», «More options», or a page of settings of the app. Mostly there is one or none. " if deeper else
           "to learn the app: its menus, its tabs, its main functions, the most important first. The page where one would write something new, such as a message or an advert, is one of them: it is only opened. No categories of goods or topics, they are contents. ")
        + "Never the contents: no chat, article, advert, person, picture, search result. Nothing that sends, calls, buys, deletes, listens, speaks, records, opens the camera or files, switches a mode such as incognito, logs in or out, or leads to advertising or to another app. "
        "Adverts and articles in a list are normal, only pass them over. Choose none only when a question or a notice about cookies covers the whole page. "
        'Answer with JSON: {"numbers": [numbers of the parts]}', len(parts))
    names = [_name(parts[number]) for number in chosen if parts[number]["press"] and not parts[number]["off"] and parts[number]["kind"] in ("button", "entry", "image")]
    been = {name for page in tour["pages"] for name in page["been"]}
    return [name for name in dict.fromkeys(names) if name and name not in been][:most]


def look(tour: Dict[str, Any], place: str, app: str, screen: str, parts: List[Dict[str, Any]], only_opens: Callable[[Dict[str, Any]], bool]) -> Optional[Dict[str, Any]]:
    """The next step of the tour, or None when it is over. ``only_opens`` is the same judge that decides what needs a yes."""
    pages, names = tour["pages"], names_on(parts)
    if tour["presses"] >= MOST_PRESSES or time.monotonic() - tour["since"] > MOST_SECONDS or any(part["secret"] for part in parts):
        if not tour["leaving"] and tour["pressed"]:
            way = seen_after(pages[-1]["via"], tour["pressed"], pages[-1]["names"], parts)
            tour["ways"] += [way] if way and place == tour["place"] else []
        tour["leaving"] += 1
        # The work begins where the tour began, not deep in some panel.
        if place != tour["place"] or not pages or tour["leaving"] > 4 or len(set(names) & set(pages[0]["names"])) * 2 >= len(pages[0]["names"]):
            return None
        return {"do": "back", "part": -1, "text": ""}
    if place != tour["place"]:  # going back has left the app, or a press led out of it
        tour["pressed"] = ""
        tour["lost"] += 1
        if not pages or tour["lost"] > 3:
            return None
        del pages[1:]
        if place or "." in tour["place"]:
            return {"do": "back", "part": -1, "text": ""}
        return {"do": "open_app", "part": -1, "text": tour["place"]}
    if not pages:
        todo = _choose(tour, app, screen, parts, FIRST) if len(names) >= FEWEST else []
        if not todo:
            tour["waits"] += 1
            return None
        pages.append({"via": "", "names": names, "todo": todo, "been": list(todo)})
        if tour["first"]:  # begun somewhere else, this is not the page the app opens with
            tour["ways"].append(["", "", _heads(names), _around(parts)])
    elif tour["pressed"]:
        pressed, page = tour["pressed"], pages[-1]
        tour["pressed"] = ""
        way = seen_after(page["via"], pressed, page["names"], parts)
        if way:
            tour["ways"].append(way)
            todo = _choose(tour, app, screen, parts, DEEPER) if len(pages) < 3 and not filled(parts) else []
            pages.append({"via": pressed, "names": names, "todo": todo, "been": list(todo)})
    while pages:
        page = pages[-1]
        here = {_name(part): number for number, part in reversed(list(enumerate(parts))) if part["press"] and not part["off"]}
        while page["todo"]:
            if page["todo"][0] not in here:
                if len(pages) > 1 or tour["lost"] or len(set(names) & set(page["names"])) * 2 >= len(page["names"]):
                    page["todo"].pop(0)
                    continue
                tour["lost"] += 1  # going back once was not enough
                return {"do": "back", "part": -1, "text": ""}
            name = page["todo"].pop(0)
            if only_opens(parts[here[name]]):
                tour["pressed"], tour["presses"] = name, tour["presses"] + 1
                return {"do": "tap", "part": here[name], "text": ""}
        if len(pages) == 1:
            return None
        pages.pop()
        if not pages[-1]["todo"] and len(pages) == 1 or pages[-1]["todo"] and pages[-1]["todo"][0] not in here:
            return {"do": "back", "part": -1, "text": ""}
    return None
