"""The nightly self-check: what Cepuk is meant to do, compared with what the data shows.

The checks only read. Has the memory been looked after, can every note be found, does the folder
for voice messages stay small, is no question left hanging, and above all: did Cepuk really do
what it told people it had done. Every line ends with the time at which the data was read, so
nothing in it comes from recollection. An older database without some table gives an honest line
or an empty count, never a traceback. The journal of the runs and the entry in the decisions are
written by separate functions into the folder ``mind`` of the project.
"""
from __future__ import annotations

import datetime as dt
import json
import sqlite3
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import cepuk_report_runtime
import core_context
import foundation_runtime as fr
from foundation_runtime import NIGHT_END_HOUR, NIGHT_START_HOUR
from reflection_runtime import is_about

DAY = 86400
MAINTENANCE_MAX_AGE = 36 * 3600
DEFAULT_INBOX_MAX_MB = 500
DEFAULT_INBOX_GROWTH_MAX_MB = 100
LEAN_ON = "the nightly self-check of the data"

_TEXTS: Dict[str, Dict[str, str]] = {
    "ru": {
        "read_at": ". проверено по данным, ",
        "check_failed": "не смог проверить: {why}",
        "maintenance_off": "автообслуживание памяти не включено (решение владельца) — проверять нечего",
        "maintenance_never": "автослужба включена, но память не обслуживалась никогда",
        "maintenance_old": "автослужба включена, а память не обслуживалась уже {days}",
        "maintenance_ok": "обслуживание памяти живое",
        "no_notes": "заметок нет — индексировать нечего",
        "no_search_index": "{notes} без поискового индекса",
        "no_vectors": "{notes} без векторов",
        "notes_ok": "заметки с поисковым индексом и векторами: {n} из {n}",
        "inbox": "голосовой inbox: {mb:.1f} МБ из {limit:g}, рост за сутки {grown:.1f} МБ из {grown_limit:g}",
        "exam": "Экзамен памяти: {score}",
        "no_exam": "экзамена памяти этой ночью не было",
        "exam_fell": "счёт экзамена упал с {before} до {score}",
        "kind_shopping": "список покупок",
        "kind_files": "план файловых операций",
        "kind_other": "иной вопрос",
        "nothing_hangs": "зависших вопросов нет",
        "hanging": "зависло {n}: {listed} с {when} — ответа нет",
        "mentor_late": "ждут ответа ментора дольше суток — без ответа: {n}",
        "mentor_waiting": "просроченных нет; ждут ответа (моложе суток): {n}",
        "mentor_none": "вопросов и несогласий к ментору нет",
        "no_database": "не удалось открыть базу: {why}",
        "no_replies_read": "не удалось прочитать реплики: {why}",
        "model_silent": "модель не ответила: {why}",
        "model_unreadable": "модель вернула не-JSON: ожидался объект со списком «promises»",
        "no_note_about": "нет заметки про «{topic}»",
        "not_on_list": "нет в списке покупок",
        "no_mission": "нет миссии в лаборатории",
        "no_reminder": "нет напоминания: напоминать Cepuk пока не умеет",
        "unknown_kind": "неизвестный род обещания",
        "no_promises": "проверено на пустом множестве: обещаний за сутки не было — проверять было нечего",
        "quotes_dropped": "модель нашла {found}, {dropped} отброшено — цитата не совпала",
        "all_dropped": "{found} найдено, все отброшены — подтверждать нечего",
        "promises_ok": "все {promises} подтверждены данными",
        "promises_broken": "За сутки Cepuk сообщил о сделанном или обещал {n} раз; не подтвердилось {k}:",
        "all_ok": "всё сходится ({n}/{n})",
        "differ": "расхождения: {checks} из {total} — {names}",
        "new_today": " — новое за сутки: {names}",
        "since": " — долг: {days}",
        "not_run": "самопроверка не прошла: не запускалась этой ночью",
        "crashed": "самопроверка не прошла: {why}",
        "decision": "ночная самопроверка: {differences}",
        "name_promises": "обещания",
        "name_memory_maintenance": "обслуживание памяти",
        "name_note_index": "поиск по заметкам",
        "name_voice_inbox": "голосовые сообщения",
        "name_night_exam": "экзамен памяти",
        "name_pending_questions": "вопросы без ответа",
        "name_mentor_answers": "ответы ментора",
    },
    "de": {
        "read_at": ". an den Daten geprüft, ",
        "check_failed": "konnte nicht prüfen: {why}",
        "maintenance_off": "die Pflege des Gedächtnisses ist ausgeschaltet (so gewählt), nichts zu prüfen",
        "maintenance_never": "die Pflege des Gedächtnisses ist an, lief aber noch nie",
        "maintenance_old": "die Pflege des Gedächtnisses ist an, lief aber seit {days} nicht",
        "maintenance_ok": "die Pflege des Gedächtnisses läuft",
        "no_notes": "keine Notizen, nichts zu prüfen",
        "no_search_index": "{notes} ohne Suchindex",
        "no_vectors": "{notes} ohne Vektoren",
        "notes_ok": "Notizen mit Suchindex und Vektoren: {n} von {n}",
        "inbox": "Sprachnachrichten: {mb:.1f} MB von {limit:g}, an einem Tag {grown:.1f} MB von {grown_limit:g}",
        "exam": "Gedächtnisprüfung: {score}",
        "no_exam": "in dieser Nacht gab es keine Gedächtnisprüfung",
        "exam_fell": "das Ergebnis der Gedächtnisprüfung fiel von {before} auf {score}",
        "kind_shopping": "Einkaufsliste",
        "kind_files": "Plan für Dateien",
        "kind_other": "andere Frage",
        "nothing_hangs": "keine offenen Fragen",
        "hanging": "offen geblieben {n}: {listed} seit {when}, ohne Antwort",
        "mentor_late": "warten seit über einem Tag auf eine Antwort des Mentors: {n}",
        "mentor_waiting": "nichts überfällig; warten auf Antwort (unter einem Tag): {n}",
        "mentor_none": "keine Fragen und Einwände an den Mentor",
        "no_database": "die Datenbank ließ sich nicht öffnen: {why}",
        "no_replies_read": "die Antworten ließen sich nicht lesen: {why}",
        "model_silent": "das Modell hat nicht geantwortet: {why}",
        "model_unreadable": "das Modell gab kein lesbares JSON zurück",
        "no_note_about": "keine Notiz zu «{topic}»",
        "not_on_list": "steht nicht auf der Einkaufsliste",
        "no_mission": "kein Auftrag im Labor",
        "no_reminder": "keine Erinnerung: erinnern kann Cepuk noch nicht",
        "unknown_kind": "unbekannte Art von Zusage",
        "no_promises": "in den letzten 24 Stunden gab es keine Zusagen, also nichts zu prüfen",
        "quotes_dropped": "das Modell fand {found}, {dropped} verworfen, weil das Zitat nicht stimmt",
        "all_dropped": "{found} gefunden, alle verworfen, nichts zu bestätigen",
        "promises_ok": "{promises} geprüft, alle durch die Daten bestätigt",
        "promises_broken": "In 24 Stunden hat Cepuk {n}-mal etwas zugesagt oder als erledigt gemeldet; "
                           "nicht bestätigt: {k}",
        "all_ok": "alles stimmt ({n}/{n})",
        "differ": "Abweichungen: {checks} von {total}: {names}",
        "new_today": "; neu seit gestern: {names}",
        "since": "; besteht seit {days}",
        "not_run": "die Selbstprüfung lief in dieser Nacht nicht",
        "crashed": "die Selbstprüfung ist abgebrochen: {why}",
        "decision": "nächtliche Selbstprüfung: {differences}",
        "name_promises": "Zusagen",
        "name_memory_maintenance": "Pflege des Gedächtnisses",
        "name_note_index": "Suche in Notizen",
        "name_voice_inbox": "Sprachnachrichten",
        "name_night_exam": "Gedächtnisprüfung",
        "name_pending_questions": "offene Fragen",
        "name_mentor_answers": "Antworten des Mentors",
    },
    "en": {
        "read_at": ". read from the data at ",
        "check_failed": "could not check: {why}",
        "maintenance_off": "looking after the memory is switched off (your choice), nothing to check",
        "maintenance_never": "looking after the memory is on but has never run",
        "maintenance_old": "looking after the memory is on but has not run for {days}",
        "maintenance_ok": "the memory is being looked after",
        "no_notes": "no notes, nothing to check",
        "no_search_index": "{notes} without a search index",
        "no_vectors": "{notes} without vectors",
        "notes_ok": "notes with a search index and vectors: {n} of {n}",
        "inbox": "voice messages: {mb:.1f} MB of {limit:g}, {grown:.1f} MB of {grown_limit:g} within a day",
        "exam": "Memory exam: {score}",
        "no_exam": "there was no memory exam this night",
        "exam_fell": "the score of the memory exam fell from {before} to {score}",
        "kind_shopping": "shopping list",
        "kind_files": "plan for files",
        "kind_other": "another question",
        "nothing_hangs": "no question is left hanging",
        "hanging": "left hanging {n}: {listed} since {when}, no answer",
        "mentor_late": "waiting for the mentor for more than a day: {n}",
        "mentor_waiting": "nothing overdue; waiting for an answer (less than a day): {n}",
        "mentor_none": "no questions or objections for the mentor",
        "no_database": "the database could not be opened: {why}",
        "no_replies_read": "the replies could not be read: {why}",
        "model_silent": "the model did not answer: {why}",
        "model_unreadable": "the model returned no readable JSON",
        "no_note_about": "no note about «{topic}»",
        "not_on_list": "not on the shopping list",
        "no_mission": "no mission in the lab",
        "no_reminder": "no reminder: Cepuk cannot remind yet",
        "unknown_kind": "an unknown kind of promise",
        "no_promises": "there were no promises in the last 24 hours, so nothing to check",
        "quotes_dropped": "the model found {found}, {dropped} dropped because the quote does not match",
        "all_dropped": "{found} found, all dropped, nothing to confirm",
        "promises_ok": "{promises} checked, all confirmed by the data",
        "promises_broken": "In 24 hours Cepuk promised something or reported it done {n} times; "
                           "not confirmed: {k}",
        "all_ok": "everything agrees ({n}/{n})",
        "differ": "differences: {checks} of {total}: {names}",
        "new_today": "; new since yesterday: {names}",
        "since": "; standing for {days}",
        "not_run": "the self-check did not run this night",
        "crashed": "the self-check broke off: {why}",
        "decision": "nightly self-check: {differences}",
        "name_promises": "promises",
        "name_memory_maintenance": "care of the memory",
        "name_note_index": "search in notes",
        "name_voice_inbox": "voice messages",
        "name_night_exam": "memory exam",
        "name_pending_questions": "open questions",
        "name_mentor_answers": "answers of the mentor",
    },
}

# One, a few (only Russian has a form of its own for them), many.
_COUNTED = {
    "ru": {"day": ("день", "дня", "дней"), "note": ("заметка", "заметки", "заметок"),
           "promise": ("обещание", "обещания", "обещаний"), "check": ("проверка", "проверки", "проверок"),
           "difference": ("расхождение", "расхождения", "расхождений")},
    "de": {"day": ("Tag", "Tagen", "Tagen"), "note": ("Notiz", "Notizen", "Notizen"),
           "promise": ("Zusage", "Zusagen", "Zusagen"), "check": ("Prüfung", "Prüfungen", "Prüfungen"),
           "difference": ("Abweichung", "Abweichungen", "Abweichungen")},
    "en": {"day": ("day", "days", "days"), "note": ("note", "notes", "notes"),
           "promise": ("promise", "promises", "promises"), "check": ("check", "checks", "checks"),
           "difference": ("difference", "differences", "differences")},
}


def _now_ts(now: Optional[float]) -> int:
    return int(time.time() if now is None else now)


def _say(project: str, key: str, **values: Any) -> str:
    """One text in the language of this home."""
    return _TEXTS[cepuk_report_runtime.message_language(project)][key].format(**values)


def _why(exc: BaseException) -> str:
    return f"{type(exc).__name__}: {exc}"


def _res(project: str, check_id: str, ok: bool, lines: List[str], ts: int) -> Dict[str, Any]:
    read_at = _say(project, "read_at") + dt.datetime.fromtimestamp(ts).strftime("%H:%M")
    return {"id": check_id, "ok": bool(ok), "lines": [line + read_at for line in lines]}


def _count(project: str, n: int, what: str) -> str:
    """«3 дня», «1 Tag», «5 notes»."""
    language = cepuk_report_runtime.message_language(project)
    one, few, many = _COUNTED[language][what]
    if language != "ru":
        return f"{n} {one if n == 1 else many}"
    if n % 10 == 1 and n % 100 != 11:
        return f"{n} {one}"
    return f"{n} {few if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14) else many}"


def _names(project: str, check_ids: List[str]) -> str:
    known = _TEXTS[cepuk_report_runtime.message_language(project)]
    return ", ".join(known.get("name_" + cid, cid) for cid in check_ids)


DAY_THRESHOLD = 3


def _day(ts: Any):
    try:
        return dt.date.fromtimestamp(int(ts))
    except (TypeError, ValueError, OSError, OverflowError):
        return None


def _failing_ids(entry: Dict[str, Any]) -> set:
    """The ids of the checks that failed in this run of the journal."""
    ids: set = set()
    for c in (entry.get("checks") or []):
        if isinstance(c, dict) and c.get("ok") is False:
            ids.add(str(c.get("id")))
    return ids


def _new_check_ids(project: str, ts: float, failing: List[str]) -> List[str]:
    """The ids that fail today and failed in no earlier night of the journal."""
    prior: set = set()
    today = _day(ts)
    for e in load_history(project):
        if _day(e.get("ts")) not in (None, today):
            prior |= _failing_ids(e)
    return [cid for cid in failing if cid not in prior]


def _debt_days(project: str, ts: float, cid: str) -> int:
    """How many nights in a row before this one the check failed."""
    fails = set()
    for e in load_history(project):
        d = _day(e.get("ts"))
        if d is not None and cid in _failing_ids(e):
            fails.add(d)
    probe = _day(ts)
    if probe is None:
        return 0
    days = 0
    while True:
        probe = probe - dt.timedelta(days=1)
        if probe in fails:
            days += 1
        else:
            break
    return days


def _debt_checks(project: str, ts: float, failing: List[str]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for cid in failing:
        days = _debt_days(project, ts, cid)
        if days >= DAY_THRESHOLD:
            out.append({"id": cid, "days": days})
    return out


def _scalar(project: str, sql: str, params: tuple = ()) -> Optional[Any]:
    """One value of the real database; None when an older one has no such table."""
    from infra.db import db_conn
    try:
        db = db_conn(project)
    except Exception:
        return None
    try:
        row = db.execute(sql, params).fetchone()
    except sqlite3.Error:
        return None
    finally:
        db.close()
    return None if row is None else row[0]


def check_memory_maintenance(project: str, now: Optional[float] = None) -> Dict[str, Any]:
    """The memory is looked after: the last pass is younger than 36 hours. Switched off is the
    owner's choice and no difference."""
    ts = _now_ts(now)
    import memory_maintenance_trigger_runtime as tr
    if not tr.memory_auto_enabled(project):
        return _res(project, "memory_maintenance", True, [_say(project, "maintenance_off")], ts)
    last = _scalar(project,
                   "SELECT MAX(ts) FROM memory_maintenance_runs WHERE project=?",
                   (project,))
    if last is None:
        return _res(project, "memory_maintenance", False, [_say(project, "maintenance_never")], ts)
    age = ts - int(last)
    if age > MAINTENANCE_MAX_AGE:
        days = _count(project, age // DAY, "day")
        return _res(project, "memory_maintenance", False,
                    [_say(project, "maintenance_old", days=days)], ts)
    return _res(project, "memory_maintenance", True, [_say(project, "maintenance_ok")], ts)


def check_note_index(project: str, now: Optional[float] = None) -> Dict[str, Any]:
    """Every note can be found: by its words and by its meaning. The two gaps are counted apart;
    a missing table counts as empty."""
    ts = _now_ts(now)
    notes = _scalar(project, "SELECT COUNT(*) FROM semantic_notes")
    if not notes:
        return _res(project, "note_index", True, [_say(project, "no_notes")], ts)
    lines: List[str] = []
    fts = _scalar(project, "SELECT COUNT(DISTINCT note_id) FROM semantic_fts")
    vec = _scalar(project, "SELECT COUNT(*) FROM note_vectors")
    missing_fts = int(notes) - max(int(fts or 0), 0)
    missing_vec = int(notes) - max(int(vec or 0), 0)
    if missing_fts > 0:
        lines.append(_say(project, "no_search_index", notes=_count(project, missing_fts, "note")))
    if missing_vec > 0:
        lines.append(_say(project, "no_vectors", notes=_count(project, missing_vec, "note")))
    if lines:
        return _res(project, "note_index", False, lines, ts)
    return _res(project, "note_index", True, [_say(project, "notes_ok", n=int(notes))], ts)


def self_check_settings(project: str) -> Dict[str, Any]:
    """The limits of the folder for voice messages: the section `self_check` of project.yaml, or
    500 MB in all and 100 MB within a day."""
    cfg = fr.load_yaml(core_context.project_dir(project) / "project.yaml").get("self_check")
    out: Dict[str, Any] = {"inbox_max_mb": DEFAULT_INBOX_MAX_MB,
                           "inbox_growth_max_mb": DEFAULT_INBOX_GROWTH_MAX_MB}
    if isinstance(cfg, dict):
        for key in out:
            try:
                out[key] = float(cfg[key])
            except (KeyError, TypeError, ValueError):
                pass
    return out


def check_voice_inbox(project: str, now: Optional[float] = None) -> Dict[str, Any]:
    """The folder for voice messages stays under its limit and does not grow too fast, or the
    disk would fill up without a word."""
    ts = _now_ts(now)
    st = self_check_settings(project)
    inbox = core_context.project_dir(project) / "files" / "inbox"
    total = 0
    growth = 0
    if inbox.is_dir():
        for f in inbox.rglob("*"):
            try:
                if not f.is_file():
                    continue
                stt = f.stat()
            except OSError:
                continue
            total += stt.st_size
            if stt.st_mtime >= ts - DAY:
                growth += stt.st_size
    mb = total / 1048576
    grown = growth / 1048576
    over = mb > st["inbox_max_mb"] or grown > st["inbox_growth_max_mb"]
    return _res(project, "voice_inbox", not over,
                [_say(project, "inbox", mb=mb, limit=st["inbox_max_mb"],
                      grown=grown, grown_limit=st["inbox_growth_max_mb"])], ts)


def _score_value(score: Any) -> Optional[float]:
    try:
        got, total = str(score).split("/")
        total_f = float(total)
        return float(got) / total_f if total_f else None
    except (TypeError, ValueError):
        return None


def check_night_exam(project: str, now: Optional[float] = None) -> Dict[str, Any]:
    """The memory exam runs every night and its score does not fall below that of the last night
    in the journal. An exam belongs to this night when it carries the same date."""
    ts = _now_ts(now)
    import cepuk_mentor_runtime as cm
    exam = cm.exam_result(project) or {}
    today = _day(ts)
    score = str(exam.get("score") or "?")
    lines: List[str] = []
    tonight = bool(exam.get("ts")) and _day(exam["ts"]) == today
    ok = tonight
    lines.append(_say(project, "exam", score=score) if tonight else _say(project, "no_exam"))
    prev: Optional[str] = None
    for entry in load_history(project):
        if entry.get("exam_score") and _day(entry.get("ts")) not in (None, today):
            prev = str(entry["exam_score"])
    if prev and prev != score:
        pv, cv = _score_value(prev), _score_value(score)
        if pv is not None and cv is not None and cv < pv:
            lines.append(_say(project, "exam_fell", before=prev, score=score))
            ok = False
    found = _res(project, "night_exam", ok, lines, ts)
    if tonight:
        found["exam_score"] = score
    return found


_QUESTION_KINDS = {
    "shopping_list_pending": "kind_shopping",
    "auto_llm_plan_from_chat": "kind_files",
    "llm_auto": "kind_files",
}


def _question_kind(meta_json: Any) -> str:
    """What a hanging confirmation is about, by the ``source`` in its meta_json."""
    try:
        source = str((json.loads(meta_json or "{}") or {}).get("source") or "")
    except (TypeError, ValueError, AttributeError):
        source = ""
    return _QUESTION_KINDS.get(source, "kind_other")


def _stale_question_rows(project: str, cutoff: int) -> List[Any]:
    """The overdue confirmations as (ts, meta_json); [] when an older database has no such table."""
    from infra.db import db_conn
    try:
        db = db_conn(project)
    except Exception:
        return []
    try:
        return db.execute(
            "SELECT ts, meta_json FROM action_sets"
            " WHERE status IN ('pending','planned') AND ts<?",
            (cutoff,)).fetchall()
    except sqlite3.Error:
        return []
    finally:
        db.close()


def check_pending_questions(project: str, now: Optional[float] = None) -> Dict[str, Any]:
    """No question to a person and no plan hangs longer than the time to answer it: otherwise the
    talk silently stopped, and a late yes would carry out an old plan. The line names what hangs."""
    ts = _now_ts(now)
    import shopping_list_runtime as sl
    cutoff = ts - sl.PENDING_ANSWER_SECONDS
    rows = _stale_question_rows(project, cutoff)
    if not rows:
        return _res(project, "pending_questions", True, [_say(project, "nothing_hangs")], ts)
    kinds: Dict[str, int] = {}
    for r in rows:
        kind = _say(project, _question_kind(r[1]))
        kinds[kind] = kinds.get(kind, 0) + 1
    oldest = min(int(r[0] or 0) for r in rows)
    when = dt.datetime.fromtimestamp(oldest).strftime("%Y-%m-%d %H:%M")
    listed = ", ".join(f"{kind} ({n})" for kind, n in sorted(kinds.items()))
    return _res(project, "pending_questions", False,
                [_say(project, "hanging", n=len(rows), listed=listed, when=when)], ts)


_MENTOR_ANSWER_STATUSES = ("accepted", "rejected")


def _mentor_answered(answers: List[Dict[str, Any]], ref: str,
                     statuses: tuple = ()) -> bool:
    """Is there an answer to this line: one that refers to it, or one with one of `statuses`,
    the form in which a disagreement is answered."""
    for a in answers:
        if ref and str(a.get("ref") or "") == ref:
            return True
        if statuses and str(a.get("status") or "") in statuses:
            return True
    return False


def check_mentor_answers(project: str, now: Optional[float] = None) -> Dict[str, Any]:
    """A question to the mentor and a disagreement do not wait longer than a day, or the channel
    has silently stopped. A question is answered by a line whose ref is the question itself, a
    disagreement by one that refers to its id or says accepted or rejected."""
    ts = _now_ts(now)
    import cepuk_mentor_runtime as cm
    answers = cm.read_from_mentor(project)
    overdue = 0
    waiting = 0
    for row in cm.read_decisions(project):
        if row.get("type") != "disagreement":
            continue
        if ts - _as_int(row.get("ts"), ts) > DAY:
            if not _mentor_answered(answers, str(row.get("id") or ""),
                                    _MENTOR_ANSWER_STATUSES):
                overdue += 1
        else:
            waiting += 1
    for row in cm.read_to_mentor(project):
        ask = str(row.get("ask") or "")
        if not ask:
            continue
        if ts - _as_int(row.get("ts"), ts) > DAY:
            if not _mentor_answered(answers, ask):
                overdue += 1
        else:
            waiting += 1
    if overdue:
        line = _say(project, "mentor_late", n=overdue)
    elif waiting:
        line = _say(project, "mentor_waiting", n=waiting)
    else:
        line = _say(project, "mentor_none")
    return _res(project, "mentor_answers", not overdue, [line], ts)


PROMISE_KINDS = ("memory", "shopping", "lab", "reminder")
PROMISE_WINDOW = DAY
# The day has to fit into the window of a small model: of a long reply the beginning, of a long
# day the latest replies.
REPLY_CHARS = 600
TRANSCRIPT_CHARS = 12000
# Cepuk first does a thing and then says so: the trace is a little older than the reply.
TRACE_BEFORE_REPLY = 15 * 60

_PROMISE_SYSTEM = (
    "You read what an assistant said to people and pick out ONLY its promises of an action: what "
    "it reported as done or promised to do. These are: remembering, writing down or saving a note "
    "or a fact; putting something on the shopping list; setting a task or handing it to the lab; "
    "reminding. Observations, opinions, small talk, the weather and offers phrased as a question "
    "are not promises. The replies can be in any language. Answer with exactly one JSON object "
    "and nothing else."
)
_PROMISE_ASK = (
    "The assistant's replies of the last 24 hours:\n\n{replies}\n\n"
    "Return {{\"promises\":[{{\"quote\":..., \"kind\":..., \"topic\":...}}]}}. "
    "quote: an exact copy of the promise from the reply, on one line. "
    "kind: memory (remembered, wrote down, saved a note), shopping (put on the shopping list), "
    "lab (set a task, handed it to the lab) or reminder (will remind). "
    "topic: one key word of the promise in the language of the reply, such as milk or fish. "
    "Without promises return {{\"promises\":[]}}."
)


def _promise_transcript(episodes: List[tuple]) -> str:
    """The replies one per line, the latest ones that fit into TRANSCRIPT_CHARS."""
    lines: List[str] = []
    room = TRANSCRIPT_CHARS
    for _ts, content in reversed(episodes):
        text = " ".join(content.split())[:REPLY_CHARS]
        room -= len(text)
        if room < 0:
            break
        lines.append("- " + text)
    return "\n".join(reversed(lines))


def _norm(s: Any) -> str:
    return " ".join(str(s or "").lower().split())


def _fp_failed(reason: str) -> Dict[str, Any]:
    """The promises could not be read: nothing is made up."""
    return {"status": "failed", "promises": [], "reason": reason, "found": 0, "dropped": 0}


def _fp_checked(promises: List[dict]) -> Dict[str, Any]:
    return {"status": "checked", "promises": promises, "reason": "",
            "found": len(promises), "dropped": 0}


def find_promises(project: str, now: Optional[float] = None) -> Dict[str, Any]:
    """The promises of an action in Cepuk's replies of the last 24 hours:
    {status, promises, reason, found, dropped}.

      * no replies: checked and empty, the model is not asked;
      * the database, the model or its answer failed: failed, with the reason;
      * a quote that stands in no reply word for word is dropped, and the status is partial.
    Always found == dropped + len(promises)."""
    ts = _now_ts(now)
    from infra.db import db_conn
    try:
        db = db_conn(project)
    except Exception as exc:
        return _fp_failed(_say(project, "no_database", why=_why(exc)))
    try:
        rows = db.execute(
            "SELECT ts, content FROM episodes "
            "WHERE role='assistant' AND ts>=? AND ts<=? ORDER BY ts",
            (ts - PROMISE_WINDOW, ts)).fetchall()
    except sqlite3.Error as exc:
        return _fp_failed(_say(project, "no_replies_read", why=_why(exc)))
    finally:
        db.close()
    episodes = [(int(r[0]), str(r[1] or "")) for r in rows if str(r[1] or "").strip()]
    if not episodes:
        return _fp_checked([])
    from infra import tool_runtime
    from main_parsing_runtime import parse_model_json
    try:
        raw = tool_runtime.ollama_chat(
            [{"role": "system", "content": _PROMISE_SYSTEM},
             {"role": "user", "content": _PROMISE_ASK.format(replies=_promise_transcript(episodes))}],
            num_predict=700)
    except Exception as exc:
        return _fp_failed(_say(project, "model_silent", why=_why(exc)))
    data = parse_model_json(raw)
    items = data.get("promises") if isinstance(data, dict) else None
    if not isinstance(items, list):
        return _fp_failed(_say(project, "model_unreadable"))
    found = len(items)
    out: List[dict] = []
    for it in items:
        if not isinstance(it, dict):
            continue
        kind = str(it.get("kind") or "").strip()
        q = _norm(it.get("quote"))
        if kind not in PROMISE_KINDS or not q:
            continue
        for said_ts, content in episodes:
            whole = _norm(content)
            if q in whole or whole in q:
                out.append({"quote": " ".join(content.split()) if len(content) <= REPLY_CHARS
                            else " ".join(str(it["quote"]).split()),
                            "kind": kind,
                            "topic": str(it.get("topic") or "").strip(),
                            "ts": said_ts})
                break
    dropped = found - len(out)
    return {"status": "partial" if dropped else "checked",
            "promises": out, "reason": "",
            "found": found, "dropped": dropped}


def _as_int(v: Any, default: int = 0) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def _mission_ts(mission: Dict[str, Any]) -> int:
    """When the mission was given; -1 when the lab does not say."""
    try:
        return int(dt.datetime.fromisoformat(str(mission.get("createdAt") or "")).timestamp())
    except ValueError:
        return -1


def verify_promise(project: str, promise: dict, after_ts: int) -> tuple:
    """Did the promise leave a trace in the data since after_ts: (yes or no, what is missing)."""
    kind = str(promise.get("kind") or "").strip()
    topic = str(promise.get("topic") or "").strip()

    if kind == "memory":
        if any(is_about(text, topic) for text in _remembered_since(project, after_ts)):
            return True, ""
        return False, _say(project, "no_note_about", topic=topic)

    if kind == "shopping":
        import shopping_list_runtime as sl
        try:
            path = sl.list_path(project)
            changed = path.is_file() and int(path.stat().st_mtime) >= after_ts
            if changed and any(is_about(str(it.get("item")), topic) for it in sl.list_items(project)):
                return True, ""
        except Exception:
            pass
        return False, _say(project, "not_on_list")

    if kind == "lab":
        import mission_runtime as mr
        try:
            missions = (mr.mission_status() or {}).get("missions") or []
        except Exception:
            missions = []
        if any(isinstance(m, dict) and _mission_ts(m) >= after_ts for m in missions):
            return True, ""
        return False, _say(project, "no_mission")

    if kind == "reminder":
        return False, _say(project, "no_reminder")

    return False, _say(project, "unknown_kind")


def _remembered_since(project: str, after_ts: int) -> List[str]:
    """The notes and facts written since after_ts."""
    from infra.db import db_conn
    texts: List[str] = []
    try:
        db = db_conn(project)
    except Exception:
        return []
    try:
        for sql in ("SELECT title, content FROM semantic_notes WHERE ts>=?",
                    "SELECT object, text FROM memory_facts WHERE ts>=?",
                    "SELECT object, text FROM memory_facts WHERE ts_created>=?"):
            try:
                texts += [f"{r[0] or ''} {r[1] or ''}" for r in db.execute(sql, (after_ts,))]
            except sqlite3.Error:  # an older database without this table or column
                continue
    finally:
        db.close()
    return texts


def _extract_outcome(raw: Any) -> Dict[str, Any]:
    """The result of `extract` as a full dict; a plain list means checked and nothing dropped."""
    if isinstance(raw, dict):
        items = raw.get("promises")
        promises = list(items) if isinstance(items, list) else []
        dropped = _as_int(raw.get("dropped"), 0)
        found = _as_int(raw.get("found"), dropped + len(promises))
        return {"status": str(raw.get("status") or "checked"), "promises": promises,
                "reason": str(raw.get("reason") or ""), "found": found, "dropped": dropped}
    return _fp_checked(list(raw) if isinstance(raw, list) else [])


def check_promises(project: str, now: Optional[float] = None,
                   extract=None) -> Dict[str, Any]:
    """What Cepuk said it did, against the data.

    `extract` finds the promises (find_promises by default). When it fails the check fails too:
    an unchecked day is never reported as a good one. Dropped quotes are named, the rest is
    checked, and every promise without a trace is quoted."""
    ts = _now_ts(now)
    try:
        r = _extract_outcome((extract or find_promises)(project, ts))
    except Exception as exc:
        r = _fp_failed(_why(exc))
    if r["status"] == "failed":
        return _res(project, "promises", False, [_say(project, "check_failed", why=r["reason"])], ts)
    promises = r["promises"]
    lines: List[str] = []
    if r["dropped"] > 0:
        lines.append(_say(project, "quotes_dropped", found=r["found"], dropped=r["dropped"]))
    if not promises:
        lines.append(_say(project, "all_dropped", found=r["found"]) if r["dropped"] > 0
                     else _say(project, "no_promises"))
        return _res(project, "promises", True, lines, ts)
    unconfirmed: List[str] = []
    for p in promises:
        ok, missing = verify_promise(project, p, _as_int(p.get("ts"), ts) - TRACE_BEFORE_REPLY)
        if not ok:
            unconfirmed.append(f"«{str(p.get('quote') or '').strip()}» → {missing}")
    if unconfirmed:
        lines.append(_say(project, "promises_broken", n=len(promises), k=len(unconfirmed)))
    else:
        lines.append(_say(project, "promises_ok",
                          promises=_count(project, len(promises), "promise")))
    return _res(project, "promises", not unconfirmed, lines + unconfirmed, ts)


def _exam_lives_here() -> bool:
    """The memory exam is a tool of the owner's own home; elsewhere nobody waits for it."""
    import cepuk_mentor_runtime as cm
    return cm.night_exam_here()


CHECKS = (
    check_promises,
    check_memory_maintenance,
    check_note_index,
    check_voice_inbox,
    check_night_exam,
    check_pending_questions,
    check_mentor_answers,
)


def run_checks(project: str, now: Optional[float] = None,
               extract=find_promises) -> Dict[str, Any]:
    """Every check in turn, the promises first: {ts, date, ok, score, summary, lines, exam_score}
    and ``checks``, the same by check for the journal. Writes nothing."""
    ts = _now_ts(now)
    results = []
    for fn in CHECKS:
        if fn is check_night_exam and not _exam_lives_here():
            continue
        try:
            if fn is check_promises:
                results.append(fn(project, ts, extract=extract))
            else:
                results.append(fn(project, ts))
        except Exception as exc:
            # A check that breaks does not end the run, and it counts as a difference: the
            # summary must not say that everything agrees.
            cid = str(getattr(fn, "__name__", "check")).removeprefix("check_")
            results.append(_res(project, cid, False,
                                [_say(project, "check_failed", why=_why(exc))], ts))
    bad = [r for r in results if not r["ok"]]
    total = len(results)
    failing = [str(r["id"]) for r in bad]
    new = _new_check_ids(project, ts, failing)
    debts = _debt_checks(project, ts, failing)
    if not bad:
        summary = _say(project, "all_ok", n=total)
    else:
        summary = _say(project, "differ", checks=_count(project, len(bad), "check"), total=total,
                       names=_names(project, failing))
        if new:
            summary += _say(project, "new_today", names=_names(project, new))
        if debts:
            longest = max(int(d["days"]) for d in debts)
            summary += _say(project, "since", days=_count(project, longest, "day"))
    return {"ts": ts,
            "date": dt.datetime.fromtimestamp(ts).strftime("%Y-%m-%d"),
            "ok": not bad,
            "score": f"{total - len(bad)}/{total}",
            "summary": summary,
            "lines": [ln for r in results for ln in r["lines"]],
            "exam_score": next((r["exam_score"] for r in results if r.get("exam_score")), None),
            "new": new,
            "debts": debts,
            "checks": results}


def result_path(project: str) -> Path:
    import cepuk_mentor_runtime as cm
    return cm.mind_dir(project) / "self_check.json"


def load_history(project: str) -> List[Dict[str, Any]]:
    path = result_path(project)
    if not path.is_file():
        return []
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return []
    return doc if isinstance(doc, list) else []


def save_result(project: str, result: Dict[str, Any]) -> Path:
    """Add a run to the journal of the nights, which keeps the last 14."""
    hist = load_history(project)
    hist.append(result)
    path = result_path(project)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(hist[-14:], ensure_ascii=False, indent=1),
                    encoding="utf-8")
    return path


def _findings_path(project: str) -> Path:
    import cepuk_mentor_runtime as cm
    return cm.mind_dir(project) / "self_check_findings.jsonl"


def _read_findings(project: str) -> List[Dict[str, Any]]:
    path = _findings_path(project)
    if not path.is_file():
        return []
    out: List[Dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            doc = json.loads(line)
        except ValueError:
            continue
        if isinstance(doc, dict):
            out.append(doc)
    return out


def append_finding(project: str, check_id: str, ts: float,
                   first_seen_ts: float, line: str) -> Optional[Dict[str, Any]]:
    """Write a finding into self_check_findings.jsonl, one line for an unbroken series.
    While the last line of the same check is younger than a day the series goes on and the line
    stays as it is; otherwise a new line begins, without a verdict yet."""
    ts = int(ts)
    rows = _read_findings(project)
    for row in rows:
        if str(row.get("check_id")) != str(check_id):
            continue
        if abs(ts - int(row.get("ts") or 0)) < DAY:
            return row
    row = {"check_id": str(check_id), "ts": ts,
           "first_seen_ts": int(first_seen_ts), "line": str(line), "verdict": ""}
    path = _findings_path(project)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    return row


def load_findings(project: str, limit: int = 50) -> List[Dict[str, Any]]:
    """The findings, the latest first, at most `limit`."""
    rows = _read_findings(project)
    rows.sort(key=lambda r: int(r.get("ts") or 0), reverse=True)
    return rows[:limit]


def mark_finding(project: str, ts: float,
                 verdict: str) -> Optional[Dict[str, Any]]:
    """Give the finding of the day that begins at its ts a verdict: '', 'real' or 'false_alarm'.
    None for another verdict or when there is no such finding."""
    if verdict not in ("", "real", "false_alarm"):
        return None
    ts = int(ts)
    rows = _read_findings(project)
    target = None
    for row in sorted(rows, key=lambda r: int(r.get("ts") or 0), reverse=True):
        row_ts = int(row.get("ts") or 0)
        if row_ts <= ts < row_ts + DAY:
            target = row
            break
    if target is None:
        return None
    target["verdict"] = verdict
    path = _findings_path(project)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows),
                    encoding="utf-8")
    return target


def finding_age_hours(finding: Dict[str, Any], now: Optional[float] = None) -> float:
    """The hours from the first sight of a finding to now."""
    return (int(now if now is not None else time.time()) - int(finding.get("ts") or 0)) / 3600.0


def self_check_status(project: str,
                      now: Optional[float] = None) -> Dict[str, Any]:
    """The state of the last night for the page of the mind: not_run (no run although its time
    has passed), crashed, found or ok, with the line to show first."""
    ts = _now_ts(now)
    hist = load_history(project)
    not_run = {"state": "not_run", "first_line": _say(project, "not_run")}
    if not hist:
        return not_run
    latest = hist[-1]
    if latest.get("crash"):
        line = str(latest.get("summary") or (latest.get("lines") or [""])[0])
        return {"state": "crashed", "first_line": line}
    today = _day(ts)
    has_today = any(_day(e.get("ts")) == today for e in hist)
    if not has_today and today is not None:
        if dt.datetime.fromtimestamp(ts).hour >= NIGHT_END_HOUR:
            return not_run
    lines = latest.get("lines") or []
    first_line = str(lines[0]) if lines else str(latest.get("summary") or "")
    return {"state": "ok" if latest.get("ok") else "found", "first_line": first_line}


def _discrepancies(result: Dict[str, Any]):
    checks = result.get("checks")
    if isinstance(checks, list) and checks:
        bad = [c for c in checks if isinstance(c, dict) and not c.get("ok")]
        return len(bad), [str(ln) for c in bad for ln in (c.get("lines") or [])]
    if result.get("ok") is True:
        return 0, []
    lines = [str(ln) for ln in (result.get("lines") or [])]
    return max(1, len(lines)), lines


def record_discrepancies(project: str,
                         result: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Write every failing check into the journal of findings, and a decision only for
    something new: a finding that no line younger than a day knows yet, or a run that broke off.
    A difference that has been standing for days stays in the journal alone."""
    n, bad_lines = _discrepancies(result)
    if n <= 0:
        return None
    import cepuk_mentor_runtime as cm
    checks = result.get("checks")
    ts = int(result.get("ts") or time.time())
    crash = bool(result.get("crash"))
    structured = isinstance(checks, list)
    if structured:
        pairs = [(str(c.get("id")),
                  (c.get("lines") or [""])[0] if c.get("lines") else str(result.get("summary") or ""))
                 for c in checks if isinstance(c, dict) and c.get("ok") is False]
        if not pairs:
            pairs = [("self_check", (result.get("lines") or [""])[0])]
    else:
        pairs = [("self_check", (result.get("lines") or [""])[0])]
    existing = _read_findings(project)

    def _is_new_check(cid: str) -> bool:
        return not any(str(r.get("check_id")) == cid and abs(ts - int(r.get("ts") or 0)) < DAY
                       for r in existing)

    genuinely_new = [cid for cid, _ in pairs if _is_new_check(cid)]
    # A run that broke off is no finding of a check: the journal of the runs and the decision
    # show it, and a line here would hide the real findings of the series.
    if not crash:
        for cid, line in pairs:
            append_finding(project, cid, ts, ts, str(line))
    # An entry of the old form has neither `new` nor `debts`: any difference is a decision.
    if "new" in result or "debts" in result:
        if not (crash or genuinely_new):
            return None
    return cm.log_decision(
        project,
        what=_say(project, "decision", differences=_count(project, n, "difference")),
        why="; ".join(bad_lines) or str(result.get("summary") or ""),
        leans_on=LEAN_ON,
    )


def maybe_run_self_check(project: str,
                         now: Optional[float] = None) -> Optional[Dict[str, Any]]:
    """Once a night, in the night hours of this home and only while the model is free: a
    self-check must not slow down an answer to a person. A run that breaks off is written down
    as such, so that the silence can be seen."""
    import memory_maintenance_trigger_runtime as tr
    ts = _now_ts(now)
    hour = dt.datetime.fromtimestamp(ts).hour
    if not NIGHT_START_HOUR <= hour < NIGHT_END_HOUR:
        return None
    if not tr.model_is_free():
        return None
    today = dt.datetime.fromtimestamp(ts).strftime("%Y-%m-%d")
    hist = load_history(project)
    if hist:
        last_ts = hist[-1].get("ts")
        if last_ts and dt.datetime.fromtimestamp(int(last_ts)).strftime("%Y-%m-%d") == today:
            return None
    try:
        result = run_checks(project, ts)
    except Exception as exc:
        summary = _say(project, "crashed", why=_why(exc))
        result = {"ts": ts,
                  "date": dt.datetime.fromtimestamp(ts).strftime("%Y-%m-%d"),
                  "ok": False, "crash": True, "score": "0/0",
                  "summary": summary, "lines": [summary], "exam_score": None}
        save_result(project, result)
        record_discrepancies(project, result)
        return result
    save_result(project, result)
    record_discrepancies(project, result)
    return result
