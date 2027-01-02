#!/usr/bin/env python3
"""The screens of the other computers of the home, for the phone.

A small program on such a computer (web/computer/program.ps1) calls home by itself, so no port is opened there. It shows a
code on its own screen; the device that says this code may look at that computer, and no other one may, not even in a home
that is open to its whole network. A picture is made only while somebody looks, lies in the memory for a few seconds and is
written nowhere. To press and to type is a second right: a device asks for it, and the person at that computer says yes
there. What a device does lies in the memory for a few seconds until the program has fetched it, and stands in no journal."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cepuk_service_runtime as service

STATE_FILE = "computers.json"
HEADER, COOKIE = "x-cepuk-computer", "cepuk_viewer"
PROGRAM = Path(__file__).resolve().parent / "web" / "computer" / "program.ps1"
LETTERS = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"  # none that looks like another one
CODE_LENGTH, CODE_SECONDS, WRONG_CODES = 8, 600, 20
MOST_COMPUTERS, MOST_VIEWERS, MOST_WAITING = 20, 20, 10
LOOK_SECONDS = 8  # so long one question for a picture counts; who has closed the page stops looking by itself
FRESH_SECONDS = 10  # an older picture is shown to nobody
HERE_SECONDS = 15  # a computer that has said nothing for longer is away
MOST_PICTURE = 1_500_000
MOST_DEEDS, DEED_SECONDS, ASK_SECONDS = 40, 5, 60  # an old press is never made up for
MOST_TEXT = 500
PRESSES = ("click", "double", "right", "move", "down", "up")
KEYS = ("enter", "back", "tab", "escape", "delete", "left", "right", "up", "down", "home", "end", "page_up", "page_down", "win", "copy", "paste", "cut", "undo", "all", "switch", "close")

KINDS = ("", "tv", "server", "mac", "tablet", "phone")  # what stands there: a computer, a box at the television, …
STATES = ("paused", "locked", "asks", "asleep")
WRONG_PROOFS, PROOF_SECONDS = 5, 900
LOCKED_KINDS = ("server", "mac", "tablet", "phone")  # opened by the fingerprint or PIN of the phone, once for each session
SESSION_SECONDS, LONGEST_SESSION, CHALLENGE_SECONDS = 900, 12 * 3600, 120

_LOCK = threading.RLock()
_codes: Dict[str, Dict[str, Any]] = {}  # the print of a computer's key -> its code
_live: Dict[str, Dict[str, Any]] = {}  # the print of a computer's key -> who looks, the last picture
_wrong: List[float] = []
_news = threading.Condition(_LOCK)


def _file() -> Path:
    return service.run_dir() / STATE_FILE


def _read() -> List[Dict[str, Any]]:
    try:
        kept = json.loads(_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [one for one in kept if isinstance(one, dict) and one.get("print")] if isinstance(kept, list) else []


def _write(kept: List[Dict[str, Any]]) -> None:
    path = _file()
    path.parent.mkdir(parents=True, exist_ok=True)
    draft = path.with_name(path.name + ".tmp")
    with os.fdopen(os.open(draft, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as file:
        json.dump(kept, file, ensure_ascii=False)
    os.replace(draft, path)


def _print(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def is_key(key: str) -> bool:
    return bool(re.fullmatch(r"[A-Za-z0-9_-]{32,64}", str(key or "")))


def _name(said: str) -> str:
    return " ".join(re.sub(r"[^\w .()+\-]", " ", str(said or "")[:60]).split())[:40] or "?"


def _same(one: Any, other: str) -> bool:
    return hmac.compare_digest(str(one), other)


# ------------------------------------------------------------------ what the program on the computer says

def hello(key: str, name: str, new_code: bool = False, state: str = "", address: str = "", kind: str = "", safe: bool = False) -> Optional[Dict[str, Any]]:
    """The program is there. It hears whether somebody looks, and the code while nobody may yet or when it asks for one.
    ``safe``: everything between this home and the computer is encrypted, or both are one machine. Only for the picture of the ways."""
    if not is_key(key):
        return None
    mine, now = _print(key), time.monotonic()
    with _LOCK:
        for other in [p for p, one in _codes.items() if now > one["until"]]:
            del _codes[other]
        kept = _read()
        known = next((one for one in kept if _same(one["print"], mine)), None)
        if known is None and mine not in _codes and len(_codes) >= MOST_WAITING:
            return None
        if known and (time.time() - float(known.get("seen") or 0) > 3600 or known.get("name") != _name(name)):
            known.update(seen=int(time.time()), name=_name(name))
            _write(kept)
        viewers = known["viewers"] if known else []
        if mine not in _codes and (new_code or not viewers):
            _codes[mine] = {"code": "".join(secrets.choice(LETTERS) for _ in range(CODE_LENGTH)), "until": now + CODE_SECONDS, "name": _name(name), "kind": kind if kind in KINDS else ""}
        if not known:
            _live.pop(mine, None)
            return {"code": _codes[mine]["code"], "look": False, "who": "", "viewers": [], "asks": {}, "control": False, "program": program_mark()}
        live = _live.setdefault(mine, {})
        live.update(here=now, address=address, safe=safe is True, state=state if state in STATES else "")
        looks = _looks(live)
        if not looks or live["state"]:
            live.pop("picture", None)
        code = _codes.get(mine)
        return {"code": code["code"] if code else "", "look": looks, "who": live.get("who", "") if looks else "", "viewers": [one["name"] for one in viewers],
                "asks": _asks(live, viewers), "control": looks and _controls(live, viewers), "program": program_mark()}


def program_mark() -> str:
    """So the program on the computer sees that this home has a newer one."""
    try:
        return hashlib.sha256(b"\xef\xbb\xbf" + PROGRAM.read_bytes()).hexdigest()
    except OSError:
        return ""


def _asks(live: Dict[str, Any], viewers: List[Dict[str, Any]]) -> Dict[str, str]:
    """The device that wants to control this computer, until somebody there has answered."""
    asks = live.get("asks") or {}
    if not asks or time.monotonic() > asks["until"] or not any(_same(v["print"], asks["print"]) and not v.get("control") for v in viewers):
        live.pop("asks", None)
        return {}
    return {"id": asks["id"], "name": asks["name"]}


def _controls(live: Dict[str, Any], viewers: List[Dict[str, Any]]) -> bool:
    """Whether the device that looks right now may press as well."""
    return any(v.get("control") is True and _same(v["print"], str(live.get("viewer", ""))) for v in viewers)


def grant(key: str, asked: str, yes: bool) -> bool:
    """The person at the computer has answered. The answer counts only for the question that stood there."""
    if not is_key(key):
        return False
    with _LOCK:
        mine, kept = _print(key), _read()
        live, one = _live.get(mine, {}), next((one for one in kept if _same(one["print"], mine)), None)
        asks = live.get("asks") or {}
        if one is None or not asks or not _same(asks["id"], str(asked)) or time.monotonic() > asks["until"]:
            return False
        live.pop("asks", None)
        live["answer"] = {"print": asks["print"], "yes": bool(yes), "at": time.monotonic()}
        for v in one["viewers"]:
            if yes and _same(v["print"], asks["print"]):
                v["control"] = True
        _write(kept)
        return True


def hold_all(key: str) -> bool:
    """Said at the computer: everybody may look on, nobody may press any more."""
    if not is_key(key):
        return False
    with _LOCK:
        kept, mine = _read(), _print(key)
        for one in kept:
            if _same(one["print"], mine):
                for v in one["viewers"]:
                    v.pop("control", None)
        _write(kept)
        _live.get(mine, {}).pop("deeds", None)
        return True


def is_looked_at(key: str) -> bool:
    """For a program inside this Cepuk: whether to look after its screen now."""
    with _LOCK:
        return _looks(_live.get(_print(key), {}))


def is_known(key: str) -> bool:
    """Whether some device may look at this screen, or has been given a code for it."""
    with _LOCK:
        mine, now = _print(key), time.monotonic()
        return any(_same(one["print"], mine) for one in _read()) or now <= _codes.get(mine, {}).get("until", -1)


def deeds(key: str, wait: float = 10.0) -> Optional[Dict[str, Any]]:
    """What the device that looks has pressed since the last question. Waits for it, so that a press arrives at once."""
    if not is_key(key):
        return None
    mine, until = _print(key), time.monotonic() + wait
    with _news:
        while True:
            live = _live.get(mine)
            one = next((one for one in _read() if _same(one["print"], mine)), None)
            if live is None or one is None:
                return None
            now = time.monotonic()
            allowed = _looks(live) and not live.get("state") and _controls(live, one["viewers"])
            fresh = [deed for at, deed in live.pop("deeds", []) if allowed and now - at < DEED_SECONDS]
            if fresh or not allowed or now >= until:
                return {"control": allowed, "deeds": fresh}
            _news.wait(min(1.0, until - now))


def _looks(live: Dict[str, Any]) -> bool:
    return time.monotonic() < live.get("until", 0)


def take_picture(key: str, picture: bytes) -> Optional[Dict[str, Any]]:
    """Whether to go on, and who controls or asks to. None: nobody knows this computer, or this is no picture."""
    if not is_key(key) or len(picture) > MOST_PICTURE or not picture.startswith(b"\xff\xd8\xff"):
        return None
    with _LOCK:
        live = _live.get(_print(key))
        if live is None:
            return None
        live["here"], live["state"] = time.monotonic(), ""
        if not _looks(live):
            live.pop("picture", None)
            return {"look": False}
        live.update(picture=picture, made=time.monotonic(), number=live.get("number", 0) + 1)
        viewers = next((one["viewers"] for one in _read() if _same(one["print"], _print(key))), [])
        return {"look": True, "who": live.get("who", ""), "control": _controls(live, viewers), "asks": _asks(live, viewers)}


def forget_viewers(key: str) -> None:
    """Said at the computer itself: nobody may look any more."""
    with _LOCK:
        mine = _print(str(key))
        _write([one for one in _read() if not _same(one["print"], mine)])
        _live.pop(mine, None)
        _codes.pop(mine, None)


# ------------------------------------------------------------------ what a phone may do

def pair(said: str, viewer: str, about: str) -> str:
    """The device that knows the code of a computer may look at it from now on. Gives back its key, "" when the code is wrong."""
    said, now = re.sub(r"[\W_]", "", str(said)).upper(), time.monotonic()
    with _LOCK:
        _wrong[:] = [at for at in _wrong if now - at < CODE_SECONDS]
        if len(_wrong) >= WRONG_CODES:
            return ""
        mine = next((p for p, one in _codes.items() if now <= one["until"] and hmac.compare_digest(one["code"].encode(), said.encode())), "")
        if not mine:
            _wrong.append(now)
            return ""
        code, kept = _codes.pop(mine), _read()
        key = viewer if is_key(viewer) and any(_same(v["print"], _print(viewer)) for one in kept for v in one["viewers"]) else secrets.token_urlsafe(32)
        one = next((one for one in kept if _same(one["print"], mine)), None)
        if one is None:
            one = {"id": secrets.token_hex(6), "name": code["name"], "kind": code.get("kind", ""), "print": mine, "added": int(time.time()), "seen": int(time.time()), "viewers": []}
            kept = [*sorted(kept, key=lambda old: old.get("seen") or 0)[-(MOST_COMPUTERS - 1):], one]
        one["viewers"] = [*[v for v in one["viewers"] if not _same(v["print"], _print(key))][-(MOST_VIEWERS - 1):],
                          {"print": _print(key), "name": _name(about), "added": int(time.time())}]
        _write(kept)
        _live.setdefault(mine, {})["here"] = now  # its screen has just been read
        return key


# ---- devices this home reaches by itself (plugins tell of them): nobody has to start a program there

_offers: Dict[str, Dict[str, Any]] = {}
_proofs: Dict[str, List[float]] = {}  # the wrong ones of the last minutes


def offer(name: str, key: str, shown: str, kind: str, ask: str, prove: Any, here: Any, kept: Any = None, safe: bool = False) -> None:
    """A device that stands on the map before anybody may look at it. ``ask`` is what it wants to hear the first time: a
    "password", a "login" (name and password) or a "code" from its own screen. ``prove(said)`` checks it at the device
    itself and gives back "" or why not; what was said is kept nowhere here. ``kept(said, key of the phone)`` follows a good proof."""
    with _LOCK:
        _offers[name] = {"key": key, "name": _name(shown), "kind": kind if kind in KINDS else "", "ask": ask, "prove": prove, "here": here, "kept": kept, "safe": safe is True}


def withdraw(name: str) -> None:
    with _LOCK:
        _offers.pop(name, None)


def offers(viewer: str) -> List[Dict[str, Any]]:
    """Those this device has no right to yet."""
    with _LOCK:
        known, mine = _read(), _print(viewer) if is_key(viewer) else ""
        open_ = {name: one for name, one in _offers.items() if not any(
            _same(kept["print"], _print(one["key"])) and any(_same(v["print"], mine) for v in kept["viewers"]) for kept in known)}
    return [{"id": name, "name": one["name"], "kind": one["kind"], "ask": one["ask"], "safe": one["safe"], "here": bool(one["here"]())} for name, one in open_.items()]


def prove(name: str, said: Dict[str, Any], viewer: str, about: str) -> Tuple[str, str]:
    """(the key of the viewer, "") or ("", why not). Who can say what the device asks for is let in and may press there too."""
    now = time.monotonic()
    with _LOCK:
        one = _offers.get(name)
        wrong = _proofs[name] = [at for at in _proofs.get(name, []) if now - at < PROOF_SECONDS]
    if one is None:
        return "", "away"
    if len(wrong) >= WRONG_PROOFS:
        return "", "wait"
    why = str(one["prove"]({key: str(said.get(key) or "")[:200] for key in ("name", "secret")}))
    if why:
        if why == "wrong":
            with _LOCK:
                _proofs[name].append(now)
        return "", why
    with _LOCK:
        _proofs.pop(name, None)
        code = str((hello(one["key"], one["name"], True, "", "", one["kind"], one["safe"]) or {}).get("code") or "")
        key = pair(code, viewer, about) if code else ""
        kept = _read()
        for computer in kept:
            for v in computer["viewers"]:
                if key and _same(computer["print"], _print(one["key"])) and _same(v["print"], _print(key)):
                    v["control"] = True
        _write(kept)
        if key:
            _proved[_print(key)] = _proved[_print(key) + _print(one["key"])] = now
    if key and one.get("kept"):
        one["kept"](said, key)
    return key, "" if key else "wait"


# ---- the lock: a key in the safe memory of the phone that works only after its fingerprint or PIN

_challenges: Dict[str, Tuple[float, str]] = {}
_sessions: Dict[str, Tuple[float, float]] = {}  # the print of a viewer -> begun, last looked
_proved: Dict[str, float] = {}


def _is_open(viewer: str) -> bool:
    begun, last = _sessions.get(_print(viewer), (-1e9, -1e9))
    now = time.monotonic()
    return now - last < SESSION_SECONDS and now - begun < LONGEST_SESSION


def _locks(viewer: str) -> List[Dict[str, Any]]:
    return [v for one in _read() if one.get("kind") in LOCKED_KINDS for v in one["viewers"] if _same(v["print"], _print(viewer))]


def challenge(viewer: str) -> Optional[Dict[str, Any]]:
    """What the phone has to sign. ``first``: it has just proved itself and may leave its public key."""
    with _LOCK:
        if not is_key(viewer) or not _locks(viewer):
            return None
        mine, now = _print(viewer), time.monotonic()
        for old in [name for name, (until, _) in _challenges.items() if now > until]:
            del _challenges[old]
        _challenges[mine] = (now + CHALLENGE_SECONDS, secrets.token_urlsafe(32))
        return {"challenge": _challenges[mine][1], "first": now - _proved.get(mine, -1e9) < PROOF_SECONDS}


def unlock(viewer: str, signature: str, public: str = "") -> str:
    """"" when the session is open. "prove": the key of the phone is another one now, the devices have to be asked again."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    with _LOCK:
        mine, now = _print(str(viewer)), time.monotonic()
        until, asked = _challenges.pop(mine, (-1e9, ""))
        mine_locks = _locks(viewer) if is_key(viewer) else []
        if now > until or not mine_locks:
            return "again"
        fresh = now - _proved.get(mine, -1e9) < PROOF_SECONDS
        known = next((v["lock"] for v in mine_locks if v.get("lock")), "")
        # a phone that has just proved itself at a device may bring a new key; otherwise only the known one counts
        use = str(public)[:400] if fresh and public else known
        try:
            lock = serialization.load_der_public_key(base64.b64decode(use, validate=True))
            if not isinstance(lock, ec.EllipticCurvePublicKey):
                return "again"
            lock.verify(base64.b64decode(str(signature)[:400], validate=True), asked.encode(), ec.ECDSA(hashes.SHA256()))
        except (InvalidSignature, ValueError, TypeError):
            return "again" if not public or str(public) == known else "prove"
        kept = _read()
        for one in kept:
            for v in one["viewers"]:
                if one.get("kind") in LOCKED_KINDS and _same(v["print"], mine):
                    if v.get("lock") not in (None, use) and _proved.get(mine + one["print"], -1e9) < now - PROOF_SECONDS:
                        v["gone"] = True  # a new key opens only what was proved with it
                    v["lock"] = use
            one["viewers"] = [v for v in one["viewers"] if not v.get("gone")]
        _write([one for one in kept if one["viewers"]])
        _proved.pop(mine, None)
        _sessions[mine] = (now, now)
        return ""


def viewer_key(key: str) -> str:
    """For a program inside this Cepuk: the key of the phone that is looking right now. In the memory only."""
    with _LOCK:
        live = _live.get(_print(key), {})
        return str(live.get("viewer_key") or "") if _looks(live) else ""


def wake(viewer: str, computer: str) -> bool:
    """A person wants the sleeping device to open its eyes; only one that may press there can say so."""
    with _news:
        one, _ = _mine(viewer, computer)
        live = _live.get(one["print"], {}) if one else {}
        if one is None or not _looks(live) or live.get("viewer") != _print(viewer) or not _controls(live, one["viewers"]):
            return False
        live["wake"] = time.monotonic()
        return True


def wants_waking(key: str) -> bool:
    """For a program inside this Cepuk; asked once, answered once."""
    with _LOCK:
        return time.monotonic() - _live.get(_print(key), {}).pop("wake", -1e9) < 15


def _mine(viewer: str, computer: str) -> Tuple[Optional[Dict[str, Any]], str]:
    if not is_key(viewer):
        return None, ""
    for one in _read():
        for v in one["viewers"]:
            if one["id"] == computer and _same(v["print"], _print(viewer)):
                return one, v["name"]
    return None, ""


def computers(viewer: str) -> List[Dict[str, Any]]:
    """Those this device may look at."""
    if not is_key(viewer):
        return []
    mine, now = _print(viewer), time.monotonic()
    with _LOCK:
        return [{"id": one["id"], "name": one["name"], "kind": one.get("kind", ""), "here": now - _live.get(one["print"], {}).get("here", -1e9) < HERE_SECONDS,
                 "address": _live.get(one["print"], {}).get("address", ""), "safe": _live.get(one["print"], {}).get("safe") is True, "watched": _looks(_live.get(one["print"], {})),
                 "control": any(v.get("control") is True and _same(v["print"], mine) for v in one["viewers"])}
                for one in _read() if any(_same(v["print"], mine) for v in one["viewers"])]


def look(viewer: str, computer: str) -> Optional[Dict[str, Any]]:
    """Says that this device looks, and gives the last picture. None: it may not."""
    with _LOCK:
        one, who = _mine(viewer, computer)
        if one is None:
            return None
        if one.get("kind") in LOCKED_KINDS:
            if not _is_open(viewer):
                return {"state": "closed", "picture": None, "number": 0, "control": False, "answer": ""}
            _sessions[_print(viewer)] = (_sessions[_print(viewer)][0], time.monotonic())
        live, now = _live.setdefault(one["print"], {}), time.monotonic()
        live["viewer_key"] = viewer
        here = now - live.get("here", -1e9) < HERE_SECONDS
        if live.get("viewer") != _print(viewer):
            live.pop("deeds", None)  # what another device pressed is not finished by this one
        live.update(until=now + LOOK_SECONDS, who=who, viewer=_print(viewer))
        answer = live.get("answer") or {}
        said = ("yes" if answer["yes"] else "no") if answer and _same(answer["print"], _print(viewer)) and now - answer["at"] < 15 else ""
        if now - live.get("made", -1e9) > FRESH_SECONDS:
            live.pop("picture", None)
        return {"state": live.get("state") or "" if here else "away", "picture": live.get("picture"), "number": live.get("number", 0),
                "control": _controls(live, one["viewers"]), "answer": said}


def ask_control(viewer: str, computer: str) -> bool:
    """The device wants to press as well: the question comes up on the screen of the computer."""
    with _LOCK:
        one, who = _mine(viewer, computer)
        if one is None:
            return False
        live = _live.setdefault(one["print"], {})
        live.pop("answer", None)
        live["asks"] = {"id": secrets.token_hex(8), "name": who, "print": _print(viewer), "until": time.monotonic() + ASK_SECONDS}
        return True


def _deed(said: Any) -> Optional[Dict[str, Any]]:
    """One press, one turn of the wheel, some letters or a known key, and nothing else."""
    if not isinstance(said, dict):
        return None
    kind = said.get("kind")
    if kind == "text":
        text = "".join(c for c in str(said.get("text") or "")[:MOST_TEXT] if c == "\n" or c.isprintable())
        return {"kind": "text", "text": text} if text else None
    if kind == "key":
        return {"kind": "key", "key": said["key"]} if said.get("key") in KEYS else None
    try:
        x, y = float(said.get("x")), float(said.get("y"))
        turn = max(-10, min(10, int(said.get("turn") or 0)))
    except (TypeError, ValueError, OverflowError):
        return None
    if not (0 <= x <= 1 and 0 <= y <= 1) or kind not in (*PRESSES, "wheel"):
        return None
    return {"kind": kind, "x": x, "y": y, **({"turn": turn} if kind == "wheel" else {})}


def act(viewer: str, computer: str, said: Any) -> bool:
    """Only a device that may control and is looking right now: nobody presses on a screen without seeing it."""
    deed = _deed(said)
    with _news:
        one, _ = _mine(viewer, computer)
        if one is None or deed is None:
            return False
        live = _live.get(one["print"], {})
        if not _looks(live) or live.get("state") or live.get("viewer") != _print(viewer) or not _controls(live, one["viewers"]):
            return False
        live["deeds"] = [*live.get("deeds", []), (time.monotonic(), deed)][-MOST_DEEDS:]
        _news.notify_all()
        return True


WORK = ("read", "tap", "double", "right", "type", "slide", "scroll_down", "scroll_up", "back", "home", "open_app", "new_window", "as_admin", "open_site", "key", "place")
WORK_SECONDS, MOST_TOLD = 25, 400_000


def work(viewer: str, computer: str, said: Any, wait: float = WORK_SECONDS) -> Dict[str, Any]:
    """One step of Cepuk itself on the computer, for the device that controls it, and what the program there says to it.

    The same right as for a press by hand, asked again while waiting: taken back at the computer, it ends at once."""
    said = said if isinstance(said, dict) else {}
    if said.get("do") not in WORK:
        return {"trouble": "unknown"}
    part = said.get("part")
    deed = {"kind": "work", "ask": secrets.token_hex(8), "do": said["do"], "part": part if type(part) is int else -1, "text": str(said.get("text") or "")[:2000]}
    until, asked = time.monotonic() + wait, False
    with _news:
        while True:
            one, _ = _mine(viewer, computer)
            live = _live.get(one["print"], {}) if one else {}
            now = time.monotonic()
            if one is None or now - live.get("here", -1e9) > HERE_SECONDS or not _looks(live) or live.get("viewer") != _print(viewer):
                return {"trouble": "away"}
            if live.get("state"):
                return {"trouble": live["state"]}
            if not _controls(live, one["viewers"]):
                return {"trouble": "control"}
            if not asked:
                live.pop("told", None)
                live["deeds"], asked = [*live.get("deeds", []), (now, deed)][-MOST_DEEDS:], True
                _news.notify_all()
            told = live.get("told") or {}
            if told.get("ask") == deed["ask"]:
                live.pop("told")
                return {"done": told.get("done") is True, **{key: told[key] for key in ("app", "parts", "apps", "windows", "runs", "more", "above", "why", "guide", "plain_keys") if key in told}, **({"kind": one["kind"]} if one.get("kind") else {})}
            if now >= until:
                return {"trouble": "slow"}
            live["until"] = max(live["until"], now + LOOK_SECONDS)
            _news.wait(min(1.0, until - now))


def take_told(key: str, said: Any) -> bool:
    """What the program on the computer answers to the step; kept until it is fetched and never written to the disk."""
    if not is_key(key) or not isinstance(said, dict):
        return False
    with _news:
        live = _live.get(_print(key))
        if live is None or not _looks(live):
            return False
        live["told"] = said
        _news.notify_all()
        return True


def stop(viewer: str, computer: str) -> bool:
    with _LOCK:
        one, _ = _mine(viewer, computer)
        if one is None:
            return False
        live = _live.setdefault(one["print"], {})
        live.update(until=0)
        live.pop("picture", None)
        live.pop("told", None)
        return True


def leave(viewer: str, computer: str) -> bool:
    """This device gives its right back. A computer nobody may look at is forgotten; its program shows a code again."""
    with _LOCK:
        one, _ = _mine(viewer, computer)
        if one is None:
            return False
        kept = _read()
        for other in kept:
            if other["id"] == computer:
                other["viewers"] = [v for v in other["viewers"] if not _same(v["print"], _print(viewer))]
        _write([other for other in kept if other["viewers"]])
        stop_live = _live.get(one["print"], {})
        stop_live.update(until=0)
        stop_live.pop("picture", None)
        return True


# ------------------------------------------------------------------ the program itself

def starter(home: str) -> str:
    """A file for a double click: it fetches the program from this home and starts it. ``home`` has been checked by the caller."""
    return "\r\n".join((
        "@echo off", "title Cepuk", "powershell -NoProfile -ExecutionPolicy Bypass -Command \"$ErrorActionPreference='Stop'; "
        "[Net.ServicePointManager]::SecurityProtocol=[Net.ServicePointManager]::SecurityProtocol -bor 3072; "
        "$d=Join-Path $env:LOCALAPPDATA 'Cepuk-Computer'; New-Item -ItemType Directory -Force $d | Out-Null; $f=Join-Path $d 'program.ps1'; "
        f"(New-Object Net.WebClient).DownloadFile('{home}/computer/program.ps1',$f); "
        f"Start-Process powershell -WindowStyle Hidden -ArgumentList ('-NoProfile -ExecutionPolicy Bypass -STA -File '+[char]34+$f+[char]34+' -CepukHome {home} -First')\"",
        "if errorlevel 1 pause", ""))
