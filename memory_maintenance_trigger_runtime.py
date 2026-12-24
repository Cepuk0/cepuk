"""Cares for the memory while nobody talks to Cepuk: digests, topics, vectors and the thinking
between talks.
"""

import logging
import os
import core_context
import time
import threading
from datetime import datetime
from typing import Dict

from infra.db import db_conn, get_working_yaml

# Per-pass bounds (owner: "с пределом времени на проход", catch-up in portions — spec
# §1.6 "ночью — крупнее"). Module attributes read at call time so they can be tuned/tested.
MAINT_MAX_DIGESTS_DAY = 10
MAINT_MAX_DIGESTS_NIGHT = 60
MAINT_MAX_SECONDS_DAY = 180.0
MAINT_MAX_SECONDS_NIGHT = 900.0


def memory_auto_enabled(project: str) -> bool:
    """Whether background maintenance runs for this project: `memory_maintenance.auto` in the
    project's working.yaml. No key -> True (on by default, the owner configures nothing).
    Environment variables never control this — the owner asked for the project config."""
    cfg = get_working_yaml(project).get("memory_maintenance")
    if isinstance(cfg, dict) and "auto" in cfg:
        return bool(cfg["auto"])
    return True


def model_is_free() -> bool:
    """False while a chat answer is being formed (`speed_journal_runtime._ACTIVE`) or a model
    call is in flight (`_MODEL_IN_FLIGHT`): maintenance must never take the model from a live
    answer. Read as module attributes at call time so tests can substitute them."""
    import speed_journal_runtime as sj
    if getattr(sj, "_ACTIVE", None):
        return False
    if getattr(sj, "_MODEL_IN_FLIGHT", 0) != 0:
        return False
    return True


def _is_daytime(now: int) -> bool:
    import datetime as _dt
    return 7 <= _dt.datetime.fromtimestamp(now).hour < 23


def pass_limits(now: int | None = None) -> dict:
    """How many digests one pass may create: small by day, bigger by night (catch-up)."""
    if now is None:
        now = int(time.time())
    return {"max_digests": MAINT_MAX_DIGESTS_DAY if _is_daytime(now) else MAINT_MAX_DIGESTS_NIGHT}


def pass_time_limit(now: int | None = None) -> float:
    """Wall-clock budget of one pass, seconds: 180 s by day, 900 s by night."""
    if now is None:
        now = int(time.time())
    return MAINT_MAX_SECONDS_DAY if _is_daytime(now) else MAINT_MAX_SECONDS_NIGHT


def get_policy(project: str, user_id: str):
    """
    Get maintenance policy for a project/user pair.
    
    Returns dict with keys:
    - idle_seconds: seconds of idleness to trigger maintenance (default 600)
    - messages_threshold: number of new messages to trigger maintenance (default 50)
    - reason: reason for the policy setting
    - updated_ts: timestamp when the policy was last set
    
    If no record exists, returns default values.
    """
    
    db = db_conn(project)
    cursor = db.execute(
        "SELECT idle_seconds, messages_threshold, reason, updated_ts FROM memory_maintenance_policy WHERE project=? AND user_id=?",
        (project, user_id)
    )
    row = cursor.fetchone()
    
    if not row:
        # Return default values with None reason
        return {
            'idle_seconds': 600,
            'messages_threshold': 50,
            'reason': None,
            'updated_ts': 0
        }
    else:
        return {
            'idle_seconds': row[0],
            'messages_threshold': row[1],
            'reason': row[2],
            'updated_ts': row[3]
        }


def record_maintenance_result(project: str, user_id: str, *, digests_created: int, topics_updated: int, duration_s: float, importance_demoted: int = 0, now: int | None = None) -> None:
    """
    Record the result of a maintenance run.
    
    Args:
        project: Project identifier
        user_id: User identifier
        digests_created: Number of digests created during maintenance
        topics_updated: Number of topics updated during maintenance  
        duration_s: Real duration of the maintenance run in seconds (never a placeholder)
        importance_demoted: Number of records whose importance was lowered in this run
        now: Timestamp for when this ran (defaults to current time)
    """
    if now is None:
        now = int(time.time())
    
    db = db_conn(project)
    db.execute(
        "INSERT INTO memory_maintenance_runs (project, user_id, digests_created, topics_updated, duration_s, importance_demoted, ts) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (project, user_id, digests_created, topics_updated, duration_s, importance_demoted, now)
    )
    db.commit()


# A pass that has not happened for longer than this while episodes still wait is shown
# to the owner as an honest stall on /mind, not as "everything is fine".
MAINT_STALE_SECONDS = 86400

# The wordings the owner sees; numbers always come from the database, never from here.
_MAINT_WORDS: Dict[str, Dict[str, str]] = {
    "ru": {
        "done": "Память обработана: {when}, пересказов {digests}, тем {topics}, "
                "в очереди {pending} реплик без пересказа",
        "stalled": "обработка памяти стоит с {since}",
        "never": "пересказов ещё не было, в очереди {pending} реплик без пересказа",
    },
    "de": {
        "done": "Gedächtnis verarbeitet: {when}, {digests} Zusammenfassungen, {topics} Themen, "
                "{pending} Zeilen warten auf eine Zusammenfassung",
        "stalled": "Gedächtnisverarbeitung steht seit {since}",
        "never": "noch keine Zusammenfassungen, {pending} Zeilen warten",
    },
    "en": {
        "done": "Memory processed: {when}, digests {digests}, topics {topics}, "
                "{pending} lines waiting for a digest",
        "stalled": "memory processing stalled since {since}",
        "never": "no digests yet, {pending} lines waiting for a digest",
    },
}


def _maint_stamp(ts: int) -> str:
    return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M")


def maintenance_users(project: str) -> list:
    """The people whose episodes this project holds — one maintenance line per one of
    them on /mind, so the owner sees every person's background memory state."""
    db = db_conn(project)
    try:
        return [row[0] for row in db.execute(
            "SELECT DISTINCT user_id FROM episodes "
            "WHERE user_id IS NOT NULL AND user_id <> '' ORDER BY user_id")]
    finally:
        db.close()


def maintenance_status(project: str, user_id: str, *, now: int | None = None) -> dict:
    """What the owner must see about this person's background memory:

    - last_run_ts: newest ts in memory_maintenance_runs for the pair, else
      memory_maintenance_state.last_run_ts, else 0 (never processed);
    - digests_created / topics_updated: from the freshest runs row, 0 when there is none;
    - pending: this person's episodes not covered by ANY memory_digests range of this
      project/user — exactly the exclusion rule build_digests applies, so pending is the
      backlog the next honest pass would take;
    - stale_since: 0 while the pass is fresh or nothing waits; once it has been standing
      for longer than MAINT_STALE_SECONDS with pending episodes — the moment it stopped:
      the last run, or the oldest uncovered episode when a runs row never existed.
    """
    if now is None:
        now = int(time.time())
    from foundation_runtime import _uid
    db = db_conn(project)
    try:
        freshest = db.execute(
            "SELECT ts, digests_created, topics_updated FROM memory_maintenance_runs "
            "WHERE project=? AND user_id=? ORDER BY ts DESC, id DESC LIMIT 1",
            (project, user_id)).fetchone()
        newest = db.execute(
            "SELECT MAX(ts) FROM memory_maintenance_runs WHERE project=? AND user_id=?",
            (project, user_id)).fetchone()
        last_run_ts = int(newest[0]) if newest and newest[0] is not None else 0
        if not last_run_ts:
            state = db.execute(
                "SELECT last_run_ts FROM memory_maintenance_state WHERE project=? AND user_id=?",
                (project, user_id)).fetchone()
            last_run_ts = int(state[0] or 0) if state else 0
        digests_created = int(freshest[1]) if freshest else 0
        topics_updated = int(freshest[2]) if freshest else 0

        # Same rule as the exclusion in build_digests: an episode waits until some digest
        # of this project/user covers its id with its episode_id_first..episode_id_last.
        uid = _uid(user_id)
        uncovered = (
            "FROM episodes e WHERE e.user_id=? AND NOT EXISTS ("
            "SELECT 1 FROM memory_digests md WHERE md.project=? AND md.user_id=?"
            " AND e.id BETWEEN md.episode_id_first AND md.episode_id_last)")
        pending = int(db.execute("SELECT COUNT(*) " + uncovered, (uid, project, uid)).fetchone()[0])

        stale_since = 0
        if last_run_ts and pending > 0 and now - last_run_ts > MAINT_STALE_SECONDS:
            if freshest is not None:
                stale_since = last_run_ts
            else:
                oldest = db.execute("SELECT MIN(e.ts) " + uncovered,
                                    (uid, project, uid)).fetchone()[0]
                stale_since = int(oldest or 0)
        return {"last_run_ts": last_run_ts, "digests_created": digests_created,
                "topics_updated": topics_updated, "pending": pending,
                "stale_since": stale_since}
    finally:
        db.close()


def maintenance_lines(project: str, *, now: int | None = None, language: str = "ru") -> list:
    """One honest line per person with episodes: when the memory was last processed, how
    many digests/topics that pass made, how many lines still wait — and, when processing
    stands still for over a day with episodes uncovered, the moment it stopped. Empty
    list when the project holds no episodes."""
    words = _MAINT_WORDS.get(language or "ru", _MAINT_WORDS["ru"])
    lines = []
    for user_id in maintenance_users(project):
        status = maintenance_status(project, user_id, now=now)
        if not status["last_run_ts"]:
            lines.append(words["never"].format(pending=status["pending"]))
            continue
        line = words["done"].format(when=_maint_stamp(status["last_run_ts"]),
                                    digests=status["digests_created"],
                                    topics=status["topics_updated"],
                                    pending=status["pending"])
        if status["stale_since"]:
            line += ", " + words["stalled"].format(since=_maint_stamp(status["stale_since"]))
        lines.append(line)
    return lines


def _maint_bounds():
    e = os.environ.get
    return (int(e("AGENT_CORE_MAINT_IDLE_MIN", "600")), int(e("AGENT_CORE_MAINT_IDLE_MAX", "21600")),
            int(e("AGENT_CORE_MAINT_MSG_MIN", "20")), int(e("AGENT_CORE_MAINT_MSG_MAX", "500")))


def adapt_policy(project: str, user_id: str, *, now: int | None = None) -> dict | None:
    """Adjust idle/messages thresholds from runs recorded AFTER the last policy change (see contract)."""
    now = int(now or time.time())
    pol = get_policy(project, user_id)
    idle, msg = pol["idle_seconds"], pol["messages_threshold"]
    imin, imax, mmin, mmax = _maint_bounds()
    db = db_conn(project)
    try:
        runs = [r[0] for r in db.execute(
            "SELECT digests_created FROM memory_maintenance_runs WHERE project=? AND user_id=? AND ts>? "
            "ORDER BY ts DESC, id DESC", (project, user_id, pol["updated_ts"] or -1))]
        if len(runs) >= 3 and all(d == 0 for d in runs[:3]):
            new_idle, new_msg, reason = idle * 2, int(msg * 1.5), "мало работы"
        elif runs and runs[0] >= 5:
            new_idle, new_msg, reason = idle // 2, int(msg / 1.5), "копится работа"
        else:
            return None
        new_idle = max(imin, min(imax, new_idle))
        new_msg = max(mmin, min(mmax, new_msg))
        if (new_idle, new_msg) == (idle, msg):
            return None
        db.execute("INSERT OR REPLACE INTO memory_maintenance_policy "
                   "(project, user_id, idle_seconds, messages_threshold, reason, updated_ts) VALUES (?,?,?,?,?,?)",
                   (project, user_id, new_idle, new_msg, reason, now))
        db.execute("INSERT INTO memory_maintenance_policy_log "
                   "(project, user_id, ts, old_idle, new_idle, old_messages, new_messages, reason) VALUES (?,?,?,?,?,?,?,?)",
                   (project, user_id, now, idle, new_idle, msg, new_msg, reason))
        db.commit()
    finally:
        db.close()
    return {"idle_seconds": new_idle, "messages_threshold": new_msg, "reason": reason, "updated_ts": now}


def maintenance_due(project: str, user_id: str, *, now: int | None = None) -> str | None:
    """
    Check if maintenance is due for a project/user pair.
    
    Returns reason why it's due, or None if not due.
    """
    if now is None:
        now = int(time.time())
    
    # Get the policy for this project/user
    policy = get_policy(project, user_id)
    idle_seconds = policy['idle_seconds']
    messages_threshold = policy['messages_threshold']
    
    # Check how many new episodes there are since the last run
    db = db_conn(project)
    cursor = db.execute(
        "SELECT last_run_ts, last_episode_id FROM memory_maintenance_state WHERE project=? AND user_id=?",
        (project, user_id)
    )
    row = cursor.fetchone()
    if not row:
        # First run - no state yet
        last_episode_id = 0
    else:
        # Handle case where query returned values
        last_episode_id = row[1] if len(row) > 1 else 0
    
    cursor = db.execute(
        "SELECT COUNT(*) FROM episodes WHERE user_id=? AND id > ?",
        (user_id, last_episode_id)
    )
    count_result = cursor.fetchone()
    if count_result is None:
        count = 0
    else:
        count = count_result[0]
    
    # If more than messages_threshold messages since the last run, it's due for maintenance
    if count >= messages_threshold:
        return "messages"
    
    # Check for idleness - if no messages in the past idle_seconds seconds
    # We need to make sure there are new messages since the last run before checking idleness
    if count > 0:
        cursor = db.execute(
            "SELECT ts FROM episodes WHERE user_id=? ORDER BY ts DESC LIMIT 1",
            (user_id,)
        )
        last_ts_result = cursor.fetchone()
        # If time difference exceeds idle_seconds, it's due for idle maintenance
        if last_ts_result and now - last_ts_result[0] >= idle_seconds:
            return "idle"
    
    # Nightly maintenance check  
    import datetime as _dt
    local_now = _dt.datetime.fromtimestamp(now)
    current_hour = local_now.hour
    if 3 <= current_hour < 5:
        cursor = db.execute(
            "SELECT last_run_ts FROM memory_maintenance_state WHERE project=? AND user_id=?",
            (project, user_id)
        )
        last_run_ts_result = cursor.fetchone()
        # Need to check when we last had maintenance today, and if it was not today
        if not last_run_ts_result or not last_run_ts_result[0] or \
                _dt.datetime.fromtimestamp(last_run_ts_result[0]).date() != local_now.date():
            return "nightly"
    
    return None


# Locks for ensuring only one maintenance run at a time per project/user pair
_maintenance_locks: Dict[str, threading.Lock] = {}


def _honest_pass_report(result, wall_s: float):
    """(digests_created, topics_updated, duration_s, importance_demoted) from a run result.
    duration_s is honest: the real duration the run measured, else the wall time we timed
    around the run call — never a placeholder."""
    if not isinstance(result, dict):
        return 0, 0, wall_s, 0
    duration_s = wall_s
    try:
        given = float(result.get('duration_s') or 0.0)
        if given > 0.0:
            duration_s = given
    except (TypeError, ValueError):
        pass
    try:
        demoted = int(result.get('importance_demoted') or 0)
    except (TypeError, ValueError):
        demoted = 0
    try:
        digests = int(result.get('digests_created') or 0)
    except (TypeError, ValueError):
        digests = 0
    try:
        topics = int(result.get('topics_updated') or 0)
    except (TypeError, ValueError):
        topics = 0
    return digests, topics, duration_s, demoted

def _get_maintenance_lock(project: str, user_id: str) -> threading.Lock:
    """Get or create a lock for a specific project/user pair."""
    key = f"{project}:{user_id}"
    if key not in _maintenance_locks:
        _maintenance_locks[key] = threading.Lock()
    return _maintenance_locks[key]


def _update_maintenance_state(project: str, user_id: str, now: int) -> None:
    """Record that this pair's pass completed: last_run_ts=now, last_episode_id=MAX(id).

    This is the critical "do not run again every tick" write, so it runs even when the
    journal (memory_maintenance_runs) failed to record — a lost journal line must not
    re-trigger a full pass 60 s later while /mind still sees nothing.
    """
    db = db_conn(project)
    try:
        row = db.execute("SELECT MAX(id) FROM episodes WHERE user_id=?", (user_id,)).fetchone()
        max_episode_id = int(row[0]) if row and row[0] is not None else 0
        db.execute(
            "INSERT OR REPLACE INTO memory_maintenance_state "
            "(project, user_id, last_run_ts, last_episode_id) VALUES (?, ?, ?, ?)",
            (project, user_id, now, max_episode_id))
        db.commit()
    finally:
        db.close()


def maybe_run_maintenance(project: str, user_id: str, *, now: int | None = None, run=None, background: bool = False) -> str | None:
    """
    Run maintenance if it is due.
    
    Returns reason why it was run, or None if not due.
    
    If maintenance_due returned reason and run is provided:
    - Call run(project, user_id) 
    - Update state last_run_ts=now, last_episode_id=max episode id for user
    - Return the reason
    - One run per (project, user_id) allowed at a time
    - Exceptions in run are caught and not propagated out
    
    If background=True:
    - Check if maintenance is due and acquire lock in calling thread
    - Run actual maintenance (run + update state + write result + adapt_policy) in background thread
    - Return reason immediately, without waiting for completion 
    """
    if now is None:
        now = int(time.time())
    
    # Check if maintenance is due
    reason = maintenance_due(project, user_id, now=now)
    if reason is None:
        return None
    
    # Yield to the live conversation: while a chat answer or a model call is in flight,
    # skip this tick entirely (no run, no run row, no state change) — the same pass will
    # happen on a later tick, when the model is free.
    if not model_is_free():
        return None
    
    # If we have a custom run function provided, use it
    if run is None:
        # Use default run_once from ops/memory_maintenance, bounded per pass: at most
        # pass_limits() digests and pass_time_limit() seconds — catch-up in portions.
        def run(project, user_id):
            import ops.memory_maintenance as _omm
            return _omm.run_once(
                project, user_id,
                max_digests=pass_limits(now)["max_digests"],
                max_seconds=pass_time_limit(now),
            )
    
    # Get lock for this project/user pair to prevent concurrent runs
    lock = _get_maintenance_lock(project, user_id)
    if not lock.acquire(blocking=False):
        # Another run is already in progress, return None immediately 
        return None
    
    # If background=True, schedule the actual work to happen in a background thread
    if background:
        def _run_background():
            try:
                # The pass itself: if run() raises, the pass was never done — no journal,
                # no state, so a later tick may honestly retry.
                t0 = time.perf_counter()
                try:
                    result = run(project, user_id)
                except Exception:
                    logging.exception(f"Error running maintenance for {project}/{user_id}: {reason}")
                    return
                wall_s = time.perf_counter() - t0

                # Honest numbers from the run result (duration: what run measured, else wall)
                digests_created, topics_updated, duration_s, importance_demoted = _honest_pass_report(result, wall_s)

                # Journaling and policy adaptation must never lose the pass: a failure here
                # is only logged, the state below still updates.
                try:
                    record_maintenance_result(project, user_id, digests_created=digests_created, topics_updated=topics_updated, duration_s=duration_s, importance_demoted=importance_demoted, now=now)
                except Exception:
                    logging.exception(f"Failed to record maintenance result for {project}/{user_id}: {reason}")

                try:
                    adapt_policy(project, user_id, now=now)
                except Exception:
                    logging.exception(f"Failed to adapt maintenance policy for {project}/{user_id}: {reason}")

                # Update state after the run (this is our critical section).
                _update_maintenance_state(project, user_id, now)
            finally:
                # Always release lock even when there's an exception
                lock.release()
        
        # Start background thread and return immediately
        thread = threading.Thread(target=_run_background)
        thread.daemon = True
        thread.start()
        
        return reason
    
    # Normal (synchronous) execution path 
    try:
        # The pass itself: if run() raises, the pass was never done — no journal, no state,
        # so a later tick may honestly retry.
        t0 = time.perf_counter()
        try:
            result = run(project, user_id)
        except Exception:
            logging.exception(f"Error running maintenance for {project}/{user_id}: {reason}")
            return reason
        wall_s = time.perf_counter() - t0

        # Honest numbers from the run result (duration: what run measured, else wall)
        digests_created, topics_updated, duration_s, importance_demoted = _honest_pass_report(result, wall_s)

        # Journaling and policy adaptation must never lose the pass: a failure here is only
        # logged, the state below still updates so the next tick does not re-run every 60 s.
        try:
            record_maintenance_result(project, user_id, digests_created=digests_created, topics_updated=topics_updated, duration_s=duration_s, importance_demoted=importance_demoted, now=now)
        except Exception:
            logging.exception(f"Failed to record maintenance result for {project}/{user_id}: {reason}")

        try:
            adapt_policy(project, user_id, now=now)
        except Exception:
            logging.exception(f"Failed to adapt maintenance policy for {project}/{user_id}: {reason}")

        # Update state after the run (this is our critical section).
        _update_maintenance_state(project, user_id, now)

        return reason
    finally:
        # Always release lock
        lock.release()


def maintenance_tick(*, now: int | None = None, run=None) -> list[tuple[str, str, str]]:
    """
    Iterate through all projects and users with episodes, 
    call maybe_run_maintenance for each pair.
    
    Returns list of (project, user_id, reason) tuples where maintenance was triggered.
    """
    if now is None:
        import time
        now = int(time.time())
    
    results = []
    
    # Get all projects from the root directory  
    project_dirs = [d for d in os.listdir(core_context.PROJECTS_ROOT) 
                    if os.path.isdir(os.path.join(core_context.PROJECTS_ROOT, d))]
    
    # For each project directory, find users with episodes and run maybe_run_maintenance  
    for project in project_dirs:
        try:
            # Check that project has memory.sqlite
            project_path = os.path.join(core_context.PROJECTS_ROOT, project)
            if not os.path.exists(os.path.join(project_path, 'memory.sqlite')):
                continue
            
            # Get database connection for this project
            db = db_conn(project)
            
            # Find all users with episodes 
            try:
                cursor = db.execute("SELECT DISTINCT user_id FROM episodes")
                users = cursor.fetchall()
            except Exception:
                # If episodes table doesn't exist or can't be accessed, skip 
                continue
            
            # For each user in the project, check if maintenance is due and run it
            for row in users:
                user_id = row[0]
                reason = maybe_run_maintenance(project, user_id, now=now, run=run)
                if reason:
                    results.append((project, user_id, reason))
                    
        except Exception as e:
            # Log the error but continue with other projects
            logging.exception(f"Error processing project {project}: {e}")

    # The night memory exam on a COPY of the default project's db. It must never
    # take the tick down with it: an exam error changes nothing about the maintenance.
    # It asks about the owner's own conversations, so only the owner's home has it.
    try:
        import cepuk_mentor_runtime
        if cepuk_mentor_runtime.night_exam_here():
            import ops.memory_exam as memory_exam
            from foundation_runtime import DEFAULT_PROJECT
            memory_exam.maybe_run_exam(DEFAULT_PROJECT, now=now)
    except Exception as e:
        logging.exception(f"Memory exam failed: {e}")

    # The nightly self-check. When it runs is decided in maybe_run_self_check; an error in it
    # neither stops this tick nor undoes the maintenance done before.
    try:
        import self_check_runtime
        from foundation_runtime import DEFAULT_PROJECT
        self_check_runtime.maybe_run_self_check(DEFAULT_PROJECT, now=now)
    except Exception as e:
        logging.exception(f"Self-check failed: {e}")

    # The nightly review of the day. Same scheduler, same
    # rule: the night / once-a-day / model-free / not-during-conversation gates live in
    # maybe_run_review, and an error here never takes the tick down.
    try:
        import nightly_review_runtime
        from foundation_runtime import DEFAULT_PROJECT
        nightly_review_runtime.maybe_run_review(DEFAULT_PROJECT, now=now)
    except Exception as e:
        logging.exception(f"Nightly review failed: {e}")

    # A talk that has gone quiet is thought over once more; the gates live in the module.
    try:
        import reflection_runtime
        from foundation_runtime import DEFAULT_PROJECT
        reflection_runtime.think_between_talks(DEFAULT_PROJECT, now=now)
    except Exception as e:
        logging.exception(f"Thinking between talks failed: {e}")

    # The hourly exchange of cards with the homes of friends. How often it runs and whether it may
    # (the owner's yes, the settings, an intact build) is decided in run_mesh_exchange; an error in
    # it neither stops this tick nor undoes the maintenance done before.
    try:
        import mesh_exchange_runtime
        from foundation_runtime import DEFAULT_PROJECT
        mesh_exchange_runtime.run_mesh_exchange(DEFAULT_PROJECT, now=now)
    except Exception as e:
        logging.exception(f"Mesh exchange failed: {e}")

    return results


_scheduler_state_lock = threading.Lock()
_scheduler_thread: "threading.Thread | None" = None
_scheduler_stop = threading.Event()


def start_maintenance_scheduler(*, tick=None, interval=None, enabled: bool | None = None) -> threading.Thread | None:
    """
    Start the background maintenance scheduler daemon thread.
    
    enabled=True starts the thread right away (from the project config, via
    memory_auto_enabled); enabled=False never starts it; enabled=None keeps the legacy
    behaviour: start only when AGENT_CORE_MAINTENANCE_AUTO=1.
    
    The thread calls maintenance_tick() every AGENT_CORE_MAINTENANCE_TICK seconds
    (default 60). Errors in the tick don't kill the thread or the server. Starting is
    idempotent: a second call returns the already-running thread instead of a second one.
    
    Returns the started thread, the already-running one, or None when not started.
    """
    global _scheduler_thread
    
    if enabled is None:
        # Legacy path: environment variable alone (existing tests rely on it).
        if os.environ.get('AGENT_CORE_MAINTENANCE_AUTO') != '1':
            return None
    elif not enabled:
        return None
    
    with _scheduler_state_lock:
        if _scheduler_thread is not None and _scheduler_thread.is_alive():
            return _scheduler_thread
        
        # Set default interval if not provided
        if interval is None:
            interval = int(os.environ.get('AGENT_CORE_MAINTENANCE_TICK', 60))
        interval = float(interval)
        
        # Use default tick function if not provided
        if tick is None:
            def tick():
                maintenance_tick(now=None, run=None)
        
        # Re-arm the stop event for a fresh run after any earlier stop_maintenance_scheduler.
        _scheduler_stop.clear()
        
        # Daemon thread to run maintenance periodically; it sleeps before the first tick so
        # starting the scheduler (e.g. at service import) never competes with service startup.
        # The sleep is broken into <=0.5 s chunks that each check the stop event, so the loop
        # is interruptible within a second even for a huge interval, while a tick still fires
        # only once per full `interval`.
        def _scheduler_thread_fn():
            while not _scheduler_stop.is_set():
                slept = 0.0
                while slept < interval and not _scheduler_stop.is_set():
                    chunk = min(0.5, interval - slept)
                    if _scheduler_stop.wait(chunk):
                        break
                    slept += chunk
                if _scheduler_stop.is_set():
                    break
                try:
                    tick()
                except Exception:
                    # Log the error but don't stop the thread
                    logging.exception("Error in maintenance scheduler")
        
        thread = threading.Thread(
            target=_scheduler_thread_fn, name="memory-maintenance-scheduler", daemon=True)
        thread.start()
        _scheduler_thread = thread
        return thread


def stop_maintenance_scheduler() -> None:
    """Stop the scheduler thread and wait for it to finish.

    Safe when the scheduler was never started, was started but never ran, or already finished:
    only a live thread is joined. The tick stops being called from the moment the event is set.
    """
    global _scheduler_thread
    _scheduler_stop.set()
    with _scheduler_state_lock:
        thread = _scheduler_thread
        _scheduler_thread = None
    if thread is not None and thread is not threading.current_thread() and thread.is_alive():
        thread.join(timeout=1.0)
