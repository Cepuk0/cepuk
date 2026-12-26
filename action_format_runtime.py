#!/usr/bin/env python3
"""Tells a person in plain words what a plan will do and what came out of it. It changes nothing.
"""

import chat_honesty_runtime as honesty
import computer_control_runtime as _computer
import computer_system_runtime as _system
import home_assistant_runtime as _home
import trash_runtime as _trash
import trust_policy_runtime as _trust


_TECHNICAL_TOKENS = ("id=", "Context:", "Actions:", "/exec", "/plan", "/cancel", "mount", "files:", "Plan ready")

_PLAIN_WORDS: dict = {
    "ru": {"write_file": "запишу файл", "delete_file": "удалю файл", "read_file": "прочитаю файл",
           "mkdir": "создам папку", "delete_dir": "удалю папку", "list_dir": "покажу содержимое папки",
           "move_file": "перемещу файл", "copy_file": "скопирую файл", "other": "выполню действие",
           "with": "с", "confirm": "Подтвердить? да/нет"},
    "de": {"write_file": "schreibe die Datei", "delete_file": "lösche die Datei", "read_file": "lese die Datei",
           "mkdir": "erstelle den Ordner", "delete_dir": "lösche den Ordner", "list_dir": "zeige den Ordnerinhalt",
           "move_file": "verschiebe die Datei", "copy_file": "kopiere die Datei", "other": "führe die Aktion aus",
           "with": "mit", "confirm": "Bestätigen? ja/nein"},
    "en": {"write_file": "write the file", "delete_file": "delete the file", "read_file": "read the file",
           "mkdir": "create the folder", "delete_dir": "delete the folder", "list_dir": "show the folder content",
           "move_file": "move the file", "copy_file": "copy the file", "other": "run the action",
           "with": "with", "confirm": "Confirm? yes/no"},
}


def _plain_word(action: dict, language: str) -> str:
    words = _PLAIN_WORDS.get(language, _PLAIN_WORDS["ru"])
    name = str(action.get("name") or action.get("tool") or "").strip().lower()
    verb = words.get(name, words["other"])
    args = action.get("args") or {}
    if not isinstance(args, dict):
        args = {}
    if name == "home_action":
        return _home.will_do(args, language)
    if name == "computer_action":
        return _computer.will_do(args, language)
    if name == "trash_file":
        return _trash.will_do(args, language)
    path = str(args.get("path") or args.get("dst") or args.get("src") or "").strip()
    path = path.split("/")[-1]
    content = str(args.get("content") or "").strip()
    if path:
        part = f"{verb} {path}"
    else:
        part = verb
    if content and len(content) <= 40:
        part = f"{part} {words['with']} {content}"
    return part


def _is_plain(text: str, actions: list, language: str) -> bool:
    if not text:
        return False
    if any(token in text for token in _TECHNICAL_TOKENS):
        return False
    names = {str(a.get("name") or a.get("tool") or "").strip().lower() for a in actions if isinstance(a, dict)}
    return not any(name and name in text for name in names)


def _risk_card_lines(actions, language: str) -> list:
    """The card lines for an action that asks ALWAYS (deletion, system, money, outward).

    «Если что-то серьёзное» the person must read what is at stake, not only «да/нет»
    (owner: «чтобы потом не сказали: что ты мне за вирус дал, который разнёс мне
    систему»). The first card line is what ``format_human_reply`` already says in ``what``,
    so here come «Зачем» (only when the action itself carries a reason — inventing one is
    forbidden) and «Чем рискую». Ordinary home work keeps the short plain question.
    """
    out, seen = [], set()
    for a in actions:
        if _trust.action_class(a) not in _trust.DANGEROUS_CLASSES:
            continue
        first = 1 if a.get("reason") or a.get("why") else 2
        for line in _trust.card_lines(a, language=language)[first:]:
            if line not in seen:
                seen.add(line)
                out.append(line)
    return out


_REPLACES = {
    "ru": "Уже есть, прежний текст будет заменён: {names}.",
    "de": "Gibt es schon, der bisherige Text wird ersetzt: {names}.",
    "en": "Already there, the old text will be replaced: {names}.",
}

# One yes puts one file into the trash; what else was meant is not left out in silence.
_NOT_THIS_TIME = {
    "ru": "Спрашиваю только про один файл за раз. Не забыл и про остальное, попроси потом отдельно: {names}.",
    "de": "Ich frage immer nur nach einer Datei. Den Rest habe ich nicht vergessen, bitte mich danach einzeln darum: {names}.",
    "en": "I ask about one file at a time. I have not forgotten the rest, ask me for it afterwards: {names}.",
}


def asks_for_a_yes(text) -> bool:
    """Whether these words end with the question that only the program asks, below a plan."""
    return any(words["confirm"] in str(text or "") for words in _PLAIN_WORDS.values())


_TOLD_BY_THE_PROGRAM = ("computer_action", "trash_file", "delete_file", "delete_dir")


def format_human_reply(action_set_id, base, actions, context_path, language, replaced=(), left=()) -> str:
    """Plain human words for a pending confirmation: what will be done + yes/no in the user's language.

    `replaced`: the files the plan would write over. `left`: files that need a question of their own."""
    lang = (language or "ru").strip().lower()
    words = _PLAIN_WORDS.get(lang, _PLAIN_WORDS["ru"])
    actions = [a for a in (actions or []) if isinstance(a, dict)]

    what = str(base or "").strip()
    serious = [a for a in actions if _trust.action_class(a) in _trust.DANGEROUS_CLASSES]
    # What cannot be taken back is named by the program itself, every single thing of it: the
    # model's words may leave one out, name another lamp than the one in the plan, or promise the
    # trash for a file that will be gone for good.
    named = serious + [a for a in actions if a.get("name") == "home_action"]
    unnamed = any(a.get("name") in _TOLD_BY_THE_PROGRAM for a in actions) or any(
        _call_parts({"action": a})[1] not in what for a in named)
    if unnamed or not _is_plain(what, actions, lang):
        told = actions if serious else actions[:3]
        what = ", ".join(_plain_word(a, lang) for a in told) or words["other"]
        if len(told) < len(actions):
            what += " " + _SHOWN_WORDS.get(lang, _SHOWN_WORDS["en"])["more"].format(count=len(actions) - len(told))
    what = "\n".join(" ".join(line.split()) for line in what.splitlines() if line.strip())
    # The question of the card stands below: the model's own one would ask twice.
    ask = words["confirm"].split("?")[0] + "?"
    if what.endswith(ask) and what != ask:
        what = what[:-len(ask)].rstrip()

    lines = [what]
    if replaced:
        lines.append(_REPLACES.get(lang, _REPLACES["en"]).format(names=", ".join(replaced)))
    lines.extend(_risk_card_lines(actions, lang))
    if left:
        lines.append(_NOT_THIS_TIME.get(lang, _NOT_THIS_TIME["en"]).format(names=", ".join(left)))
    lines.append(words["confirm"])
    return "\n".join(lines)


_DONE_WORDS: dict = {
    "ru": {"done": "Готово", "error": "Не вышло", "none": "Ничего не выполнено",
           "write_file": ("файл", "записан"), "delete_file": ("файл", "удалён"),
           "read_file": ("файл", "прочитан"), "mkdir": ("папка", "создана"),
           "delete_dir": ("папка", "удалена"), "list_dir": ("папка", "показана"),
           "move_file": ("файл", "перемещён"), "copy_file": ("файл", "скопирован"),
           "home_state": ("устройство", ""), "home_action": ("устройство", "переключено"),
           "computer_state": ("", ""), "computer_action": ("", ""), "trash_file": ("файл", ""),
           "other": ("действие", "выполнено")},
    "de": {"done": "Fertig", "error": "Fehlgeschlagen", "none": "Nichts ausgeführt",
           "write_file": ("Datei", "geschrieben"), "delete_file": ("Datei", "gelöscht"),
           "read_file": ("Datei", "gelesen"), "mkdir": ("Ordner", "erstellt"),
           "delete_dir": ("Ordner", "gelöscht"), "list_dir": ("Ordner", "gezeigt"),
           "move_file": ("Datei", "verschoben"), "copy_file": ("Datei", "kopiert"),
           "home_state": ("Gerät", ""), "home_action": ("Gerät", "geschaltet"),
           "computer_state": ("", ""), "computer_action": ("", ""), "trash_file": ("Datei", ""),
           "other": ("Aktion", "ausgeführt")},
    "en": {"done": "Done", "error": "Failed", "none": "Nothing was done",
           "write_file": ("file", "written"), "delete_file": ("file", "deleted"),
           "read_file": ("file", "read"), "mkdir": ("folder", "created"),
           "delete_dir": ("folder", "deleted"), "list_dir": ("folder", "listed"),
           "move_file": ("file", "moved"), "copy_file": ("file", "copied"),
           "home_state": ("device", ""), "home_action": ("device", "switched"),
           "computer_state": ("", ""), "computer_action": ("", ""), "trash_file": ("file", ""),
           "other": ("action", "done")},
}


# What the file tools say when they refuse, in the words of the person. A sentence that is not
# here goes to the honesty owner, which keeps human words and replaces the machine's.
_REFUSALS: dict = {
    "ru": {"pc_off": "Управление компьютером выключено: его включает строка computer: control: true в config/cepuk.yaml.",
           "pc_late": "Назначенное время уже прошло.",
           "pc_nobody": "За этим компьютером сейчас никто не вошёл в систему, открыть негде.",
           "pc_forbidden": "Система не разрешает мне это сделать.",
           "pc_silent": "Я не нашёл на этом компьютере звуковое устройство.",
           "pc_not_done": "Компьютер этого не сделал.",
           "ha_off": "Home Assistant не подключён: адрес и токен записываются в config/cepuk.yaml.",
           "ha_silent": "Home Assistant не отвечает.",
           "ha_token": "Home Assistant не принял токен.",
           "ha_no_device": "Такого устройства в Home Assistant нет.",
           "ha_unreachable": "Home Assistant сейчас не видит это устройство.",
           "ha_not_allowed": "Замки, сигнализацию и подобное я не переключаю.",
           "no_file": "Такого файла нет.", "no_folder": "Такой папки нет.",
           "tr_owner": "Убирать файлы в корзину я могу только по просьбе хозяина.",
           "tr_nowhere": "Я его не нашёл: ни в моей папке, ни на рабочем столе, ни в загрузках, ни рядом. Скажи точное имя и папку.",
           "tr_move": "Переносить и переименовывать я могу только файлы из своей папки, а этого там нет. Файл с этого компьютера могу убрать в корзину: попроси его удалить.",
           "tr_gone": "Такого файла в домашней папке уже нет.",
           "tr_not_yours": "Я убираю в корзину только обычные файлы человека из домашней папки.",
           "tr_folder": "Это папка, а я убираю только отдельные файлы.",
           "tr_parts": "Это одна часть из нескольких файлов, нужных только вместе.",
           "tr_in_use": "С этим файлом сейчас работает программа, я его не тронул.",
           "tr_changed": "Файл изменился после моего вопроса, я его не тронул. Попроси ещё раз, и я спрошу заново.",
           "tr_none": "Положить этот файл в корзину не получается, поэтому он остался на месте. Насовсем я не удаляю.",
           "not_empty": "Папка не пустая.", "outside": "Это место вне моих папок, туда мне нельзя.",
           "kept": "Здесь лежат мои собственные записи, как файл я их не трогаю."},
    "de": {"pc_off": "Die Steuerung des Computers ist ausgeschaltet: computer: control: true in config/cepuk.yaml schaltet sie ein.",
           "pc_late": "Die gewählte Zeit ist schon vorbei.",
           "pc_nobody": "An diesem Computer ist gerade niemand angemeldet.",
           "pc_forbidden": "Das System erlaubt mir das nicht.",
           "pc_silent": "Ich finde an diesem Computer kein Tongerät.",
           "pc_not_done": "Der Computer hat das nicht getan.",
           "ha_off": "Home Assistant ist nicht verbunden: Adresse und Token stehen in config/cepuk.yaml.",
           "ha_silent": "Home Assistant antwortet nicht.",
           "ha_token": "Home Assistant hat das Token abgelehnt.",
           "ha_no_device": "Dieses Gerät gibt es in Home Assistant nicht.",
           "ha_unreachable": "Home Assistant erreicht dieses Gerät gerade nicht.",
           "ha_not_allowed": "Schlösser, Alarmanlagen und Ähnliches schalte ich nicht.",
           "no_file": "Diese Datei gibt es nicht.", "no_folder": "Diesen Ordner gibt es nicht.",
           "tr_owner": "Dateien in den Papierkorb legen kann ich nur, wenn der Besitzer darum bittet.",
           "tr_nowhere": "Ich finde sie nicht: weder in meinem Ordner noch auf dem Desktop, in den Downloads oder daneben. Sag mir den genauen Namen und den Ordner.",
           "tr_move": "Verschieben und umbenennen kann ich nur Dateien in meinem Ordner, und diese liegt dort nicht. Eine Datei von diesem Computer kann ich in den Papierkorb legen: Bitte mich, sie zu löschen.",
           "tr_gone": "Diese Datei gibt es im persönlichen Ordner nicht mehr.",
           "tr_not_yours": "In den Papierkorb lege ich nur gewöhnliche Dateien aus dem persönlichen Ordner.",
           "tr_folder": "Das ist ein Ordner, ich lege nur einzelne Dateien weg.",
           "tr_parts": "Das ist ein Teil von mehreren Dateien, die nur zusammen etwas nützen.",
           "tr_in_use": "Ein Programm arbeitet gerade mit dieser Datei, ich habe sie nicht angerührt.",
           "tr_changed": "Die Datei hat sich nach meiner Frage geändert, ich habe sie nicht angerührt. Bitte mich noch einmal, dann frage ich neu.",
           "tr_none": "Diese Datei lässt sich nicht in den Papierkorb legen, sie liegt noch an ihrem Platz. Endgültig lösche ich nicht.",
           "not_empty": "Der Ordner ist nicht leer.",
           "outside": "Das liegt außerhalb meiner Ordner, dorthin darf ich nicht.",
           "kept": "Das sind meine eigenen Aufzeichnungen, als Datei fasse ich sie nicht an."},
    "en": {"pc_off": "Controlling the computer is switched off: computer: control: true in config/cepuk.yaml switches it on.",
           "pc_late": "The chosen time has already passed.",
           "pc_nobody": "Nobody is logged in at this computer right now.",
           "pc_forbidden": "The system does not allow me to do that.",
           "pc_silent": "I find no sound device on this computer.",
           "pc_not_done": "The computer did not do it.",
           "ha_off": "Home Assistant is not connected: its address and token belong in config/cepuk.yaml.",
           "ha_silent": "Home Assistant does not answer.",
           "ha_token": "Home Assistant refused the token.",
           "ha_no_device": "There is no such device in Home Assistant.",
           "ha_unreachable": "Home Assistant cannot reach this device right now.",
           "ha_not_allowed": "I do not switch locks, alarm systems and the like.",
           "no_file": "There is no such file.", "no_folder": "There is no such folder.",
           "tr_owner": "I put files into the trash only when the owner asks.",
           "tr_nowhere": "I cannot find it: not in my folder, on the desktop, in downloads or beside them. Tell me the exact name and the folder.",
           "tr_move": "I can move and rename only files in my own folder, and this one is not there. A file of this computer I can put into the trash: ask me to delete it.",
           "tr_gone": "This file is no longer in the home folder.",
           "tr_not_yours": "I put only ordinary files of the person from the home folder into the trash.",
           "tr_folder": "This is a folder, I move only single files.",
           "tr_parts": "This is one part of several files that are of use only together.",
           "tr_in_use": "A program is working with this file right now, I did not touch it.",
           "tr_changed": "The file has changed since my question, I did not touch it. Ask me once more and I will ask you again.",
           "tr_none": "This file cannot be put into the trash, so it stays where it is. I never delete for good.",
           "not_empty": "The folder is not empty.",
           "outside": "That is outside my folders, I may not go there.",
           "kept": "These are my own records, I do not touch them as files."},
}
_REFUSAL_OF = {
    "Not a file": "no_file", "Source not a file": "no_file", "Not a directory": "no_folder",
    "Directory not empty": "not_empty", "Path traversal not allowed": "outside",
    "Hidden paths not allowed": "outside", "Path escapes sandbox": "outside",
    "Symlinks not allowed in sandbox paths": "outside", "Kept by the program": "kept",
    _home.NOT_CONNECTED: "ha_off", _home.NO_ANSWER: "ha_silent", _home.TOKEN_REFUSED: "ha_token",
    _home.NO_DEVICE: "ha_no_device", _home.NOT_REACHABLE: "ha_unreachable", _home.NOT_ALLOWED: "ha_not_allowed",
    _computer.NOT_ALLOWED: "pc_off", _computer.TIME_PASSED: "pc_late", _system.NO_DESKTOP: "pc_nobody",
    _trash.NOT_OWNER: "tr_owner", _trash.NOT_THERE: "tr_gone", _trash.NOT_THE_PERSONS: "tr_not_yours",
    _trash.A_FOLDER: "tr_folder", _trash.NOT_FOUND: "tr_nowhere",
    _trash.ONLY_MY_OWN: "tr_move", _trash.IN_PARTS: "tr_parts", _trash.IN_USE: "tr_in_use",
    _trash.CHANGED: "tr_changed", _trash.NO_TRASH: "tr_none",
    _system.NO_PERMISSION: "pc_forbidden", _system.NO_SOUND: "pc_silent", _system.NOT_DONE: "pc_not_done",
}

# What the person asked to see is shown whole up to these limits.
_SHOWN_CHARS = 4000
_SHOWN_NAMES = 60
_SHOWN_WORDS: dict = {
    "ru": {"computer_state": "Вот что сейчас на компьютере:", "empty_computer_state": "Ничего не нашлось.",
           "home_state": "Вот что говорят устройства:", "empty_home_state": "Таких устройств нет.",
           "list_dir": "В папке {path}:", "read_file": "В файле {path}:",
           "empty_list_dir": "Папка {path} пуста.", "empty_read_file": "Файл {path} пустой.",
           "home": "моих файлов", "more": "… и ещё {count}"},
    "de": {"computer_state": "So steht es am Computer:", "empty_computer_state": "Nichts gefunden.",
           "home_state": "Das sagen die Geräte:", "empty_home_state": "Solche Geräte gibt es nicht.",
           "list_dir": "Im Ordner {path}:", "read_file": "In der Datei {path}:",
           "empty_list_dir": "Der Ordner {path} ist leer.", "empty_read_file": "Die Datei {path} ist leer.",
           "home": "meiner Dateien", "more": "… und {count} weitere"},
    "en": {"computer_state": "This is how the computer stands:", "empty_computer_state": "Nothing found.",
           "home_state": "This is what the devices say:", "empty_home_state": "There are no such devices.",
           "list_dir": "In the folder {path}:", "read_file": "In the file {path}:",
           "empty_list_dir": "The folder {path} is empty.", "empty_read_file": "The file {path} is empty.",
           "home": "of my files", "more": "… and {count} more"},
}


def _call_parts(call: dict) -> tuple:
    """(name, name of the file or folder) of one call."""
    action = call.get("action") if isinstance(call.get("action"), dict) else {}
    name = str(action.get("name") or action.get("tool") or "").strip().lower()
    args = action.get("args") if isinstance(action.get("args"), dict) else action
    if name in ("home_state", "home_action"):
        return name, _home.device_name(args)
    if name in ("computer_state", "computer_action"):
        return name, str(args.get("program") or args.get("url") or "")
    if name == "trash_file":
        return name, _trash.shown_path(args)
    path = str(args.get("path") or args.get("dst") or args.get("src") or "").strip().rstrip("/")
    return name, path.split("/")[-1]


def _plain_failure_line(words: dict, language: str, noun: str, path: str, error: str) -> str:
    """One plain sentence for a failed call: what failed + why, in human words.

    The technical truth of the call is not shown here: it lives in the tool result and in the
    execution journal, so the human answer keeps only human words of the language of the answer.
    """
    what = " ".join([noun, path]).strip()
    said = " ".join(str(error or "").split())
    refusal = _REFUSAL_OF.get(said)
    if refusal:
        sentence = _REFUSALS.get(language, _REFUSALS["en"])[refusal]
    else:
        sentence = honesty.strip_service_text(said[:120], language)
    head = f"{words['error']}: {what}" if what else words["error"]
    return f"{head}. {sentence}" if sentence else f"{head}."


def _shown(name: str, path: str, output: str, words: dict) -> str:
    """What a look into a folder or a file found, under one line that says where."""
    path = words["home"] if path in ("", ".") else path
    text = output.strip()
    if not text:
        return words[f"empty_{name}"].format(path=path)
    if name in ("list_dir", "home_state", "computer_state"):
        names = text.splitlines()
        text = "\n".join(names[:_SHOWN_NAMES])
        if len(names) > _SHOWN_NAMES:
            text += "\n" + words["more"].format(count=len(names) - _SHOWN_NAMES)
    elif len(text) > _SHOWN_CHARS:
        text = text[:_SHOWN_CHARS].rstrip() + "…"
    return words[name].format(path=path) + "\n" + text


def format_shown_reply(tool_calls, language) -> str:
    """The answer to a plan that ran at once: what was read is shown, the rest is told in words."""
    lang = (language or "ru").strip().lower()
    words = _SHOWN_WORDS.get(lang, _SHOWN_WORDS["en"])
    parts = []
    for call in tool_calls or []:
        name, path = _call_parts(call)
        if "error" in call or name not in ("list_dir", "read_file", "home_state", "computer_state"):
            parts.append(format_human_exec_reply([call], lang))
        else:
            parts.append(_shown(name, path, str(call.get("output") or ""), words))
    return "\n\n".join(parts) or format_human_exec_reply([], lang)


def format_human_exec_reply(tool_calls, language) -> str:
    """Human words for the result of executed actions: 'Готово: файл notes.txt записан'."""
    lang = (language or "ru").strip().lower()
    words = _DONE_WORDS.get(lang, _DONE_WORDS["ru"])
    calls = [tc for tc in (tool_calls or []) if isinstance(tc, dict)]

    done = []
    failed = []
    for tc in calls[:3]:
        name, path = _call_parts(tc)
        noun, verb = words.get(name, words["other"])

        if "error" in tc:
            failed.append(_plain_failure_line(words, lang, noun, path, str(tc.get("error") or "")))
            continue

        if name == "home_action":
            done.append(_home.was_done(tc["action"].get("args") or {}, lang))
            continue
        if name == "computer_action":
            done.append(_computer.was_done(tc["action"].get("args") or {}, lang))
            continue
        if name == "trash_file":
            done.append(_trash.was_done(tc["action"].get("args") or {}, lang))
            continue
        part = f"{noun} {path} {verb}" if path else f"{noun} {verb}"
        done.append(part)

    if not done and not failed:
        return words["none"]

    lines = [f"{words['done']}: " + ", ".join(done)] if done else []
    lines.extend(failed)
    return "\n".join(lines)
