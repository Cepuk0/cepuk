"""The SQLite database of a project: its tables, their upgrades, and connections that wait instead
of failing when the file is busy.
"""

from __future__ import annotations

import logging
import sqlite3
import threading
import time
import pathlib
import yaml
from typing import Any, Dict, List, Tuple
from core_context import project_dir


_DB_WRITE_LOCK = threading.RLock()

# Tables the memory-maintenance pass (m1122_0857) reads/writes. Single source for
# migrate_db: create the table when absent, otherwise ALTER every missing column.
# Entry is (column_name, column_ddl); an empty name means a table-level constraint.
# NOT NULL columns always carry a DEFAULT so ALTER TABLE ADD COLUMN works on old DBs.
_MAINTENANCE_SCHEMA: Dict[str, List[Tuple[str, str]]] = {
    "memory_maintenance_runs": [
        ("id", "INTEGER PRIMARY KEY AUTOINCREMENT"),
        ("project", "TEXT NOT NULL DEFAULT ''"),
        ("user_id", "TEXT NOT NULL DEFAULT ''"),
        ("digests_created", "INTEGER NOT NULL DEFAULT 0"),
        ("topics_updated", "INTEGER NOT NULL DEFAULT 0"),
        ("duration_s", "REAL NOT NULL DEFAULT 0.0"),
        ("importance_demoted", "INTEGER NOT NULL DEFAULT 0"),
        ("ts", "INTEGER NOT NULL DEFAULT (strftime('%s', 'now'))"),
    ],
    "memory_maintenance_state": [
        ("project", "TEXT NOT NULL DEFAULT ''"),
        ("user_id", "TEXT NOT NULL DEFAULT ''"),
        ("last_run_ts", "INTEGER NOT NULL DEFAULT 0"),
        ("last_episode_id", "INTEGER NOT NULL DEFAULT 0"),
        ("", "PRIMARY KEY (project, user_id)"),
    ],
    "memory_maintenance_policy": [
        ("project", "TEXT NOT NULL DEFAULT ''"),
        ("user_id", "TEXT NOT NULL DEFAULT ''"),
        ("idle_seconds", "INTEGER NOT NULL DEFAULT 600"),
        ("messages_threshold", "INTEGER NOT NULL DEFAULT 50"),
        ("updated_ts", "INTEGER NOT NULL DEFAULT (strftime('%s', 'now'))"),
        ("reason", "TEXT"),
        ("", "PRIMARY KEY (project, user_id)"),
    ],
    "memory_maintenance_policy_log": [
        ("id", "INTEGER PRIMARY KEY AUTOINCREMENT"),
        ("project", "TEXT NOT NULL DEFAULT ''"),
        ("user_id", "TEXT NOT NULL DEFAULT ''"),
        ("old_idle", "INTEGER NOT NULL DEFAULT 0"),
        ("new_idle", "INTEGER NOT NULL DEFAULT 0"),
        ("old_messages", "INTEGER NOT NULL DEFAULT 0"),
        ("new_messages", "INTEGER NOT NULL DEFAULT 0"),
        ("reason", "TEXT NOT NULL DEFAULT ''"),
        ("ts", "INTEGER NOT NULL DEFAULT (strftime('%s', 'now'))"),
    ],
    "memory_digests": [
        ("id", "INTEGER PRIMARY KEY AUTOINCREMENT"),
        ("project", "TEXT NOT NULL DEFAULT ''"),
        ("user_id", "TEXT NOT NULL DEFAULT ''"),
        ("context_path", "TEXT NOT NULL DEFAULT 'base'"),
        ("episode_id_first", "INTEGER NOT NULL DEFAULT 0"),
        ("episode_id_last", "INTEGER NOT NULL DEFAULT 0"),
        ("summary", "TEXT NOT NULL DEFAULT ''"),
        ("topics", "TEXT NOT NULL DEFAULT '[]'"),
        ("importance", "REAL NOT NULL DEFAULT 0.5"),
        ("created_ts", "INTEGER NOT NULL DEFAULT (strftime('%s', 'now'))"),
        ("last_recalled_ts", "INTEGER DEFAULT NULL"),
        ("", "UNIQUE(project, user_id, context_path, episode_id_first, episode_id_last)"),
    ],
    "memory_topics": [
        ("id", "INTEGER PRIMARY KEY AUTOINCREMENT"),
        ("project", "TEXT NOT NULL DEFAULT ''"),
        ("user_id", "TEXT NOT NULL DEFAULT ''"),
        ("context_path", "TEXT NOT NULL DEFAULT 'base'"),
        ("title", "TEXT NOT NULL DEFAULT ''"),
        ("summary", "TEXT NOT NULL DEFAULT ''"),
        ("created_ts", "INTEGER NOT NULL DEFAULT (strftime('%s', 'now'))"),
        ("digest_ids_json", "TEXT NOT NULL DEFAULT '[]'"),
        ("importance", "REAL NOT NULL DEFAULT 0.5"),
        ("last_recalled_ts", "INTEGER DEFAULT NULL"),
    ],
}


def _maintenance_create_sql(table: str) -> str:
    parts = [ddl if not name else f"{name} {ddl}" for name, ddl in _MAINTENANCE_SCHEMA[table]]
    body = ",\n                ".join(parts)
    return f"CREATE TABLE IF NOT EXISTS {table} (\n                {body}\n            )"


def _row_probe_sql(table: str) -> str:
    return "SELECT 1 FROM " + table + " LIMIT 1"


def _alter_add_column_sql(table: str, column: str, column_ddl: str) -> str:
    return "ALTER TABLE " + table + " ADD COLUMN " + column + " " + column_ddl + ";"


def _is_locked_error(e: Exception) -> bool:
    msg = str(e).lower()
    return isinstance(e, sqlite3.OperationalError) and (
        "database is locked" in msg or "database table is locked" in msg or msg.strip() == "locked"
    )


def _db_write_retry(fn, tries: int = 7, base_sleep: float = 0.08):
    last = None
    for i in range(tries):
        try:
            with _DB_WRITE_LOCK:
                return fn()
        except Exception as e:
            last = e
            if not _is_locked_error(e):
                raise
            time.sleep(base_sleep * (2 ** i))
    raise last


# Paths already brought to the current schema in this process (migrate_db is a
# no-op afterwards, so once per path per process is enough).
_SCHEMA_READY_PATHS: set = set()
_SCHEMA_READY_LOCK = threading.Lock()


def _ensure_current_schema(db_path: pathlib.Path) -> None:
    """Bring an existing project DB to the current schema when it is opened.

    Prod DBs predate the columns the memory-maintenance pass writes (m1122_0857:
    memory_maintenance_runs.importance_demoted and friends); init_db only shapes
    fresh DBs, so every open goes through migrate_db's idempotent ALTERs — once
    per path per process. A persistent failure is logged and NOT memoized: the
    next open retries, and a read path never dies here (the pass itself stays
    crash-safe via record_maintenance_result's own handling).
    """
    key = str(pathlib.Path(db_path).resolve())
    if key in _SCHEMA_READY_PATHS:
        return
    with _SCHEMA_READY_LOCK:
        if key in _SCHEMA_READY_PATHS:
            return
        try:
            _db_write_retry(lambda: migrate_db(db_path))
            _SCHEMA_READY_PATHS.add(key)
        except Exception:  # noqa: BLE001
            logging.getLogger(__name__).exception(
                "schema migration to current columns failed for %s", db_path)


def init_db(db_path: pathlib.Path) -> None:
    conn = sqlite3.connect(str(db_path), timeout=30.0, check_same_thread=False)
    try:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.execute("PRAGMA busy_timeout=8000;")

        conn.execute("""
            CREATE TABLE IF NOT EXISTS episodes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts INTEGER NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                summary TEXT,
                session_id TEXT,
                user_id TEXT,
                context_path TEXT NOT NULL DEFAULT 'base',
                meta_text TEXT
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS semantic_notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts INTEGER NOT NULL,
                type TEXT NOT NULL,
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                tags_json TEXT NOT NULL,
                user_id TEXT,
                context_path TEXT NOT NULL DEFAULT 'base'
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS session_summaries (
                session_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                context_path TEXT NOT NULL DEFAULT 'base',
                ts INTEGER NOT NULL,
                turns INTEGER NOT NULL,
                summary TEXT NOT NULL,
                PRIMARY KEY(session_id, user_id, context_path)
            )
        """)

        conn.execute("""
            CREATE VIRTUAL TABLE IF NOT EXISTS semantic_fts
            USING fts5(content, tags, note_id UNINDEXED, user_id UNINDEXED, context_path UNINDEXED)
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS action_sets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts INTEGER NOT NULL,
                session_id TEXT,
                user_id TEXT,
                context_path TEXT NOT NULL DEFAULT 'base',
                user_message TEXT NOT NULL,
                reply TEXT NOT NULL,
                needs_approval INTEGER NOT NULL,
                actions_json TEXT NOT NULL,
                status TEXT NOT NULL,
                meta_json TEXT
            )
        """)

        # Create memory_digests table
        conn.execute("""
            CREATE TABLE IF NOT EXISTS memory_digests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project TEXT NOT NULL,
                user_id TEXT NOT NULL,
                context_path TEXT NOT NULL DEFAULT 'base',
                episode_id_first INTEGER NOT NULL,
                episode_id_last INTEGER NOT NULL,
                summary TEXT NOT NULL,
                topics TEXT NOT NULL,
                importance REAL NOT NULL,
                created_ts INTEGER NOT NULL DEFAULT (strftime('%s', 'now')),
                last_recalled_ts INTEGER DEFAULT NULL,
                UNIQUE(project, user_id, context_path, episode_id_first, episode_id_last)
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS memory_maintenance_state (
                project TEXT NOT NULL,
                user_id TEXT NOT NULL,
                last_run_ts INTEGER NOT NULL DEFAULT 0,
                last_episode_id INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (project, user_id)
            )
        """)

        # Create memory_maintenance_policy table
        conn.execute("""
            CREATE TABLE IF NOT EXISTS memory_maintenance_policy (
                project TEXT NOT NULL,
                user_id TEXT NOT NULL,
                idle_seconds INTEGER NOT NULL DEFAULT 600,
                messages_threshold INTEGER NOT NULL DEFAULT 50,
                updated_ts INTEGER NOT NULL DEFAULT (strftime('%s', 'now')),
                reason TEXT,
                PRIMARY KEY (project, user_id)
            )
        """)

        # Create memory_maintenance_runs table
        conn.execute("""
            CREATE TABLE IF NOT EXISTS memory_maintenance_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project TEXT NOT NULL,
                user_id TEXT NOT NULL,
                digests_created INTEGER NOT NULL DEFAULT 0,
                topics_updated INTEGER NOT NULL DEFAULT 0,
                duration_s REAL NOT NULL DEFAULT 0.0,
                importance_demoted INTEGER NOT NULL DEFAULT 0,
                ts INTEGER NOT NULL DEFAULT (strftime('%s', 'now'))
            )
        """)

        # Create memory_topics table
        conn.execute("""
            CREATE TABLE IF NOT EXISTS memory_topics (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project TEXT NOT NULL,
                user_id TEXT NOT NULL,
                context_path TEXT NOT NULL DEFAULT 'base',
                title TEXT NOT NULL,
                summary TEXT NOT NULL,
                created_ts INTEGER NOT NULL DEFAULT (strftime('%s', 'now')),
                digest_ids_json TEXT NOT NULL,
                importance REAL NOT NULL,
                last_recalled_ts INTEGER DEFAULT NULL
            )
        """)

        conn.commit()
    finally:
        conn.close()


def migrate_db(db_path: pathlib.Path) -> None:
    conn = sqlite3.connect(str(db_path), timeout=30.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.execute("PRAGMA busy_timeout=8000;")

        def table_exists(table: str) -> bool:
            rows = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchall()
            return len(rows) > 0

        def col_exists(table: str, col: str) -> bool:
            rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
            return any(r["name"] == col for r in rows)

        # episodes
        if table_exists("episodes"):
            if not col_exists("episodes", "user_id"):
                conn.execute("ALTER TABLE episodes ADD COLUMN user_id TEXT;")
            if not col_exists("episodes", "context_path"):
                conn.execute("ALTER TABLE episodes ADD COLUMN context_path TEXT NOT NULL DEFAULT 'base';")
            # one voice clip stores the file in meta_text ("files:<path>"), not in the words
            if not col_exists("episodes", "meta_text"):
                conn.execute("ALTER TABLE episodes ADD COLUMN meta_text TEXT;")

        # semantic_notes
        if table_exists("semantic_notes"):
            if not col_exists("semantic_notes", "user_id"):
                conn.execute("ALTER TABLE semantic_notes ADD COLUMN user_id TEXT;")
            if not col_exists("semantic_notes", "context_path"):
                conn.execute("ALTER TABLE semantic_notes ADD COLUMN context_path TEXT NOT NULL DEFAULT 'base';")

        # action_sets
        if table_exists("action_sets"):
            if not col_exists("action_sets", "user_id"):
                conn.execute("ALTER TABLE action_sets ADD COLUMN user_id TEXT;")
            if not col_exists("action_sets", "context_path"):
                conn.execute("ALTER TABLE action_sets ADD COLUMN context_path TEXT NOT NULL DEFAULT 'base';")
            if not col_exists("action_sets", "meta_json"):
                try:
                    conn.execute("ALTER TABLE action_sets ADD COLUMN meta_json TEXT;")
                except Exception:
                    pass

        # session_summaries rebuild if missing user_id or context_path
        rows = conn.execute("PRAGMA table_info(session_summaries)").fetchall() if table_exists("session_summaries") else []
        cols = [r["name"] for r in rows] if rows else []
        needs_rebuild_summaries = table_exists("session_summaries") and (
            ("user_id" not in cols) or ("context_path" not in cols)
        )

        if needs_rebuild_summaries:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS session_summaries_new (
                    session_id TEXT NOT NULL,
                    user_id TEXT NOT NULL,
                    context_path TEXT NOT NULL DEFAULT 'base',
                    ts INTEGER NOT NULL,
                    turns INTEGER NOT NULL,
                    summary TEXT NOT NULL,
                    PRIMARY KEY(session_id, user_id, context_path)
                )
            """)
            try:
                if "user_id" in cols and "context_path" in cols:
                    conn.execute("""
                        INSERT OR IGNORE INTO session_summaries_new(session_id, user_id, context_path, ts, turns, summary)
                        SELECT session_id, user_id, COALESCE(context_path,'base'), ts, turns, summary
                        FROM session_summaries
                    """)
                elif "user_id" in cols:
                    conn.execute("""
                        INSERT OR IGNORE INTO session_summaries_new(session_id, user_id, context_path, ts, turns, summary)
                        SELECT session_id, COALESCE(user_id,'default'), 'base', ts, turns, summary
                        FROM session_summaries
                    """)
                else:
                    conn.execute("""
                        INSERT OR IGNORE INTO session_summaries_new(session_id, user_id, context_path, ts, turns, summary)
                        SELECT session_id, 'default', 'base', ts, turns, summary
                        FROM session_summaries
                    """)
            except Exception:
                pass
            conn.execute("DROP TABLE IF EXISTS session_summaries;")
            conn.execute("ALTER TABLE session_summaries_new RENAME TO session_summaries;")

        # Maintenance-pass tables (m1122_0857): create when absent, otherwise complete the
        # existing table with every current-schema column (prod DBs predate new columns).
        for table, columns in _MAINTENANCE_SCHEMA.items():
            if not table_exists(table):
                conn.execute(_maintenance_create_sql(table))
                continue
            has_rows = conn.execute(_row_probe_sql(table)).fetchone() is not None
            for col, ddl in columns:
                if not col or "PRIMARY KEY" in ddl.upper():
                    continue
                if not col_exists(table, col):
                    alter_ddl = ddl
                    if has_rows and "strftime" in ddl:
                        # SQLite forbids ADD COLUMN with a non-constant default when the
                        # table already has rows; backfill such timestamps with 0 instead.
                        alter_ddl = ddl.replace("DEFAULT (strftime('%s', 'now'))", "DEFAULT 0")
                    conn.execute(_alter_add_column_sql(table, col, alter_ddl))

        conn.commit()
    finally:
        conn.close()


def db_conn(project: str) -> sqlite3.Connection:
    pdir = project_dir(project)
    db_path = pdir / "memory.sqlite"
    if not db_path.exists():
        raise RuntimeError("Project not initialized")
    _ensure_current_schema(db_path)
    conn = sqlite3.connect(str(db_path), timeout=10, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=FULL;")
    conn.execute("PRAGMA busy_timeout=10000;")
    return conn
# --- compatibility aliases for legacy memory_db wrapper ---


def get_working_yaml(project: str) -> Dict[str, Any]:
    pdir = project_dir(project)
    path = pdir / "working.yaml"
    if not path.exists():
        return {}
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except Exception:
        return {}
