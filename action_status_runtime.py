#!/usr/bin/env python3
"""Finds the plan that waits for an answer, says what it is about, and closes plans nobody answered.
"""

from typing import List, Optional
import json
import time

import infra.db as dbi
from foundation_runtime import _sid, _uid, _cpath

_NOTHING_WAITS = {
    "ru": "Сейчас ничего не ждёт твоего ответа.",
    "de": "Gerade wartet nichts auf deine Antwort.",
    "en": "Nothing is waiting for your answer right now.",
}


def _pending_answer_window() -> float:
    """The answer window every pending confirmation has — the one the shopping
    list dialogue already uses: after it an answer is late."""
    from shopping_list_runtime import PENDING_ANSWER_SECONDS

    return float(PENDING_ANSWER_SECONDS)


def get_last_executable_action_set_id(project: str, session_id: Optional[str], user_id: Optional[str], context_path: Optional[str]) -> Optional[int]:
    """The freshest open plan the owner may still confirm; None when nothing
    waits inside the answer window — a stale plan is never executable this way."""
    conn = dbi.db_conn(project)
    try:
        sid = _sid(session_id)
        uid = _uid(user_id)
        cpath = _cpath(context_path)
        cutoff = time.time() - _pending_answer_window()
        row = conn.execute(
            "SELECT id FROM action_sets WHERE session_id=? AND user_id=? AND context_path=?"
            " AND status IN ('pending','planned') AND ts>=? ORDER BY id DESC LIMIT 1",
            (sid, uid, cpath, cutoff),
        ).fetchone()
        return int(row["id"]) if row else None
    finally:
        conn.close()


def file_was_changed(project: str, name: str) -> bool:
    """Whether a plan that was carried out deleted or moved a file of this name; "": any file at all."""
    conn = dbi.db_conn(project)
    try:
        rows = conn.execute("SELECT actions_json FROM action_sets WHERE status='done' "
                            "ORDER BY id DESC LIMIT 1000").fetchall()
    finally:
        conn.close()
    return any(action.get("name") in ("trash_file", "delete_file", "delete_dir", "move_file")
               and name.casefold() in json.dumps(action, ensure_ascii=False).casefold()
               for row in rows for action in json.loads(row["actions_json"] or "[]"))


def has_open_action_set(project: str, session_id: Optional[str], user_id: Optional[str], context_path: Optional[str]) -> bool:
    """Whether a plan of this talk was never answered, however long ago it was offered."""
    conn = dbi.db_conn(project)
    try:
        return conn.execute(
            "SELECT 1 FROM action_sets WHERE session_id=? AND user_id=? AND context_path=?"
            " AND status IN ('pending','planned') LIMIT 1",
            (_sid(session_id), _uid(user_id), _cpath(context_path)),
        ).fetchone() is not None
    finally:
        conn.close()


def close_stale_action_sets(project: str, *, apply: bool = True) -> List[int]:
    """Every 'pending'/'planned' action_set older than the answer window is
    closed, not executed: a late «да» must never run a stale plan.

    apply=True moves them to status='canceled' (needs_approval=0, like cancel);
    apply=False is a dry-run returning the same ids without touching anything.
    """
    cutoff = time.time() - _pending_answer_window()
    conn = dbi.db_conn(project)
    try:
        rows = conn.execute(
            "SELECT id FROM action_sets WHERE status IN ('pending','planned') AND ts<? ORDER BY id",
            (cutoff,),
        ).fetchall()
    finally:
        conn.close()
    ids = [int(r["id"]) for r in rows]
    if not ids or not apply:
        return ids

    def _do():
        conn = dbi.db_conn(project)
        try:
            for aid in ids:
                conn.execute(
                    "UPDATE action_sets SET status='canceled', needs_approval=0 WHERE id=?",
                    (aid,),
                )
            conn.commit()
        finally:
            conn.close()

    dbi._db_write_retry(_do)
    return ids


def describe_pending(project: str, session_id: str, user_id: str, context_path: str, language: str = "ru") -> str:
    """What waits for the person's word, in their language; nothing waiting is said plainly."""
    from action_format_runtime import format_human_reply
    from action_runtime import load_action_set

    pid = get_last_executable_action_set_id(project, session_id, user_id, context_path)
    if not pid:
        return _NOTHING_WAITS.get(language, _NOTHING_WAITS["en"])
    actions = json.loads(load_action_set(project, pid)["actions_json"] or "[]")
    return format_human_reply(pid, "", actions, context_path, language)


def cancel_all_pending_action_sets(
    project: str,
    session_id: str,
    user_id: str,
    context_path: str,
) -> int:
    """
    Cancel all pending action sets in the current project/session/user/context.
    Project is resolved by dbi.db_conn(project); action_sets table has no project column.
    """
    sid = _sid(session_id)
    uid = _uid(user_id)
    cpath = _cpath(context_path)

    def _do():
        conn = dbi.db_conn(project)
        try:
            cur = conn.execute(
                """
                UPDATE action_sets
                SET status='canceled', needs_approval=0
                WHERE session_id=?
                  AND user_id=?
                  AND context_path=?
                  AND status='pending'
                """,
                (sid, uid, cpath),
            )
            changed = int(cur.rowcount or 0)
            conn.commit()
            return changed
        finally:
            conn.close()

    return int(dbi._db_write_retry(_do))
