import os as _os
import sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))
# ops/memory_maintenance.py

import time
from typing import Optional, Callable
import argparse

from memory_digest_runtime import build_digests, demote_unused
from memory_topics_runtime import rebuild_topics


def run_once(project: str, user_id: str, *,
             summarize=None, summarize_topic=None,
             min_age_seconds: int = 3600,
             max_digests: Optional[int] = None,
             max_seconds: Optional[float] = None,
             model_is_free: Optional[Callable[[], bool]] = None) -> dict:
    """
    One pass of memory maintenance:
    build_digests -> rebuild_topics -> demote unused records -> report.
    
    Returns a dict with at least:
    - digests_created (int): how many digests were created in this pass
    - topics_updated (int): how many topics were created/updated
    - importance_demoted (int): records lowered in importance this pass
    - duration_s (float): real wall-clock duration of this pass (> 0)
    - ts (int): timestamp of the pass
    
    max_digests: at most this many digests this pass (catch-up in portions).
    max_seconds: before each new digest compare the elapsed pass time with it and stop
    when exceeded — uncovered episodes stay for the next pass, we return what we made.
    model_is_free: callable checked before each new digest in a max_seconds pass; a busy
    model (live chat answer forming) ends the pass the same honest way as an exceeded time
    budget. Not passed -> memory_maintenance_trigger_runtime.model_is_free is used, so an
    automatic pass yields to the chat on its own.
    Episodes are never deleted; text reaching the model goes through redact_secrets
    (done inside build_digests).
    """
    
    # Start timestamp
    ts = int(time.time())
    started = time.perf_counter()
    
    # 1. Build digests from old episodes
    digests_created = 0
    if max_seconds is None:
        digests_created = build_digests(
            project, user_id,
            min_age_seconds=min_age_seconds,
            summarize=summarize,
            max_digests=max_digests
        )
    else:
        # Yield to the live conversation inside the pass: before EVERY new retelling the
        # model must be free, exactly like the time budget — what is made is kept, the
        # rest waits for the next pass. Default: the trigger runtime's own checker.
        if model_is_free is None:
            import memory_maintenance_trigger_runtime as _mmt
            model_is_free = _mmt.model_is_free
        # Time-limited pass: re-check the budget before every new digest.
        remaining = None if max_digests is None else int(max_digests)
        while remaining is None or remaining > 0:
            if not model_is_free():
                break
            if time.perf_counter() - started >= max_seconds:
                break
            made = build_digests(
                project, user_id,
                min_age_seconds=min_age_seconds,
                summarize=summarize,
                max_digests=1 if remaining is None else min(1, remaining)
            )
            digests_created += made
            if remaining is not None:
                remaining -= made
            if made == 0:
                break
    
    # 2. Rebuild topics from digests
    topics_updated = rebuild_topics(
        project, user_id,
        summarize_topic=summarize_topic
    )
    
    # 3. Demote importance of unused records
    importance_demoted = demote_unused(project, user_id)
    
    # 4. Return report (duration is the real pass duration)
    result = {
        'digests_created': digests_created,
        'topics_updated': topics_updated,
        'ts': ts,
        'importance_demoted': importance_demoted,
        'duration_s': max(time.perf_counter() - started, 1e-9),
    }
    
    return result


# Allow running directly for manual testing
if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument('--if-due', action='store_true', help='Run maintenance only if due')
    args = parser.parse_args()
    
    # Test run with default values
    try:
        import memory_maintenance_trigger_runtime as mmt
        
        if args.if_due:
            print("Running maintenance tick...")
            results = mmt.maintenance_tick(run=run_once)
            for project, user_id, reason in results:
                print(f"PROJECT: {project}, USER: {user_id}, REASON: {reason}")
        else:
            result = run_once("agent_core", "default")
            print(f"Memory maintenance completed: {result}")
    except Exception as e:
        print(f"Error in memory maintenance: {e}")
        exit(1)