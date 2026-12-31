"""
The channel with the mentor and the page of thinking.

Cepuk writes to the mentor one JSON line per event — ts, what, knows, tried, ask — into
projects/<project>/files/mind/to_mentor.jsonl, and reads the mentor's answers from
from_mentor.jsonl in the order the mentor wrote them.

Every decision leaves a line in the thinking journal decisions.jsonl: when, what was done, why,
and what it leaned on. The page /mind shows this journal for a person, /mind/api is the
JSON the mentor reads.
"""
from __future__ import annotations

import importlib.util
import json
import time
import uuid
from datetime import datetime
from html import escape
from pathlib import Path
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

import chat_honesty_runtime as honesty
import home_cards_runtime
import mesh_policy_runtime
import weather_runtime
from foundation_runtime import project_path, _p

# The words the page shows in each language; the first is the name this page calls itself, and
# the tab title is the brand title built from it.
MIND_WORDS: Dict[str, Dict[str, str]] = {
    "ru": {"profile": "Модель", "review": "Разбор дня", "no_review": "Разбора дня пока нет.",
           "no_decisions": "Решений пока нет.", "no_mentor": "Вопросов и ответов ментора пока нет.",
           "mesh_on": "Mesh включён", "mesh_off": "Mesh выключен",
           "mesh_unset": "вы ещё не выбрали, участвовать ли", "mesh_no": "вы выбрали «Нет»",
           "mesh_build": "эта копия Cepuk не прошла проверку для Mesh"},
    "de": {"profile": "Modell", "review": "Rückblick auf den Tag", "no_review": "Noch kein Rückblick.",
           "no_decisions": "Noch keine Entscheidungen.", "no_mentor": "Noch keine Fragen und Antworten.",
           "mesh_on": "Mesh ist an", "mesh_off": "Mesh ist aus",
           "mesh_unset": "ihr habt noch nicht entschieden, ob ihr mitmacht", "mesh_no": "ihr habt „Nein“ gewählt",
           "mesh_build": "diese Kopie von Cepuk hat die Prüfung für Mesh nicht bestanden"},
    "en": {"profile": "Model", "review": "Review of the day", "no_review": "No review yet.",
           "no_decisions": "No decisions yet.", "no_mentor": "No questions and answers yet.",
           "mesh_on": "Mesh is on", "mesh_off": "Mesh is off",
           "mesh_unset": "you have not chosen yet whether to take part", "mesh_no": "you chose “No”",
           "mesh_build": "this copy of Cepuk did not pass the check for Mesh"},
}
PAGE_HEADERS: Dict[str, tuple] = {
    "ru": ("Страница Cepuk", "Решения", "Разговор с ментором"),
    "de": ("Cepuk-Seite", "Entscheidungen", "Gespräch mit dem Mentor"),
    "en": ("Cepuk page", "Decisions", "Talk with the mentor"),
}

# The section that makes the quiet background memory work visible to the owner.
MAINT_HEADERS: Dict[str, str] = {
    "ru": "Фоновая память",
    "de": "Hintergrund-Gedächtnis",
    "en": "Background memory",
}
MAINT_EMPTY: Dict[str, str] = {
    "ru": "Фоновая обработка ещё не запускалась.",
    "de": "Hintergrundverarbeitung noch nicht gestartet.",
    "en": "Background processing has not run yet.",
}

# The night memory exam line: score, the word before the date, and the honest note
# when the exam never ran. The words are the owner's: «Экзамен памяти: 3/4 от 2026-11-23 04:10».
EXAM_HEADERS: Dict[str, tuple] = {
    "ru": ("Экзамен памяти", "от", "ещё не запускался"),
    "de": ("Gedächtnisprüfung", "vom", "noch nicht gestartet"),
    "en": ("Memory exam", "from", "not run yet"),
}
EXAM_RESULT_FILENAME = "memory_exam.json"

# The understanding exam: before/after runs of the owner's live
# questions, written by ops/understanding_exam.py. The page line is Russian whatever the
# page language — these are the owner's words («Экзамен понимания: 8/10»).
UNDERSTANDING_EXAM_FILENAME = "understanding_exam.json"

# The night self-check section: the owner sees the honest
# line of the last night, its plain-word discrepancies and the last 14 nights, plus the
# button that runs a check by hand.
SELF_CHECK_HEADERS: Dict[str, str] = {
    "ru": "Самопроверка",
    "de": "Selbstprüfung",
    "en": "Self-check",
}
SELF_CHECK_EMPTY: Dict[str, str] = {
    "ru": "Самопроверка ещё не запускалась.",
    "de": "Selbstprüfung noch nicht gestartet.",
    "en": "Self-check has not run yet.",
}
SELF_CHECK_FORM_BUTTON: Dict[str, str] = {
    "ru": "Проверить сейчас",
    "de": "Jetzt prüfen",
    "en": "Check now",
}

# The day's self-confidence line: the owner sees how much concretes
# about people the answers carried, how many stood on a source, and how many the
# after-answer check had to annotate.
PROVENANCE_HEADERS: Dict[str, str] = {
    "ru": "Происхождение конкретики",
    "de": "Herkunft der Details",
    "en": "Provenance of details",
}
PROVENANCE_LINE: Dict[str, str] = {
    "ru": "всего {claims}, с источником {sourced}, дописано {annotated}",
    "de": "insgesamt {claims}, mit Quelle {sourced}, ergänzt {annotated}",
    "en": "total {claims}, sourced {sourced}, annotated {annotated}",
}

# The drift measure: how many of the day's people-concretes had neither a source
# nor a mark, and how many reflect-mode (hypothesis) answers the journal holds.
DRIFT_LINE: Dict[str, str] = {
    "ru": "Дрифт: без источника {drift}/{claims}; размышлений за сутки {reflect}",
    "de": "Drift: ohne Quelle {drift}/{claims}; Überlegungen im Tag {reflect}",
    "en": "Drift: without a source {drift}/{claims}; reflections in 24h {reflect}",
}

# The disagreement counters: the owner sees how often Cepuk said «I disagree» and how
# the mentor answered — a right that must be visible in the data, not only in the talk.
DISAGREEMENT_LINE: Dict[str, str] = {
    "ru": "не согласен: {total}, принято: {accepted}, отклонено с причиной: {rejected}",
    "de": "nicht einverstanden: {total}, angenommen: {accepted}, abgelehnt mit Grund: {rejected}",
    "en": "disagreed: {total}, accepted: {accepted}, rejected with a reason: {rejected}",
}


def mind_dir(project: Optional[str]) -> Path:
    p = _p(project)
    path = project_path(p) / "files" / "mind"
    path.mkdir(parents=True, exist_ok=True)
    return path


def to_mentor_path(project: Optional[str]) -> Path:
    return mind_dir(project) / "to_mentor.jsonl"


def from_mentor_path(project: Optional[str]) -> Path:
    return mind_dir(project) / "from_mentor.jsonl"


def decisions_path(project: Optional[str]) -> Path:
    return mind_dir(project) / "decisions.jsonl"


def mentor_key_path(project: Optional[str]) -> Path:
    """The mentor's secret: the only thing a local answer write must match in X-Mentor-Key."""
    return mind_dir(project) / "mentor.key"


def _read_jsonl(path: Path) -> List[Dict[str, Any]]:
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


def _append_jsonl(path: Path, doc: Dict[str, Any]) -> Dict[str, Any]:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(doc, ensure_ascii=False) + "\n")
    return doc


def write_to_mentor(project: Optional[str], entry: Dict[str, Any]) -> Dict[str, Any]:
    """Append one event as one JSON line: ts, what, knows, tried, ask."""
    entry = entry if isinstance(entry, dict) else {}
    row = {
        "ts": int(time.time()),
        "what": str(entry.get("what") or ""),
        "knows": str(entry.get("knows") or ""),
        "tried": str(entry.get("tried") or ""),
        "ask": str(entry.get("ask") or ""),
    }
    _append_jsonl(to_mentor_path(project), row)
    return row


def read_from_mentor(project: Optional[str]) -> List[Dict[str, Any]]:
    """The mentor's answers, in the order the mentor wrote them."""
    return _read_jsonl(from_mentor_path(project))


def read_to_mentor(project: Optional[str]) -> List[Dict[str, Any]]:
    """The questions Cepuk wrote to the mentor, in the order they were written."""
    return _read_jsonl(to_mentor_path(project))


def write_from_mentor(project: Optional[str], body: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Append the mentor's answer as one JSON line: the body fields stored as-is plus ts.

    `answer` is required; `ref`, `status`, `reason`, `changed` are kept when present. The
    values are copied verbatim — the mentor's words are not reshaped here. Returns the row,
    or None when there is no answer to store or the answer breaks the required form (so
    nothing is appended). The form of an answer to a disagreement: «accepted» must say
    what changed (`changed` non-empty), «rejected» must give the `reason`; any other
    explicit status is no answer form either. An answer without `status` (a plain reply to
    a question) keeps the plain behavior."""
    if not isinstance(body, dict):
        return None
    answer = body.get("answer")
    if answer is None or (isinstance(answer, str) and not answer.strip()):
        return None
    if "status" in body:
        status = str(body.get("status") or "").strip()
        if status == "accepted":
            changed = body.get("changed")
            if not (isinstance(changed, str) and changed.strip()):
                return None
        elif status == "rejected":
            reason = body.get("reason")
            if not (isinstance(reason, str) and reason.strip()):
                return None
        else:
            return None
    row: Dict[str, Any] = {"answer": answer}
    for field in ("ref", "status", "reason", "changed"):
        if field in body:
            row[field] = body[field]
    row["ts"] = int(time.time())
    _append_jsonl(from_mentor_path(project), row)
    return row


def _pair_mentor_channel(
        questions: List[Dict[str, Any]],
        answers: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Questions in their written order, each immediately followed by its answer.

    An answer belongs to the first still-unused question whose ask equals the answer's ref;
    answers that match no question are kept at the end so nothing the mentor wrote is lost,
    and every answer is placed exactly once."""
    pool = list(answers)
    ordered = sorted(questions, key=lambda q: q.get("ts") or 0)
    out: List[Dict[str, Any]] = []
    for question in ordered:
        ask = str(question.get("ask") or "")
        out.append({"kind": "ask", "row": question})
        for i, answer in enumerate(pool):
            if ask and str(answer.get("ref") or "") == ask:
                out.append({"kind": "answer", "row": pool.pop(i)})
                break
    for answer in pool:
        out.append({"kind": "answer", "row": answer})
    return out


def read_decisions(project: Optional[str]) -> List[Dict[str, Any]]:
    """The thinking journal: every decision that was made, in the order it was written."""
    return [_journal_fields(row) for row in _read_jsonl(decisions_path(project))]


def log_disagreement(project: Optional[str], entry: Dict[str, Any]) -> Dict[str, Any]:
    """The right to disagree: one «I disagree» line into the thinking journal.

    A disagreement is a voice, not an action: it says what Cepuk disagrees with
    (`about`: the mentor's answer, a mission, or a rule), about what (`subject`),
    what exactly and why, on what data it leans, and what it proposes instead.
    Nothing here executes anything — the owner's boundaries stay as they were.
    The line goes through `log_decision` like every other decision: its own fields
    (`type`, `id`, `about`, `subject`, `data`, `proposal`) ride on the row as extras,
    and the data it leans on is also the `leans_on` the page shows."""
    entry = entry if isinstance(entry, dict) else {}
    data = str(entry.get("data") or "")
    return log_decision(
        project,
        str(entry.get("what") or ""),
        str(entry.get("why") or ""),
        str(entry.get("leans_on") or data),
        type="disagreement",
        id=uuid.uuid4().hex,
        about=str(entry.get("about") or ""),
        subject=str(entry.get("subject") or ""),
        data=data,
        proposal=str(entry.get("proposal") or ""),
    )


def disagreement_counts(project: Optional[str]) -> Dict[str, int]:
    """The counters the owner measures: voiced disagreements and the mentor's answers.

    total is every disagreement line in the journal; accepted and rejected count the
    answers in from_mentor carrying that status — an answer to a disagreement needs no
    id link, the counters measure the channel, not one pair."""
    total = sum(1 for d in read_decisions(project) if d.get("type") == "disagreement")
    answers = read_from_mentor(project)
    accepted = sum(1 for m in answers if str(m.get("status") or "") == "accepted")
    rejected = sum(1 for m in answers if str(m.get("status") or "") == "rejected")
    return {"total": total, "accepted": accepted, "rejected": rejected}


def log_decision(project: Optional[str], what: str, why: str, leans_on: str,
                 **extra: Any) -> Dict[str, Any]:
    """The one writer of the thinking journal: exactly one line {ts, what, why, leans_on}.

    Every decision — a step of the observer, a disagreement, a night
    self-check — is appended through this function and only through it, so reading the
    journal once shows one schema for all of them. `extra` carries a writer's own fields
    (a disagreement keeps `type`, `id`, `about`, `subject`, `data`, `proposal`; the forum
    plugin marks every line with `channel: "forum"` so /mind can show the forum apart); it can
    never replace the four schema keys, and `ts` is always the whole unix time here.
    Old lines written with `did`/`based_on` stay in the file as they are."""
    row: Dict[str, Any] = dict(extra)
    row.update({
        "ts": int(time.time()),
        "what": str(what or ""),
        "why": str(why or ""),
        "leans_on": str(leans_on or ""),
    })
    return _append_jsonl(decisions_path(project), row)


def _memory_maintenance_entries(project: str) -> List[Dict[str, Any]]:
    """The real state of the quiet background memory pass per person (the owner must see
    the quiet work): when it ran, what it made, what still waits, and when it stalled."""
    import memory_maintenance_trigger_runtime as maintenance
    entries = []
    for user_id in maintenance.maintenance_users(project):
        entry = maintenance.maintenance_status(project, user_id)
        entry["user_id"] = user_id
        entries.append(entry)
    return entries


def night_exam_here() -> bool:
    """Whether this home has the memory exam: it is the owner's own tool and is not shipped."""
    return importlib.util.find_spec("ops.memory_exam") is not None


def exam_result(project: Optional[str]) -> Optional[Dict[str, Any]]:
    """The last night memory exam result, as ops.memory_exam wrote it, or None."""
    path = mind_dir(project) / EXAM_RESULT_FILENAME
    if not path.is_file():
        return None
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return None
    return doc if isinstance(doc, dict) else None


# The honest not-knowing is its own outcome, so the owner sees it as its own number on
# the page, never mixed into the ok-score. The number appears only when the stored result
# really counted it — an old file without that key keeps its plain score.
EXAM_FORGOTTEN_LABELS: Dict[str, str] = {
    "ru": "честно не помню",
    "en": "honestly forgotten",
}


def format_exam_score(result: Dict[str, Any], lang: str = "ru") -> str:
    """The exam score the owner can believe: the score, and — when the run really
    counted honest not-knowing — that count as its own number after « · ». A result stored
    before this change has no numeric `forgotten`, so its line stays exactly as it was."""
    score = str(result.get("score") or "?")
    forgotten = result.get("forgotten")
    if isinstance(forgotten, bool) or not isinstance(forgotten, (int, float)):
        return score
    label = EXAM_FORGOTTEN_LABELS.get(lang, EXAM_FORGOTTEN_LABELS["en"])
    return f"{score} · {label}: {forgotten}"


def _exam_line(project: Optional[str], lang: str) -> str:
    """The honest exam line for the owner: score, the honest not-knowing when it was
    counted, and the date — or that the exam never ran."""
    title, before_date, never = EXAM_HEADERS.get(lang, EXAM_HEADERS["en"])
    result = exam_result(project)
    if not result:
        return f"{title}: {never}"
    try:
        moment = datetime.fromtimestamp(int(result.get("ts"))).strftime("%Y-%m-%d %H:%M")
    except (TypeError, ValueError, OSError, OverflowError):
        moment = str(result.get("ts") or "")
    return f"{title}: {format_exam_score(result, lang)} {before_date} {moment}"


def understanding_exam_result(project: Optional[str]) -> Optional[Dict[str, Any]]:
    """The understanding exam file, as ops/understanding_exam.py wrote it, or None."""
    path = mind_dir(project) / UNDERSTANDING_EXAM_FILENAME
    if not path.is_file():
        return None
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return None
    return doc if isinstance(doc, dict) else None


def _understanding_latest(doc: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The newest labeled run; on equal timestamps the one stored later wins, which is
    the after run."""
    best = None
    for entry in doc.values():
        if not isinstance(entry, dict):
            continue
        try:
            ts = int(entry.get("ts") or 0)
        except (TypeError, ValueError):
            ts = 0
        if best is None or ts >= best[0]:
            best = (ts, entry)
    return best[1] if best else None


def _understanding_items(project: str) -> str:
    """The owner's exam lines: the score, до/после of both runs and «скрытая половина».
    Empty when the exam never ran. Russian whatever the page language — contract words."""
    doc = understanding_exam_result(project)
    if not doc:
        return ""
    last = _understanding_latest(doc)
    if last is None:
        return ""
    lines = [f"Экзамен понимания: {int(last.get('correct') or 0)}/"
             f"{int(last.get('total') or 0)}"]
    for label, title in (("before", "до"), ("after", "после")):
        entry = doc.get(label)
        if isinstance(entry, dict):
            lines.append(f"{title}: {int(entry.get('correct') or 0)}/"
                         f"{int(entry.get('total') or 0)}")
    hidden_total = int(last.get("hidden_total") or 0)
    hidden_correct = int(last.get("hidden_correct") or 0)
    percent = round(100 * hidden_correct / hidden_total) if hidden_total else 0
    lines.append(f"скрытая половина: {percent}% (норма >=90%)")
    return "".join(f'<li><p class="understanding">{escape(line)}</p></li>' for line in lines)


def _live_phrase_items(project: str) -> str:
    """The live-phrase exam lines for the owner: the saved markdown report, one <p> per
    line. Empty when the exam never ran — the page shows no section, never zeros."""
    block = _live_phrase_block(project)
    lines = [str(line).lstrip("#").strip()
             for line in str(block.get("text") or "").splitlines() if str(line).strip()]
    return "".join(f'<li><p class="live-phrase">{escape(line)}</p></li>' for line in lines)


def _self_check_history(project: str) -> List[Dict[str, Any]]:
    """The night self-check runs, chronologically, at most the last 14 (self_check_runtime
    keeps the history itself; the page and the API must never show more)."""
    import self_check_runtime
    return self_check_runtime.load_history(project)[-14:]


def _nightly_review_block(project: str) -> Dict[str, Any]:
    """The /mind.json block of the nightly day-review: the latest honest review, the
    per-day series and the frequency of each error class. Latest is None until a
    nightly review actually ran — the page then shows no lines, never zeros."""
    import nightly_review_runtime as nr
    return {
        "latest": nr.latest_review(project),
        "days": nr.day_series(project, days=14),
        "classes": nr.class_series(project, weeks=4),
    }


def _forum_block(project: str) -> Dict[str, Any]:
    """The /mind.json block of the forum: what Cepuk did there, how many answers the hour
    already spent, and which logins wait out their seven days. The forum plugin writes its
    decisions through `log_decision` with `channel: "forum"`, and this reads exactly them."""
    try:
        import plugins.cepuk_forum.forum_runtime as forum_runtime
    except ImportError:  # the forum plugin is private: an install of a friend has none
        return {"entries": [], "answers_this_hour": 0, "pending": [], "absent": True}
    return {
        "entries": [row for row in read_decisions(project)
                    if str(row.get("channel") or "") == "forum"],
        "answers_this_hour": forum_runtime.answers_this_hour(project),
        "pending": forum_runtime.pending_moderations(project),
    }


def mind_api(project: Optional[str], now: Optional[float] = None) -> Dict[str, Any]:
    import answer_provenance_runtime as provenance_runtime
    import self_check_runtime
    import model_profile_runtime
    p = _p(project)
    history = _self_check_history(p)
    status = self_check_runtime.self_check_status(p, now=now)
    profile = model_profile_runtime.active_profile()
    return {
        "project": p,
        "decisions": read_decisions(p),
        "disagreements": disagreement_counts(p),
        "mentor": read_from_mentor(p),
        "memory_maintenance": _memory_maintenance_entries(p),
        "memory_exam": exam_result(p),
        "self_check": {"latest": history[-1] if history else None,
                       "history": history,
                       "first_line": status.get("first_line") or ""},
        "provenance": provenance_runtime.day_metrics(p),
        "model_profile": {"id": profile.get("model_profile_id"),
                          "label": profile.get("label"),
                          "model": profile.get("model")},
        "live_phrase_exam": _live_phrase_block(p),
        "nightly_review": _nightly_review_block(p),
        "mesh": mesh_policy_runtime.mesh_status(p),
        "forum": _forum_block(p),
    }


def _live_phrase_block(project: str) -> Dict[str, Any]:
    """The /mind.json block of the live-phrase exam; {} until ops/live_phrase_exam wrote
    its report next to the other exam files."""
    try:
        import ops.live_phrase_exam as lpe
    except ImportError:  # the exam is the owner's own tool: another home has none
        return {}
    return lpe.api_block(project)


def _time_str(ts: Any) -> str:
    try:
        moment = datetime.fromtimestamp(int(ts), ZoneInfo(weather_runtime.timezone()))
    except (ValueError, TypeError, OverflowError, OSError):
        return str(ts or "")
    return moment.strftime("%Y-%m-%d %H:%M %Z")


def mind_page(project: Optional[str], language: Optional[str] = None,
              now: Optional[float] = None) -> str:
    p = _p(project)
    import model_profile_runtime
    import home_page_runtime
    lang = honesty.template_language(language or home_cards_runtime.language_for(p))
    words = MIND_WORDS[lang]
    _profile = model_profile_runtime.active_profile()
    profile_id = str(_profile.get("model_profile_id") or "")
    profile_words = ", ".join(w for w in (model_profile_runtime._label(profile_id, lang),
                                          str(_profile.get("model") or "")) if w)
    profile_line = (
        f'<p class="model-profile time">{escape(words["profile"])}: {escape(profile_words)}</p>'
    )
    headers = PAGE_HEADERS
    title, decisions_title, mentor_title = headers.get(lang, headers["en"])
    decisions = read_decisions(p)
    mentor = read_from_mentor(p)
    decision_items = "".join(
        f'<li><p class="time">{escape(_time_str(item.get("ts")))}</p>'
        f'<p class="what">{escape(str(item.get("what") or ""))}</p>'
        f'<p class="why">{escape(honesty.strip_service_text(str(item.get("why") or ""), lang))}</p>'
        f'<p class="leans">{escape(str(item.get("leans_on") or ""))}</p></li>'
        for item in decisions
    ) or f'<li>{escape(words["no_decisions"])}</li>'
    dis_counts = disagreement_counts(p)
    dis_line = DISAGREEMENT_LINE.get(lang, DISAGREEMENT_LINE["en"]).format(**dis_counts)
    decision_items = (f'<li class="disagreements">{escape(dis_line)}</li>'
                      + decision_items)
    def _mentor_li(entry: Dict[str, Any]) -> str:
        row = entry.get("row") or {}
        time_html = f'<p class="time">{escape(_time_str(row.get("ts")))}</p>'
        if entry.get("kind") == "ask":
            return (f'<li class="mentor-ask">{time_html}'
                    f'<p class="ask">{escape(str(row.get("ask") or ""))}</p></li>')
        extras = " · ".join(
            f"{key}: {escape(str(row.get(key)))}"
            for key in ("status", "reason", "changed") if row.get(key))
        extra_html = f'<p class="extra">{extras}</p>' if extras else ""
        return (f'<li class="mentor-answer">{time_html}'
                f'<p class="answer">{escape(str(row.get("answer") or ""))}</p>{extra_html}</li>')
    mentor_items = "".join(
        _mentor_li(entry)
        for entry in _pair_mentor_channel(read_to_mentor(p), mentor)
    ) or f'<li>{escape(words["no_mentor"])}</li>'
    import memory_maintenance_trigger_runtime as maintenance_runtime
    maintenance_lines = maintenance_runtime.maintenance_lines(p, language=lang)
    maint_title = MAINT_HEADERS.get(lang, MAINT_HEADERS["en"])
    maint_items = "".join(
        f'<li><p class="maint">{escape(line)}</p></li>' for line in maintenance_lines
    ) or f'<li>{escape(MAINT_EMPTY.get(lang, MAINT_EMPTY["en"]))}</li>'
    exam_item = (f'<li><p class="exam">{escape(_exam_line(p, lang))}</p></li>'
                 if night_exam_here() else "")
    understanding_items = _understanding_items(p)
    live_phrase_items = _live_phrase_items(p)
    import self_check_runtime
    self_check_hist = _self_check_history(p)
    self_check_title = SELF_CHECK_HEADERS.get(lang, SELF_CHECK_HEADERS["en"])
    if not self_check_hist:
        self_check_items = (
            f'<li>{escape(SELF_CHECK_EMPTY.get(lang, SELF_CHECK_EMPTY["en"]))}</li>')
    else:
        latest = self_check_hist[-1]
        status = self_check_runtime.self_check_status(p, now=now)
        first_line = str(status.get("first_line") or "")
        head = f"{self_check_title} {latest.get('date')}: {latest.get('summary') or ''}"
        _, bad_lines = self_check_runtime._discrepancies(latest)
        first_html = (f'<li><p class="sc-first">{escape(first_line)}</p></li>'
                      if first_line else "")
        self_check_items = (first_html + f'<li><p class="sc">{escape(head)}</p></li>' +
            "".join(f'<li><p class="sc-bad">{escape(ln)}</p></li>' for ln in bad_lines) +
            "".join(f'<li><p class="sc-hist">{escape(str(e.get("date") or ""))} — '
                    f'{escape(str(e.get("score") or ""))}: '
                    f'{escape(str(e.get("summary") or ""))}</p></li>'
                    for e in self_check_hist))
    check_form = (
        f'<form method="post" action="/mind/check"><button type="submit">'
        f'{escape(SELF_CHECK_FORM_BUTTON.get(lang, SELF_CHECK_FORM_BUTTON["en"]))}'
        f'</button></form>')
    import nightly_review_runtime
    review = _nightly_review_block(p)
    latest_review = review.get("latest") or {}
    review_items = "".join(
        f'<li><p class="time">{escape(str(ln.get("ts_ref") or ""))} · '
        f'{escape(nightly_review_runtime.basis_label(ln.get("basis"), lang))}</p>'
        f'<p class="what">{escape(str(ln.get("text") or ""))}</p>'
        f'<p class="why">{escape(str(ln.get("because") or ""))}</p></li>'
        for ln in (latest_review.get("lines") or [])
    ) or f'<li>{escape(words["no_review"])}</li>'
    import answer_provenance_runtime as provenance_runtime
    metrics = provenance_runtime.day_metrics(p)
    prov_title = PROVENANCE_HEADERS.get(lang, PROVENANCE_HEADERS["en"])
    prov_line = PROVENANCE_LINE.get(lang, PROVENANCE_LINE["en"]).format(
        claims=metrics["concrete_claims"], sourced=metrics["sourced"],
        annotated=metrics["annotated"])
    drift_line = DRIFT_LINE.get(lang, DRIFT_LINE["en"]).format(
        drift=metrics.get("drift_unsourced_claims", 0), claims=metrics["concrete_claims"],
        reflect=metrics.get("reflect_count", 0))
    if mesh_policy_runtime.mesh_status(p).get("on"):
        mesh_line = words["mesh_on"]
    else:
        why_off = {"yes": "mesh_build", "no": "mesh_no"}.get(mesh_policy_runtime.mesh_choice(p), "mesh_unset")
        mesh_line = f'{words["mesh_off"]}: {words[why_off]}'
        changed = mesh_policy_runtime.verify_build().get("changed") if why_off == "mesh_build" else None
        if changed:
            mesh_line += f' ({", ".join(changed)})'
    mesh_html = f'<section><h2>Mesh</h2><p class="mesh">{escape(mesh_line)}</p></section>'
    forum_block = _forum_block(p)
    forum_items = "".join(
        f'<li><p class="time">{escape(_time_str(item.get("ts")))}</p>'
        f'<p class="what">{escape(str(item.get("what") or ""))}</p>'
        f'<p class="why">{escape(str(item.get("why") or ""))}</p></li>'
        for item in forum_block.get("entries") or []
    ) or "<li>Форумных решений пока нет.</li>"
    forum_pending = forum_block.get("pending") or []
    forum_pending_html = (
        f'<p class="pending">Ждут переименования: '
        f'{escape(", ".join(str(e.get("username") or "") for e in forum_pending))}</p>'
        if forum_pending else "")
    # The forum and the mentor belong to the home that has them: another home sees no empty blocks.
    forum_html = "" if forum_block.get("absent") else (
                  f'<section><h2>Форум</h2>'
                  f'<p class="leans">Ответов за этот час: '
                  f'{forum_block.get("answers_this_hour")}</p>'
                  f'{forum_pending_html}<ul>{forum_items}</ul></section>')
    mentor_html = (f'<section><h2>{escape(mentor_title)}</h2><ul>{mentor_items}</ul></section>'
                   if mentor or read_to_mentor(p) or mentor_key_path(p).is_file() else "")
    body = (
        f'{profile_line}{mesh_html}<section><h2>{escape(maint_title)}</h2><ul>{maint_items}{exam_item}{understanding_items}{live_phrase_items}</ul></section>'
        f'<section><h2>{escape(self_check_title)}</h2><ul>{self_check_items}</ul>{check_form}</section>'
        f'<section><h2>{escape(words["review"])}</h2><ul>{review_items}</ul></section>'
        f'<section><h2>{escape(prov_title)}</h2><ul><li><p class="prov">{escape(prov_line)}</p>'
        f'<p class="drift">{escape(drift_line)}</p></li></ul></section>'
        f'{forum_html}'
        f'<section><h2>{escape(decisions_title)}</h2><ul>{decision_items}</ul></section>'
        f'{mentor_html}'
    )
    return home_page_runtime.document_page(title, body, lang, here="me")


def _journal_fields(row: Dict[str, Any]) -> Dict[str, Any]:
    """One journal line as the reader expects it: the old observer names fill missing keys.

    A line written before the one-schema switch carries «did»/«based_on» where the page
    and /mind/api read `what`/`leans_on`. The file is never rewritten or migrated —
    only this read copy gains the fields it lacks, a key that is already there is
    never replaced, and every other field (`ts`, `why`, `type`, ...) rides on as is."""
    if not row.get("what") and row.get("did"):
        row = dict(row, what=str(row["did"]))
    if not row.get("leans_on") and row.get("based_on"):
        row = dict(row, leans_on=str(row["based_on"]))
    return row
