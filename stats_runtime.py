#!/usr/bin/env python3
"""Counts what is stored for one conversation: turns, notes and plans."""

from typing import Any, Dict

from foundation_runtime import _cpath, _sid, _uid
from infra import db as dbi

def _stats_for(project: str, user_id: str, session_id: str, context_path: str) -> Dict[str, Any]:
    conn = dbi.db_conn(project)
    try:
        uid = _uid(user_id)
        sid = _sid(session_id)
        cpath = _cpath(context_path)
        like = cpath + ".%"
        rows = conn.execute(
            """
            SELECT
              (SELECT COUNT(1) FROM episodes WHERE user_id=? AND session_id=? AND (context_path=? OR context_path LIKE ?)) AS episodes,
              (SELECT COUNT(1) FROM semantic_notes WHERE user_id=? AND (context_path=? OR context_path LIKE ?)) AS notes,
              (SELECT COUNT(1) FROM action_sets WHERE user_id=? AND session_id=? AND (context_path=? OR context_path LIKE ?)) AS action_sets,
              (SELECT COUNT(1) FROM action_sets WHERE user_id=? AND session_id=? AND (context_path=? OR context_path LIKE ?) AND status='pending') AS pending
            """,
            (uid, sid, cpath, like, uid, cpath, like, uid, sid, cpath, like, uid, sid, cpath, like),
        ).fetchone()
        return {
            "episodes": int(rows["episodes"] or 0),
            "notes": int(rows["notes"] or 0),
            "action_sets": int(rows["action_sets"] or 0),
            "pending": int(rows["pending"] or 0),
        }
    finally:
        conn.close()
