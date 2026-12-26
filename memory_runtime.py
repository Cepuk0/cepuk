#!/usr/bin/env python3
"""Stores every turn of a talk and keeps the running summary of a long one."""

from typing import Optional
import os
import re
import sqlite3
import time

import infra.db as dbi
import speed_journal_runtime
from infra.tool_runtime import ollama_chat
from foundation_runtime import _uid, _sid, _cpath, _cpath_ancestors

SESSION_SUMMARY_PROTOCOL = """
You maintain a running SESSION SUMMARY for a local agent.
Return ONLY plain text (no JSON, no markdown).
Keep it compact, factual, and actionable.

Include:
- current goal / task
- key facts about user/project
- decisions and constraints
- open questions / TODO
- current state / next steps

Constraints:
- max 2500 chars
- do not invent facts: an offer or a question of the assistant is not a decision of the user
- write in the language the user writes in
"""

SUMMARY_UPDATE_EVERY_TURNS = 6

SUMMARY_MAX_CHARS = 2500

# Empty: the model that answers in the chat.
SUMMARY_MODEL = os.environ.get("OLLAMA_SUMMARY_MODEL")

# The upload route of the old voice flow wrote `[upload] … -> files:…` plus an assistant
# «Uploaded to files:… (N bytes).»; on the 24.11 prod copy 344 of 2159 episodes (16 %) were
# such service lines. They are not turns of the person: the model must not read them as its
# own speech, and summaries, digests and recall skip them. The old rows are never rewritten.
_SERVICE_PREFIXES = ("Uploaded to", "[upload]")
_BRACKET_TOKEN_RE = re.compile(r"\[[^\[\]]+\]")


def is_service_episode(content: str) -> bool:
    """True for a memory line that is service chatter, not a turn of the person.

    Covers the old upload pair (`Uploaded to …`, `[upload] … -> files:…`) and a turn that
    carries nothing but the page's attachment chip or the audio marker, e.g.
    `/ [Anhang: inbox/…/voice.webm]`. A line with human words next to a marker stays."""
    s = str(content or "").strip()
    if not s:
        return False
    if s.startswith(_SERVICE_PREFIXES):
        return True
    had_marker = False
    for line in s.splitlines():
        t = line.strip()
        if not t:
            continue
        if not _BRACKET_TOKEN_RE.search(t):
            return False
        if _BRACKET_TOKEN_RE.sub(" ", t).strip(" /|,;:.-"):
            return False
        had_marker = True
    return had_marker


_VOICE_TURN_WINDOW_SEC = 600


def _saved_voice_episode(conn, role: str, content: str, sid: str, uid: str, meta_text: Optional[str]) -> Optional[int]:
    """The id of the transcript the upload has just saved, when this turn carries the same words.

    The upload keeps the transcript at once, so it is not lost; the chat then sends the same
    words as the turn. Two rows would make the person say everything twice.
    """
    if role != "user" or meta_text is not None:
        return None
    row = conn.execute(
        "SELECT id, ts, role, content, meta_text FROM episodes WHERE session_id=? AND user_id=? ORDER BY id DESC LIMIT 1",
        (sid, uid),
    ).fetchone()
    if not row or row["role"] != "user" or not str(row["meta_text"] or "").startswith("files:"):
        return None
    if int(time.time()) - int(row["ts"] or 0) > _VOICE_TURN_WINDOW_SEC:
        return None
    said = " ".join(str(row["content"] or "").split())
    return int(row["id"]) if said and said in " ".join((content or "").split()) else None


# The mark (``meta_text``) of what Cepuk writes by himself: an open chat page looks for these lines.
UNASKED = "unasked"


def add_episode(project: str, role: str, content: str, session_id: Optional[str], user_id: Optional[str], context_path: Optional[str], meta_text: Optional[str] = None) -> int:
    """Adds one episode and returns its id, so a caller can point a journal row at it."""
    def _do():
        conn = dbi.db_conn(project)
        try:
            same = _saved_voice_episode(conn, role, content, _sid(session_id), _uid(user_id), meta_text)
            if same is not None:
                conn.execute("UPDATE episodes SET content=?, context_path=? WHERE id=?", (content, _cpath(context_path), same))
                conn.commit()
                return same
            cur = conn.execute(
                "INSERT INTO episodes(ts, role, content, summary, session_id, user_id, context_path, meta_text) VALUES(?,?,?,?,?,?,?,?)",
                (int(time.time()), role, content, None, _sid(session_id), _uid(user_id), _cpath(context_path), meta_text),
            )
            conn.commit()
            return int(cur.lastrowid)
        finally:
            conn.close()
    return dbi._db_write_retry(_do)

def get_session_turns(conn: sqlite3.Connection, session_id: str, user_id: str, context_path: str, *, include_ancestors: bool = True) -> int:
    cpath = _cpath(context_path)
    ancestors = _cpath_ancestors(cpath) if include_ancestors else [cpath]
    qmarks = ",".join(["?"] * len(ancestors))
    row = conn.execute(
        f"SELECT COUNT(1) AS c FROM episodes WHERE session_id=? AND user_id=? AND context_path IN ({qmarks})",
        (session_id, user_id, *ancestors),
    ).fetchone()
    return int(row["c"]) if row and row["c"] is not None else 0

def save_session_summary(conn: sqlite3.Connection, sid: str, uid: str, cpath: str, turns: int, summary: str) -> None:
    conn.execute(
        """
        INSERT INTO session_summaries(session_id, user_id, context_path, ts, turns, summary)
        VALUES(?,?,?,?,?,?)
        ON CONFLICT(session_id, user_id, context_path) DO UPDATE SET
          ts=excluded.ts,
          turns=excluded.turns,
          summary=excluded.summary
        """,
        (sid, uid, cpath, int(time.time()), int(turns), summary),
    )

def build_summary_update_text(project: str, session_id: str, user_id: str, context_path: str, last_n: int = 14) -> str:
    conn = dbi.db_conn(project)
    try:
        ancestors = _cpath_ancestors(context_path)
        qmarks = ",".join(["?"] * len(ancestors))
        rows = conn.execute(
            f"SELECT role, content FROM episodes WHERE session_id=? AND user_id=? AND context_path IN ({qmarks}) ORDER BY id DESC LIMIT ?",
            (session_id, user_id, *ancestors, last_n),
        ).fetchall()
        rows = list(reversed(rows))
        return "\n".join(f"{r['role']}: {r['content']}" for r in rows if not is_service_episode(r["content"]))
    finally:
        conn.close()

def summary_update_needed(project: str, session_id: Optional[str], user_id: Optional[str], context_path: Optional[str]) -> bool:
    """True when the session summary of this conversation is due for an update.

    The same rule as `update_session_summary_if_needed` uses, but read without doing
    any work: a chat reply defers only an update that this conversation needs."""
    sid = _sid(session_id)
    uid = _uid(user_id)
    cpath = _cpath(context_path)

    conn = dbi.db_conn(project)
    try:
        turns_now = get_session_turns(conn, sid, uid, cpath, include_ancestors=True)
        if turns_now < 2:
            return False
        row = conn.execute(
            "SELECT turns FROM session_summaries WHERE session_id=? AND user_id=? AND context_path=?",
            (sid, uid, cpath),
        ).fetchone()
        turns_saved = int(row["turns"]) if row else 0
        return (turns_now - turns_saved) >= SUMMARY_UPDATE_EVERY_TURNS
    finally:
        conn.close()

def update_session_summary_if_needed(project: str, session_id: Optional[str], user_id: Optional[str], context_path: Optional[str]) -> None:
    sid = _sid(session_id)
    uid = _uid(user_id)
    cpath = _cpath(context_path)

    if not summary_update_needed(project, sid, uid, cpath):
        return

    conn = dbi.db_conn(project)
    try:
        turns_now = get_session_turns(conn, sid, uid, cpath, include_ancestors=True)
        row = conn.execute(
            "SELECT summary FROM session_summaries WHERE session_id=? AND user_id=? AND context_path=?",
            (sid, uid, cpath),
        ).fetchone()
        summary_old = row["summary"] if row else ""
    finally:
        conn.close()

    recent_blob = build_summary_update_text(project, sid, uid, cpath, last_n=14)
    msgs = [
        {"role": "system", "content": SESSION_SUMMARY_PROTOCOL},
        {"role": "user", "content": f"Current summary:\n{summary_old}\n\nNew dialogue chunk:\n{recent_blob}\n\nUpdate the summary."},
    ]

    try:
        speed_journal_runtime.model_call_started()
        started = time.perf_counter()
        try:
            summary_new = ollama_chat(msgs, model=SUMMARY_MODEL).strip()
        finally:
            speed_journal_runtime.model_call_done(time.perf_counter() - started)
    except Exception:
        return

    if not summary_new:
        return

    if len(summary_new) > SUMMARY_MAX_CHARS:
        summary_new = summary_new[:SUMMARY_MAX_CHARS].rstrip()

    def _do_write():
        conn2 = dbi.db_conn(project)
        try:
            save_session_summary(conn2, sid, uid, cpath, turns_now, summary_new)
            conn2.commit()
        finally:
            conn2.close()

    try:
        dbi._db_write_retry(_do_write)
    except Exception:
        return
