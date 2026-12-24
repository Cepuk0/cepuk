#!/usr/bin/env python3
"""The vocabulary of the lasting memory: the kinds, statuses and sources an entry may have."""

from __future__ import annotations

from typing import Dict, List


MEMORY_KINDS: List[str] = [
    "entity",
    "fact",
    "preference",
    "goal",
    "relationship",
    "project_state",
    "memory_link",
    "consolidation_run",
    "episode",
    "session_summary",
    "semantic_note",
]

ENTITY_TYPES: List[str] = [
    "user",
    "agent",
    "project",
    "person",
    "organization",
    "tool",
    "file",
    "module",
    "concept",
    "task",
    "goal",
    "system",
    "location",
    "artifact",
]

FACT_PREDICATES: List[str] = [
    "is",
    "has",
    "uses",
    "owns",
    "works_as",
    "works_on",
    "prefers",
    "needs",
    "learns",
    "knows",
    "contains",
    "depends_on",
    "belongs_to",
    "replaces",
    "supersedes",
    "conflicts_with",
    "supports",
]

PREFERENCE_SCOPES: List[str] = [
    "user",
    "project",
    "session",
    "family",
    "global",
]

GOAL_STATUSES: List[str] = [
    "active",
    "paused",
    "completed",
    "abandoned",
    "superseded",
    "blocked",
]

GOAL_HORIZONS: List[str] = [
    "immediate",
    "short",
    "medium",
    "long",
    "life",
]

MEMORY_STATUSES: List[str] = [
    "active",
    "stale",
    "disputed",
    "retracted",
    "archived",
]

SOURCE_KINDS: List[str] = [
    "user_explicit",
    "user_implicit",
    "assistant_observed",
    "tool_result",
    "project_audit",
    "uploaded_file",
    "consolidation",
    "manual_command",
    "system_generated",
]

RELATION_TYPES: List[str] = [
    "supports",
    "contradicts",
    "depends_on",
    "belongs_to",
    "part_of",
    "causes",
    "blocks",
    "enables",
    "supersedes",
    "related_to",
    "applies_to",
    "derived_from",
]

LINK_TYPES: List[str] = [
    "produced",
    "consolidated_into",
    "source_of",
    "supports",
    "contradicts",
    "mentions",
    "derived_from",
    "belongs_to",
    "related_to",
]

CONFIDENCE_BANDS: Dict[str, float] = {
    "weak_inference": 0.2,
    "probable": 0.5,
    "strong": 0.8,
    "explicit_or_verified": 1.0,
}

CONSOLIDATION_STATUSES: List[str] = [
    "started",
    "dry_run",
    "completed",
    "failed",
    "canceled",
]

DEFAULT_MEMORY_STATUS = "active"
DEFAULT_SOURCE_KIND = "consolidation"
DEFAULT_CONFIDENCE = CONFIDENCE_BANDS["probable"]


def is_valid_memory_status(value: str) -> bool:
    return value in MEMORY_STATUSES


def is_valid_source_kind(value: str) -> bool:
    return value in SOURCE_KINDS


def normalize_confidence(value: float | int | None) -> float:
    if value is None:
        return DEFAULT_CONFIDENCE
    try:
        v = float(value)
    except Exception:
        return DEFAULT_CONFIDENCE
    if v < 0.0:
        return 0.0
    if v > 1.0:
        return 1.0
    return v
