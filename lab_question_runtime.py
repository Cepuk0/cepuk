#!/usr/bin/env python3
"""
Lab question runtime — the question a lab mission asks its owner.

The owner sees a question in the chat, not only as one line of the lab card at home:
this owner knows which mission waits in ``needs_input``, how the question becomes
buttons (words of the model), how the owner's answer leaves through ``lab-mission
answer`` and how the question reaches the owner exactly once (at night — in the
morning). Everything the owner is told speaks his interface language.
"""

from __future__ import annotations

import hashlib
import json
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Set
from zoneinfo import ZoneInfo

import cepuk_mentor_runtime
import cepuk_report_runtime
import memory_runtime
import mission_runtime
import weather_runtime
from foundation_runtime import OWNER_USER_ID
from infra.tool_runtime import ollama_chat
from main_parsing_runtime import parse_model_json

OPTION_LABELS: Dict[str, List[str]] = {
    "ru": ["Да", "Нет"],
    "de": ["Ja", "Nein"],
    "en": ["Yes", "No"],
}

FRAMES: Dict[str, Dict[str, str]] = {
    "ru": {"ask": "Лаборатория спрашивает (поручение {mission}): {question}",
           "accepted": "Принято, работа продолжается"},
    "de": {"ask": "Die Werkstatt fragt (Auftrag {mission}): {question}",
           "accepted": "Angenommen, die Arbeit geht weiter"},
    "en": {"ask": "The lab asks (mission {mission}): {question}",
           "accepted": "Accepted, work continues"},
}

ANSWER_FAILURE_PREFIX = "Ответ не отправлен"
MAX_CHOICE_LABELS = 4
QUIET_START_HOUR = 23
QUIET_END_HOUR = 7  # quiet 23:00 .. 06:59
NOTIFY_SESSION = "lab_questions"

OPTIONS_PROTOCOL = (
    "You read one question a lab mission asks its owner. Answer with ONE JSON object only: "
    '{"kind": "yes_no" or "choice" or "free", "options": [short labels]}. '
    '"yes_no" when the owner can answer by yes or no; options must then be an empty list. '
    '"choice" when the question names concrete alternatives to pick between; options are then '
    "at most 4 short labels of those alternatives, in the order the question names them. "
    '"free" when the owner must answer in his own words; options must then be an empty list. '
    "Write no text besides the JSON."
)


def _lang(project: str) -> str:
    """The language every string of this owner speaks: the chat's choice, via its owner."""
    return cepuk_report_runtime.message_language(project)


def journal_path(project: str) -> Path:
    return cepuk_mentor_runtime.mind_dir(project) / "lab_questions.json"


def _load_journal(project: str) -> Dict[str, Any]:
    path = journal_path(project)
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        doc = {}
    if not isinstance(doc, dict):
        doc = {}
    for section in ("answered", "notified", "queued"):
        if not isinstance(doc.get(section), list):
            doc[section] = []
    return doc


def _save_journal(project: str, journal: Dict[str, Any]) -> None:
    journal_path(project).write_text(json.dumps(journal, ensure_ascii=False), encoding="utf-8")


def _question_key(mission_id: str, question: str) -> str:
    digest = hashlib.sha256(str(question).encode("utf-8")).hexdigest()
    return f"{mission_id}|{digest[:12]}"


def _free_card() -> Dict[str, Any]:
    return {"kind": "free", "options": []}


def _yes_no_buttons(lang: str) -> Dict[str, Any]:
    return {"kind": "yes_no", "options": list(OPTION_LABELS.get(lang) or OPTION_LABELS["ru"])}


def _choice_buttons(raw_options: Any) -> Dict[str, Any]:
    options = [str(o).strip() for o in (raw_options or []) if str(o).strip()]
    options = options[:MAX_CHOICE_LABELS]
    if not options:
        return _free_card()
    return {"kind": "choice", "options": options}


BUTTON_BUILDERS = {
    "yes_no": lambda obj, lang: _yes_no_buttons(lang),
    "choice": lambda obj, lang: _choice_buttons(obj.get("options")),
}


def question_options(project: str, question: str) -> Dict[str, Any]:
    """How the question becomes buttons: the model's words, honest free on any doubt."""
    lang = _lang(project)
    messages = [
        {"role": "system", "content": OPTIONS_PROTOCOL},
        {"role": "user", "content": f"Question: {question}\nLabels language: {lang}"},
    ]
    try:
        raw = ollama_chat(messages)
    except Exception:
        return _free_card()
    obj = parse_model_json(raw)
    if not isinstance(obj, dict):
        return _free_card()
    build = BUTTON_BUILDERS.get(str(obj.get("kind") or ""))
    if build is None:
        return _free_card()
    return build(obj, lang)


def pending_question(project: str) -> Optional[Dict[str, Any]]:
    """The question awaiting the owner now, or None: closed questions never resurface."""
    status = mission_runtime.mission_status()
    if not status.get("ok"):
        return None
    answered = set(_load_journal(project)["answered"])
    for mission in status.get("missions") or []:
        if not isinstance(mission, dict):
            continue
        if str(mission.get("status")) != "needs_input":
            continue
        mission_id = str(mission.get("id") or "").strip()
        question = str(mission.get("questions") or "").strip()
        if not mission_id or not question:
            continue
        if _question_key(mission_id, question) in answered:
            continue
        return {
            "mission_id": mission_id,
            "mission": str(mission.get("title") or ""),
            "question": question,
            "options": question_options(project, question)["options"],
        }
    return None


def mark_answered(project: str, mission_id: str, question: Optional[str] = None) -> None:
    """Close the card of one mission: its current question joins the answered journal.

    A caller that already knows the question (e.g. chat, from the pending missions it
    cached on its last status read) passes it in, so closing the card does not pay an
    extra command lookup per answered message; without it the question is looked up."""
    if question is None:
        status = mission_runtime.mission_status()
        question = ""
        if status.get("ok"):
            for mission in status.get("missions") or []:
                if isinstance(mission, dict) and str(mission.get("id") or "").strip() == str(mission_id):
                    question = str(mission.get("questions") or "").strip()
                    break
    if not question:
        return
    journal = _load_journal(project)
    key = _question_key(str(mission_id), question)
    if key not in journal["answered"]:
        journal["answered"].append(key)
        _save_journal(project, journal)


def answer_from_chat(project: str, mission_id: str, text: str) -> Dict[str, Any]:
    """The owner's answer leaves exactly once; only a delivered answer closes the card."""
    lang = _lang(project)
    run = mission_runtime.mission_answer(mission_id, text)
    if run.get("ok"):
        mark_answered(project, mission_id)
        frame = FRAMES.get(lang) or FRAMES["ru"]
        return {"ok": True, "reply": frame["accepted"]}
    return {"ok": False,
            "reply": mission_runtime.plain_failure_reply(ANSWER_FAILURE_PREFIX, run.get("error"), lang)}


def is_quiet_hours(now: Optional[float] = None) -> bool:
    """True from 23:00 to 06:59 in the owner's own timezone: no chat pings by night."""
    if now is None:
        now = time.time()
    hour = datetime.fromtimestamp(float(now), ZoneInfo(weather_runtime.timezone())).hour
    return hour >= QUIET_START_HOUR or hour < QUIET_END_HOUR


def _ask_text(project: str, row: Dict[str, Any]) -> str:
    lang = _lang(project)
    frame = FRAMES.get(lang) or FRAMES["ru"]
    return frame["ask"].format(mission=row["mission"], question=row["question"])


def _write_episode(project: str, text: str) -> None:
    memory_runtime.add_episode(project, "assistant", text, NOTIFY_SESSION,
                               OWNER_USER_ID, NOTIFY_SESSION)


def notify_owner(project: str, row: Dict[str, Any], now: Optional[float] = None) -> Optional[Dict[str, Any]]:
    """Tell the owner the question once: at night the line waits, the morning delivers it."""
    if now is None:
        now = time.time()
    entry = {"mission_id": str((row or {}).get("mission_id") or "").strip(),
             "mission": str((row or {}).get("mission") or "").strip(),
             "question": str((row or {}).get("question") or "").strip()}
    if not entry["mission_id"] or not entry["question"]:
        return None
    journal = _load_journal(project)
    key = _question_key(entry["mission_id"], entry["question"])
    if key in journal["notified"]:
        return None
    if is_quiet_hours(now):
        if not any(str(q.get("key")) == key for q in journal["queued"] if isinstance(q, dict)):
            journal["queued"].append({"key": key, **entry})
            _save_journal(project, journal)
        return None
    _write_episode(project, _ask_text(project, entry))
    journal["notified"].append(key)
    _save_journal(project, journal)
    return entry


def deliver_notifications(project: str, now: Optional[float] = None,
                          waiting: Optional[Set[str]] = None) -> List[Dict[str, Any]]:
    """The morning pass: every stored night question reaches the owner exactly once.

    A question that was answered during the night is dropped, and so is one whose mission is not
    among `waiting`, the ids of the missions that still wait for an answer."""
    if now is None:
        now = time.time()
    if is_quiet_hours(now):
        return []
    journal = _load_journal(project)
    if not journal["queued"]:
        return []
    delivered: List[Dict[str, Any]] = []
    for item in journal["queued"]:
        if not isinstance(item, dict):
            continue
        key = str(item.get("key") or "")
        entry = {"mission_id": str(item.get("mission_id") or ""),
                 "mission": str(item.get("mission") or ""),
                 "question": str(item.get("question") or "")}
        if not key or not entry["mission_id"] or not entry["question"]:
            continue
        if key in journal["notified"] or key in journal["answered"]:
            continue
        if waiting is not None and entry["mission_id"] not in waiting:
            continue
        _write_episode(project, _ask_text(project, entry))
        journal["notified"].append(key)
        delivered.append(entry)
    journal["queued"] = []
    _save_journal(project, journal)
    return delivered
