#!/usr/bin/env python3
"""Stores a plan of actions and moves it from status to status."""

import json
import sqlite3
import time
from typing import Any, Dict, List, Optional

from fastapi import HTTPException

import infra.db as dbi
from foundation_runtime import _sid, _uid, _cpath


def _norm_status(s: str) -> str:
    x = (s or "").strip().lower()
    if x in ("pending", "planned", "running", "done", "canceled", "failed"):
        return x
    return "done"


def save_action_set(
    project: str,
    session_id: Optional[str],
    user_id: Optional[str],
    context_path: Optional[str],
    user_message: str,
    reply: str,
    needs_approval: bool,
    actions: List[Dict[str, Any]],
    status: str,
    meta: Optional[Dict[str, Any]] = None,
) -> int:
    status_n = _norm_status(status)

    # If status is terminal, force needs_approval=0.
    if status_n in ("done", "canceled", "failed"):
        needs_approval = False

    def _do():
        conn = dbi.db_conn(project)
        try:
            cur = conn.execute(
                "INSERT INTO action_sets(ts, session_id, user_id, context_path, user_message, reply, needs_approval, actions_json, status, meta_json) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (
                    int(time.time()),
                    _sid(session_id),
                    _uid(user_id),
                    _cpath(context_path),
                    user_message,
                    reply,
                    1 if needs_approval else 0,
                    json.dumps(actions, ensure_ascii=False),
                    status_n,
                    json.dumps(meta or {}, ensure_ascii=False),
                ),
            )
            conn.commit()
            return int(cur.lastrowid)
        finally:
            conn.close()
    return int(dbi._db_write_retry(_do))


def load_action_set(project: str, action_set_id: int) -> sqlite3.Row:
    conn = dbi.db_conn(project)
    try:
        row = conn.execute("SELECT * FROM action_sets WHERE id=?", (action_set_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="action_set not found")
        return row
    finally:
        conn.close()


def update_action_set_status(project: str, action_set_id: int, status: str, *, needs_approval: Optional[int] = None) -> None:
    status_n = _norm_status(status)

    def _do():
        conn = dbi.db_conn(project)
        try:
            if needs_approval is None:
                conn.execute("UPDATE action_sets SET status=? WHERE id=?", (status_n, action_set_id))
            else:
                conn.execute("UPDATE action_sets SET status=?, needs_approval=? WHERE id=?", (status_n, int(needs_approval), action_set_id))
            conn.commit()
        finally:
            conn.close()
    dbi._db_write_retry(_do)
