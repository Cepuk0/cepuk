#!/usr/bin/env python3
"""The tables of the lasting memory: people, facts, preferences, goals, relationships and project
states.
"""

from __future__ import annotations

from typing import Dict, List

import infra.db as dbi


TYPED_MEMORY_TABLES: List[str] = [
    "memory_entities",
    "memory_facts",
    "memory_preferences",
    "memory_goals",
    "memory_relationships",
    "memory_project_states",
    "memory_links",
    "memory_consolidation_runs",
]


def memory_schema_tables() -> Dict[str, str]:
    return {
        "memory_entities": """
            CREATE TABLE IF NOT EXISTS memory_entities (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts_created INTEGER NOT NULL,
                ts_updated INTEGER NOT NULL,
                project TEXT NOT NULL,
                user_id TEXT,
                context_path TEXT NOT NULL DEFAULT 'base',
                entity_type TEXT NOT NULL,
                entity_key TEXT NOT NULL,
                display_name TEXT NOT NULL,
                description TEXT,
                confidence REAL NOT NULL DEFAULT 0.5,
                source_kind TEXT NOT NULL DEFAULT 'manual_command',
                source_ref TEXT,
                reason TEXT,
                status TEXT NOT NULL DEFAULT 'active',
                meta_json TEXT,
                UNIQUE(project, user_id, context_path, entity_type, entity_key)
            )
        """,
        "memory_facts": """
            CREATE TABLE IF NOT EXISTS memory_facts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts_created INTEGER NOT NULL,
                ts_updated INTEGER NOT NULL,
                project TEXT NOT NULL,
                user_id TEXT,
                context_path TEXT NOT NULL DEFAULT 'base',
                subject TEXT NOT NULL,
                predicate TEXT NOT NULL,
                object TEXT NOT NULL,
                text TEXT NOT NULL,
                confidence REAL NOT NULL DEFAULT 0.5,
                source_kind TEXT NOT NULL DEFAULT 'consolidation',
                source_ref TEXT,
                reason TEXT,
                status TEXT NOT NULL DEFAULT 'active',
                supersedes_id INTEGER,
                meta_json TEXT
            )
        """,
        "memory_preferences": """
            CREATE TABLE IF NOT EXISTS memory_preferences (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts_created INTEGER NOT NULL,
                ts_updated INTEGER NOT NULL,
                project TEXT NOT NULL,
                user_id TEXT,
                context_path TEXT NOT NULL DEFAULT 'base',
                preference_key TEXT NOT NULL,
                preference_value TEXT NOT NULL,
                strength REAL NOT NULL DEFAULT 0.5,
                scope TEXT NOT NULL DEFAULT 'user',
                confidence REAL NOT NULL DEFAULT 0.5,
                source_kind TEXT NOT NULL DEFAULT 'user_explicit',
                source_ref TEXT,
                reason TEXT,
                status TEXT NOT NULL DEFAULT 'active',
                meta_json TEXT
            )
        """,
        "memory_goals": """
            CREATE TABLE IF NOT EXISTS memory_goals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts_created INTEGER NOT NULL,
                ts_updated INTEGER NOT NULL,
                project TEXT NOT NULL,
                user_id TEXT,
                context_path TEXT NOT NULL DEFAULT 'base',
                title TEXT NOT NULL,
                description TEXT,
                status TEXT NOT NULL DEFAULT 'active',
                priority REAL NOT NULL DEFAULT 0.5,
                horizon TEXT,
                parent_goal_id INTEGER,
                source_kind TEXT NOT NULL DEFAULT 'consolidation',
                source_ref TEXT,
                reason TEXT,
                confidence REAL NOT NULL DEFAULT 0.5,
                meta_json TEXT
            )
        """,
        "memory_relationships": """
            CREATE TABLE IF NOT EXISTS memory_relationships (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts_created INTEGER NOT NULL,
                ts_updated INTEGER NOT NULL,
                project TEXT NOT NULL,
                user_id TEXT,
                context_path TEXT NOT NULL DEFAULT 'base',
                src_type TEXT NOT NULL,
                src_id INTEGER NOT NULL,
                relation TEXT NOT NULL,
                dst_type TEXT NOT NULL,
                dst_id INTEGER NOT NULL,
                confidence REAL NOT NULL DEFAULT 0.5,
                source_kind TEXT NOT NULL DEFAULT 'consolidation',
                source_ref TEXT,
                reason TEXT,
                status TEXT NOT NULL DEFAULT 'active',
                meta_json TEXT
            )
        """,
        "memory_project_states": """
            CREATE TABLE IF NOT EXISTS memory_project_states (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts_created INTEGER NOT NULL,
                ts_updated INTEGER NOT NULL,
                project TEXT NOT NULL,
                context_path TEXT NOT NULL DEFAULT 'base',
                state_key TEXT NOT NULL,
                state_value TEXT NOT NULL,
                confidence REAL NOT NULL DEFAULT 0.5,
                source_kind TEXT NOT NULL DEFAULT 'project_audit',
                source_ref TEXT,
                reason TEXT,
                status TEXT NOT NULL DEFAULT 'active',
                meta_json TEXT,
                UNIQUE(project, context_path, state_key)
            )
        """,
        "memory_links": """
            CREATE TABLE IF NOT EXISTS memory_links (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts_created INTEGER NOT NULL,
                project TEXT NOT NULL,
                user_id TEXT,
                src_kind TEXT NOT NULL,
                src_id INTEGER NOT NULL,
                link_type TEXT NOT NULL,
                dst_kind TEXT NOT NULL,
                dst_id INTEGER NOT NULL,
                weight REAL NOT NULL DEFAULT 0.5,
                reason TEXT,
                meta_json TEXT
            )
        """,
        "memory_consolidation_runs": """
            CREATE TABLE IF NOT EXISTS memory_consolidation_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts_start INTEGER NOT NULL,
                ts_end INTEGER,
                project TEXT NOT NULL,
                user_id TEXT,
                context_path TEXT NOT NULL DEFAULT 'base',
                input_window_json TEXT,
                created_counts_json TEXT,
                updated_counts_json TEXT,
                conflicts_json TEXT,
                status TEXT NOT NULL DEFAULT 'started',
                model TEXT,
                meta_json TEXT
            )
        """,
    }


def ensure_typed_memory_schema(project: str) -> None:
    ddl_map = memory_schema_tables()

    def _do() -> None:
        conn = dbi.db_conn(project)
        try:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA synchronous=NORMAL;")
            conn.execute("PRAGMA busy_timeout=10000;")
            for table in TYPED_MEMORY_TABLES:
                conn.execute(ddl_map[table])

            conn.execute("CREATE INDEX IF NOT EXISTS idx_memory_entities_scope ON memory_entities(project, user_id, context_path, entity_type, status)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_memory_facts_scope ON memory_facts(project, user_id, context_path, status, confidence)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_memory_facts_spo ON memory_facts(project, subject, predicate, object)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_memory_preferences_scope ON memory_preferences(project, user_id, context_path, status)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_memory_goals_scope ON memory_goals(project, user_id, context_path, status, priority)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_memory_relationships_src ON memory_relationships(project, src_type, src_id, relation, status)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_memory_relationships_dst ON memory_relationships(project, dst_type, dst_id, relation, status)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_memory_project_states_scope ON memory_project_states(project, context_path, status)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_memory_links_src ON memory_links(project, src_kind, src_id, link_type)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_memory_links_dst ON memory_links(project, dst_kind, dst_id, link_type)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_memory_consolidation_runs_scope ON memory_consolidation_runs(project, user_id, context_path, status)")

            conn.commit()
        finally:
            conn.close()

    dbi._db_write_retry(_do)
