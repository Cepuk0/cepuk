#!/usr/bin/env python3
"""Learns from corrections: what was wrong and how to act instead.

When the owner says that an answer or an action was wrong, the correction becomes a lesson:
what was done, what was wrong with it, how to act instead. The correction is recognised by
the model, after the answer has been given (semantic_writeback_runtime runs the watch in the
background), and it sees what the assistant had said just before. The owner has said it, so
the lesson is in force at once and stands in the prompt of the following turns.
"""
from __future__ import annotations

import json
import re
import time
from typing import Any, Dict, List, Optional

import main_parsing_runtime

LESSON_SUBJECT = "cepuk"
LESSON_PREFIX = "lesson:"
# The owner said it in the conversation: such a lesson is in force at once.
SAID_BY_PERSON = "человек сказал"
PERSON_WEIGHT = "поправка человека"
_MAX_LESSONS = 8
_BLOCK_CHARS = 1800
_PREVIOUS_ANSWER_CHARS = 1500


def _default_ask():
    import infra.tool_runtime as tool_runtime

    return getattr(tool_runtime, "ollama_chat")


def _call_model(messages: List[Dict[str, str]], ask=None):
    fn = ask or _default_ask()
    return fn(messages, num_predict=400, temperature=0.0)


def _json_object(raw: Any) -> Dict[str, Any]:
    if isinstance(raw, dict):
        return dict(raw)
    try:
        parsed = json.loads(raw) if raw else {}
    except Exception:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _as_bool(value: Any) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "да", "is", "истина"}
    return bool(value)


def _uid(user_id: Optional[str]) -> str:
    from foundation_runtime import _uid as foundation_uid

    return foundation_uid(user_id)


def _source_ref(quote: Any, quote_ts: Any) -> str:
    ts = int(quote_ts or time.time())
    return f"{quote}@{ts}"


def _predicate(error_class: str) -> str:
    slug = re.sub(r"[^\w]+", "_", str(error_class or "").lower(), flags=re.UNICODE).strip("_")
    return f"{LESSON_PREFIX}{slug or 'correction'}"


def _is_derived(evidence: Any) -> bool:
    text = str(evidence or "").strip().lower()
    return text.startswith("выв") or text in {"derived", "inferred", "вывод"}


def _weight_for(evidence: Any) -> str:
    """What a lesson weighs: said by the person himself, or only what it is (a conclusion of the
    nightly review, something seen in the work loop)."""
    return PERSON_WEIGHT if evidence == SAID_BY_PERSON else str(evidence or "derived")


_LESSON_WORDS = {
    "ru": ("Что сделал", "Что было не так", "Как надо", "Пример"),
    "de": ("Was ich tat", "Was daran falsch war", "Wie es richtig ist", "Beispiel"),
    "en": ("What I did", "What was wrong", "How to act", "Example"),
}


def _lesson_text(detection: Dict[str, Any], lang: str) -> str:
    words = _LESSON_WORDS.get(lang, _LESSON_WORDS["en"])
    keys = ("what_i_did", "what_was_wrong", "how_to_act", "example")
    return "\n".join(f"{word}: {str(detection[key]).strip()}"
                     for word, key in zip(words, keys) if str(detection.get(key) or "").strip())


_DETECT_PROMPT = (
    "You watch a conversation between a person and their assistant. Decide whether the person's "
    "NEW MESSAGE corrects the assistant's behaviour: says that the previous answer or action was "
    "wrong, unwanted, or should be done differently from now on. Judge by meaning, in any language.\n"
    "It is NOT a correction when the person asks a question, gives a new task, adds or changes the "
    "details of the task, chooses between options, declines an offer, or talks about somebody else. "
    "When the assistant did what was asked and the person now wants another value, that is a changed "
    "wish, not a mistake.\n"
    "Answer with JSON only. No correction: {\"is_correction\": false}\n"
    "A correction: {\"is_correction\": true, \"what_i_did\": \"\", \"what_was_wrong\": \"\", "
    "\"how_to_act\": \"\", \"example\": \"\", \"error_class\": \"\", \"repeats\": 0}\n"
    "how_to_act: one short rule the assistant can follow in later conversations, not only in this one. "
    "error_class: two to four words naming the kind of mistake. repeats: the number of the known rule "
    "that already says the same, else 0. Write the texts in the language of the message."
)


def detect_correction(message: str, *, project: str, user_id: str, previous_answer: str = "",
                      ask=None) -> Dict[str, Any]:
    """Whether the message corrects the assistant, decided by the model.

    The model sees the answer the message reacts to, and the lessons already in force, so a
    mistake made again is counted on the known lesson instead of becoming one more."""
    msg = str(message or "").strip()
    if not msg:
        return {"is_correction": False}
    known = _active_lessons(project, user_id)[:20]
    parts = []
    if previous_answer:
        parts.append(f"PREVIOUS ANSWER OF THE ASSISTANT:\n{str(previous_answer)[:_PREVIOUS_ANSWER_CHARS]}")
    if known:
        parts.append("KNOWN RULES:\n" + "\n".join(
            f"{number}. {lesson['how_to_act']}" for number, lesson in enumerate(known, 1)))
    parts.append(f"NEW MESSAGE:\n{msg}")
    try:
        raw = _call_model(
            [{"role": "system", "content": _DETECT_PROMPT},
             {"role": "user", "content": "\n\n".join(parts)}],
            ask=ask,
        )
    except Exception as exc:  # noqa: BLE001 - an unavailable model teaches nothing
        return {"is_correction": False, "error": str(exc)}
    out = main_parsing_runtime.parse_model_json(raw) or {}
    out["is_correction"] = _as_bool(out.get("is_correction"))
    try:
        number = int(out.get("repeats") or 0)
    except (TypeError, ValueError):
        number = 0
    out["repeats_lesson_id"] = int(known[number - 1]["id"]) if 1 <= number <= len(known) else 0
    return out


def record_lesson(
    project: str,
    user_id: str,
    detection: Dict[str, Any],
    *,
    quote: str,
    quote_ts: Any = None,
    corrected_by: Optional[str] = None,
    evidence: str = "derived",
    session_id: str = "",
) -> int:
    import cepuk_report_runtime
    from memory_typed_runtime import add_fact

    detection = detection or {}
    ts = int(quote_ts or time.time())
    error_class = str(detection.get("error_class") or "").strip() or "correction"
    how_to_act = str(detection.get("how_to_act") or "").strip() or (
        str(detection.get("what_was_wrong") or "").strip() or error_class)
    status = "stale" if _is_derived(evidence) else "active"
    meta = {
        "corrected_by": corrected_by or _uid(user_id),
        "evidence": evidence,
        "source_quote": str(quote or ""),
        "source_ts": ts,
        "violated": 0,
        "what_i_did": detection.get("what_i_did") or "",
        "what_was_wrong": detection.get("what_was_wrong") or "",
        "how_to_act": how_to_act,
        "example": detection.get("example") or quote or "",
        "error_class": error_class,
        "area": str(detection.get("area") or "").strip(),
        "weight": detection.get("weight") or _weight_for(evidence),
        "updated_at": int(time.time()),
    }
    if session_id:
        meta["session_id"] = session_id
    return int(add_fact(
        project,
        LESSON_SUBJECT,
        _predicate(error_class),
        how_to_act,
        _lesson_text(detection, cepuk_report_runtime.message_language(project)),
        user_id=_uid(user_id),
        source_kind="assistant_observed",
        source_ref=_source_ref(quote, ts),
        reason="owner correction",
        status=status,
        meta=meta,
    ))


def _row_to_lesson(row: Any) -> Dict[str, Any]:
    if row is None:
        return {}
    lesson = {key: row[key] for key in row.keys()}
    lesson["meta"] = _json_object(lesson.get("meta_json"))
    meta = lesson["meta"]
    how = str(meta.get("how_to_act") or "").strip()
    if not how:
        match = re.search(r"Как надо:\s*(.+)", str(lesson.get("text") or ""))
        how = match.group(1).strip() if match else str(lesson.get("object") or "")
    lesson["how_to_act"] = how
    return lesson


def get_lesson(project: str, lesson_id: int) -> Dict[str, Any]:
    from infra.db import db_conn
    from memory_schema_runtime import ensure_typed_memory_schema

    ensure_typed_memory_schema(project)
    conn = db_conn(project)
    try:
        row = conn.execute("SELECT * FROM memory_facts WHERE id=?", (int(lesson_id),)).fetchone()
    finally:
        conn.close()
    return _row_to_lesson(row)


def _set_lesson_meta(project: str, lesson_id: int, meta: Dict[str, Any]) -> None:
    from infra.db import db_conn
    from memory_schema_runtime import ensure_typed_memory_schema

    ensure_typed_memory_schema(project)
    conn = db_conn(project)
    try:
        conn.execute(
            "UPDATE memory_facts SET ts_updated=?, meta_json=? WHERE id=?",
            (int(time.time()), json.dumps(meta, ensure_ascii=False, sort_keys=True), int(lesson_id)),
        )
        conn.commit()
    finally:
        conn.close()


def _active_lessons(project: str, user_id: str) -> List[Dict[str, Any]]:
    from infra.db import db_conn
    from memory_schema_runtime import ensure_typed_memory_schema

    ensure_typed_memory_schema(project)
    conn = db_conn(project)
    try:
        rows = conn.execute(
            "SELECT * FROM memory_facts "
            "WHERE project=? AND user_id=? AND subject=? AND predicate LIKE ? AND status=? "
            "ORDER BY id DESC",
            (project, _uid(user_id), LESSON_SUBJECT, f"{LESSON_PREFIX}%", "active"),
        ).fetchall()
    finally:
        conn.close()
    return [_row_to_lesson(row) for row in rows]


def _word_stems(text: Any) -> set:
    return {word[:5] for word in re.findall(r"\w{4,}", str(text or "").lower())}


def lessons_for_situation(project: str, user_id: str, message: str) -> List[Dict[str, Any]]:
    """The lessons the next answer is formed with; the model itself applies the fitting ones.

    What the owner corrected goes in first: a rule nearer to the message, then one broken
    before, then the newest. What the assistant worked out itself goes in only when it is
    about the same thing as the message."""
    stems = _word_stems(message)
    said, own = [], []
    for lesson in _active_lessons(project, user_id):
        meta = lesson.get("meta") or {}
        near = len(stems & _word_stems(f"{lesson['how_to_act']} {meta.get('what_i_did') or ''}"))
        rank = (near, int(meta.get("violated") or 0), int(lesson["id"]))
        if meta.get("weight") == PERSON_WEIGHT:
            said.append((rank, lesson))
        elif near >= 2:
            own.append((rank, lesson))
    ordered = [lesson for group in (said, own)
               for _, lesson in sorted(group, key=lambda pair: pair[0], reverse=True)]
    return ordered[:_MAX_LESSONS]


_BLOCK_HEADERS = {
    "ru": "Уроки из поправок хозяина (следуй тем, что подходят к этому сообщению):",
    "en": "Lessons from the owner's corrections (follow those that fit this message):",
    "de": "Lehren aus Korrekturen des Besitzers (befolge, was zu dieser Nachricht passt):",
}


def lesson_context_block(lessons: List[Dict[str, Any]], lang: str = "ru") -> str:
    lines = [_BLOCK_HEADERS.get(str(lang or "ru").lower()[:2], _BLOCK_HEADERS["en"])]
    size = len(lines[0])
    for lesson in lessons[:_MAX_LESSONS]:
        how = str(lesson.get("how_to_act") or lesson.get("object") or "").strip()
        if not how:
            continue
        size += len(how) + 3
        if size > _BLOCK_CHARS:
            break
        lines.append(f"- {how}")
    return "\n".join(lines) if len(lines) > 1 else ""


def note_lesson_repeated(project: str, lesson_id: int) -> Dict[str, Any]:
    """The owner had to say it again: the lesson counts one more violation."""
    lesson = get_lesson(project, lesson_id)
    if not lesson:
        return {}
    meta = lesson.get("meta") or {}
    meta["violated"] = int(meta.get("violated") or 0) + 1
    meta["violated_at"] = int(time.time())
    _set_lesson_meta(project, lesson_id, meta)
    return get_lesson(project, lesson_id)


def observe_owner_turn(project: str, user_id: str, message: str, session_id: str = "",
                       previous_answer: str = "", ask=None) -> int:
    """Learn from one message of the owner: the id of the lesson it touched, 0 when none."""
    detection = detect_correction(message, project=project, user_id=user_id,
                                  previous_answer=previous_answer, ask=ask)
    if not detection.get("is_correction"):
        return 0
    if detection["repeats_lesson_id"]:
        note_lesson_repeated(project, detection["repeats_lesson_id"])
        return detection["repeats_lesson_id"]
    if not str(detection.get("how_to_act") or "").strip():
        return 0  # dissatisfied, but with no word on how to do better: there is no rule to keep
    return record_lesson(project, user_id, detection, quote=message, corrected_by=_uid(user_id),
                         evidence=SAID_BY_PERSON, session_id=session_id)
