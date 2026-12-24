#!/usr/bin/env python3
"""How much Cepuk does by itself is chosen by its owner.

Cepuk understands free speech, and its people should see in one place how much they trust it,
read in plain words what that means and change it at any moment. This is a setting and no gate
on words: the message reaches the model whole, the model learns the mode from one line, and the
code, not that line, keeps things safe.

The choice lives in ``projects/<project>/trust_mode.json`` (the field ``"mode"``). A broken or
empty file is read as ``DEFAULT_MODE``; an unknown mode is refused with ``ValueError``.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict

import core_context

STORE_FILE_NAME = "trust_mode.json"

# The three modes by growing trust; with "question" nothing happens without asking.
MODES: tuple = ("question", "hybrid", "trust")
DEFAULT_MODE = "question"

# Each mode in the language of the page, Russian for an unknown one (see ``_texts``):
# ``label`` for the setting and the card, ``explanation`` for what it allows and what it asks.
MODE_TEXTS: Dict[str, Dict[str, Dict[str, str]]] = {
    "question": {
        "ru": {
            "label": "Всё через вопрос",
            "explanation": (
                "Ничего не делаю без спроса: перед любым действием, что что-то меняет, "
                "я задаю вопрос и жду ответа «да». Это самый осторожный режим — вопрос "
                "задаю и про простые, и про опасные дела."
            ),
        },
        "de": {
            "label": "Alles per Rückfrage",
            "explanation": (
                "Ich tue nichts ohne Nachfrage: vor jeder Handlung, die etwas verändert, "
                "stelle ich eine Rückfrage und warte auf «Ja». Das ist der vorsichtigste "
                "Modus — ich frage sowohl bei einfachen als auch bei gefährlichen Dingen."
            ),
        },
        "en": {
            "label": "Ask every time",
            "explanation": (
                "I do nothing without asking: before any action that changes something, I "
                "ask and wait for a «yes». This is the most careful mode — I ask both for "
                "simple and for dangerous things."
            ),
        },
    },
    "hybrid": {
        "ru": {
            "label": "Гибрид",
            "explanation": (
                "Без вопроса я делаю только безопасные домашние дела: заметки и списки, "
                "а также чтение разрешённых папок. Всё остальное — по-прежнему "
                "через вопрос, а опасное я спрашиваю всегда."
            ),
        },
        "de": {
            "label": "Hybrid",
            "explanation": (
                "Ohne Rückfrage erledige ich nur Harmloses im Haushalt: Notizen und Listen "
                "sowie das Lesen erlaubter Ordner. Alles übrige bleibt wie "
                "bisher mit Rückfrage, und Gefährliches frage ich immer."
            ),
        },
        "en": {
            "label": "Hybrid",
            "explanation": (
                "Without asking I only do safe household things: notes and lists, "
                "plus reading the allowed folders. Everything else still goes through a "
                "question, and I always ask about anything dangerous."
            ),
        },
    },
    "trust": {
        "ru": {
            "label": "Полное доверие",
            "explanation": (
                "Доверяю себе больше и делаю сам, в том числе пакетную работу в своей "
                "песочнице. Но опасное — удаление, программы, настройки системы, деньги и "
                "отправка наружу — я спрашиваю всегда, даже здесь."
            ),
        },
        "de": {
            "label": "Vollstes Vertrauen",
            "explanation": (
                "Ich traue mir mehr zu und mache vieles selbst, auch Stapelarbeit in meiner "
                "eigenen Sandbox. Aber Gefährliches — Löschen, Programme, Systemeinstellungen, "
                "Geld und Hinausschicken — frage ich immer, auch hier."
            ),
        },
        "en": {
            "label": "Full trust",
            "explanation": (
                "I trust myself more and do much on my own, including batch work in my own "
                "sandbox. But the dangerous things — deletion, programs, system settings, "
                "money and sending outward — I always ask, even here."
            ),
        },
    },
}

# The line for the prompt. No quotation marks, line breaks or slashes: it is copied as it is.
_PROMPT_SENTENCES: Dict[str, Dict[str, str]] = {
    "question": {
        "ru": "Режим управления: всё через вопрос — перед тем, что меняет, я спрошу разрешение.",
        "de": "Steuerungsmodus: alles per Rückfrage — bevor ich etwas verändere, frage ich um Erlaubnis.",
        "en": "Control mode: ask every time — before anything that changes something, I ask for permission.",
    },
    "hybrid": {
        "ru": ("Режим управления: гибрид — без вопроса только заметки, списки "
               "и чтение разрешённых папок; всё остальное — спрошу, опасное спрашиваю всегда."),
        "de": ("Steuerungsmodus: Hybrid — ohne Rückfrage laufen nur Notizen, Listen "
               "und das Lesen erlaubter Ordner; alles andere frage ich ab, Gefährliches immer."),
        "en": ("Control mode: hybrid — without asking only notes, lists and reading "
               "allowed folders run; everything else I ask about, and always about the dangerous things."),
    },
    "trust": {
        "ru": ("Режим управления: полное доверие — делаю больше сам, но опасное — удаление, "
               "программы, настройки системы, деньги, отправка наружу — я спрашиваю всегда."),
        "de": ("Steuerungsmodus: vollstes Vertrauen — ich mache mehr selbst, aber Gefährliches — "
               "Löschen, Programme, Systemeinstellungen, Geld, Hinausschicken — frage ich immer."),
        "en": ("Control mode: full trust — I do more on my own, but the dangerous things — deletion, "
               "programs, system settings, money, sending outward — I always ask."),
    },
}


def _store_path(project: str) -> Path:
    return core_context.project_dir(project) / STORE_FILE_NAME


def _read_store(project: str) -> Dict[str, Any]:
    path = _store_path(project)
    if not path.is_file():
        return {}
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        # A broken or empty file means that nothing was chosen.
        return {}
    return loaded if isinstance(loaded, dict) else {}


def _write_store(project: str, data: Dict[str, Any]) -> None:
    path = _store_path(project)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, sort_keys=True) + "\n",
                    encoding="utf-8")


def trust_mode(project: str) -> str:
    """The chosen mode: ``question``, ``hybrid`` or ``trust``; ``question`` by default."""
    mode = _read_store(project).get("mode")
    return mode if mode in MODES else DEFAULT_MODE


def set_trust_mode(project: str, mode: str) -> str:
    """Keep the choice; an unknown mode is a ``ValueError``."""
    if mode not in MODES:
        raise ValueError("mode: режим — только «question», «hybrid» или «trust», а не %r" % (mode,))
    _write_store(project, {"mode": mode})
    return mode


def _texts(mode: str, language: str) -> Dict[str, str]:
    """The texts of a mode in this language, Russian for an unknown one."""
    per_lang = MODE_TEXTS.get(mode) or {}
    return per_lang.get(language) or per_lang.get("ru") or {}


def mode_label(mode: str, language: str = "ru") -> str:
    """The short name of a mode."""
    return _texts(mode, language).get("label", "")


def mode_explanation(mode: str, language: str = "ru") -> str:
    """What the mode does without asking and what it asks about."""
    return _texts(mode, language).get("explanation", "")


_QUESTION_LEADS: Dict[str, str] = {
    "ru": "Сколько я могу делать сам? Человек выбирает и меняет это в любой момент:",
    "de": "Wie viel darf ich selbst tun? Der Besitzer wählt und ändert das jederzeit:",
    "en": "How much may I do on my own? The owner chooses and can change this at any time:",
}
_RU_LEAD = _QUESTION_LEADS["ru"]


def question_text(language: str = "ru") -> str:
    """The question of the card: three equal modes with their names and explanations."""
    lines = [_QUESTION_LEADS.get(language) or _RU_LEAD]
    for mode in MODES:
        lines.append("")
        lines.append("%s — %s" % (mode_label(mode, language), mode_explanation(mode, language)))
    return "\n".join(lines)


def prompt_line(project: str = "agent_core", language: str = "ru") -> str:
    """One line for the system prompt: the mode and what Cepuk asks about in it. For the model to
    know, while the code keeps things safe. Empty when there is no such mode."""
    mode = trust_mode(project)
    return _PROMPT_SENTENCES.get(mode, {}).get(language) or _PROMPT_SENTENCES.get(
        mode, {}).get("ru") or ""
