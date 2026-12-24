#!/usr/bin/env python3
"""The rules of forgetting: what is erased, what is only set aside, and what may still be recalled.
It touches no data itself.
"""

from __future__ import annotations

from typing import Any, Dict, Optional

import memory_types_runtime as mt


RETRIEVABLE_STATUSES = ["active"]


MEMORY_KIND_ALIASES = {
    "entities": "entity",
    "memory_entity": "entity",
    "memory_entities": "entity",

    "facts": "fact",
    "memory_fact": "fact",
    "memory_facts": "fact",

    "prefs": "preference",
    "pref": "preference",
    "preferences": "preference",
    "memory_preference": "preference",
    "memory_preferences": "preference",

    "goals": "goal",
    "memory_goal": "goal",
    "memory_goals": "goal",

    "relationships": "relationship",
    "memory_relationship": "relationship",
    "memory_relationships": "relationship",

    "project_state": "project_state",
    "project_states": "project_state",
    "memory_project_state": "project_state",
    "memory_project_states": "project_state",

    "link": "memory_link",
    "links": "memory_link",
    "memory_links": "memory_link",

    "consolidation": "consolidation_run",
    "consolidation_runs": "consolidation_run",
    "memory_consolidation_run": "consolidation_run",
    "memory_consolidation_runs": "consolidation_run",

    "semantic": "semantic_note",
    "semantic_notes": "semantic_note",
    "note": "semantic_note",
    "notes": "semantic_note",

    "summary": "session_summary",
    "session_summaries": "session_summary",

    "episode": "episode",
    "episodes": "episode",
}

FORGET_MODE_ALIASES = {
    "soft": "soft",
    "forget": "soft",

    "archive": "archive",
    "archived": "archive",

    "retract": "retract",
    "retracted": "retract",

    "stale": "stale",
    "obsolete": "stale",

    "dispute": "dispute",
    "disputed": "dispute",

    "purge": "purge",
    "hard": "purge",
    "delete": "purge",
    "permanent": "purge",
    "permanently": "purge",
}

DEFAULT_FORGET_STATUS_BY_KIND = {
    "entity": "archived",
    "fact": "retracted",
    "preference": "retracted",
    "goal": "abandoned",
    "relationship": "archived",
    "project_state": "archived",
    "memory_link": None,
    "consolidation_run": "archived",
    "semantic_note": None,
    "session_summary": None,
    "episode": None,
}

MODE_STATUS_OVERRIDES = {
    "archive": "archived",
    "retract": "retracted",
    "stale": "stale",
    "dispute": "disputed",
}


def normalize_memory_kind(value: str) -> str:
    raw = (value or "").strip().lower().replace("-", "_").replace(" ", "_")
    if not raw:
        return ""
    if raw in MEMORY_KIND_ALIASES:
        return MEMORY_KIND_ALIASES[raw]
    if raw in mt.MEMORY_KINDS:
        return raw
    return raw


def normalize_forget_mode(value: Optional[str]) -> str:
    raw = (value or "soft").strip().lower().replace("-", "_").replace(" ", "_")
    return FORGET_MODE_ALIASES.get(raw, "soft")


def is_hard_delete_mode(mode: Optional[str]) -> bool:
    return normalize_forget_mode(mode) == "purge"


def forget_status_for_kind(kind: str, mode: str = "soft") -> Optional[str]:
    k = normalize_memory_kind(kind)
    m = normalize_forget_mode(mode)

    if m == "purge":
        return None

    if m in MODE_STATUS_OVERRIDES:
        status = MODE_STATUS_OVERRIDES[m]
        if k == "goal" and status in mt.GOAL_STATUSES:
            return status
        if status in mt.MEMORY_STATUSES:
            return status
        return DEFAULT_FORGET_STATUS_BY_KIND.get(k)

    return DEFAULT_FORGET_STATUS_BY_KIND.get(k)


def is_retrievable_status(status: Optional[str]) -> bool:
    return (status or "").strip().lower() in RETRIEVABLE_STATUSES


def can_retrieve_row(row: Dict[str, Any]) -> bool:
    return is_retrievable_status(str((row or {}).get("status") or ""))
