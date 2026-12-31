#!/usr/bin/env python3
"""Remembers how long every answer took and what the time was spent on, never the words themselves.

One line per chat answer: when the answer was answered, by which path, how long it
took, how much of that time was the model, how many model calls this answer made,
whether the first model call for this answer met another answer already in flight
and how long it waited for it, and the length of the message. The message text is
never stored, only its length. The rows live in the `speed_journal` table, the owner
of which is this module.

The path that answers a message never writes to the database: `record_chat_answer`
only queues the entry, and `flush_pending_speed_journal` — called off the reply by
the background worker — prunes rows older than KEEP_DAYS and writes the queue.

Contract order of the names this module owns:
  speed_journal_runtime, ensure_speed_journal_schema, bind_speed_request,
  release_speed_request, model_call_started, model_call_done, stt_call_done, record_chat_answer,
  pending_speed_journal_entries, flush_pending_speed_journal, speed_journal_rows,
  path_for_source, KEEP_DAYS, start_speed_journal_worker, stop_speed_journal_worker,
  wait_for_human_quiet.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any, Dict, List

import family_runtime
import infra.db as dbi

KEEP_DAYS = 14

# A record that has sat in the model queue longer than this is dead: its thread died or forgot
# to release, and it must never mute every later model answer until a restart. A real model
# answer is tens of seconds (even long chains, minutes), so a live neighbour never crosses it.
# Read from this module global at check time, so tests can lower it.
SPEED_QUEUE_STALE_SECONDS = 600
# A talk or a work on a screen goes on a moment after each answer. Begun in that gap, a pass of the memory was cut off by
# the next step and begun anew after it, while the model went on writing the lost answer: every step waited ten seconds (31.12.).
SILENCE_AFTER_ANSWER = 25.0

_LOGGER = logging.getLogger(__name__)

TABLE = "speed_journal"
COLUMNS = ("ts", "project", "person", "path", "total_seconds", "model_seconds",
           "model_calls", "model_queue_seconds", "model_queue_waited", "message_len",
           "stt_seconds", "stt_calls")

# The queue of answers that were already delivered; the worker writes it off the reply path.
_PENDING: List[Dict[str, Any]] = []
# The journal path of a remembered background writeback: it is not an answer anyone waits
# for, so the speed page counts it under `paths` but keeps it out of `slowest`.
MEMORY_WRITE_PATH = "memory_write"
_PENDING_LOCK = threading.Lock()
# Entries another thread has taken to the database right now; a second flush waits for
# them instead of returning while their rows are still in that thread's hands.
_PENDING_CLAIMED: set = set()
_FLUSH_COND = threading.Condition(_PENDING_LOCK)
_QUEUE_EVENT = threading.Event()
_WORKER_STOP = threading.Event()
_WORKER_STARTED = False
_WORKER_THREAD = None
# The window that lets a burst of answers settle into one flush; the order of the queue is kept.
_SETTLE_SECONDS = 0.15

# The answer being formed, per thread: `bind_speed_request` puts it, the model hooks fill it.
_ACTIVE: Dict[int, Dict[str, Any]] = {}
# How many model calls are in flight right now, across all answers.
_MODEL_IN_FLIGHT = 0
_MODEL_COUNT_LOCK = threading.Lock()
_MODEL_CALL_LOCK = threading.Lock()
# The answer whose model call runs on this very thread. It must not be looked up in `_ACTIVE`: a
# record that got too old is dropped there while its call still runs, and the lock stayed shut for good.
_CALLING = threading.local()

# Answers that have not finished yet are put in the model queue in the order they started.
# The first answer can call the model immediately; a later answer can call only after the
# answers before it have had their first model call (or completed without one).
_FIRST_CALL_ORDER = 0
_FIRST_CALL_LOCK = threading.Lock()
_FIRST_CALL_COND = threading.Condition(_FIRST_CALL_LOCK)
MOST_ASIDE = 8  # so often one memory pass makes room; then it finishes, or nothing would be remembered in a long talk
_LAST_ANSWER_AT = float("-inf")  # when the last answer to a person ended

_PATH_BY_SOURCE = {"shopping_list": "shopping", "chat_multi_request": "multi"}


def path_for_source(source: str) -> str:
    """The name of the gate that answered: the shopping list, the multi-request, otherwise the model."""
    return _PATH_BY_SOURCE.get(str(source or ""), "model")


def ensure_speed_journal_schema(project: str) -> None:
    def _do():
        conn = dbi.db_conn(project)
        try:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS speed_journal (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts INTEGER NOT NULL,
                    project TEXT NOT NULL,
                    person TEXT NOT NULL,
                    path TEXT NOT NULL,
                    total_seconds REAL NOT NULL,
                    model_seconds REAL NOT NULL,
                    model_calls INTEGER NOT NULL,
                    model_queue_seconds REAL NOT NULL,
                    model_queue_waited INTEGER NOT NULL,
                    message_len INTEGER NOT NULL
                )
                """
            )
            # A table of the old shape (pre stt columns) keeps its rows and gains the columns;
            # every old answer reads back as "no speech recognition in it".
            existing = {row[1] for row in conn.execute("PRAGMA table_info(speed_journal)").fetchall()}
            if "stt_seconds" not in existing:
                conn.execute("ALTER TABLE speed_journal ADD COLUMN stt_seconds REAL NOT NULL DEFAULT 0")
            if "stt_calls" not in existing:
                conn.execute("ALTER TABLE speed_journal ADD COLUMN stt_calls INTEGER NOT NULL DEFAULT 0")
            conn.commit()
        finally:
            conn.close()

    dbi._db_write_retry(_do)


def _purge_stale_locked(exclude_ident=None) -> None:
    """Drop `_ACTIVE` records older than `SPEED_QUEUE_STALE_SECONDS`. Caller holds `_FIRST_CALL_COND`.

    A record is dead when `time.perf_counter() - ctx["bound_at"]` exceeds the limit; the limit
    is read from this module's global at call time, so tests can lower it. The current waiter's
    own record (`exclude_ident`) is never dropped — its own deadline is handled by the wait loop.
    The order follows the same single rule as `_release_current_locked`: a dead record advances
    `_FIRST_CALL_ORDER` exactly once and only when it never started its first model call and is
    exactly next in line; once `_ACTIVE` empties, the order resets to 0; every waiter is woken.
    Each dead record logs exactly one WARNING naming its `queue_position`."""
    global _FIRST_CALL_ORDER
    now = time.perf_counter()
    limit = SPEED_QUEUE_STALE_SECONDS
    dead = [(tid, ctx) for tid, ctx in list(_ACTIVE.items())
            if tid != exclude_ident and (now - float(ctx.get("bound_at", now))) > limit]
    if not dead:
        return
    for tid, ctx in dead:
        _ACTIVE.pop(tid, None)
        pos = int(ctx.get("queue_position", 0))
        age = now - float(ctx.get("bound_at", now))
        _LOGGER.warning("dropping stale model-queue record: queue_position=%d age=%.1fs", pos, age)
        if not ctx.get("background") and not ctx.get("first_call_started") and pos == int(_FIRST_CALL_ORDER):
            _FIRST_CALL_ORDER += 1
    if not _ACTIVE:
        _FIRST_CALL_ORDER = 0
    _FIRST_CALL_COND.notify_all()


def bind_speed_request(project: str, user_id: str, *, background: bool = False) -> Dict[str, Any]:
    """Start measuring this answer on the current thread. Called at the top of chat_auto.

    `background` marks the remembered memory pass running after an answer: a person
    waiting for an answer always outranks it, so a background record takes no place in
    `_FIRST_CALL_ORDER` and never delays a later answer — it calls the model only when
    the human queue is quiet (`wait_for_human_quiet`)."""
    global _ACTIVE
    if _ACTIVE is None:
        # A busy-model simulation may replace the queue with None (`model_is_free` reads it as a
        # truth value); the live queue must survive that and keep counting answers.
        _ACTIVE = {}
    thread_id = threading.get_ident()
    with _FIRST_CALL_COND:
        _purge_stale_locked(thread_id)
        ctx = {
            "project": project,
            "user_id": user_id,
            "bound_at": time.perf_counter(),
            "model_calls": 0,
            "model_seconds": 0.0,
            "model_queue_seconds": 0.0,
            "model_queue_waited": 0,
            "stt_seconds": 0.0,
            "stt_calls": 0,
            "queue_position": sum(1 for c in _ACTIVE.values() if not c.get("background")),
            "first_call_started": False,
            "background": bool(background),
            "person_waits": threading.Event(),
            "stepped_aside": 0,
        }
        _ACTIVE[thread_id] = ctx
        if not background:
            for other in _ACTIVE.values():
                if other.get("background"):
                    other["person_waits"].set()
    return ctx


def person_waits():
    """The sign that a person asks something while the memory pass on this thread has the model; None for
    a call somebody waits for, and for one that has made room so often that it may finish now."""
    ctx = getattr(_CALLING, "ctx", None)
    return ctx["person_waits"] if ctx and ctx.get("background") and ctx["stepped_aside"] < MOST_ASIDE else None


def step_aside() -> None:
    """The memory pass leaves the model to the person and comes back when their answer is there."""
    global _MODEL_IN_FLIGHT
    ctx = _CALLING.ctx
    ctx["stepped_aside"] += 1
    with _MODEL_COUNT_LOCK:
        _MODEL_IN_FLIGHT -= 1
    _MODEL_CALL_LOCK.release()
    ctx["person_waits"].clear()
    wait_for_human_quiet()
    _MODEL_CALL_LOCK.acquire()
    with _MODEL_COUNT_LOCK:
        _MODEL_IN_FLIGHT += 1


def wait_for_human_quiet() -> bool:
    """True when no human answer is being formed and no model call is in flight, and the last
    answer is a while ago: the person reads it and then asks again. Without a graphics card that while is longer.

    The background memory pass asks here before its own model call: the person waiting
    for an answer always goes first, the background never talks over it. Bounded by
    `SPEED_QUEUE_STALE_SECONDS` (read at call time, so tests can lower it): a stale human
    record or a leaked in-flight counter can never block the memory pass forever; on the
    fuse this returns False and the caller proceeds. A processor gets six times as long: there a
    call in the middle of a long talk costs the person a minute."""
    import small_model_runtime

    silence = small_model_runtime.SILENCE_SECONDS if small_model_runtime.active() else SILENCE_AFTER_ANSWER
    deadline = time.perf_counter() + float(SPEED_QUEUE_STALE_SECONDS) * (6 if small_model_runtime.active() else 1)
    while True:
        with _FIRST_CALL_COND:
            now = time.perf_counter()
            limit = float(SPEED_QUEUE_STALE_SECONDS)
            forming = any(not c.get("background")
                          and (now - float(c.get("bound_at", now))) <= limit
                          for c in _ACTIVE.values()) or now - _LAST_ANSWER_AT < silence
        with _MODEL_COUNT_LOCK:
            in_flight = _MODEL_IN_FLIGHT
        if not forming and not in_flight:
            return True
        if time.perf_counter() >= deadline:
            return False
        time.sleep(0.05)


def model_call_started() -> None:
    """Begin one model call for the answer being formed on this thread.

    Model calls are taken in the order the answers started. The first answer can call the
    model immediately; a later answer is in the model queue until it actually gets its first
    model call. `model_queue_seconds` is measured from the moment this answer started until
    this first model call can actually begin.
    """
    global _MODEL_IN_FLIGHT, _FIRST_CALL_ORDER
    ctx = _ACTIVE.get(threading.get_ident())
    if ctx is None:
        return

    first_call = int(ctx["model_calls"]) == 0
    if first_call and not ctx.get("background"):
        thread_id = threading.get_ident()
        with _FIRST_CALL_COND:
            while int(ctx.get("queue_position", 0)) > int(_FIRST_CALL_ORDER):
                _purge_stale_locked(thread_id)
                if int(ctx.get("queue_position", 0)) <= int(_FIRST_CALL_ORDER):
                    break
                # The fuse: an answer that has itself waited past the limit stops blocking on
                # neighbours that look alive but never call the model, and calls it anyway.
                if (time.perf_counter() - float(ctx["bound_at"])) >= SPEED_QUEUE_STALE_SECONDS:
                    break
                _FIRST_CALL_COND.wait(SPEED_QUEUE_STALE_SECONDS)
            ctx["first_call_started"] = True
            _FIRST_CALL_ORDER += 1
            _FIRST_CALL_COND.notify_all()
    elif first_call:
        # A background memory pass never joins the human queue: it waits until the person
        # got the model, then takes its own turn.
        wait_for_human_quiet()

    _MODEL_CALL_LOCK.acquire()
    _CALLING.ctx = ctx

    with _MODEL_COUNT_LOCK:
        _MODEL_IN_FLIGHT += 1
        ctx["model_calls"] += 1

    if first_call and not ctx.get("background") and int(ctx.get("queue_position", 0)) > 0:
        ctx["model_queue_waited"] = 1
        ctx["model_queue_seconds"] = time.perf_counter() - ctx["bound_at"]


def model_call_done(seconds: float) -> None:
    """The model call for this answer ended after `seconds`; no-op for no bound answer."""
    global _MODEL_IN_FLIGHT
    ctx = getattr(_CALLING, "ctx", None)
    if ctx is None:
        return
    _CALLING.ctx = None
    with _MODEL_COUNT_LOCK:
        _MODEL_IN_FLIGHT -= 1
    ctx["model_seconds"] += float(seconds)
    _MODEL_CALL_LOCK.release()


def stt_call_done(seconds: float) -> None:
    """One speech-recognition call for the answer being formed on this thread ended after
    `seconds`; no-op for no bound answer.

    `attachments_runtime.read_attachment` calls this around `stt_runtime.transcribe`, so the
    journal shows how much of an answer's wall time the voice recognition ate. Recognition
    that runs outside any answer — the transcription at upload in /v1/upload, which no one
    waits an answer for — finds no bound record here and writes nothing, raises nothing."""
    ctx = _ACTIVE.get(threading.get_ident())
    if ctx is None:
        return
    ctx["stt_seconds"] += float(seconds)
    ctx["stt_calls"] += 1


def _release_current_locked() -> None:
    """Take this thread's answer out of the model queue and let the answers after it move up.

    Caller must hold `_FIRST_CALL_COND`. The order advances exactly once, and only for an
    answer that never started its first model call and is exactly next in line; once the
    queue empties, the order resets so a fresh burst starts from the front. Releasing an
    answer that already left the queue does nothing. This is the single release path shared
    by `record_chat_answer` and `release_speed_request`, so the order never moves twice."""
    global _FIRST_CALL_ORDER, _LAST_ANSWER_AT
    ctx = _ACTIVE.pop(threading.get_ident(), None)
    if ctx is None:
        return
    if not ctx.get("background"):
        _LAST_ANSWER_AT = time.perf_counter()
    if not ctx.get("background") and not ctx.get("first_call_started") and int(ctx.get("queue_position", 0)) == int(_FIRST_CALL_ORDER):
        _FIRST_CALL_ORDER += 1
    if not _ACTIVE:
        _FIRST_CALL_ORDER = 0
    _FIRST_CALL_COND.notify_all()


def release_speed_request() -> None:
    """Free the answer being formed on this thread from the model queue, on any outcome.

    `chat_auto` calls this in a finally, so an exception raised before the first model call
    can no longer leave the answer in `_ACTIVE` forever — that used to block `_FIRST_CALL_ORDER`
    from ever advancing or resetting and mute every later message until a restart. Idempotent:
    after `record_chat_answer` (or a previous release) has already removed the answer it does
    nothing, so the order advances at most once per answer."""
    global _ACTIVE
    if _ACTIVE is None:
        _ACTIVE = {}
    with _FIRST_CALL_COND:
        _release_current_locked()


def record_chat_answer(project: str, user_id: str, path: str, total_seconds: float,
                       model_seconds: float, model_calls: int, model_queue_seconds: float,
                       model_queue_waited: int, message_len: int, ts: float | None = None,
                       stt_seconds: float = 0.0, stt_calls: int = 0) -> Dict[str, Any]:
    """Queue one answer. The reply path never touches the database here.

    `stt_seconds`/`stt_calls` default to 0, so callers that never recognize voice
    (the background memory pass) keep working and are journaled as "no recognition"."""
    entry = {
        "ts": int(ts if ts is not None else time.time()),
        "project": str(project),
        "person": family_runtime.display_name(project, user_id),
        "path": str(path),
        "total_seconds": float(total_seconds),
        "model_seconds": float(model_seconds),
        "model_calls": int(model_calls),
        "model_queue_seconds": float(model_queue_seconds),
        "model_queue_waited": int(model_queue_waited),
        "message_len": int(message_len),
        "stt_seconds": float(stt_seconds),
        "stt_calls": int(stt_calls),
    }
    with _PENDING_LOCK:
        _PENDING.append(entry)
    _QUEUE_EVENT.set()

    # The same single release path as `release_speed_request`: removing this answer from
    # `_ACTIVE` and advancing the order happens in exactly one place.
    with _FIRST_CALL_COND:
        _release_current_locked()
    return entry


def pending_speed_journal_entries() -> List[Dict[str, Any]]:
    with _PENDING_LOCK:
        return list(_PENDING)


def _write_journal_batch(project: str, entries: List[Dict[str, Any]]) -> None:
    """One batch, one database: every answer's row belongs to its own project's journal."""

    def _do():
        ensure_speed_journal_schema(project)
        conn = dbi.db_conn(project)
        try:
            conn.execute("DELETE FROM speed_journal WHERE ts < ?", (int(time.time()) - KEEP_DAYS * 86400,))
            for entry in entries:
                conn.execute(
                    "INSERT INTO speed_journal (ts, project, person, path, total_seconds, model_seconds, model_calls, model_queue_seconds, model_queue_waited, message_len, stt_seconds, stt_calls) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    tuple(entry[col] for col in COLUMNS),
                )
            conn.commit()
        finally:
            conn.close()

    dbi._db_write_retry(_do)


def flush_pending_speed_journal() -> int:
    """Write the queued answers. Called off the reply path, by the worker.

    A flush is complete only once its rows are visible: entries another thread has just
    taken to the database are waited for instead of left behind, so a caller that reads
    the journal after a flush never sees a half-written queue. When the journal is
    written, the rows older than KEEP_DAYS are removed first, so a row written with an
    old time is visible until the next write prunes it."""
    while True:
        with _FLUSH_COND:
            entries = [e for e in _PENDING if id(e) not in _PENDING_CLAIMED]
            if not entries:
                if not _PENDING_CLAIMED:
                    return 0
                _FLUSH_COND.wait(2.0)
                continue
            for e in entries:
                _PENDING_CLAIMED.add(id(e))
        try:
            batches: Dict[str, List[Dict[str, Any]]] = {}
            for e in entries:
                batches.setdefault(str(e["project"]), []).append(e)
            for project, batch in batches.items():
                _write_journal_batch(project, batch)
        except Exception:
            with _PENDING_LOCK:
                for e in entries:
                    _PENDING_CLAIMED.discard(id(e))
                _FLUSH_COND.notify_all()
            raise
        ids = {id(e) for e in entries}
        with _PENDING_LOCK:
            _PENDING[:] = [e for e in _PENDING if id(e) not in ids]
            for e in entries:
                _PENDING_CLAIMED.discard(id(e))
            _FLUSH_COND.notify_all()
        return len(entries)


def speed_journal_rows(project: str, hours: int) -> List[Dict[str, Any]]:
    """The journal rows of the project inside the time window, oldest first."""
    ensure_speed_journal_schema(str(project))
    conn = dbi.db_conn(str(project))
    try:
        rows = conn.execute(
            "SELECT rowid, " + ", ".join(COLUMNS) + " FROM speed_journal WHERE ts >= ? ORDER BY ts, id",
            (int(time.time()) - int(hours) * 3600,),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def start_speed_journal_worker() -> None:
    """Start the background worker that writes the journal, once."""
    global _WORKER_STARTED, _WORKER_THREAD
    with _PENDING_LOCK:
        if _WORKER_STARTED:
            return
        _WORKER_STARTED = True
        _WORKER_THREAD = threading.Thread(
            target=_journal_worker_loop, name="speed-journal-worker", daemon=True)
    _WORKER_STOP.clear()
    _WORKER_THREAD.start()


def stop_speed_journal_worker() -> None:
    """Stop the worker and empty the queue, so a stopped journal leaves nothing behind.

    Only a thread that is actually running is joined: a worker created but never started, or
    one that has already finished, must not raise on `join`.
    """
    global _WORKER_STARTED, _WORKER_THREAD
    _WORKER_STOP.set()
    _QUEUE_EVENT.set()
    with _PENDING_LOCK:
        _WORKER_STARTED = False
    thread = _WORKER_THREAD
    if thread is not None and thread is not threading.current_thread() and thread.is_alive():
        thread.join(timeout=2.0)
    _WORKER_THREAD = None
    with _PENDING_LOCK:
        _PENDING.clear()
        _PENDING_CLAIMED.clear()
        _FLUSH_COND.notify_all()


def _journal_worker_loop() -> None:
    while not _WORKER_STOP.is_set():
        _QUEUE_EVENT.wait()
        if _WORKER_STOP.is_set():
            break
        # A burst of answers settles into one write; the order of the queue is kept.
        _WORKER_STOP.wait(_SETTLE_SECONDS)
        if _WORKER_STOP.is_set():
            break
        flush_pending_speed_journal()
        _QUEUE_EVENT.clear()
