#!/usr/bin/env python3
"""Whether to ask before an action is decided by the code, from the class of the action.

The model offers an action; the class of the action and the chosen mode (``trust_mode_runtime``)
decide whether the person sees a card with Yes and No. Nothing here looks at the words of the
message: only the offered action counts.

The classes:
  * ``read``: looking at something, never asked about;
  * ``domestic``: notes, lists and other single entries of the home;
  * ``own_work``: moving and renaming within the own files of Cepuk;
  * ``deletion``;
  * ``trash``: a file of the person goes to the trash of the computer;
  * ``system_change``: programs and settings of the system, foreign code included;
  * ``outward``: the internet, sending, money;
  * ``device`` and ``strong_device``: things of the home, and the harmless part of the computer;
  * ``power`` and ``website``: switching the computer off, and opening an address in its browser.
``question`` asks about everything, ``hybrid`` about everything but ``domestic``, ``trust`` about
everything but ``domestic`` and ``own_work``. The classes in ``DANGEROUS_CLASSES`` ask ALWAYS, at
full trust too: the check stands in ``needs_card`` itself, not only in the table.

Risky work (foreign code, downloads, checks) runs only through ``run_risk_work`` in a throwaway
place from ``research_fetch_runtime``: the folder is destroyed in ``finally``, only text comes
back, and without protection, or when Landlock did not take hold, ``ok`` is ``False``: an
unprotected run is never passed off as a safe one. ``isolation_state`` names only the protection
really found on this machine.

``action_denied`` (the owner's folders can only be read and copied FROM) stays a stricter floor in
every mode: no card opens it.
"""
from __future__ import annotations

import os
import platform
import shutil
from typing import Any, Dict, List

import research_fetch_runtime as rf

CLASSES: tuple = ("domestic", "own_work", "device", "deletion", "trash", "system_change", "outward",
                  "strong_device", "power", "website")
DANGEROUS_CLASSES: frozenset = frozenset({"deletion", "trash", "system_change", "outward", "strong_device", "power",
                                         "website"})

READ_CLASS = "read"
UNKNOWN_CLASS = "system_change"  # an action nobody knows gets the strictest class

# The class by the name of the action. What is missing here counts as system_change.
ACTION_CLASSES: Dict[str, str] = {
    "write_file": "domestic",
    "make_table": "domestic",
    "mkdir": "domestic",
    "move_file": "own_work",
    "delete_file": "deletion",
    "delete_dir": "deletion",
    "trash_file": "trash",
    "install_program": "system_change",
    "remove_program": "system_change",
    "system_setting": "system_change",
    "run_program": "system_change",
    "http_request": "outward",
    "web_fetch": "outward",
    "send_message": "outward",
    "send_email": "outward",
    "transfer_money": "outward",
    "read_manual": "website",
}

READ_ACTIONS: frozenset = frozenset({"read_file", "list_dir", "home_state", "computer_state"})

# What each mode allows without a card; the dangerous classes are never among it.
FREE_BY_MODE: Dict[str, tuple] = {
    "question": (),
    "hybrid": ("domestic",),
    "trust": ("domestic", "own_work", "device"),
}

# The exit code of research_fetch_runtime.run_restricted when Landlock did not take hold.
UNPROTECTED_RC = 123

_LANGS = ("ru", "de", "en")

_PREFIXES: Dict[str, tuple] = {
    "ru": ("Что сделаю:", "Зачем:", "Чем рискую:"),
    "de": ("Was ich mache:", "Wozu:", "Was dabei passieren kann:"),
    "en": ("What I will do:", "Why:", "What it risks:"),
}

# The reason comes from the action; without one there is a neutral phrase, never an invented one.
_REASON_FALLBACK: Dict[str, str] = {
    "ru": "причину я не назвал",
    "de": "Grund habe ich nicht angegeben",
    "en": "I did not give a reason",
}

_RISK: Dict[str, Dict[str, str]] = {
    "ru": {
        "device": "в доме переключится настоящее устройство",
        "strong_device": "в доме переключится настоящее устройство",
        "power": "открытые программы закроются, несохранённое может пропасть; до включения я не отвечаю",
        "website": "сайт увидит, что к нему зашли с этого компьютера",
        "read": "только читаю — ничего не меняется",
        "domestic": "меняется только своя рабочая папка",
        "own_work": "меняется только своя рабочая папка, и сразу несколько файлов",
        "deletion": "удалённое не вернуть",
        "trash": "файла не будет на прежнем месте; из корзины его можно вернуть, пока её не очистили",
        "system_change": "можно сломать систему или программу",
        "outward": "данные уходят наружу, обратно их не вернуть",
    },
    "de": {
        "device": "ein echtes Gerät im Haus wird geschaltet",
        "strong_device": "ein echtes Gerät im Haus wird geschaltet",
        "power": "offene Programme werden geschlossen, Ungespeichertes kann verloren gehen; bis zum Einschalten antworte ich nicht",
        "website": "die Website sieht, dass dieser Computer sie besucht",
        "read": "ich lese nur — nichts wird verändert",
        "domestic": "nur mein eigener Arbeitsordner ändert sich",
        "own_work": "nur mein eigener Arbeitsordner ändert sich, und mehrere Dateien zugleich",
        "deletion": "Gelöschtes ist nicht zurückzuholen",
        "trash": "die Datei fehlt an ihrem Platz; aus dem Papierkorb lässt sie sich holen, bis er geleert wird",
        "system_change": "ein Programm oder die Systemeinstellungen können kaputtgehen",
        "outward": "Daten gehen nach draußen",
    },
    "en": {
        "device": "a real device in the home is switched",
        "strong_device": "a real device in the home is switched",
        "power": "open programs close and unsaved work may be lost; I do not answer until the computer is on again",
        "website": "the website sees that this computer visits it",
        "read": "I only read — nothing changes",
        "domestic": "only my own working folder changes",
        "own_work": "only my own working folder changes, several files at once",
        "deletion": "deleted data cannot be brought back",
        "trash": "the file is gone from its place; it can be put back from the trash until that is emptied",
        "system_change": "a program or a system setting can break",
        "outward": "data leaves this machine",
    },
}

# What will be done, by the name of the action; without a name the neutral phrase of the class.
_WHAT_VERBS: Dict[str, Dict[str, str]] = {
    "ru": {
        "write_file": "запишу файл", "make_table": "сделаю таблицу Excel", "workshop": "сделаю в мастерской",
        "mkdir": "создам папку",
        "move_file": "перемещу файл",
        "delete_file": "удалю файл", "delete_dir": "удалю папку",
        "trash_file": "уберу в корзину файл",
        "install_program": "установлю программу",
        "remove_program": "удалю программу", "system_setting": "изменю настройку системы",
        "run_program": "запущу программу", "http_request": "отправлю запрос наружу на",
        "web_fetch": "скачаю из интернета", "send_message": "отправлю сообщение наружу",
        "send_email": "отправлю письмо наружу", "transfer_money": "переведу деньги",
        "read_file": "прочитаю файл", "list_dir": "покажу содержимое папки",
        "copy_file": "скопирую файл", "read_manual": "прочитаю в интернете инструкцию к программе",
    },
    "de": {
        "write_file": "schreibe die Datei", "make_table": "erstelle die Excel-Tabelle", "workshop": "mache in der Werkstatt",
        "mkdir": "erstelle den Ordner",
        "move_file": "verschiebe die Datei",
        "delete_file": "lösche die Datei", "delete_dir": "lösche den Ordner",
        "trash_file": "lege in den Papierkorb die Datei",
        "install_program": "installiere das Programm",
        "remove_program": "deinstalliere das Programm", "system_setting": "ändere die Systemeinstellung",
        "run_program": "starte das Programm", "http_request": "schicke eine Anfrage nach draußen an",
        "web_fetch": "hole etwas aus dem Internet", "send_message": "schicke die Nachricht nach draußen",
        "send_email": "schicke die E-Mail nach draußen", "transfer_money": "überweise Geld",
        "read_file": "lese die Datei", "list_dir": "zeige den Ordnerinhalt",
        "copy_file": "kopiere die Datei", "read_manual": "lese im Internet die Anleitung des Programms",
    },
    "en": {
        "write_file": "write the file", "make_table": "make the Excel table", "workshop": "make in the workshop",
        "mkdir": "create the folder",
        "move_file": "move the file",
        "delete_file": "delete the file", "delete_dir": "delete the folder",
        "trash_file": "move to the trash the file",
        "install_program": "install the program",
        "remove_program": "remove the program", "system_setting": "change the system setting",
        "run_program": "run the program", "http_request": "send a request outward to",
        "web_fetch": "fetch from the internet", "send_message": "send the message outward",
        "send_email": "send the e-mail outward", "transfer_money": "transfer money",
        "read_file": "read the file", "list_dir": "show the folder content",
        "copy_file": "copy the file", "read_manual": "read on the internet the manual of the program",
    },
}

_WHAT_BY_CLASS: Dict[str, Dict[str, str]] = {
    "ru": {"device": "переключу устройство", "strong_device": "переключу устройство",
           "read": "только посмотрю", "domestic": "запишу в свою рабочую папку",
           "own_work": "сделаю пакетную работу в своей папке", "deletion": "удалю", "trash": "уберу в корзину",
           "system_change": "изменю что-то в системе", "outward": "отправлю данные наружу",
           "power": "выключу компьютер", "website": "открою в браузере"},
    "de": {"device": "ich schalte ein Gerät", "strong_device": "ich schalte ein Gerät",
           "read": "ich schaue nur nach", "domestic": "schreibe in meinen eigenen Ordner",
           "own_work": "Stapelarbeit in meinem eigenen Ordner", "deletion": "ich lösche etwas",
           "trash": "ich lege etwas in den Papierkorb",
           "system_change": "ich ändere etwas im System", "outward": "ich schicke Daten nach draußen",
           "power": "ich schalte den Computer aus", "website": "ich öffne im Browser"},
    "en": {"device": "I switch a device", "strong_device": "I switch a device",
           "read": "I only look", "domestic": "write into my own folder",
           "own_work": "batch work inside my own folder", "deletion": "I delete something",
           "trash": "I move something to the trash",
           "system_change": "I change something in the system", "outward": "I send data outward",
           "power": "I switch the computer off", "website": "I open in the browser"},
}

# The field of the action that names its object: a file, a program or an address.
_ARG_FIELDS = ("entity_id", "path", "dst", "src", "name", "program", "url", "target", "to")

# What can confine a process on this machine; each is really looked for.
_ISOLATION_TOOLS = ("bwrap", "unshare")


def _action_parts(action: Any):
    """Name and arguments of the offered action, as ``sandbox_policy_runtime`` reads them."""
    act = action if isinstance(action, dict) else {}
    name = str(act.get("name") or act.get("tool") or "").strip().lower()
    args = act.get("args")
    if not isinstance(args, dict):
        args = {}
    return name, args


def _language(language: str) -> str:
    lang = str(language or "").strip().lower()
    return lang if lang in _LANGS else "ru"


def is_dangerous(class_name: str) -> bool:
    """A dangerous class: a card in every mode."""
    return str(class_name) in DANGEROUS_CLASSES


def action_class(action: Any) -> str:
    """The class of an offered action; an unknown one gets the strictest."""
    name, args = _action_parts(action)
    if name in READ_ACTIONS:
        return READ_CLASS
    if name == "copy_file":
        # A copy INTO the own files of Cepuk touches nothing outside; a copy into a folder of the
        # owner (desktop, documents) belongs to the strictest class.
        if str(args.get("dst_mount") or "files").strip().lower() == "files":
            return READ_CLASS
        return UNKNOWN_CLASS
    if name == "home_action":
        import home_assistant_runtime

        domain = str(args.get("entity_id") or "").split(".")[0]
        return "device" if domain in home_assistant_runtime.HARMLESS_DOMAINS else "strong_device"
    if name == "computer_action":
        what = str(args.get("action") or "")
        # Taking back a planned switch-off is free: the minutes until then are running.
        return {"cancel": READ_CLASS, "open_website": "website", "shut_down": "power", "restart": "power",
                "sleep": "power"}.get(what, "device")
    if name == "workshop":
        # The program runs closed in and only copies go in. Until the closed Python is there, a site has to be asked for it.
        import closed_python_runtime

        return "website" if not closed_python_runtime.ready() else "domestic" if args.get("makes") else READ_CLASS
    return ACTION_CLASSES.get(name, UNKNOWN_CLASS)


def needs_card(action: Any, project: str = "agent_core") -> bool:
    """Is a card needed? Never for reading, always for danger, by the mode for the rest."""
    cls = action_class(action)
    if cls == READ_CLASS:
        return False
    if is_dangerous(cls):
        return True
    import trust_mode_runtime

    mode = trust_mode_runtime.trust_mode(project)
    free = FREE_BY_MODE.get(mode)
    if free is None:
        return True
    return cls not in free


def plan_needs_card(actions: Any, project: str = "agent_core") -> bool:
    """One question for a plan: a card is needed when any of its actions needs one."""
    return any(needs_card(a, project) for a in (actions or []))


def _object_of(args: Dict[str, Any]) -> str:
    """The short name of what the action is about: a file, a program, an address."""
    for field in _ARG_FIELDS:
        value = str(args.get(field) or "").strip()
        if value:
            if field in ("path", "dst", "src"):
                tail = value.replace("\\", "/").rstrip("/").split("/")[-1].strip()
                return tail or value
            return value
    return ""


def card_lines(action: Any, project: str = "agent_core", language: str = "ru") -> List[str]:
    """The three lines of a card: what will be done, why, and what is at stake.

    The why is copied from the field ``reason`` (or ``why``) of the action; when it is empty a neutral
    phrase stands there. A reason is never made up.
    """
    act = action if isinstance(action, dict) else {}
    name, args = _action_parts(action)
    cls = action_class(action)
    lang = _language(language)
    verb = _WHAT_VERBS[lang].get(name) or _WHAT_BY_CLASS[lang].get(cls, "")
    obj = _object_of(args)
    what = " ".join(part for part in (verb, obj) if part)
    reason = " ".join(str(act.get("reason") or act.get("why") or "").split())
    first, second, third = _PREFIXES[lang]
    return [f"{first} {what}",
            f"{second} {reason or _REASON_FALLBACK[lang]}",
            f"{third} {_RISK[lang].get(cls) or _RISK[lang][UNKNOWN_CLASS]}"]


def run_risk_work(project: str, argv: list, timeout: int = 60) -> dict:
    """Risky work (foreign code, downloads, checks) in a throwaway isolated place; only text comes
    out, no files and no paths.

    The place comes from ``research_fetch_runtime``: ``make_sandbox()`` and ``run_restricted`` (with
    Landlock the system is read-only and only the sandbox can be written). ``cleanup_sandbox`` always
    runs, also after a crash or a timeout.
    """
    sandbox = rf.make_sandbox()
    try:
        result = rf.run_restricted([str(a) for a in (argv or [])], sandbox, timeout)
    finally:
        rf.cleanup_sandbox(sandbox)
    returncode = result.get("returncode")
    stdout = str(result.get("stdout") or "")
    stderr = str(result.get("stderr") or "")
    text, _truncated = rf.limit_text(stdout + stderr)
    # isolated only when the protection exists and took hold in the child process
    isolated = rf.landlock_abi() >= 1 and returncode != UNPROTECTED_RC
    return {"returncode": returncode, "stdout": stdout, "stderr": stderr, "text": text,
            "ok": bool(isolated and returncode == 0), "isolated": bool(isolated)}


def _note(language: str, available: bool, means: List[str]) -> str:
    """An honest phrase about the protection of the machine: only what was really found."""
    lang = _language(language)
    if os.name == "nt":
        return {
            "ru": ("На Windows Landlock нет, поэтому рискованную работу я сам не запускаю: "
                   "только в Windows Sandbox, WSL или контейнере — что выберешь. Без такого "
                   "окружения не запускаю вовсе."),
            "de": ("Unter Windows gibt es kein Landlock, deshalb starte ich riskante Arbeit "
                   "nicht selbst: nur in Windows Sandbox, WSL oder einem Container — je nach "
                   "deiner Wahl. Ohne solche Umgebung starte ich gar nicht."),
            "en": ("Windows has no Landlock, so I do not start risky work myself: only in "
                   "Windows Sandbox, WSL or a container — whichever you choose. Without such "
                   "an environment I do not start it at all."),
        }[lang]
    if available:
        joined = ", ".join(means)
        return {
            "ru": f"На этой машине есть {joined}: рискованную работу запускаю только в "
                  "одноразовой песочнице, которая после работы уничтожается; наружу выходит "
                  "только текст, а не файлы.",
            "de": f"Dieser Rechner hat {joined}: riskante Arbeit starte ich nur in einer "
                  "Einweg-Sandbox, die danach gelöscht wird; nach draußen geht nur Text, "
                  "keine Dateien.",
            "en": f"This machine has {joined}: I start risky work only in a one-off sandbox "
                  "that is destroyed afterwards; only text comes out, never files.",
        }[lang]
    return {
        "ru": "На этой машине я не нашёл ни Landlock, ни bwrap/unshare — рискованную работу "
              "не запускаю вовсе, потому что не могу её ограничить.",
        "de": "Auf diesem Rechner habe ich weder Landlock noch bwrap/unshare gefunden — "
              "riskante Arbeit starte ich gar nicht, weil ich sie nicht einschränken kann.",
        "en": "I found neither Landlock nor bwrap/unshare on this machine — I do not start "
              "risky work at all, because I cannot restrict it.",
    }[lang]


def isolation_state() -> dict:
    """The platform, whether anything can confine a process, and ONLY what was really found:
    Landlock by its ABI, bwrap and unshare by looking for the program."""
    means: List[str] = []
    if rf.landlock_abi() >= 1:
        means.append("landlock")
    for tool in _ISOLATION_TOOLS:
        if shutil.which(tool):
            means.append(tool)
    available = bool(rf.isolation_available()) and os.name != "nt"
    return {"platform": platform.system(), "available": available,
            "means": means, "note": _note("ru", available, means)}
