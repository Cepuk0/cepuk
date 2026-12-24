"""Write and delete the notes Cepuk keeps about a person (`semantic_notes`)."""

from __future__ import annotations

import json
from typing import List, Optional


import infra.db as dbi
import time

# Canonical defaults live in foundation_runtime.py.
from foundation_runtime import _uid, _sid, _cpath


# Identity/context helpers are owned by foundation_runtime.
# memory.commands imports _uid, _sid and _cpath as aliases.

def _insert_semantic_note(conn, note_type: str, title: str, content: str, tags: List[str], uid: str, cpath: str) -> int:
    note_type_n = (note_type or "").strip().lower()
    if note_type_n not in ("fact", "decision", "howto", "config"):
        note_type_n = "fact"

    title_n = (title or "").strip()[:120]
    content_n = (content or "").strip()[:2000]
    tags_n = [str(x).strip() for x in (tags or []) if str(x).strip()][:12]
    tags_json = json.dumps(tags_n, ensure_ascii=False)

    cur = conn.execute(
        "INSERT INTO semantic_notes(ts, type, title, content, tags_json, user_id, context_path) VALUES(?,?,?,?,?,?,?)",
        (int(time.time()), note_type_n, title_n, content_n, tags_json, uid, cpath),
    )
    note_id = int(cur.lastrowid)

    try:
        # ensure FTS content includes title + content
        fts_text = (str(title or "").strip() + "\n" + str(content or "").strip()).strip()
        conn.execute(
            "INSERT INTO semantic_fts(content, tags, note_id, user_id, context_path) VALUES(?,?,?,?,?)",
            (fts_text, " ".join(tags_n), note_id, uid, cpath),
        )
    except Exception:
        # FTS might be missing/broken; ignore
        pass
    return note_id


def add_semantic_notes(project: str, note_type: str, rows: List[tuple], user_id: Optional[str], context_path: Optional[str]) -> List[int]:
    """Several notes (title, content, tags) in one transaction: all of them or none."""
    def _do():
        conn = dbi.db_conn(project)
        try:
            uid = _uid(user_id)
            cpath = _cpath(context_path)
            ids = [_insert_semantic_note(conn, note_type, title, content, tags, uid, cpath)
                   for title, content, tags in rows]
            conn.commit()
            return ids
        finally:
            conn.close()

    return list(dbi._db_write_retry(_do))


def add_semantic_note(project: str, note_type: str, title: str, content: str, tags: List[str], user_id: Optional[str], context_path: Optional[str]) -> int:
    return int(add_semantic_notes(project, note_type, [(title, content, tags)], user_id, context_path)[0])

def delete_semantic_notes_by_ids(project: str, user_id: str, context_path: str, ids: List[int]) -> int:
    if not ids:
        return 0

    def _do():
        conn = dbi.db_conn(project)
        try:
            uid = _uid(user_id)
            cpath = _cpath(context_path)
            qmarks = ",".join(["?"] * len(ids))
            gone = conn.execute(f"DELETE FROM semantic_notes WHERE user_id=? AND context_path=? AND id IN ({qmarks})", (uid, cpath, *ids)).rowcount
            try:
                conn.execute(f"DELETE FROM semantic_fts WHERE user_id=? AND context_path=? AND note_id IN ({qmarks})", (uid, cpath, *ids))
            except Exception:
                pass
            conn.commit()
            return gone
        finally:
            conn.close()

    return int(dbi._db_write_retry(_do))

def clear_session_summary(project: str, session_id: str, user_id: str, context_path: str) -> None:
    def _do():
        conn = dbi.db_conn(project)
        try:
            conn.execute(
                "DELETE FROM session_summaries WHERE session_id=? AND user_id=? AND context_path=?",
                (_sid(session_id), _uid(user_id), _cpath(context_path)),
            )
            conn.commit()
        finally:
            conn.close()
    dbi._db_write_retry(_do)
