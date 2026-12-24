#!/usr/bin/env python3
"""
Mission runtime — chat missions through the external lab-mission command.

The command path comes from AGENT_CORE_MISSION_CMD (read at call time), default
~/bin/lab-mission. The owner's text is passed VERBATIM on stdin. Every failure
is an honest error dict, never an exception. The action is decided by the model,
no hardcoded phrase list.
"""

from __future__ import annotations

import os
import re
import subprocess
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import chat_honesty_runtime as honesty
import cepuk_report_runtime
import cepuk_settings_runtime
import family_runtime
from execution_observability_runtime import emit_execution_event
from foundation_runtime import OWNER_USER_ID, _uid, _p
from infra.tool_runtime import ollama_chat
from main_parsing_runtime import parse_model_json

ENV_CMD = "AGENT_CORE_MISSION_CMD"
DEFAULT_CMD = "~/bin/lab-mission"
TIMEOUT = 60


def mission_command_path() -> Path:
    raw = os.environ.get(ENV_CMD) or DEFAULT_CMD
    return Path(raw).expanduser()


def run_mission_command(args: List[str], stdin_text: str) -> Dict[str, Any]:
    cmd = mission_command_path()
    try:
        proc = subprocess.run(
            [str(cmd), *[str(a) for a in args]],
            input=str(stdin_text),
            capture_output=True,
            text=True,
            timeout=TIMEOUT,
        )
    except Exception as e:  # missing binary, timeout, any OSError: honest error
        return {"ok": False, "stdout": "", "error": f"command failed: {e}"}
    stdout = (proc.stdout or "").strip()
    stderr = (proc.stderr or "").strip()
    if proc.returncode == 0:
        return {"ok": True, "stdout": stdout, "error": ""}
    return {"ok": False, "stdout": stdout, "error": stderr or stdout or f"exit code {proc.returncode}"}


def mission_submit(text: str, user_id: str) -> Dict[str, Any]:
    run = run_mission_command(["submit", "--from", str(user_id)], str(text))
    if not run["ok"]:
        return {"ok": False, "mission_id": None, "error": run["error"]}
    return {"ok": True, "mission_id": run["stdout"] or None}


def mission_status() -> Dict[str, Any]:
    run = run_mission_command(["status", "--json"], "")
    if not run["ok"]:
        return {"ok": False, "error": run["error"]}
    doc = parse_model_json(run["stdout"])
    if not isinstance(doc, dict):
        return {"ok": False, "error": f"not a JSON status: {run['stdout']}"}
    # Reading the status tells nothing to the owner: the report owner keeps its table ready for
    # reads and writes nothing here, the watch is the one that sees a change.
    cepuk_report_runtime.ensure_cepuk_events_schema(_p())
    return {"ok": True, "lab": doc.get("lab", {}), "missions": doc.get("missions", [])}


def mission_answer(mission_id: str, text: str) -> Dict[str, Any]:
    return run_mission_command(["answer", str(mission_id)], str(text))


RUNNING = {"running"}
DONE = {"done"}
WAITING = {"new", "planning", "needs_input", "plan_failed", "queued"}


def format_status_reply(status_doc: Dict[str, Any], lang: str = "ru") -> str:
    missions = list((status_doc or {}).get("missions") or [])
    if not missions:
        return "Сейчас поручений нет."
    lines = ["Поручения в чате:"]
    for section, statuses in (("Ждёт:", WAITING), ("Выполняется:", RUNNING), ("Сделано:", DONE)):
        group = [m for m in missions if str(m.get("status")) in statuses]
        if not group:
            continue
        lines.append(section)
        for m in group:
            status_ru = str(m.get("status_ru") or m.get("status") or "").strip()
            title = str(m.get("title") or "").strip()
            lines.append(f"{m.get('id')} — {status_ru} — {title}")
            if str(m.get("status")) == "needs_input":
                questions = str(m.get("questions") or "").strip()
                if questions:
                    lines.append(f"Вопросы агента: {questions}")
    return "\n".join(lines)


# What the person hears about an order for the lab, besides the lab's own words.
_REPLIES = {
    "ru": {"submitted": "Передал в лабораторию. Спроси «как дела с поручением», расскажу, что там.",
           "owner_only": "Поручения лаборатории может давать только хозяин. Спроси его, он решит.",
           "nothing_waits": "Нет поручений, ожидающих ответа.",
           "answered": "Ответ отправлен лаборатории.",
           "no_lab": "У меня дома нет лаборатории, поэтому передать туда задачу я не могу. "
                     "Напиши, что нужно, обычными словами, и я попробую сделать это сам.",
           "not_submitted": "Поручение не принято", "not_answered": "Ответ не отправлен",
           "no_status": "Не удалось получить статус"},
    "de": {"submitted": "Ich habe es ans Labor übergeben. Frag mich «wie steht es um den Auftrag», dann erzähle ich es dir.",
           "owner_only": "Aufträge fürs Labor kann nur der Besitzer geben. Frag ihn, er entscheidet.",
           "nothing_waits": "Kein Auftrag wartet auf eine Antwort.",
           "answered": "Die Antwort ist ans Labor geschickt.",
           "no_lab": "Bei mir ist kein Labor angeschlossen, deshalb kann ich dort nichts abgeben. "
                     "Sag mir einfach, was du brauchst, und ich versuche es selbst.",
           "not_submitted": "Der Auftrag wurde nicht angenommen", "not_answered": "Die Antwort wurde nicht geschickt",
           "no_status": "Den Stand konnte ich nicht abrufen"},
    "en": {"submitted": "I handed it over to the lab. Ask me how the order is going and I will tell you.",
           "owner_only": "Only the owner can give orders to the lab. Ask them, they will decide.",
           "nothing_waits": "No order is waiting for an answer.",
           "answered": "The answer is sent to the lab.",
           "no_lab": "There is no lab connected here, so I cannot hand anything over to one. "
                     "Just tell me what you need and I will try to do it myself.",
           "not_submitted": "The order was not accepted", "not_answered": "The answer was not sent",
           "no_status": "I could not get the status"},
}


def _say(key: str, language: str) -> str:
    return _REPLIES[honesty.template_language(language)][key]


def lab_is_connected() -> bool:
    """A lab is the owner's own addition: a home without its command has none, and there the
    agent neither offers the lab nor sends anything to it."""
    return mission_command_path().exists()


def format_confirm_reply(mission_id: str, lang: str = "ru") -> str:
    return _say("submitted", lang)


def _mission_title(mission: Any) -> str:
    """The human name of a mission: its title, never its id."""
    title = str((mission or {}).get("title") or "").strip()
    return title


def _finished_today(mission: Any, today: str) -> bool:
    finished = str((mission or {}).get("finished_at") or (mission or {}).get("done_at") or "")
    return finished[:10] == today


def human_status_summary(status_doc: Dict[str, Any], lang: str = "ru") -> Dict[str, Any]:
    """The lab status in human counts and names: no ids, no machine words.

    ``running`` — the human name of what the lab does right now (empty when idle),
    ``chunk`` — the piece of work as «N из M» when the running mission names it,
    ``queue`` — how many missions wait, ``done_today`` — how many are finished today,
    ``waiting`` — True when a mission waits for a human answer (needs_input).
    """
    missions = [m for m in list((status_doc or {}).get("missions") or []) if isinstance(m, dict)]
    lab = (status_doc or {}).get("lab") if isinstance((status_doc or {}).get("lab"), dict) else {}
    running = [m for m in missions if str(m.get("status")) in RUNNING]
    waiting = [m for m in missions if str(m.get("status")) in WAITING]
    done = [m for m in missions if str(m.get("status")) in DONE]
    ru = str(lang or "ru").lower().startswith("ru")
    chunk = None
    for m in running:
        try:
            step, total = int(m.get("step")), int(m.get("steps_total"))
        except (TypeError, ValueError):
            continue
        if step > 0 and total > 0:
            chunk = f"{step} из {total}" if ru else f"{step} of {total}"
            break
    if lab.get("today_done") is not None:
        try:
            done_today = int(lab.get("today_done"))
        except (TypeError, ValueError):
            done_today = len(done)
    else:
        done_today = len([m for m in done if _finished_today(m, time.strftime("%Y-%m-%d"))])
    return {
        "running": " · ".join([t for t in (_mission_title(m) for m in running) if t]),
        "chunk": chunk,
        "queue": len(waiting),
        "done_today": done_today,
        "waiting": any(str(m.get("status")) == "needs_input" for m in missions),
    }


_LAB_ANSWER = {
    "ru": {
        "running": "Сейчас в работе — {running}",
        "chunk": ", кусок {chunk}",
        "still": "Сейчас в лаборатории ничего не делается",
        "empty": "Поручений сейчас нет",
        "queue": "Ещё {queue} ждут своей очереди",
        "done": "Сегодня готово: {done}",
        "waiting": "Есть поручение, которое ждёт твоего ответа",
    },
    "de": {
        "running": "Gerade in Arbeit: {running}",
        "chunk": ", Teil {chunk}",
        "still": "In der Werkstatt läuft gerade nichts",
        "empty": "Zurzeit gibt es keine Aufträge",
        "queue": "In der Warteschlange: {queue}",
        "done": "Heute fertig: {done}",
        "waiting": "Ein Auftrag wartet auf deine Antwort",
    },
    "en": {
        "running": "Now in work — {running}",
        "chunk": ", piece {chunk}",
        "still": "Nothing is running in the lab right now",
        "empty": "There are no missions right now",
        "queue": "{queue} more wait in the queue",
        "done": "Finished today: {done}",
        "waiting": "One mission waits for your answer",
    },
}


def human_lab_answer(summary: Dict[str, Any], lang: str = "ru") -> str:
    """Two to four plain sentences about the lab for any person: no ids, no tables."""
    s = summary if isinstance(summary, dict) else {}
    code = str(lang or "ru").lower()[:2]
    say = _LAB_ANSWER.get(code, _LAB_ANSWER["en"])
    running = str(s.get("running") or "").strip()
    chunk = str(s.get("chunk") or "").strip()
    try:
        queue = int(s.get("queue") or 0)
    except (TypeError, ValueError):
        queue = 0
    try:
        done_today = int(s.get("done_today") or 0)
    except (TypeError, ValueError):
        done_today = 0

    lines: List[str] = []
    if running:
        lines.append(say["running"].format(running=running)
                     + (say["chunk"].format(chunk=chunk) if chunk else ""))
    elif queue:
        lines.append(say["still"])
    else:
        lines.append(say["empty"])
    if queue:
        lines.append(say["queue"].format(queue=queue))
    if done_today:
        lines.append(say["done"].format(done=done_today))
    if s.get("waiting") and len(lines) < 4:
        lines.append(say["waiting"])
    return ". ".join(lines[:4]) + "."


def waiting_questions(status_doc: Dict[str, Any]) -> List[str]:
    """What the lab asks the person, one line per waiting mission, under its human name."""
    lines = []
    for m in (status_doc or {}).get("missions") or []:
        questions = str((m or {}).get("questions") or "").strip()
        if questions and str(m.get("status")) == "needs_input":
            title = _mission_title(m)
            lines.append(f"{title}: {questions}" if title else questions)
    return lines


def handle_lab_status_request(project: str, user_id: str = "", lang: str = "ru",
                              full: bool = False) -> str:
    """The reply to a question about what the lab is doing, for any person.

    A short human answer by default; the full list of missions only when asked for it.
    """
    doc = mission_status()
    if not doc.get("ok"):
        return plain_failure_reply(_say("no_status", lang), doc.get("error"), lang)
    if full:
        return format_status_reply(doc, lang)
    return human_lab_answer(human_status_summary(doc, lang), lang)


# What a person is shown for a failed mission call: plain words of the honesty owner, while the
# technical truth of the command stays in the execution journal (the same rule as the weather tool).
MISSION_TOOL = "lab_mission"
STATUS_FAILURE_PREFIX = _REPLIES["ru"]["no_status"]


def plain_failure_reply(prefix: str, error: Any, language: str) -> str:
    sentence = honesty.strip_service_text(" ".join(str(error or "").split()), language)
    return f"{prefix}. {sentence}" if sentence else f"{prefix}."


def _journal_failure(project: str, action: str, error: Any, duration_ms: int) -> None:
    emit_execution_event(
        mode="chat",
        project=project,
        tool_name=f"{MISSION_TOOL}:{action}",
        status="error",
        duration_ms=int(duration_ms),
        error_message=str(error or ""),
    )


# Gate rule: a message can be a mission only when it is about the agent itself
# (its abilities, behavior, code, errors in it) or about the lab and its missions.
# Word-boundary stems only — inflected forms match, no memorized phrases.
_GATE_MARKERS = {
    "referent": ("ты", "теб", "себ", "сво", "тво", "наш", "you", "your", "yourself"),
    "self_ability": ("сам", "самост", "автомат", "постоян", "by yourself"),
    # standing ability of the agent itself: "сам" alone is ambiguous (the owner can do it himself)
    "standing": ("самост", "сам себе", "сам для", "сам ему", "сам им", "сам ей",
                 "автомат", "постоян", "по себе", "by yourself"),
    "acquire": ("науч", "осво", "внедр", "приуч", "добав", "введи", "реализу", "learn", "add", "implement"),
    "change": ("сдел", "делай", "почин", "исправ", "улучш", "измен", "настрой", "переработ", "дополн",
               "включ", "решай", "выбирай", "начни", "прекрати", "перестан", "fix", "improve", "change"),
    "ability": ("умен", "умей", "умее", "навык", "способн", "функци", "модул", "код", "поведен",
                "ошиб", "баг", "распозн", "инструмент", "логик", "механик", "интерфейс", "памят",
                "skill", "ability", "behavior", "behaviour", "code", "bug", "error"),
    "lab": ("лаб", "поручен", "mission", "задач", "task", "lab"),
    "household": ("списк", "покупк", "напомн", "запомн", "план", "спланир", "свет", "кухн", "ванн",
                  "туалет", "убор", "убер", "прибер", "пылесос", "готов", "пригот", "стир", "посуд",
                  "мебел", "полк", "позвон", "звонок", "телефон", "сказк", "рассказ", "мне", "меня",
                  "нам", "вас", "мой", "моя", "мои", "семь", "дочк", "сын", "жен", "муж", "реб", "дет",
                  "врач", "выходн", "поездк", "ужин", "завтрак", "обед", "бутербр", "коф", "дом",
                  "квартир", "комнат", "гостин", "спальн", "кран", "смесит", "шкаф", "ковёр", "окн",
                  "двер", "лампочк", "батаре", "ремонт", "list", "reminder", "plan", "cook", "clean",
                  "light", "phone", "story", "grocery"),
}
_GATE_RE = {
    name: re.compile(r"\b(?:" + "|".join(re.escape(s) for s in stems) + r")", re.UNICODE)
    for name, stems in _GATE_MARKERS.items()
}


def _gate_hit(text: str, group: str) -> bool:
    return bool(_GATE_RE[group].search(text))


# A question about the whole list of abilities the agent already has — «что ты умеешь?»,
# «какие у тебя навыки», "what can you do", "was kannst du" — is ordinary chat: the reply
# comes from the registry skill_hint line, and CLASSIFY_PROTOCOL calls it "chat" too.
# A question naming ONE concrete ability («ты умеешь писать письма?») has no list-question
# word and stays a mission request.
_ASK_CAPABILITY_LIST_RE = re.compile(
    r"\b(?:что|какие|какая|what|was|welche)\b[^?!.]*\b(?:умен|умей|умее|можешь|можете|способн|навык"
    r"|skill|ability|kannst|koennen|können)",
    re.UNICODE,
)


def mission_intent_gate(text: str) -> bool:
    """True only when the message can be a mission for the lab.

    Mission = the agent is asked to change itself (abilities, behavior, code, errors in it)
    or the message concerns the lab and its missions. A request to do something for the
    owner or for the house is an ordinary chat message. Unclear = ordinary request:
    a false mission is worse than a missed one, the owner always has /lab <text>.
    """
    t = str(text or "").lower()
    if not t:
        return False

    # Asking which abilities the agent already has changes nothing: it is chat even
    # though «умеешь» is an ability stem — unless the same sentence also asks to
    # acquire or change something («что ты умеешь можешь добавить себе» stays a mission).
    if _ASK_CAPABILITY_LIST_RE.search(t) and not (_gate_hit(t, "acquire") or _gate_hit(t, "change")):
        return False

    # The agent is asked to acquire/fix its own standing ability.
    agent_acquires = _gate_hit(t, "ability") or (
        _gate_hit(t, "acquire") and (_gate_hit(t, "referent") or _gate_hit(t, "self_ability"))
    )
    if agent_acquires:
        return True

    # A change asked of the agent itself (its behavior is the target, household words
    # are only the content of the new standing behavior): "make it so that you ...".
    if _gate_hit(t, "change") and (_gate_hit(t, "referent") or _gate_hit(t, "standing")):
        return True

    # Something for the owner or for the house — ordinary request, even if addressed to the agent.
    if _gate_hit(t, "household"):
        return False

    if _gate_hit(t, "lab"):
        return True

    return False


CLASSIFY_PROTOCOL = (
    "You classify one chat message for the lab-mission command. Answer with ONE JSON object only: "
    '{"action": "submit" or "status" or "answer" or "chat", "mission_id": string or null}. '
    'action "submit" ONLY when the request is about the agent itself — its abilities, behavior, '
    "code, or errors in it. When the message asks the agent to learn, add or fix a standing "
    "ability of itself (\"learn to...\", \"add yourself the skill...\", \"make it so that you always...\"), "
    "it is submit even when the content of that ability is about family or house topics. "
    "Household requests (a list, a reminder, a plan, cooking, cleaning, "
    "light, a phone call, a story, memory about the owner) are NEVER submit, they are action \"chat\". "
    "A question about what the agent already can do is not a request to change: action \"chat\". "
    'action "status": the user asks what is happening in the lab or with the missions given to the lab. '
    "A question whether you have already done what was asked in this chat (a picture, a file, a letter) "
    'is action "chat". '
    'action "answer": the user answers questions the agent asked the master about a pending mission; '
    "set mission_id to the id from the PENDING list. action \"chat\": everything else (talk, questions, memory). "
    "If it is unclear whether the message is a mission or an ordinary request, answer \"chat\". "
    "Do not invent mission ids."
)


def classify_mission_intent(text: str, pending: Any, model: Optional[str] = None) -> Dict[str, Any]:
    pending_ids = [str(p.get("id") if isinstance(p, dict) else p) for p in (pending or [])]
    # Fast path: an ordinary request for the owner/house must not reach the model at all
    # (no delay for family chat). A pending answer or a gate-True candidate still needs the model.
    if not pending_ids and not mission_intent_gate(text):
        return {"action": "chat", "mission_id": None}
    messages = [
        {"role": "system", "content": CLASSIFY_PROTOCOL + " PENDING: " + (", ".join(pending_ids) or "none")},
        {"role": "user", "content": str(text)},
    ]
    try:
        raw = ollama_chat(messages, model=model)
    except Exception as e:
        return {"action": "chat", "mission_id": None, "error": f"model_error: {e}"}
    obj = parse_model_json(raw)
    if not isinstance(obj, dict) or obj.get("action") not in ("submit", "status", "answer", "chat"):
        return {"action": "chat", "mission_id": None, "error": f"bad_json: {raw}"}
    mission_id = obj.get("mission_id")
    mission_id = str(mission_id) if mission_id else None
    if obj["action"] == "answer" and not mission_id and len(pending_ids) == 1:
        mission_id = pending_ids[0]
    return {"action": obj["action"], "mission_id": mission_id}


def is_owner(project: str, user_id: str) -> bool:
    entry = family_runtime.members(project).get(_uid(user_id))
    if isinstance(entry, dict) and str(entry.get("role")) == "owner":
        return True
    return _uid(user_id) == OWNER_USER_ID


# Missions waiting for the owner's answer, as the runtime last saw them in a status read.
# Chat must not pay a command lookup per message for this: an ordinary family message is
# ordinary, and the answer branch works on the pending missions the agent already knows.
_PENDING: List[Dict[str, Any]] = []


def known_pending() -> List[Dict[str, Any]]:
    return list(_PENDING)


def _read_status(project: str) -> Dict[str, Any]:
    """The status of the lab; what waits for an answer is remembered, a failure is journaled."""
    started = time.perf_counter()
    doc = mission_status()
    if doc.get("ok"):
        _PENDING[:] = [m for m in (doc.get("missions") or []) if str(m.get("status")) == "needs_input"]
    else:
        _journal_failure(project, "status", doc.get("error"), (time.perf_counter() - started) * 1000)
    return doc


def _submit(decision: Dict[str, Any], text: str, project: str, user_id: str, language: str) -> Dict[str, Any]:
    started = time.perf_counter()
    run = mission_submit(text, user_id)
    if not run.get("ok"):
        _journal_failure(project, "submit", run.get("error"), (time.perf_counter() - started) * 1000)
        return {"mission_id": None,
                "reply": plain_failure_reply(_say("not_submitted", language), run.get("error"), language)}
    return {"mission_id": run.get("mission_id"), "reply": format_confirm_reply(run.get("mission_id"), language)}


def _status(decision: Dict[str, Any], text: str, project: str, user_id: str, language: str) -> Dict[str, Any]:
    doc = _read_status(project)
    if not doc.get("ok"):
        return {"mission_id": None,
                "reply": plain_failure_reply(_say("no_status", language), doc.get("error"), language)}
    return {"mission_id": None, "reply": "\n".join([
        human_lab_answer(human_status_summary(doc, language), language), *waiting_questions(doc)])}


def _answer(decision: Dict[str, Any], text: str, project: str, user_id: str, language: str) -> Dict[str, Any]:
    mission_id = decision.get("mission_id")
    if not mission_id:
        # The remembered list may be hours old: an answer goes only to a question that waits now.
        doc = _read_status(project)
        if not doc.get("ok"):
            return {"mission_id": None,
                    "reply": plain_failure_reply(_say("no_status", language), doc.get("error"), language)}
        if not _PENDING:
            return {"mission_id": None, "reply": _say("nothing_waits", language)}
        mission_id = str(_PENDING[0].get("id"))
    started = time.perf_counter()
    run = mission_answer(mission_id, text)
    if not run.get("ok"):
        _journal_failure(project, "answer", run.get("error"), (time.perf_counter() - started) * 1000)
        return {"mission_id": mission_id,
                "reply": plain_failure_reply(_say("not_answered", language), run.get("error"), language)}
    import lab_question_runtime

    question = next((str(m.get("questions") or "").strip()
                     for m in _PENDING if str(m.get("id")) == str(mission_id)), None)
    lab_question_runtime.mark_answered(project, mission_id, question)
    return {"mission_id": mission_id, "reply": _say("answered", language)}


_EXECUTORS = {"submit": _submit, "status": _status, "answer": _answer}


def execute_decision(decision: Dict[str, Any], text: str, project: str, user_id: str) -> Optional[Dict[str, Any]]:
    """Carry out what was decided about a message to the lab; None when it is ordinary chat."""
    action = decision.get("action")
    executor = _EXECUTORS.get(action)
    if executor is None:
        return None
    language = honesty.language_of(text) if text else cepuk_settings_runtime.language()
    if not is_owner(project, user_id):
        return {"action": action, "mission_id": None, "reply": _say("owner_only", language)}
    if not lab_is_connected():
        return {"action": action, "mission_id": None, "reply": _say("no_lab", language)}
    return {"action": action, **executor(decision, text, project, user_id, language)}


def handle_mission_message(raw_msg: str, project: str, user_id: str, session_id: str, cpath: str,
                           pending: Any = None) -> Dict[str, Any]:
    """The reply the chat shows to the owner: classify, then execute the right call."""
    text = str(raw_msg or "").strip()
    result = execute_decision(classify_mission_intent(text, pending), text, project, user_id) if text else None
    if result is None:
        return {"handled": False, "action": "chat", "reply": "", "mission_id": None}
    return {"handled": True, **result}
