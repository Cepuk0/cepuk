#!/usr/bin/env python3
"""Stores, lists, changes and erases the entries of the lasting memory."""

from __future__ import annotations

from typing import Any, Dict, List, Optional
import json
import time

import infra.db as dbi
import memory_types_runtime as mt
import memory_governance_runtime as gov
from foundation_runtime import _uid, _cpath
from memory_schema_runtime import ensure_typed_memory_schema


def _now() -> int:
    return int(time.time())


def _json_dumps_meta(meta: Optional[dict]) -> Optional[str]:
    if meta is None:
        return None
    return json.dumps(meta, ensure_ascii=False, sort_keys=True)


def _row_to_dict(row: Any) -> Dict[str, Any]:
    return {k: row[k] for k in row.keys()}


def _norm_status(status: Optional[str]) -> str:
    s = (status or mt.DEFAULT_MEMORY_STATUS).strip()
    return s if mt.is_valid_memory_status(s) else mt.DEFAULT_MEMORY_STATUS


def _norm_source_kind(source_kind: Optional[str]) -> str:
    s = (source_kind or mt.DEFAULT_SOURCE_KIND).strip()
    return s if mt.is_valid_source_kind(s) else mt.DEFAULT_SOURCE_KIND


def _norm_limit(limit: int) -> int:
    try:
        n = int(limit)
    except Exception:
        return 50
    return max(1, min(n, 500))


def _query_list(project: str, sql: str, params: tuple[Any, ...]) -> List[Dict[str, Any]]:
    ensure_typed_memory_schema(project)
    conn = dbi.db_conn(project)
    try:
        rows = conn.execute(sql, params).fetchall()
        return [_row_to_dict(r) for r in rows]
    finally:
        conn.close()


def list_entities(
    project: str,
    *,
    user_id: Optional[str] = None,
    context_path: Optional[str] = None,
    entity_type: Optional[str] = None,
    status: Optional[str] = "active",
    limit: int = 50,
) -> List[Dict[str, Any]]:
    uid = _uid(user_id)
    cpath = _cpath(context_path)
    params: List[Any] = [project, uid, cpath]
    where = ["project=?", "user_id=?", "context_path=?"]

    if entity_type:
        where.append("entity_type=?")
        params.append(entity_type)
    if status is not None:
        where.append("status=?")
        params.append(_norm_status(status))

    params.append(_norm_limit(limit))
    return _query_list(
        project,
        f"SELECT * FROM memory_entities WHERE {' AND '.join(where)} ORDER BY id DESC LIMIT ?",
        tuple(params),
    )


def add_fact(
    project: str,
    subject: str,
    predicate: str,
    object: str,
    text: str,
    *,
    user_id: Optional[str] = None,
    context_path: Optional[str] = None,
    confidence: float | int | None = None,
    source_kind: Optional[str] = None,
    source_ref: Optional[str] = None,
    reason: Optional[str] = None,
    status: Optional[str] = None,
    supersedes_id: Optional[int] = None,
    meta: Optional[dict] = None,
) -> int:
    ensure_typed_memory_schema(project)
    uid = _uid(user_id)
    cpath = _cpath(context_path)
    ts = _now()
    conf = mt.normalize_confidence(confidence)
    sk = _norm_source_kind(source_kind)
    st = _norm_status(status)
    meta_json = _json_dumps_meta(meta)

    def _do() -> int:
        conn = dbi.db_conn(project)
        try:
            cur = conn.execute(
                """
                INSERT INTO memory_facts(
                    ts_created, ts_updated, project, user_id, context_path,
                    subject, predicate, object, text,
                    confidence, source_kind, source_ref, reason, status,
                    supersedes_id, meta_json
                )
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    ts, ts, project, uid, cpath,
                    subject, predicate, object, text,
                    conf, sk, source_ref, reason, st,
                    supersedes_id, meta_json,
                ),
            )
            conn.commit()
            return int(cur.lastrowid)
        finally:
            conn.close()

    return int(dbi._db_write_retry(_do))


def list_facts(
    project: str,
    *,
    user_id: Optional[str] = None,
    context_path: Optional[str] = None,
    subject: Optional[str] = None,
    predicate: Optional[str] = None,
    status: Optional[str] = "active",
    limit: int = 50,
) -> List[Dict[str, Any]]:
    uid = _uid(user_id)
    cpath = _cpath(context_path)
    params: List[Any] = [project, uid, cpath]
    where = ["project=?", "user_id=?", "context_path=?"]

    if subject:
        where.append("subject=?")
        params.append(subject)
    if predicate:
        where.append("predicate=?")
        params.append(predicate)
    if status is not None:
        where.append("status=?")
        params.append(_norm_status(status))

    params.append(_norm_limit(limit))
    return _query_list(
        project,
        f"SELECT * FROM memory_facts WHERE {' AND '.join(where)} ORDER BY id DESC LIMIT ?",
        tuple(params),
    )


def add_preference(
    project: str,
    preference_key: str,
    preference_value: str,
    *,
    user_id: Optional[str] = None,
    context_path: Optional[str] = None,
    strength: float | int | None = None,
    scope: str = "user",
    confidence: float | int | None = None,
    source_kind: Optional[str] = "user_explicit",
    source_ref: Optional[str] = None,
    reason: Optional[str] = None,
    status: Optional[str] = None,
    meta: Optional[dict] = None,
) -> int:
    ensure_typed_memory_schema(project)
    uid = _uid(user_id)
    cpath = _cpath(context_path)
    ts = _now()
    conf = mt.normalize_confidence(confidence)
    strength_n = mt.normalize_confidence(strength)
    sk = _norm_source_kind(source_kind)
    st = _norm_status(status)
    meta_json = _json_dumps_meta(meta)

    def _do() -> int:
        conn = dbi.db_conn(project)
        try:
            cur = conn.execute(
                """
                INSERT INTO memory_preferences(
                    ts_created, ts_updated, project, user_id, context_path,
                    preference_key, preference_value, strength, scope,
                    confidence, source_kind, source_ref, reason, status, meta_json
                )
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    ts, ts, project, uid, cpath,
                    preference_key, preference_value, strength_n, scope,
                    conf, sk, source_ref, reason, st, meta_json,
                ),
            )
            conn.commit()
            return int(cur.lastrowid)
        finally:
            conn.close()

    return int(dbi._db_write_retry(_do))


def list_preferences(
    project: str,
    *,
    user_id: Optional[str] = None,
    context_path: Optional[str] = None,
    scope: Optional[str] = None,
    status: Optional[str] = "active",
    limit: int = 50,
) -> List[Dict[str, Any]]:
    uid = _uid(user_id)
    cpath = _cpath(context_path)
    params: List[Any] = [project, uid, cpath]
    where = ["project=?", "user_id=?", "context_path=?"]

    if scope:
        where.append("scope=?")
        params.append(scope)
    if status is not None:
        where.append("status=?")
        params.append(_norm_status(status))

    params.append(_norm_limit(limit))
    return _query_list(
        project,
        f"SELECT * FROM memory_preferences WHERE {' AND '.join(where)} ORDER BY id DESC LIMIT ?",
        tuple(params),
    )


def add_goal(
    project: str,
    title: str,
    *,
    description: Optional[str] = None,
    user_id: Optional[str] = None,
    context_path: Optional[str] = None,
    status: Optional[str] = "active",
    priority: float | int | None = None,
    horizon: Optional[str] = None,
    parent_goal_id: Optional[int] = None,
    source_kind: Optional[str] = None,
    source_ref: Optional[str] = None,
    reason: Optional[str] = None,
    confidence: float | int | None = None,
    meta: Optional[dict] = None,
) -> int:
    ensure_typed_memory_schema(project)
    uid = _uid(user_id)
    cpath = _cpath(context_path)
    ts = _now()
    conf = mt.normalize_confidence(confidence)
    priority_n = mt.normalize_confidence(priority)
    sk = _norm_source_kind(source_kind)
    st = status if status in mt.GOAL_STATUSES else "active"
    meta_json = _json_dumps_meta(meta)

    def _do() -> int:
        conn = dbi.db_conn(project)
        try:
            cur = conn.execute(
                """
                INSERT INTO memory_goals(
                    ts_created, ts_updated, project, user_id, context_path,
                    title, description, status, priority, horizon,
                    parent_goal_id, source_kind, source_ref, reason, confidence, meta_json
                )
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    ts, ts, project, uid, cpath,
                    title, description, st, priority_n, horizon,
                    parent_goal_id, sk, source_ref, reason, conf, meta_json,
                ),
            )
            conn.commit()
            return int(cur.lastrowid)
        finally:
            conn.close()

    return int(dbi._db_write_retry(_do))


def list_goals(
    project: str,
    *,
    user_id: Optional[str] = None,
    context_path: Optional[str] = None,
    status: Optional[str] = "active",
    limit: int = 50,
) -> List[Dict[str, Any]]:
    uid = _uid(user_id)
    cpath = _cpath(context_path)
    params: List[Any] = [project, uid, cpath]
    where = ["project=?", "user_id=?", "context_path=?"]

    if status is not None:
        st = status if status in mt.GOAL_STATUSES else "active"
        where.append("status=?")
        params.append(st)

    params.append(_norm_limit(limit))
    return _query_list(
        project,
        f"SELECT * FROM memory_goals WHERE {' AND '.join(where)} ORDER BY priority DESC, id DESC LIMIT ?",
        tuple(params),
    )


def list_project_states(
    project: str,
    *,
    context_path: Optional[str] = None,
    status: Optional[str] = "active",
    limit: int = 50,
) -> List[Dict[str, Any]]:
    cpath = _cpath(context_path)
    params: List[Any] = [project, cpath]
    where = ["project=?", "context_path=?"]

    if status is not None:
        where.append("status=?")
        params.append(_norm_status(status))

    params.append(_norm_limit(limit))
    return _query_list(
        project,
        f"SELECT * FROM memory_project_states WHERE {' AND '.join(where)} ORDER BY id DESC LIMIT ?",
        tuple(params),
    )


def _update_status_by_id(
    project: str,
    table: str,
    row_id: int,
    status: str,
    *,
    user_id: Optional[str] = None,
    context_path: Optional[str] = None,
    reason: Optional[str] = None,
) -> int:
    ensure_typed_memory_schema(project)
    ts = _now()
    params: List[Any] = [status, ts]
    sets = ["status=?", "ts_updated=?"]

    if reason is not None:
        sets.append("reason=?")
        params.append(reason)

    where = ["id=?"]
    params.append(int(row_id))

    if user_id is not None:
        where.append("user_id=?")
        params.append(_uid(user_id))
    if context_path is not None and table != "memory_project_states":
        where.append("context_path=?")
        params.append(_cpath(context_path))
    if context_path is not None and table == "memory_project_states":
        where.append("context_path=?")
        params.append(_cpath(context_path))

    def _do() -> int:
        conn = dbi.db_conn(project)
        try:
            cur = conn.execute(
                f"UPDATE {table} SET {', '.join(sets)} WHERE {' AND '.join(where)}",
                tuple(params),
            )
            conn.commit()
            return int(cur.rowcount or 0)
        finally:
            conn.close()

    return int(dbi._db_write_retry(_do))


def _purge_by_id(
    project: str,
    table: str,
    row_id: int,
    *,
    kind: str,
    user_id: Optional[str] = None,
    context_path: Optional[str] = None,
) -> int:
    ensure_typed_memory_schema(project)

    where = ["id=?"]
    params: List[Any] = [int(row_id)]

    if user_id is not None and table != "memory_project_states":
        where.append("user_id=?")
        params.append(_uid(user_id))
    if context_path is not None:
        where.append("context_path=?")
        params.append(_cpath(context_path))

    norm_kind = gov.normalize_memory_kind(kind)

    def _do() -> int:
        conn = dbi.db_conn(project)
        try:
            cur = conn.execute(
                f"DELETE FROM {table} WHERE {' AND '.join(where)}",
                tuple(params),
            )
            deleted = int(cur.rowcount or 0)
            if deleted:
                conn.execute(
                    "DELETE FROM memory_links WHERE project=? AND ((src_kind=? AND src_id=?) OR (dst_kind=? AND dst_id=?))",
                    (project, norm_kind, int(row_id), norm_kind, int(row_id)),
                )
            conn.commit()
            return deleted
        finally:
            conn.close()

    return int(dbi._db_write_retry(_do))


def update_entity_status(
    project: str,
    entity_id: int,
    status: str,
    *,
    user_id: Optional[str] = None,
    context_path: Optional[str] = None,
    reason: Optional[str] = None,
) -> int:
    return _update_status_by_id(project, "memory_entities", entity_id, _norm_status(status), user_id=user_id, context_path=context_path, reason=reason)


def update_fact_status(
    project: str,
    fact_id: int,
    status: str,
    *,
    user_id: Optional[str] = None,
    context_path: Optional[str] = None,
    reason: Optional[str] = None,
) -> int:
    return _update_status_by_id(project, "memory_facts", fact_id, _norm_status(status), user_id=user_id, context_path=context_path, reason=reason)


def update_preference_status(
    project: str,
    preference_id: int,
    status: str,
    *,
    user_id: Optional[str] = None,
    context_path: Optional[str] = None,
    reason: Optional[str] = None,
) -> int:
    return _update_status_by_id(project, "memory_preferences", preference_id, _norm_status(status), user_id=user_id, context_path=context_path, reason=reason)


def update_goal_status(
    project: str,
    goal_id: int,
    status: str,
    *,
    user_id: Optional[str] = None,
    context_path: Optional[str] = None,
    reason: Optional[str] = None,
) -> int:
    st = status if status in mt.GOAL_STATUSES else "active"
    return _update_status_by_id(project, "memory_goals", goal_id, st, user_id=user_id, context_path=context_path, reason=reason)


def update_project_state_status(
    project: str,
    state_id: int,
    status: str,
    *,
    context_path: Optional[str] = None,
    reason: Optional[str] = None,
) -> int:
    return _update_status_by_id(project, "memory_project_states", state_id, _norm_status(status), context_path=context_path, reason=reason)


def forget_typed_memory_by_id(
    project: str,
    kind: str,
    row_id: int,
    *,
    mode: str = "soft",
    user_id: Optional[str] = None,
    context_path: Optional[str] = None,
    reason: Optional[str] = None,
) -> Dict[str, Any]:
    k = gov.normalize_memory_kind(kind)
    m = gov.normalize_forget_mode(mode)

    table_by_kind = {
        "entity": "memory_entities",
        "fact": "memory_facts",
        "preference": "memory_preferences",
        "goal": "memory_goals",
        "project_state": "memory_project_states",
        "memory_link": "memory_links",
    }

    table = table_by_kind.get(k)
    if not table:
        return {
            "ok": False,
            "kind": k,
            "id": int(row_id),
            "mode": m,
            "changed": 0,
            "status": None,
            "error": "unsupported_kind",
        }

    if gov.is_hard_delete_mode(m) or k == "memory_link":
        changed = _purge_by_id(project, table, int(row_id), kind=k, user_id=user_id, context_path=context_path)
        return {
            "ok": changed > 0,
            "kind": k,
            "id": int(row_id),
            "mode": m,
            "changed": changed,
            "status": None,
            "hard_delete": True,
        }

    status = gov.forget_status_for_kind(k, m)
    if not status:
        return {
            "ok": False,
            "kind": k,
            "id": int(row_id),
            "mode": m,
            "changed": 0,
            "status": None,
            "error": "no_status_for_kind",
        }

    if k == "entity":
        changed = update_entity_status(project, int(row_id), status, user_id=user_id, context_path=context_path, reason=reason)
    elif k == "fact":
        changed = update_fact_status(project, int(row_id), status, user_id=user_id, context_path=context_path, reason=reason)
    elif k == "preference":
        changed = update_preference_status(project, int(row_id), status, user_id=user_id, context_path=context_path, reason=reason)
    elif k == "goal":
        changed = update_goal_status(project, int(row_id), status, user_id=user_id, context_path=context_path, reason=reason)
    elif k == "project_state":
        changed = update_project_state_status(project, int(row_id), status, context_path=context_path, reason=reason)
    else:
        changed = 0

    return {
        "ok": changed > 0,
        "kind": k,
        "id": int(row_id),
        "mode": m,
        "changed": changed,
        "status": status,
        "hard_delete": False,
    }
