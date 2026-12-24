#!/usr/bin/env python3
"""After an answer, picks out of the talk what is worth remembering and stores it, in the
background.
"""

import logging
import re
import threading
import time
from typing import Any, Dict, List, Optional

import infra.db as dbi
import main_parsing_runtime
import speed_journal_runtime
from foundation_runtime import _cpath
from infra import tool_runtime
from memory.commands import add_semantic_note


def ollama_chat(messages, **kw):
    """The model call, resolved at call time through the module that owns the transport.

    A test may replace this module's `ollama_chat` or `tool_runtime.ollama_chat` —
    whichever it replaces is what this pass really calls, so the background writeback
    can never be the one place that still reaches the live model server."""
    return tool_runtime.ollama_chat(messages, **kw)


def _measured_chat(messages, **kw):
    """One model call of the background pass, counted by the speed journal.

    The hooks sit here, at the call site: the journal lets the call start only while no
    human answer is forming, and measures it."""
    speed_journal_runtime.model_call_started()
    call_started = time.perf_counter()
    try:
        return ollama_chat(messages, **kw)
    finally:
        speed_journal_runtime.model_call_done(time.perf_counter() - call_started)


_LOGGER = logging.getLogger(__name__)

NOTES_EXTRACT_PROTOCOL = """
Extract semantic notes from the conversation. Output ONLY valid JSON.

Schema:
{
  "notes": [
    {
      "type": "fact" | "decision" | "howto" | "config",
      "title": "short",
      "content": "compact, concrete",
      "tags": ["tag1","tag2"]
    }
  ]
}

Rules:
- Worth keeping: who somebody is and what they are called, where they live, what they like or
  avoid, their work, plans and decisions, how something at home is done.
- Write title and content in the language of the User.
- A request is not a fact: when the User only asks for something to be done (write a file, add to
  a list, remind, delete, look up, explain), there is nothing to keep.
- If the User states nothing of that kind, output {"notes":[]}
- Facts come ONLY from what the User said. The Assistant text is context, never a source of facts.
- Do not record the current time or date.
- Keep content short: one complete sentence.
"""

def extract_semantic_notes(user_msg: str) -> List[Dict[str, Any]]:
    msgs = [
        {"role": "system", "content": NOTES_EXTRACT_PROTOCOL},
        # only the user's own words: given the assistant's answer, the model copied facts from it
        {"role": "user", "content": f"User:\n{user_msg}"},
    ]
    try:
        obj = main_parsing_runtime.parse_model_json(_measured_chat(msgs))
    except Exception:
        return []
    notes = (obj or {}).get("notes")
    if not isinstance(notes, list):
        return []

    clean: List[Dict[str, Any]] = []
    for n in notes:
        if not isinstance(n, dict):
            continue
        t = n.get("type")
        title = n.get("title")
        content = n.get("content")
        tags = n.get("tags", [])
        if t not in ("fact", "decision", "howto", "config"):
            continue
        if not isinstance(title, str) or not isinstance(content, str):
            continue
        if not isinstance(tags, list):
            tags = []
        tags = [str(x) for x in tags if str(x).strip()]
        title_s = title.strip()
        content_s = content.strip()
        if len(content_s) < 10 or is_time_snapshot(content_s):
            continue
        clean.append({"type": t, "title": title_s[:120], "content": content_s[:2000], "tags": tags[:12]})
    return clean

_TIME = re.compile(r"\b\d{1,2}:\d{2}\b")
_NOW = re.compile(r"(?i)\b(сейчас|текущее время|текущая дата|current time|today is)\b")
_DATE = re.compile(r"\b\d{1,2}[./]\d{1,2}([./]\d{2,4})?\b|\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2}\s+(январ|феврал|март|апрел|ма[яй]|июн|июл|август|сентябр|октябр|ноябр|декабр)\w*", re.I)


_QUESTION_WORD_FIRST = re.compile(
    r"^(что|чем|почему|зачем|как|кто|какой|какая|какие|где|куда|сколько|какое|какого"
    r"|what|why|how|who|when|where|wer|warum|was|wie|wann)\b", re.I)


def is_assertion_part(part: str) -> bool:
    """One sentence that states something the user asserted, not a question about it.

    A question marks the whole part, and a part that asks about what the agent itself
    said is a rhetorical question: the user stated nothing the fact extractor could take.
    """
    if "?" in part or len(re.findall(r"\w+", part)) < 3:
        return False
    if _QUESTION_WORD_FIRST.match(part.strip()):
        return False
    import weather_runtime  # the gate owns the rule about the agent's own answer
    return not weather_runtime.is_answer_complaint(part)


def has_assertion(text: str) -> bool:
    """True if at least one sentence of the user's message is an assertion, not a question.
    A command to the program («/exec id=3») states nothing about the person."""
    if (text or "").lstrip().startswith("/"):
        return False
    parts = [x.strip() for x in re.split(r"(?<=[.!?])\s+", (text or "").strip()) if x.strip()]
    return any(is_assertion_part(x) for x in parts)


def is_time_snapshot(content: str) -> bool:
    """'Сейчас 07:20…' style notes: a clock time, or 'now/current time' together with a date."""
    return bool(_TIME.search(content) or (_NOW.search(content) and _DATE.search(content)))


def _norm(text: str) -> str:
    return " ".join((text or "").split()).lower()


def _existing_contents(project: str, user_id: Optional[str], context_path: Optional[str]) -> set:
    conn = dbi.db_conn(project)
    try:
        rows = conn.execute("SELECT content FROM semantic_notes WHERE user_id=? AND context_path=?",
                            (user_id or "", _cpath(context_path))).fetchall()
    finally:
        conn.close()
    return {_norm(r[0]) for r in rows}


def semantic_writeback(project: str, user_id: Optional[str], context_path: Optional[str],
                       user_msg: str, assistant_msg: str,
                       *, respect_existing: bool = True) -> List[Dict[str, Any]]:
    """Turn one answered message into semantic notes and owner facts.

    respect_existing=True (the synchronous contract): notes already saved with the same
    wording are skipped, so repeated small talk cannot fill the notebook with duplicates.
    respect_existing=False (the remembered background pass): the person was answered and
    this pass was its own promised write — what the model extracted for THIS message is
    recorded, not silently dropped because an older message once produced the same words."""
    written: List[Dict[str, Any]] = []
    if not has_assertion(user_msg):
        return written  # questions only: nothing the user stated, do not even ask the model
    try:
        notes = extract_semantic_notes(user_msg)
        seen = _existing_contents(project, user_id, context_path) if respect_existing else set()
        for n in notes:
            if _norm(n["content"]) in seen:
                continue
            seen.add(_norm(n["content"]))
            nid = add_semantic_note(project, n["type"], n["title"], n["content"], n["tags"], user_id, context_path)
            written.append({"id": nid, **n, "context_path": _cpath(context_path)})
        
        # Update owner facts after writing notes
        try:
            import owner_facts_update_runtime as ofu
            ofu.update_owner_facts(project, user_id or "", user_msg)
        except Exception:  # noqa: BLE001  profile update must never break the writeback
            pass
    except Exception:
        pass
    return written


# The memory pass runs after the answer, not inside it: remembered passes wait in this
# FIFO queue and ONE background worker runs them and journals each as a `memory_write`
# row, the way the session summary is deferred (main_time_runtime).
_PENDING_JOBS: List[tuple] = []
# What a person asked to keep, still to be compared with the known facts.
_PENDING_FACTS: List[tuple] = []
# The owner's messages still to be read for a correction (correction_lesson_runtime); the
# same worker takes them when no memory pass is waiting.
_PENDING_WATCHES: List[tuple] = []
_JOB_LOCK = threading.Lock()
_JOB_EVENT = threading.Event()
_JOB_STOP = threading.Event()
_JOB_STARTED = False
_JOB_THREAD = None
# The window that lets a burst of defers settle before the worker takes the queue.
_JOB_SETTLE_SECONDS = 0.15
# How long stop() waits for a pass already in flight before giving up (a stuck worker must
# never hang a test session, but a pass mid-model-call must finish before the next test starts).
_JOB_STOP_DRAIN_SECONDS = 10.0


def defer_semantic_writeback(project: str, user_id: Optional[str], context_path: Optional[str],
                             user_msg: str, assistant_msg: str) -> None:
    """Remember the memory pass (semantic notes + owner facts) to run after the answer.

    FIFO: the passes run in the order the messages were answered, one at a time; the
    worker starts a model call only while no human answer is forming (speed journal)."""
    with _JOB_LOCK:
        _PENDING_JOBS.append((project, user_id, context_path, user_msg, assistant_msg))
    _JOB_EVENT.set()
    start_semantic_writeback_worker()


def defer_owner_facts(project: str, user_id: Optional[str], context_path: Optional[str], text: str) -> None:
    """Remember to compare one thing the person asked to keep with the facts known so far:
    the note itself is already written, but «my cat is now called Leo» makes an old fact stale."""
    with _JOB_LOCK:
        _PENDING_FACTS.append((project, user_id, context_path, text, ""))
    _JOB_EVENT.set()
    start_semantic_writeback_worker()


def defer_correction_watch(project: str, user_id: Optional[str], session_id: Optional[str],
                           message: str, previous_answer: str) -> None:
    """Remember to read this message of the owner for a correction of the previous answer."""
    with _JOB_LOCK:
        _PENDING_WATCHES.append((project, user_id, session_id, message, previous_answer))
    _JOB_EVENT.set()
    start_semantic_writeback_worker()


def pending_correction_watches() -> List[tuple]:
    with _JOB_LOCK:
        return list(_PENDING_WATCHES)


def pending_semantic_writebacks() -> List[tuple]:
    with _JOB_LOCK:
        return list(_PENDING_JOBS)


def clear_pending_semantic_writebacks() -> int:
    """Drop the remembered passes not run yet (used by tests, so the queue of one
    isolated database never leaks into the next one)."""
    with _JOB_LOCK:
        n = len(_PENDING_JOBS)
        _PENDING_JOBS.clear()
        _PENDING_FACTS.clear()
        _PENDING_WATCHES.clear()
    return n


def start_semantic_writeback_worker() -> None:
    """Start the background worker that runs the remembered memory passes, once."""
    global _JOB_STARTED, _JOB_THREAD
    with _JOB_LOCK:
        if _JOB_STARTED:
            return
        _JOB_STARTED = True
    _JOB_STOP.clear()
    # the memory_write rows need their flusher wherever this worker was started from
    speed_journal_runtime.start_speed_journal_worker()
    _JOB_THREAD = threading.Thread(
        target=_writeback_worker_loop, name="semantic-writeback-worker", daemon=True)
    _JOB_THREAD.start()


def stop_semantic_writeback_worker() -> None:
    """Stop the worker (used by tests so it does not drain the queue behind other tests).

    Waits (bounded) for a pass already in flight, so a model call started by this pass
    cannot still be running — or finish — once the caller moves on to the next thing."""
    global _JOB_STARTED, _JOB_THREAD
    _JOB_STOP.set()
    _JOB_EVENT.set()
    with _JOB_LOCK:
        _JOB_STARTED = False
    thread = _JOB_THREAD
    if thread is not None and thread is not threading.current_thread():
        thread.join(timeout=_JOB_STOP_DRAIN_SECONDS)
    _JOB_THREAD = None


def _take_next_job():
    """The next remembered work: (the function that does it, its arguments), or None."""
    with _JOB_LOCK:
        if _PENDING_JOBS:
            return _write_back, _PENDING_JOBS.pop(0)
        if _PENDING_FACTS:
            return _update_facts, _PENDING_FACTS.pop(0)
        if _PENDING_WATCHES:
            return _watch_correction, _PENDING_WATCHES.pop(0)
    return None


def _write_back(project, user_id, context_path, user_msg, assistant_msg) -> None:
    semantic_writeback(project, user_id, context_path, user_msg, assistant_msg,
                       respect_existing=False)


def _update_facts(project, user_id, context_path, text, _) -> None:
    import owner_facts_update_runtime

    owner_facts_update_runtime.update_owner_facts(project, user_id or "", text, add_new=False)


def _watch_correction(project, user_id, session_id, message, previous_answer) -> None:
    import correction_lesson_runtime

    correction_lesson_runtime.observe_owner_turn(
        project, user_id or "", message, session_id or "", previous_answer, ask=_measured_chat)


def _run_job(work, args) -> None:
    """One remembered pass: measured as an answer of its own, journaled as `memory_write`.

    A failing pass is logged and stays in the journal; it never reaches the person and
    never stops the worker."""
    project, user_id, _, user_msg, _ = args
    started = time.perf_counter()
    ctx = speed_journal_runtime.bind_speed_request(project, user_id or "", background=True)
    try:
        try:
            work(*args)
        except Exception:  # noqa: BLE001  one bad pass must not kill the memory worker
            _LOGGER.exception("background memory pass failed")
    finally:
        try:
            speed_journal_runtime.record_chat_answer(
                project, user_id or "", speed_journal_runtime.MEMORY_WRITE_PATH,
                time.perf_counter() - started,
                ctx["model_seconds"], ctx["model_calls"],
                ctx["model_queue_seconds"], ctx["model_queue_waited"],
                len(user_msg or ""))
        except Exception:  # noqa: BLE001  the journal is never the person's problem
            _LOGGER.exception("memory_write journal row failed")
            speed_journal_runtime.release_speed_request()


def _writeback_worker_loop() -> None:
    while not _JOB_STOP.is_set():
        _JOB_EVENT.wait()
        if _JOB_STOP.is_set():
            break
        # a burst of defers settles first; then the queue is taken in FIFO order, one at a time
        _JOB_STOP.wait(_JOB_SETTLE_SECONDS)
        if _JOB_STOP.is_set():
            break
        while True:
            job = _take_next_job()
            if job is None:
                break
            _run_job(*job)
        _JOB_EVENT.clear()
        with _JOB_LOCK:
            if _PENDING_JOBS or _PENDING_WATCHES:  # a pass deferred during the clear must not be lost
                _JOB_EVENT.set()
