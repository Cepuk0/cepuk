"""Thinking between conversations: Cepuk reads a finished talk again and may bring back a better
idea.

Cepuk answers quickly while the person waits. Some time after the talk has gone quiet it
reads it once more, calmly, together with what it remembers, and may find something worth
bringing back: a missed point, a better idea, a question that was left open. The model
decides whether there is such a thing; most talks need nothing more.

A thought is a guess, so it never becomes a fact in the memory. It lives in the table
`reflections`, belongs to the person whose talk it was, and is offered to the model the next
few times this person writes. A row without a thought says "this talk was thought about".
"""

from __future__ import annotations

import datetime as _dt
import logging
import re
import time
from typing import Any, Dict, List, Optional

import infra.db as dbi
from foundation_runtime import _uid

log = logging.getLogger(__name__)

QUIET_SECONDS = 15 * 60          # the talk is over when nobody wrote for this long
TOO_OLD_SECONDS = 24 * 3600      # an older talk is no longer "just now"
MAX_PER_DAY = 3
TALK_MESSAGES = 14
OFFER_TIMES = 3                  # a thought enters this many prompts, then it is let go
OFFER_SECONDS = 3 * 24 * 3600
LISTED = 5

_TEXTS = {
    "ru": {
        "none": "Пока ничего не надумал.",
        "list": "Вот о чём я думал между разговорами (это мои догадки, не проверенные факты):",
        "stop": "Хорошо, об этом больше не думаю: {topic}.",
        "stop_any": "Хорошо, больше об этом не думаю.",
    },
    "de": {
        "none": "Bisher ist mir nichts Neues eingefallen.",
        "list": "Darüber habe ich zwischen unseren Gesprächen nachgedacht (Vermutungen, keine geprüften Fakten):",
        "stop": "Gut, darüber denke ich nicht mehr nach: {topic}.",
        "stop_any": "Gut, darüber denke ich nicht mehr nach.",
    },
    "en": {
        "none": "Nothing new has come to my mind yet.",
        "list": "This is what I thought about between our talks (my guesses, not checked facts):",
        "stop": "All right, I will not think about this any more: {topic}.",
        "stop_any": "All right, I will not think about it any more.",
    },
}


def _say(language: Any, key: str, **values: Any) -> str:
    import chat_honesty_runtime

    return _TEXTS[chat_honesty_runtime.template_language(language)][key].format(**values)


def _run(project: str, sql: str, params: tuple = ()) -> List[Dict[str, Any]]:
    """One statement on the table of thoughts, which is made on first use."""

    def _do() -> List[Dict[str, Any]]:
        conn = dbi.db_conn(project)
        try:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS reflections("
                "id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER NOT NULL, user_id TEXT NOT NULL,"
                " topic TEXT NOT NULL DEFAULT '', thought TEXT NOT NULL DEFAULT '',"
                " offered INTEGER NOT NULL DEFAULT 0, closed INTEGER NOT NULL DEFAULT 0)")
            rows = [dict(row) for row in conn.execute(sql, params).fetchall()]
            conn.commit()
            return rows
        finally:
            conn.close()

    return dbi._db_write_retry(_do)


def _save(project: str, uid: str, ts: int, topic: str = "", thought: str = "", closed: bool = False) -> None:
    _run(project, "INSERT INTO reflections(ts, user_id, topic, thought, closed) VALUES(?,?,?,?,?)",
         (int(ts), uid, topic, thought, int(closed)))


def thoughts(project: str, user_id: str) -> List[Dict[str, Any]]:
    """The thoughts this person has not closed, the newest first."""
    return _run(project, "SELECT * FROM reflections WHERE user_id=? AND closed=0 AND thought<>''"
                         " ORDER BY id DESC", (_uid(user_id),))


def closed_topics(project: str, user_id: str) -> List[str]:
    """What this person asked not to think about."""
    return [row["topic"] for row in _run(
        project, "SELECT topic FROM reflections WHERE user_id=? AND closed=1 AND topic<>''"
                 " ORDER BY id DESC LIMIT 20", (_uid(user_id),))]


# ------------------------------------------------------------------ when and about what

def _talk(project: str, uid: str) -> List[Dict[str, Any]]:
    rows = _run(project, "SELECT ts, role, content FROM episodes WHERE user_id=?"
                         " AND role IN ('user','assistant') ORDER BY id DESC LIMIT ?", (uid, TALK_MESSAGES))
    return rows[::-1]


def _talk_to_think_about(project: str, uid: str, now: int) -> List[Dict[str, Any]]:
    """The talk that has just gone quiet and was not thought about yet, or nothing."""
    talk = _talk(project, uid)
    if not any(row["role"] == "user" for row in talk):
        return []
    last = int(talk[-1]["ts"])
    if not QUIET_SECONDS <= now - last <= TOO_OLD_SECONDS:
        return []
    midnight = int(_dt.datetime.combine(_dt.date.fromtimestamp(now), _dt.time()).timestamp())
    seen = _run(project, "SELECT MAX(ts) AS newest, SUM(ts>=?) AS today FROM reflections WHERE user_id=?",
                (midnight, uid))[0]
    # What Cepuk wrote by himself since then is no new talk.
    heard = max(int(row["ts"]) for row in talk if row["role"] == "user")
    if int(seen["newest"] or 0) > heard or int(seen["today"] or 0) >= MAX_PER_DAY:
        return []
    return talk


def _is_child(project: str, uid: str, now: int) -> bool:
    import family_runtime

    entry = family_runtime.members(project).get(uid)
    return family_runtime.person_kind(entry, _dt.date.fromtimestamp(now)) != "adult"


def _remembered(project: str, uid: str, talk: List[Dict[str, Any]]) -> str:
    import memory_recall_runtime

    query = " ".join(str(row["content"]) for row in talk if row["role"] == "user")[-600:]
    try:
        found = memory_recall_runtime.recall_deep(project, uid, query)
    except Exception:  # noqa: BLE001  without the memory it can still think about the talk
        log.warning("nothing could be recalled for a thought", exc_info=True)
        return ""
    digests = found.get("digests") if isinstance(found, dict) else None
    return "\n".join(f"- {str(d.get('summary') or '').strip()[:400]}" for d in (digests or [])[:3])


def _prompt(talk: List[Dict[str, Any]], remembered: str, before: List[str], closed: List[str],
            language: str) -> List[Dict[str, str]]:
    from context_runtime import ANSWER_LANGUAGE_NAMES

    system = (
        "You are Cepuk, the assistant of this home. Your talk with a person has been quiet for a while. "
        "Read it again calmly and ask yourself: did I miss something, was something left open, is there "
        "a clearly better idea, a risk or a connection to what I remember that would really help this "
        "person?\n"
        "Be strict. Small talk, a finished request, a weather or time question need nothing more. A thing "
        "you already said in the talk is not a thought. Never invent facts about the person, and never "
        "claim that you did, checked or looked up something: you only thought.\n"
        'Answer with one JSON object: {"topic": "...", "thought": "..."}. topic: two to five words. '
        "thought: one or two concrete sentences you would say to the person, in "
        f"{ANSWER_LANGUAGE_NAMES.get(language, 'English')}. "
        'If there is nothing worth coming back to, answer {"topic": "", "thought": ""}.'
    )
    parts = ["The talk:\n" + "\n".join(
        f"[{_dt.datetime.fromtimestamp(int(row['ts'])):%Y-%m-%d %H:%M}] "
        f"{'Person' if row['role'] == 'user' else 'You'}: {str(row['content']).strip()[:900]}" for row in talk)]
    if remembered:
        parts.append("From your memory of earlier talks:\n" + remembered)
    if before:
        parts.append("You already had these thoughts, do not repeat them:\n- " + "\n- ".join(before))
    if closed:
        parts.append("The person asked you NOT to think about:\n- " + "\n- ".join(closed))
    return [{"role": "system", "content": system}, {"role": "user", "content": "\n\n".join(parts)}]


# ------------------------------------------------------------------ thinking

def think_once(project: str, user_id: str, *, now: Optional[int] = None, ask=None) -> Optional[Dict[str, str]]:
    """Think about the last talk of this person if it is time to; the thought, or None."""
    now = int(now if now is not None else time.time())
    uid = _uid(user_id)
    talk = _talk_to_think_about(project, uid, now)
    if not talk or _is_child(project, uid, now):
        return None

    import chat_honesty_runtime
    import main_parsing_runtime
    import program_book_chat_runtime

    if ask is None:
        from infra.tool_runtime import ollama_chat as ask
    said = next(row["content"] for row in reversed(talk) if row["role"] == "user")
    language = chat_honesty_runtime.language_of(said)
    if program_book_chat_runtime.offer_after(talk, project, uid, language, ask):
        _save(project, uid, now)
        return None
    before = [row["thought"] for row in thoughts(project, uid)[:LISTED]]
    messages = _prompt(talk, _remembered(project, uid, talk), before, closed_topics(project, uid),
                       language)
    answer = main_parsing_runtime.parse_model_json(ask(messages, num_predict=300, temperature=0.3))
    answer = answer if isinstance(answer, dict) else {}
    thought = str(answer.get("thought") or "").strip()
    topic = str(answer.get("topic") or "").strip() if thought else ""
    _save(project, uid, now, topic, thought)
    return {"topic": topic, "thought": thought} if thought else None


def think_between_talks(project: str, *, now: Optional[int] = None, ask=None) -> Optional[Dict[str, str]]:
    """The step of the background scheduler: at most one talk of one person at a time."""
    import cepuk_settings_runtime
    import game_mode_runtime
    import memory_maintenance_trigger_runtime
    import speed_journal_runtime

    now = int(now if now is not None else time.time())
    if not cepuk_settings_runtime.get("think.between_talks", True) or game_mode_runtime.is_on():
        return None
    for user_id in memory_maintenance_trigger_runtime.maintenance_users(project):
        if not _talk_to_think_about(project, _uid(user_id), now) or _is_child(project, _uid(user_id), now):
            continue
        if not memory_maintenance_trigger_runtime.model_is_free():
            return None
        speed_journal_runtime.bind_speed_request(project, user_id, background=True)
        try:
            return think_once(project, user_id, now=now, ask=ask)
        finally:
            speed_journal_runtime.release_speed_request()
    return None


# ------------------------------------------------------------------ back in the talk

def reflection_context_block(project: str, user_id: str, *, now: Optional[int] = None) -> str:
    """The newest thought for the prompt of this person's next messages, a few times only."""
    now = int(now if now is not None else time.time())
    fresh = [row for row in thoughts(project, user_id)[:1]
             if row["offered"] < OFFER_TIMES and now - row["ts"] <= OFFER_SECONDS]
    if not fresh:
        return ""
    _run(project, "UPDATE reflections SET offered=offered+1 WHERE id=?", (fresh[0]["id"],))
    return (
        "After your last talk with this person you kept thinking about it on your own"
        f" ({fresh[0]['topic']}): {fresh[0]['thought']}\n"
        "This is your guess, not a fact. Answer the message first. If the thought fits this moment and "
        "you have not told it in this conversation yet, add it in one short sentence and say that it came "
        "to you afterwards; otherwise leave it out."
    )


def is_about(text: str, wanted: str) -> bool:
    """«дача» also means the thought about «дачный участок»: the endings do not count."""
    words = re.findall(r"\w+", text.casefold())
    stems = [word[:max(3, len(word) - 2)] for word in re.findall(r"\w{3,}", wanted.casefold())]
    return any(word.startswith(stem) for stem in stems for word in words)


def stop_thinking_about(project: str, user_id: str, topic: str) -> str:
    """Close what the person does not want thought about; the topic that was closed."""
    uid = _uid(user_id)
    open_now = thoughts(project, uid)
    wanted = topic.strip()
    known = [row for row in open_now if is_about(f"{row['topic']} {row['thought']}", wanted)] if wanted else open_now[:1]
    for row in known:
        _run(project, "UPDATE reflections SET closed=1 WHERE id=?", (row["id"],))
    if wanted or known:
        wanted = wanted or known[0]["topic"]
    else:
        # Nothing was thought yet: "do not think about this" means what is being talked about.
        wanted = next((str(row["content"]).strip()[:200] for row in reversed(_talk(project, uid))
                       if row["role"] == "user"), "")
    if wanted:
        _save(project, uid, int(time.time()), wanted, closed=True)
    return wanted if (topic.strip() or known) else ""


def handle_reflection_request(slots: Any, decision_text: str, project: str, user_id: str,
                              session_id: str, cpath: str, language: str) -> str:
    """What the person asked about the thinking: to stop it for a topic, or to tell of it."""
    slots = slots if isinstance(slots, dict) else {}
    if str(slots.get("intent") or "").strip().lower() == "stop":
        topic = stop_thinking_about(project, user_id, str(slots.get("topic") or ""))
        return _say(language, "stop", topic=topic) if topic else _say(language, "stop_any")
    rows = thoughts(project, user_id)[:LISTED]
    if not rows:
        return _say(language, "none")
    return "\n".join([_say(language, "list")] + [f"- {row['topic']}: {row['thought']}" for row in rows])
