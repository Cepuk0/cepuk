"""Background chat jobs: POST starts one, the page polls it for steps and the reply."""
import contextvars
import logging
import threading
import time
import uuid

import context_runtime
import foundation_runtime
import made_files_runtime
import phone_help_runtime
import progress_runtime
import window_look_runtime

KEEP_DONE_SECONDS = 3600
# The only failure wording the owner ever sees; the raw exception stays in the log.
HUMAN_ERROR_PHRASES = {
    "ru": "Не получилось ответить, попробуй ещё раз",
    "de": "Ich konnte nicht antworten, versuch es bitte noch einmal",
    "en": "I could not answer, please try again",
}
_LOGGER = logging.getLogger(__name__)
_jobs = {}
_lock = threading.Lock()


def run_chat(payload: dict) -> dict:
    """Same as POST /v1/chat_auto with this body."""
    import main
    from api_models import ChatAutoRequest

    endpoint = next(r.endpoint for r in main.app.routes if getattr(r, "path", "") == "/v1/chat_auto")
    return endpoint(ChatAutoRequest(**payload))


def _cleanup(now):
    with _lock:
        for jid in [j for j, v in _jobs.items() if v["done_at"] and now - v["done_at"] > KEEP_DONE_SECONDS]:
            del _jobs[jid]


def _files_of(result, payload):
    """The files to download under the answer; without them the answer still goes out."""
    try:
        return made_files_runtime.files_of(foundation_runtime._p(payload.get("project")), result, payload.get("message") or "")
    except Exception:  # noqa: BLE001
        _LOGGER.exception("the files of an answer could not be looked up")
        return []


def _begin(context, job, payload):
    context.run(_work, job, payload)


def _work(job, payload):
    said = context_runtime._language_words(payload.get("message"))  # the name of a file has no language
    language = context_runtime.answer_language(said, ui_language=payload.get("ui_language"))
    progress_runtime.bind(job["steps"], language, job["stop"], job.get("draft"))
    window_look_runtime.lend(payload.pop("window", None))
    phone_help_runtime.lend(payload.pop("phone", None), payload.get("user_id"), payload.pop("computer", None))
    try:
        result = run_chat(payload)  # module global, looked up at call time so tests can replace it
        if hasattr(result, "model_dump"):
            result = result.model_dump()
        result = result if isinstance(result, dict) else {"reply": str(result)}
        job["result"] = {**result, "files": _files_of(result, payload)}
        job["status"] = "done"
    except Exception as exc:  # noqa: BLE001
        # The owner sees only the short phrase; the raw text and traceback go to the log.
        _LOGGER.error("chat job %s failed: %r: %s", job["job_id"], exc, exc, exc_info=True)
        job["error"] = HUMAN_ERROR_PHRASES[progress_runtime.language()]
        job["status"] = "error"
    finally:
        progress_runtime.unbind()
        window_look_runtime.lend(None)
        phone_help_runtime.lend(None)
        job["done_at"] = time.time()


def start_job(payload: dict) -> str:
    _cleanup(time.time())
    jid = uuid.uuid4().hex[:16]
    job = {"job_id": jid, "status": "running", "steps": [], "draft": {"said": ""}, "result": None, "error": None, "done_at": None,
           "stop": progress_runtime.Stop()}
    with _lock:
        _jobs[jid] = job
    # The answer still knows which device asked (phone_access_runtime.py).
    threading.Thread(target=_begin, args=(contextvars.copy_context(), job, payload), daemon=True).start()
    return jid


def get_job(job_id: str, after: int = 0):
    job = _jobs.get(job_id)
    if job is None:
        return None
    result = job["result"]
    return {"job_id": job_id, "status": job["status"], "steps": [s for s in list(job["steps"]) if s["i"] > after],
            "said": job["draft"]["said"] if result is None else "",  # the answer as far as it is written
            "reply": (result or {}).get("reply"), "result": result, "error": job["error"],
            "can_stop": job["stop"].possible and not job["stop"].pressed.is_set()}


def stop_job(job_id: str) -> bool:
    """The person pressed stop. False when there is nothing to stop any more."""
    job = _jobs.get(job_id)
    if job is None or not job["stop"].possible:
        return False
    job["stop"].pressed.set()
    return True


def join_background_threads(timeout: float = 2.0) -> None:
    """Wait for this module's own still-running background threads; safe when there are none.

    Every thread this module starts has its target callable defined in this module, so a thread
    is joined exactly when its target comes from here. A finished thread or one started
    elsewhere is skipped, never joined, so an empty or already-drained state never raises. Threads
    a joined thread spawns are waited for too, until none of this module's threads are left or
    the timeout passes.
    """
    deadline = time.perf_counter() + max(0.0, float(timeout))
    while True:
        me = threading.current_thread()
        live = [t for t in threading.enumerate()
                if t is not me and t.is_alive()
                and getattr(getattr(t, "_target", None), "__module__", None) == __name__]
        if not live:
            return
        remaining = deadline - time.perf_counter()
        if remaining <= 0.0:
            return
        for t in live:
            t.join(timeout=remaining)
