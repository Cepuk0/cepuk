#!/usr/bin/env python3
"""Watches the missions of a connected lab in the background and brings their questions to the chat.

`cepuk_watch_runtime` owns the watch state: one project-wide lock, a run timestamp, the last
seen mission status snapshot, and the decision journal. A watch looks at the lab status, writes
only real changes, and never repeats the same happened event. Stuck things ask the mentor; a
question for the owner is answered from the owner's stored decision if memory has it, otherwise
the report owner asks the owner. An hour of an empty queue is reported once with the fixed frame.
The background worker is single copy and must not block the chat reply.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

try:  # POSIX: the real cross-process lock.
    import fcntl
except ImportError:  # Windows has no fcntl at all — the start must not crash.
    fcntl = None  # type: ignore[assignment]

try:  # Windows: the cross-process lock there is msvcrt.locking.
    import msvcrt
except ImportError:  # not Windows (and no fcntl): in-process-only lock below.
    msvcrt = None  # type: ignore[assignment]

import cepuk_mentor_runtime
import cepuk_report_runtime
import foundation_runtime
import lab_question_runtime
import memory_typed_runtime as typed
import mission_runtime
from infra.tool_runtime import ollama_chat
from main_parsing_runtime import parse_model_json

log = logging.getLogger("cepuk_watch_runtime")

WATCH_INTERVAL_SECONDS = 900
IDLE_AFTER_SECONDS = 3600
NUM_PREDICT = 140
STUCK_KINDS = ("failed", "plan_failed", "merge_failed", "needs_mentor")
WATCH_PAUSE_FILENAME = "watch.pause"
WATCH_PAUSE_MAX_SECONDS = 900
WATCH_STEP_LOCK_FILENAME = "watch.step.lock"

DECISION_PROTOCOL = (
    "You decide what to do with a lab question using only the stored owner decisions. "
    'Answer with ONE JSON object only: {"fact_id": number or null, "action": "answer" or "ask", '
    '"mission_id": string or null, "why": string}. If one stored fact answers the question, '
    "put its fact id in fact_id and action 'answer'. If no stored fact answers it, action 'ask' "
    "and fact_id null. The why field must say what was used, in plain words, without invented "
    "facts and without naming the forbidden constant word."
)

_WATCH_THREADS: Dict[str, threading.Thread] = {}
_WATCH_STOPS: Dict[str, threading.Event] = {}
_ACTIVE_LOCKS: Dict[str, Any] = {}


def _lock_file(handle: Any, block: bool) -> bool:
    """Take the OS lock on an open file handle; False when another holder has it.

    One lock for every platform so the watch stays one copy everywhere:
    `fcntl.flock` on POSIX, `msvcrt.locking` on Windows, and — when a Python has
    neither — the lock is in-process only (`_ACTIVE_LOCKS`), which still blocks a
    second copy in this process and must never crash the start.
    """
    if fcntl is not None:
        flags = fcntl.LOCK_EX if block else (fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            fcntl.flock(handle.fileno(), flags)
        except OSError:
            return False
        return True
    if msvcrt is not None:
        # msvcrt locks a byte range at the current position: one byte at offset 0.
        try:
            handle.seek(0)
        except OSError:
            return False
        mode = msvcrt.LK_LOCK if block else msvcrt.LK_NBLCK
        while True:
            try:
                msvcrt.locking(handle.fileno(), mode, 1)
                return True
            except OSError:
                if not block:
                    return False
                # LK_LOCK waits and retries, then raises: keep waiting like a blocking flock.
                try:
                    handle.seek(0)
                except OSError:
                    return False
    return True


def _unlock_file(handle: Any) -> None:
    """Release the OS lock taken by `_lock_file`; a lock we never had is not an error."""
    if fcntl is not None:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
    elif msvcrt is not None:
        try:
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        except OSError:
            pass


class _WatchLock:
    """One held lock handle. Closing it releases the process-side lock."""

    def __init__(self, project: str, handle: Any) -> None:
        self.project = project
        self.handle = handle
        self.closed = False

    def fileno(self) -> int:
        return self.handle.fileno()

    def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        _unlock_file(self.handle)
        try:
            self.handle.close()
        except Exception:  # noqa: BLE001
            pass
        if _ACTIVE_LOCKS.get(self.project) is self:
            _ACTIVE_LOCKS.pop(self.project, None)

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:  # noqa: BLE001
            pass

    def __bool__(self) -> bool:
        return True


def state_path(project: Optional[str]) -> Path:
    """The watch state file, owned by this runtime."""
    name = foundation_runtime._p(project)
    path = cepuk_mentor_runtime.mind_dir(name) / "state.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def last_status_path(project: Optional[str]) -> Path:
    """The last seen mission-status snapshot, as id -> status."""
    name = foundation_runtime._p(project)
    path = cepuk_mentor_runtime.mind_dir(name) / "last_status.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _read_json(path: Path) -> Dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError:
        return {}
    try:
        doc = json.loads(raw)
    except ValueError:
        return {}
    return doc if isinstance(doc, dict) else {}


def _write_json(path: Path, doc: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")


def watch_pause_path(mind: Any) -> Path:
    """The pause flag inside a mind dir: `watch.pause`."""
    return Path(mind) / WATCH_PAUSE_FILENAME


def set_watch_pause(mind: Any, seconds: Optional[float] = None,
                    now: Optional[float] = None) -> Path:
    """Pause the watch for at most WATCH_PAUSE_MAX_SECONDS: a forgotten pause self-expires."""
    span = WATCH_PAUSE_MAX_SECONDS if seconds is None else seconds
    span = min(span, WATCH_PAUSE_MAX_SECONDS)
    base = time.time() if now is None else now
    path = watch_pause_path(mind)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"until": base + span}), encoding="utf-8")
    return path


def watch_paused(mind: Any, now: Optional[float] = None) -> bool:
    """True only while the pause flag exists, parses as an object with a numeric until > now."""
    path = watch_pause_path(mind)
    if not path.is_file():
        return False
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if not isinstance(doc, dict):
        return False
    until = doc.get("until")
    if isinstance(until, bool) or not isinstance(until, (int, float)):
        return False
    base = time.time() if now is None else now
    return until > base


def clear_watch_pause(mind: Any) -> None:
    """Remove the pause flag; an absent flag is not an error."""
    watch_pause_path(mind).unlink(missing_ok=True)


def _fact_by_id(facts: List[Dict[str, Any]], fact_id: Any) -> Optional[Dict[str, Any]]:
    for fact in facts:
        if str(fact.get("id") or "") == str(fact_id or ""):
            return fact
    return None


def decide_from_memory(
    question: str,
    facts: List[Dict[str, Any]],
    model: Optional[str] = None,
) -> Dict[str, Any]:
    """Ask the model to choose a stored owner fact or admit that no stored fact answers it."""
    rows = [fact for fact in (facts or []) if isinstance(fact, dict)]
    fact_lines = "\n".join(
        f"{fact.get('id')}: {fact.get('text') or ''}"
        for fact in rows
    )
    messages = [
        {"role": "system", "content": DECISION_PROTOCOL},
        {"role": "user", "content": f"Question: {question}\nFACTS:\n{fact_lines}"},
    ]
    raw = ollama_chat(messages, model=model, num_predict=NUM_PREDICT)
    obj = parse_model_json(raw)
    return obj if isinstance(obj, dict) else {}


def acquire_watch_lock(project: Optional[str]) -> Any:
    """The one watch lock for this project; a second copy of the watch gets None."""
    name = foundation_runtime._p(project)
    if _ACTIVE_LOCKS.get(name) is not None:
        return None

    path = cepuk_mentor_runtime.mind_dir(name) / "watch.lock"
    try:
        handle = open(path, "a+", encoding="utf-8")
    except OSError:
        return None
    if not _lock_file(handle, block=False):
        handle.close()
        return None

    lock = _WatchLock(name, handle)
    _ACTIVE_LOCKS[name] = lock
    return lock


def _process_changed_event(project: str, event: Dict[str, Any]) -> None:
    kind = str(event.get("kind") or "").strip().lower()
    if kind in cepuk_report_runtime.HAPPENED_KINDS:
        cepuk_report_runtime.record_happened(project, event)

    mission_id = str(event.get("mission_id") or "")
    title = str(event.get("title") or "")
    why = str(event.get("why") or "")

    if kind == "needs_input":
        question = str(event.get("questions") or why or title or "")
        facts = typed.list_facts(
            project,
            subject="cepuk",
            predicate="owner_decision",
            user_id=foundation_runtime.OWNER_USER_ID,
            status="active",
        )
        decision = decide_from_memory(question, facts)
        fact_id = decision.get("fact_id")
        action = str(decision.get("action") or "").strip().lower()
        fact = _fact_by_id(facts, fact_id)

        if action == "answer" and fact:
            fact_text = str(fact.get("text") or "")
            mission_runtime.mission_answer(str(decision.get("mission_id") or mission_id), fact_text)
            cepuk_mentor_runtime.log_decision(
                project,
                what=f"answered {mission_id}",
                why=str(decision.get("why") or "the stored fact answers this question"),
                leans_on=f"fact {fact.get('id')}",
            )
        else:
            event_for_owner = {
                "kind": "question",
                "mission_id": mission_id,
                "title": title or question,
                "why": question,
            }
            cepuk_report_runtime.record_event(project, event_for_owner, now=time.time())
            cepuk_mentor_runtime.log_decision(
                project,
                what=f"asked the owner about {mission_id}",
                why=str(decision.get("why") or "no stored fact answers this question"),
                leans_on="no matching fact in memory",
            )
            lab_question_runtime.notify_owner(
                project,
                {"mission_id": mission_id, "mission": title or question, "question": question},
            )
        return

    if kind in STUCK_KINDS:
        cepuk_mentor_runtime.write_to_mentor(
            project,
            {
                "what": f"{kind}: {title}",
                "knows": why,
                "tried": "read the lab status change once",
                "ask": f"What should the watch do with this stuck mission? {title}",
            },
        )

    cepuk_mentor_runtime.log_decision(
        project,
        what=f"recorded {kind} {mission_id}",
        why=why or f"the mission status changed to {kind}",
        leans_on="mission status",
    )


def watch_step_lock_path(mind: Any) -> Path:
    """The step flag inside a mind dir: `watch.step.lock`, held only while one watch step runs."""
    return Path(mind) / WATCH_STEP_LOCK_FILENAME


def _run_plugin_watch_steps(project: str) -> None:
    """Call every watch step a plugin registered, once each, after the lab-status step.

    One step raising must not take the watch down and must not stop the steps after it,
    so each call stands on its own and the failure is only reported to the log.
    """
    import plugin_runtime

    now = time.time()
    for step_name, fn in plugin_runtime.watch_steps():
        try:
            fn(project, now)
        except Exception:  # noqa: BLE001 - one broken plugin step must not take the watch down
            log.exception("plugin watch step %s failed — the watch carries the others", step_name)


def watch_once(project: Optional[str], lock: Any = None) -> List[Dict[str, Any]]:
    """One observer step: `mind/watch.step.lock` is held for its duration only — busy inside,
    free after, the file stays on disk. A live pause writes nothing and creates no step lock.
    A pause that goes live between the first check and taking the step lock still stops the
    step: the pause is checked once more under the lock before anything is read or written.
    After the lab-status step, every watch step a plugin registered runs once (paused alike:
    none of them). The process-wide one-copy lock `watch.lock` is a separate, untouched
    concern."""
    name = foundation_runtime._p(project)
    mind = cepuk_mentor_runtime.mind_dir(name)
    if watch_paused(mind):
        return []
    handle = open(watch_step_lock_path(mind), "a+", encoding="utf-8")
    try:
        if not _lock_file(handle, block=True):
            return []
        try:
            if watch_paused(mind):
                return []
            result = _watch_step(name)
            _deliver_night_questions(name)
            _run_plugin_watch_steps(name)
            return result
        finally:
            _unlock_file(handle)
    finally:
        handle.close()


def _deliver_night_questions(name: str) -> None:
    """Hand over the lab questions that came up during the quiet hours and are still open."""
    try:
        seen = _read_json(last_status_path(name))
        lab_question_runtime.deliver_notifications(
            name, waiting={str(m) for m, kind in seen.items() if kind == "needs_input"})
    except Exception:
        logging.exception("the night questions of the lab were not delivered")


def _resolve_moved_on_alerts(name: str, previous: Dict[str, Any], current: Dict[str, Any]) -> List[str]:
    """Close the alerts of a mission that moved on: a stuck thing that is no longer stuck.

    A mission whose last seen status was an alert and which now stands under a kind that is not an
    alert — requeued, resumed, accepted, done — or which has left the queue altogether, is no
    longer news the owner has to act on. The report owns the closing; the watch only says that the
    lab status is what told it so.
    """
    alerts = cepuk_report_runtime.ALERT_KINDS
    closed: List[str] = []
    for mission_id in sorted(previous):
        if str(previous.get(mission_id) or "").strip().lower() not in alerts:
            continue
        kind = str(current.get(mission_id) or "").strip().lower()
        if kind in alerts:
            continue
        keys = cepuk_report_runtime.resolve_alerts(name, str(mission_id), "lab")
        if not keys:
            continue
        closed.extend(keys)
        cepuk_mentor_runtime.log_decision(
            name,
            what=f"resolved the alert of {mission_id}",
            why=f"the mission is {kind or 'no longer in the queue'}",
            leans_on="mission status",
        )
    return closed


def _watch_step(name: str) -> List[Dict[str, Any]]:
    """Read the lab status once and write only the events that really changed."""
    state = _read_json(state_path(name))
    status = mission_runtime.mission_status()
    if not status.get("ok"):
        state["last_run_ts"] = time.time()
        _write_json(state_path(name), state)
        return []

    missions = [row for row in (status.get("missions") or []) if isinstance(row, dict)]
    first_look = not last_status_path(name).exists()   # the very first look only learns the queue: no messages about old missions
    previous = _read_json(last_status_path(name))
    current = {}

    if first_look:
        # Everything that already lay in the report before this first look is not a message the
        # owner has to read: the first look reads it, and only what changes after it is shown.
        cepuk_report_runtime.mark_read(name, cepuk_report_runtime.stored_keys(name))

    changed: List[Dict[str, Any]] = []
    # Everything rolls out at once: while any accepted mission is not yet mentor-verified, the whole
    # queue holds the deploy word back, so a verified mission is not announced ready on its own.
    deploy_blocked = any(
        str(m.get("status") or "").strip().lower() == "done" and not m.get("verified_for_deploy")
        for m in missions
    )
    for row in missions:
        mission_id = str(row.get("id") or "")
        kind = str(row.get("status") or "").strip().lower()
        current[mission_id] = kind
        if previous.get(mission_id, "") != kind and (not first_look or kind == "needs_input"):   # a waiting question is answered even on the first look
            event = {
                "kind": kind,
                "mission_id": mission_id,
                "title": str(row.get("title") or ""),
                "why": str(row.get("why") or row.get("error") or ""),
                "questions": str(row.get("questions") or ""),
                "updatedAt": str(row.get("updatedAt") or row.get("createdAt") or ""),
                "verified_for_deploy": bool(row.get("verified_for_deploy")),
                "deploy_blocked": deploy_blocked,
            }
            changed.append(event)

    _write_json(last_status_path(name), current)
    _resolve_moved_on_alerts(name, previous, current)

    if missions:
        state["last_nonempty_ts"] = time.time()
        state["idle_announced"] = False
    else:
        last_nonempty = float(state.get("last_nonempty_ts") or 0.0)
        if not last_nonempty:
            state["last_nonempty_ts"] = time.time()
        elif time.time() - last_nonempty >= IDLE_AFTER_SECONDS and not state.get("idle_announced"):
            reason = "the queue was empty for more than an hour"
            event = {"kind": "idle", "mission_id": "", "title": "", "why": reason}
            cepuk_report_runtime.record_event(name, event, now=time.time())
            cepuk_mentor_runtime.log_decision(
                name,
                what="alerted the owner after an hour of empty missions",
                why=reason,
                leans_on="watch state last_nonempty_ts",
            )
            state["idle_announced"] = True

    for event in changed:
        _process_changed_event(name, event)

    state["last_run_ts"] = time.time()
    _write_json(state_path(name), state)
    return changed


def run_cycle(project: Optional[str], lock: Any = None) -> List[Dict[str, Any]]:
    """The guarded watch cycle: at most one real look per watch interval."""
    name = foundation_runtime._p(project)
    state = _read_json(state_path(name))
    last_run_ts = float(state.get("last_run_ts") or 0.0)
    if last_run_ts and time.time() - last_run_ts < WATCH_INTERVAL_SECONDS:
        return []

    if lock is None:
        lock = _ACTIVE_LOCKS.get(name) or acquire_watch_lock(name)
        if lock is None:
            return []

    return watch_once(name, lock=lock)


def _watch_worker(project: str, lock: Any, stop_event: threading.Event) -> None:
    try:
        watch_once(project, lock=lock)
        while not stop_event.is_set():
            # Sleep in an interruptible wait so stop_lab_watch ends this worker within a
            # second instead of waiting out the whole WATCH_INTERVAL_SECONDS.
            if stop_event.wait(WATCH_INTERVAL_SECONDS):
                return
            run_cycle(project, lock=lock)
    except Exception:  # noqa: BLE001
        return


def start_lab_watch(project: Optional[str] = None) -> Optional[threading.Thread]:
    """Start the single watch worker for this project, if this process can own it."""
    name = foundation_runtime._p(project)
    existing = _WATCH_THREADS.get(name)
    if existing is not None and existing.is_alive():
        return existing

    lock = _ACTIVE_LOCKS.get(name) or acquire_watch_lock(name)
    if lock is None:
        return None

    stop_event = threading.Event()
    thread = threading.Thread(
        target=lambda: _watch_worker(name, lock, stop_event),
        name=f"cepuk-watch {name[:12]}",
        daemon=True,
    )
    _WATCH_THREADS[name] = thread
    _WATCH_STOPS[name] = stop_event
    thread.start()
    return thread


def stop_lab_watch() -> None:
    """Silence and wait for every watch worker, then empty the registry.

    Safe when no watch was ever started (the registry is empty) and when a thread was created
    but never started or already finished: only a live thread is joined.
    """
    for ev in list(_WATCH_STOPS.values()):
        ev.set()
    for thread in list(_WATCH_THREADS.values()):
        if thread is not None and thread is not threading.current_thread() and thread.is_alive():
            thread.join(timeout=1.0)
    _WATCH_THREADS.clear()
    _WATCH_STOPS.clear()
