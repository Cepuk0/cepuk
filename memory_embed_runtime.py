"""Search in the notes by meaning: vectors from a local embedding model, stored next to the notes.
"""

from __future__ import annotations

import math
import os
import struct
import threading
import time

import requests

from infra.db import db_conn

DEFAULT_EMBED_URL = "http://127.0.0.1:11434"
DEFAULT_EMBED_MODEL = "bge-m3"
DEFAULT_EMBED_TIMEOUT_SECONDS = 60
DEFAULT_KEEP_ALIVE_SECONDS = 300

_LOCAL = threading.local()


def _error_reason(exc: BaseException) -> str:
    """Why an embed request produced nothing: the server is unreachable, or it took too long."""
    if isinstance(exc, requests.exceptions.Timeout):
        return "timeout"
    if isinstance(exc, (requests.exceptions.ConnectionError, ConnectionError, OSError)):
        return "unreachable"
    return "error"


def _post_embed(texts: list[str], timeout: float) -> tuple[list[list[float]], str | None]:
    """One POST /api/embed asking the server to keep the model loaded. Never raises."""
    try:
        import game_mode_runtime

        game_mode_runtime.refuse_while_playing()
        url = os.environ.get("AGENT_CORE_EMBED_URL", DEFAULT_EMBED_URL).rstrip("/")
        model = os.environ.get("AGENT_CORE_EMBED_MODEL", DEFAULT_EMBED_MODEL)
        response = requests.post(
            f"{url}/api/embed",
            json={
                "model": model,
                "input": list(texts),
                "keep_alive": DEFAULT_KEEP_ALIVE_SECONDS,
            },
            timeout=timeout,
        )
        response.raise_for_status()
        data = response.json()
        return [[float(x) for x in vec] for vec in (data.get("embeddings") or [])], None
    except Exception as exc:  # noqa: BLE001  server down or bad answer: no vectors, no raise
        return [], _error_reason(exc)


def embed(texts: list[str]) -> list[list[float]]:
    """Embed texts via Ollama /api/embed. Any error -> [] (never raise).

    `keep_alive` tells the server not to unload the model between messages, so the next
    answer does not pay for a reload. The reason of the failure is remembered per thread
    for the caller that reports a skipped lookup.
    """
    vectors, reason = _post_embed(list(texts), DEFAULT_EMBED_TIMEOUT_SECONDS)
    _LOCAL.reason = reason
    return vectors


def _run_in_background(texts: list[str]) -> None:
    """Fire one embed request without waiting for the answer: the model finishes loading
    while the current reply is being written, so the next message is not delayed again."""
    threading.Thread(target=lambda: embed(list(texts)), daemon=True).start()


def _embed_capped(texts: list[str], budget: float) -> tuple[list[list[float]], str | None]:
    """Ask for vectors but never wait longer than `budget` seconds.

    A request that did not make it in time is left running in the background, and one more
    request is fired there, so the model is already loaded for the next message.
    """
    slot: dict = {"vectors": [], "reason": None}
    done = threading.Event()

    def worker() -> None:
        try:
            slot["vectors"] = embed(list(texts))
        except Exception as exc:  # noqa: BLE001  embed never raises, a stand-in fake might
            slot["reason"] = _error_reason(exc)
        slot["reason"] = slot["reason"] or getattr(_LOCAL, "reason", None)
        done.set()

    threading.Thread(target=worker, daemon=True).start()
    if done.wait(max(0.0, budget)):
        return slot["vectors"], slot["reason"]
    _run_in_background(texts)
    return [], "timeout"


def _ensure_table(conn) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS note_vectors ("
        "note_id INTEGER PRIMARY KEY, model TEXT, dim INTEGER, vec BLOB)"
    )


def _open(project):
    conn = db_conn(project)
    _ensure_table(conn)
    return conn


def _model_name() -> str:
    return os.environ.get("AGENT_CORE_EMBED_MODEL", DEFAULT_EMBED_MODEL)


def _cosine(a: list[float], b: list[float]) -> float:
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(x * x for x in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return sum(x * y for x, y in zip(a, b)) / (na * nb)


def index_notes(project: str, user_id: str, limit: int = 20) -> int:
    """Embed semantic_notes of this user that have no vector yet (<= limit per call)."""
    conn = _open(project)
    try:
        rows = conn.execute(
            "SELECT id, content FROM semantic_notes "
            "WHERE user_id = ? AND id NOT IN (SELECT note_id FROM note_vectors) "
            "ORDER BY id LIMIT ?",
            (user_id, int(limit)),
        ).fetchall()
        if not rows:
            return 0
        vectors = embed([r["content"] for r in rows])
        if not vectors:
            return 0
        model = _model_name()
        added = 0
        for row, vec in zip(rows, vectors):
            if not vec:
                continue
            conn.execute(
                "INSERT INTO note_vectors(note_id, model, dim, vec) VALUES (?, ?, ?, ?)",
                (row["id"], model, len(vec), struct.pack(f"{len(vec)}d", *vec)),
            )
            added += 1
        conn.commit()
        return added
    finally:
        conn.close()


def semantic_search(
    project: str,
    user_id: str,
    query: str,
    k: int = 3,
    min_score: float = 0.45,
    timeout: float | None = None,
    skip_report: dict | None = None,
) -> list[dict]:
    """Notes of this user similar to query by meaning, best first.

    `timeout` caps the wait for the query vectors: with it the call returns within `timeout`
    seconds and the lookup is skipped when the server did not answer in time or is unreachable.
    `skip_report`, when given, records whether the lookup was skipped and why — debug data of
    the answer, nothing the human sees.
    """
    started = time.monotonic()
    conn = _open(project)
    try:
        if timeout is None:
            vectors = embed([query])
            reason = getattr(_LOCAL, "reason", None)
        else:
            vectors, reason = _embed_capped([query], max(0.0, float(timeout) - (time.monotonic() - started)))

        if not vectors or not vectors[0]:
            if skip_report is not None:
                skip_report["skipped"] = True
                skip_report["reason"] = reason or "no_vectors"
                skip_report["budget_s"] = float(timeout) if timeout is not None else None
            return []
        if skip_report is not None:
            skip_report["skipped"] = False
            skip_report["reason"] = None
            skip_report["budget_s"] = float(timeout) if timeout is not None else None
        q = vectors[0]

        # Notes that were indexed carry their vectors; a note added after the last indexing has
        # none yet, so it is embedded too — inside the same budget, never beyond it.
        rows = conn.execute(
            "SELECT sn.id AS note_id, nv.dim, nv.vec, sn.title, sn.content "
            "FROM semantic_notes sn LEFT JOIN note_vectors nv ON nv.note_id = sn.id "
            "WHERE sn.user_id = ?",
            (user_id,),
        ).fetchall()
        missing = [r for r in rows if r["vec"] is None]
        on_the_fly: dict[int, list[float]] = {}
        if missing:
            texts = [r["content"] for r in missing]
            if timeout is None:
                vecs = embed(texts)
            else:
                budget = float(timeout) - (time.monotonic() - started)
                vecs = _embed_capped(texts, budget)[0] if budget > 0.0 else []
            for row, vec in zip(missing, vecs):
                if vec:
                    on_the_fly[row["note_id"]] = vec

        out = []
        for r in rows:
            vec = on_the_fly.get(r["note_id"])
            if vec is None:
                if r["dim"] != len(q):
                    continue
                vec = list(struct.unpack(f"{r['dim']}d", bytes(r["vec"])))
            score = _cosine(q, vec)
            if score >= min_score:
                out.append(
                    {
                        "note_id": r["note_id"],
                        "score": score,
                        "title": r["title"],
                        "content": r["content"],
                    }
                )
        out.sort(key=lambda x: x["score"], reverse=True)
        return out[:k]
    finally:
        conn.close()


def join_background_threads(timeout: float = 2.0) -> None:
    """Wait for this module's own still-running background threads; safe when there are none.

    Every thread this module starts has its target callable defined in this module, so a thread
    is joined exactly when its target comes from here. A finished thread or one started
    elsewhere is skipped, never joined, so an empty or already-drained state never raises. Threads
    a joined thread spawns (e.g. a capped embed firing a background retry) are waited for too,
    until none of this module's threads are left or the timeout passes.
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
