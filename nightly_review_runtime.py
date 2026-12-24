#!/usr/bin/env python3
"""The nightly review: Cepuk looks at its own mistakes of the day and learns from them.

Once a night, when the model is free, Cepuk takes the LIVE journals of the day (the corrections
from the talks and the lessons, the refusals, the slow answers, the answers that needed several
model calls or went through a gate, from speed_journal) and asks the model to review the day
honestly: three to five lines about what went wrong and why, each with the time (HH:MM) of the very
talk and the mark whether it was seen, concluded or guessed. Growth is not the number of lessons but
a whole CLASS of mistakes that no longer comes back, so the nights group the mistakes by class and
keep the frequency of each.

The code invents nothing: a line of the model without a time, or with a time that is not among the
events of the day, is dropped.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import main_parsing_runtime

REVIEW_MODEL_BUDGET_SECONDS = 600
LESSON_IDLE_DAYS = 30

# How a line of the review is known, and what of the day is looked at: kept as plain keys, shown to
# a person in the language of the page.
BASES = ("seen", "derived", "guessed")
_BASIS_LABELS = {
    "ru": {"seen": "видел", "derived": "вывел", "guessed": "предположил"},
    "de": {"seen": "gesehen", "derived": "geschlossen", "guessed": "vermutet"},
    "en": {"seen": "seen", "derived": "concluded", "guessed": "guessed"},
}
_KIND_LABELS = {
    "ru": {"correction": "поправка", "refusal": "не смог", "slow": "медленно, секунд",
           "many_calls": "много обращений к модели", "gate": "ответил без модели",
           "because": "вывел из журнала дня"},
    "de": {"correction": "Korrektur", "refusal": "konnte nicht", "slow": "langsam, Sekunden",
           "many_calls": "viele Modellaufrufe", "gate": "ohne Modell geantwortet",
           "because": "aus dem Tagesjournal geschlossen"},
    "en": {"correction": "correction", "refusal": "could not", "slow": "slow, seconds",
           "many_calls": "many model calls", "gate": "answered without the model",
           "because": "concluded from the journal of the day"},
}
_LANGUAGE_NAMES = {"ru": "Russian", "de": "German", "en": "English"}

# An answer that says it cannot do the thing, in the languages Cepuk answers in.
_REFUSAL = re.compile(
    r"\bне (?:могу|умею)\b"
    r"|\bkann ich\b[^.!?\n]{0,40}\bnicht\b|\bich kann\b[^.!?\n]{0,40}\bnicht\b"
    r"|\bI (?:can(?:no|['’])t|can not|am (?:not able|unable) to)\b|\bI['’]m (?:not able|unable) to\b",
    re.IGNORECASE)


def basis_label(basis: Any, lang: str) -> str:
    """How a line is known, in the words of the page; an entry of an older night stays as it is."""
    return _BASIS_LABELS.get(lang, _BASIS_LABELS["en"]).get(str(basis or ""), str(basis or ""))


def _hhmm(ts: Any) -> str:
    try:
        return dt.datetime.fromtimestamp(int(ts)).strftime("%H:%M")
    except (ValueError, TypeError, OverflowError, OSError):
        return ""


def _date_str(ts: Any) -> str:
    try:
        return dt.datetime.fromtimestamp(int(ts)).strftime("%Y-%m-%d")
    except (ValueError, TypeError, OverflowError, OSError):
        return ""


def _day_bounds(ts: int):
    """The bounds of the calendar day of `ts` in local time."""
    moment = dt.datetime.fromtimestamp(int(ts))
    start = int(moment.replace(hour=0, minute=0, second=0, microsecond=0).timestamp())
    return start, start + 86400 - 1


def _mind_file(project: str, name: str) -> Path:
    import cepuk_mentor_runtime as cm

    return cm.mind_dir(project) / name


def _read_json(path: Path, default: Any):
    if not path.is_file():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return default


def _write_json(path: Path, doc: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")


# --------------------------------------------------------------------------- #
# 1. the events of the day from the live journals                              #
# --------------------------------------------------------------------------- #
def _all_lessons(project: str) -> List[Dict[str, Any]]:
    """All lessons of the project that came from corrections, in any status, from the live memory."""
    from infra.db import db_conn
    from memory_schema_runtime import ensure_typed_memory_schema
    import correction_lesson_runtime as clr

    ensure_typed_memory_schema(project)
    conn = db_conn(project)
    try:
        rows = conn.execute(
            "SELECT * FROM memory_facts WHERE project=? AND subject=? AND predicate LIKE ? "
            "ORDER BY id", (project, clr.LESSON_SUBJECT, f"{clr.LESSON_PREFIX}%"),
        ).fetchall()
    finally:
        conn.close()
    return [clr._row_to_lesson(row) for row in rows]


def collect_day_events(project: str, day_start_ts: int, day_end_ts: int) -> List[Dict[str, Any]]:
    """The events of the day with their time HH:MM: corrections, refusals, answers slower than 30 s,
    answers with more than two model calls, gates."""
    from infra.db import db_conn

    a, b = int(day_start_ts), int(day_end_ts)
    events: List[Dict[str, Any]] = []

    def add(kind: str, ts: int, text: str) -> None:
        events.append({"ts": ts, "kind": kind, "text": str(text)[:300], "ref": _hhmm(ts)})

    conn = db_conn(project)
    try:
        rows = conn.execute(
            "SELECT ts, role, content FROM episodes WHERE ts >= ? AND ts <= ? "
            "ORDER BY ts, id", (a, b)).fetchall()
    finally:
        conn.close()
    for row in rows:
        ts = int(row["ts"])
        role = str(row["role"] or "")
        content = str(row["content"] or "")
        if role == "assistant" and _REFUSAL.search(content):
            add("refusal", ts, content)

    import speed_journal_runtime as sj

    sj.ensure_speed_journal_schema(project)
    conn = db_conn(project)
    try:
        rows = conn.execute(
            "SELECT ts, path, total_seconds, model_calls FROM speed_journal "
            "WHERE project = ? AND ts >= ? AND ts <= ? ORDER BY ts, id",
            (project, a, b)).fetchall()
    finally:
        conn.close()
    for row in rows:
        ts = int(row["ts"])
        path = str(row["path"] or "")
        total = float(row["total_seconds"] or 0.0)
        calls = int(row["model_calls"] or 0)
        if total > 30:
            add("slow", ts, str(int(total)))
        if calls > 2:
            add("many_calls", ts, str(calls))
        if path not in ("model", "memory_write"):
            add("gate", ts, path)

    # The lessons correction_lesson_runtime wrote on this day (the live memory).
    for lesson in _all_lessons(project):
        meta = lesson.get("meta") or {}
        try:
            lts = int(meta.get("source_ts") or 0)
        except (TypeError, ValueError):
            lts = 0
        if a <= lts <= b:
            add("correction", lts, meta.get("what_was_wrong") or meta.get("how_to_act") or "")

    # One entry per (kind, ts): a lesson about a correction already seen in the talk is the same fact.
    seen = set()
    unique: List[Dict[str, Any]] = []
    for event in events:
        key = (event["kind"], event["ts"])
        if key in seen:
            continue
        seen.add(key)
        unique.append(event)
    unique.sort(key=lambda e: e["ts"])
    return unique


# --------------------------------------------------------------------------- #
# 2. the review: the model, then an honest check of its lines                  #
# --------------------------------------------------------------------------- #
DEDUCED = BASES[1]  # a conclusion the person has not confirmed


def _history_path(project: str) -> Path:
    return _mind_file(project, "nightly_review.json")


def _prompt_events(events: List[Dict[str, Any]]) -> str:
    return json.dumps(
        [{"ref": e["ref"], "kind": e["kind"], "text": e["text"]} for e in events],
        ensure_ascii=False,
    )


def _home_language(project: str) -> str:
    import cepuk_report_runtime

    return cepuk_report_runtime.message_language(project)


_REVIEW_PROMPT = (
    "You are Cepuk, looking back honestly at your own day. Rely ONLY on the events given; invent "
    "nothing. The kinds of events: correction = the person corrected you, refusal = you said you "
    "could not, slow = seconds an answer took, many_calls = model calls one answer needed, "
    "gate = answered without the model.\n"
    "Answer with JSON only:\n"
    '{"lines":[{"text":"","ts_ref":"HH:MM","because":"","basis":"seen|derived|guessed"}],'
    '"error_classes":{"<kind of mistake>":<how many>},'
    '"lessons":[{"what_i_did":"","what_was_wrong":"","how_to_act":"",'
    '"example":"","error_class":"","area":""}]}\n'
    "Give 3 to 5 lines: what went wrong and why. ts_ref: only a time that stands among the events. "
    "basis: seen = it stands in the events, derived = you concluded it, guessed = you are not sure. "
    "error_classes: short names of the KINDS of mistakes and how often each happened. "
    "With few events make the review shorter, but never invent a time. "
    "Write all texts in {language}."
)


def _review_prompt(events: List[Dict[str, Any]], lang: str) -> List[Dict[str, str]]:
    system = _REVIEW_PROMPT.replace("{language}", _LANGUAGE_NAMES.get(lang, "English"))
    return [{"role": "system", "content": system},
            {"role": "user", "content": "The events of the day (JSON):\n" + _prompt_events(events)}]


def _call_review_model(ask, events: List[Dict[str, Any]], started: float, lang: str) -> Dict[str, Any]:
    if time.monotonic() - started > REVIEW_MODEL_BUDGET_SECONDS:
        return {}
    try:
        raw = ask(_review_prompt(events, lang), num_predict=900, temperature=0.0)
    except Exception:  # noqa: BLE001 - an unavailable model leaves it a conclusion
        return {}
    return main_parsing_runtime.parse_model_json(raw) or {}


def _normalize_basis(value: Any) -> str:
    text = str(value or "").strip().lower()
    for base in BASES:
        if text == base or (base and base in text):
            return base
    return DEDUCED


def _sanitize_lines(raw_lines: Any, known: set) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    if not isinstance(raw_lines, (list, tuple)):
        return out
    for item in raw_lines:
        if not isinstance(item, dict):
            continue
        ref = str(item.get("ts_ref") or "").strip()
        if ref not in known:  # a line without a real time of this day is dropped
            continue
        text = str(item.get("text") or "").strip()
        if not text:
            continue
        out.append({
            "text": text[:400],
            "ts_ref": ref,
            "because": str(item.get("because") or "").strip()[:400],
            "basis": _normalize_basis(item.get("basis")),
        })
    return out[:5]


def _fallback_lines(events: List[Dict[str, Any]], lang: str) -> List[Dict[str, Any]]:
    """When the model gave no honest line: lines marked as conclusions, from the facts of the day."""
    words = _KIND_LABELS.get(lang, _KIND_LABELS["en"])
    order = {"correction": 0, "refusal": 1, "slow": 2, "many_calls": 3, "gate": 4}
    ranked = sorted(events, key=lambda e: (order.get(e["kind"], 9), e["ts"]))
    lines = []
    for event in ranked:
        if len(lines) >= 5:
            break
        text = f"{words[event['kind']]}: {event['text']}".rstrip(": ")
        lines.append({"text": text[:400], "ts_ref": event["ref"],
                      "because": words["because"], "basis": DEDUCED})
    return lines


def _sanitize_classes(raw: Any) -> Dict[str, int]:
    if not isinstance(raw, dict):
        return {}
    out: Dict[str, int] = {}
    for key, value in raw.items():
        name = str(key).strip()
        if not name:
            continue
        try:
            count = int(value)
        except (TypeError, ValueError):
            count = 1
        out[name] = max(0, count)
    return out


def _record_review_lessons(project: str, raw: Any, ts: int) -> List[int]:
    import correction_lesson_runtime as clr

    ids: List[int] = []
    if not isinstance(raw, (list, tuple)):
        return ids
    for item in raw[:5]:
        if not isinstance(item, dict):
            continue
        if not str(item.get("how_to_act") or "").strip():
            continue  # no word on how to do better: there is no rule to keep
        try:
            lesson_id = clr.record_lesson(
                project, None, item,
                quote=str(item.get("example") or item.get("error_class") or "nightly review"),
                quote_ts=int(ts), corrected_by="nightly review", evidence=DEDUCED,
            )
            ids.append(int(lesson_id))
        except Exception:  # noqa: BLE001 - a failed lesson write must not kill the review
            pass
    return ids


def run_review(project: str, *, now: Any = None, day: Any = None, ask=None) -> Dict[str, Any]:
    """Review a day of the project (`day`, today by default): honest lines, classes, lessons."""
    started = time.monotonic()
    ts = int(now if now is not None else time.time())
    day_start, day_end = _day_bounds(ts if day is None else day)
    events = collect_day_events(project, day_start, day_end)
    known = {e["ref"] for e in events}

    if ask is None:
        import infra.tool_runtime as tool_runtime
        ask = tool_runtime.ollama_chat

    lang = _home_language(project)
    data = _call_review_model(ask, events, started, lang)
    lines = _sanitize_lines(data.get("lines"), known)
    if len(lines) < 3:
        lines = _fallback_lines(events, lang)

    result = {
        "ts": ts,
        "date": _date_str(day_start),
        "day_start": day_start,
        "day_end": day_end,
        "events_count": len(events),
        "lines": lines,
        "error_classes": _sanitize_classes(data.get("error_classes")),
        "lessons": _record_review_lessons(project, data.get("lessons"), ts),
    }
    history = _read_json(_history_path(project), [])
    if not isinstance(history, list):
        history = []
    history.append(result)
    _write_json(_history_path(project), history[-14:])
    return result


def latest_review(project: str) -> Optional[Dict[str, Any]]:
    history = _read_json(_history_path(project), [])
    if isinstance(history, list) and history:
        return history[-1]
    return None


# --------------------------------------------------------------------------- #
# 3. order among the lessons (doubles, outdated ones)                          #
# --------------------------------------------------------------------------- #
def _set_lesson_status(project: str, lesson_id: int, status: str) -> None:
    from infra.db import db_conn
    from memory_schema_runtime import ensure_typed_memory_schema

    ensure_typed_memory_schema(project)
    conn = db_conn(project)
    try:
        conn.execute(
            "UPDATE memory_facts SET status=?, ts_updated=? WHERE id=?",
            (status, int(time.time()), int(lesson_id)),
        )
        conn.commit()
    finally:
        conn.close()


def _source_ts(lesson: Dict[str, Any]) -> int:
    meta = lesson.get("meta") or {}
    try:
        return int(meta.get("source_ts") or 0)
    except (TypeError, ValueError):
        return 0


def tidy_lessons(project: str, *, now: Any = None) -> Dict[str, int]:
    """Tidy the lessons at night: merge doubles, archive old conclusions of its own.

    Doubles are active lessons with the same right behaviour, and the newest one stays. What a person
    said does not lose its force with time; only the assistant's own conclusions older than
    LESSON_IDLE_DAYS days go into the archive."""
    import correction_lesson_runtime as clr

    cutoff = int(now if now is not None else time.time()) - LESSON_IDLE_DAYS * 86400
    active = [l for l in _all_lessons(project) if l.get("status") == "active"]
    active.sort(key=lambda l: (_source_ts(l), int(l["id"])), reverse=True)
    duplicates = archived = 0
    seen = set()
    for lesson in active:
        key = (lesson.get("user_id"), " ".join(lesson["how_to_act"].lower().split()))
        if key in seen:
            duplicates += 1
        elif (lesson["meta"].get("weight") != clr.PERSON_WEIGHT
              and 0 < _source_ts(lesson) < cutoff):
            archived += 1
        else:
            seen.add(key)
            continue
        _set_lesson_status(project, int(lesson["id"]), "archived")
    return {"duplicates": duplicates, "archived": archived}


# --------------------------------------------------------------------------- #
# 4. growth: the rows of days and the frequency of classes of mistakes         #
# --------------------------------------------------------------------------- #
def _violations_in_window(project: str, a: int, b: int) -> int:
    """How many lessons the person had to repeat on this day."""
    count = 0
    for lesson in _all_lessons(project):
        meta = lesson.get("meta") or {}
        try:
            when = int(meta.get("violated_at") or 0)
        except (TypeError, ValueError):
            when = 0
        if a <= when <= b:
            count += 1
    return count


def day_series(project: str, days: int = 14) -> List[Dict[str, Any]]:
    """The last `days` calendar days: corrections, refusals, slow answers, broken lessons."""
    days = max(1, int(days))
    today = dt.datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    out: List[Dict[str, Any]] = []
    for offset in range(days - 1, -1, -1):
        day_start = int((today - dt.timedelta(days=offset)).timestamp())
        day_end = day_start + 86400 - 1
        events = collect_day_events(project, day_start, day_end)
        kinds = [e["kind"] for e in events]
        out.append({
            "date": _date_str(day_start),
            "corrections": kinds.count("correction"),
            "cant": kinds.count("refusal"),
            "slow": kinds.count("slow"),
            "lessons_violated": _violations_in_window(project, day_start, day_end),
        })
    return out


def class_series(project: str, weeks: int = 4) -> Dict[str, int]:
    """The frequency of every CLASS of mistakes in the lessons of the last `weeks` weeks."""
    cutoff = int(time.time()) - max(1, int(weeks)) * 7 * 86400
    counts: Dict[str, int] = {}
    for lesson in _all_lessons(project):
        meta = lesson.get("meta") or {}
        name = str(meta.get("error_class") or "").strip()
        if not name:
            continue
        src = _source_ts(lesson)
        try:
            created = int(lesson.get("ts_created") or 0)
        except (TypeError, ValueError):
            created = 0
        if max(src, created) >= cutoff:
            counts[name] = counts.get(name, 0) + 1
    return counts


# --------------------------------------------------------------------------- #
# 5. the nightly run: at night, once a day, never during a talk                #
# --------------------------------------------------------------------------- #
def _gate_path(project: str) -> Path:
    return _mind_file(project, "nightly_review_gate.json")


def _recent_activity(project: str, now_ts: int) -> bool:
    """True when somebody spoke less than ten minutes ago: no review during a talk."""
    import speed_journal_runtime as sj
    from infra.db import db_conn

    sj.ensure_speed_journal_schema(project)
    conn = db_conn(project)
    try:
        row = conn.execute(
            "SELECT MAX(ts) AS m FROM speed_journal WHERE project=? AND ts<=?",
            (project, int(now_ts)),
        ).fetchone()
    finally:
        conn.close()
    last = int((row["m"] if row else 0) or 0)
    return bool(last) and 0 < (int(now_ts) - last) < 600


def maybe_run_review(project: str, *, now: Any = None, ask=None) -> Optional[Dict[str, Any]]:
    """Once a night, when the model is free and nobody has spoken for a while."""
    import speed_journal_runtime as sj
    from foundation_runtime import NIGHT_END_HOUR, NIGHT_START_HOUR

    ts = int(now if now is not None else time.time())
    hour = dt.datetime.fromtimestamp(ts).hour
    if not (NIGHT_START_HOUR <= hour < NIGHT_END_HOUR):
        return None
    if not sj.wait_for_human_quiet():
        return None
    if _recent_activity(project, ts):
        return None

    day = _date_str(ts)
    gate = _read_json(_gate_path(project), {})
    if isinstance(gate, dict) and gate.get("last_run_date") == day:
        return None

    tidy_lessons(project, now=ts)
    # The night already belongs to the new date; the day to review is the one that has ended.
    result = run_review(project, now=ts, day=_day_bounds(ts)[0] - 1, ask=ask)
    _write_json(_gate_path(project), {"last_run_date": day, "last_run_ts": ts})
    return result
