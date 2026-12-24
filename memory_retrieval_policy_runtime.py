#!/usr/bin/env python3
"""Chooses which entries of the lasting memory reach the model, in which order and how many. It only
reads.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

import memory_governance_runtime as gov
import memory_typed_runtime as typed


DEFAULT_LIMITS: Dict[str, int] = {
    "preferences": 8,
    "project_states": 8,
    "goals": 8,
    "facts": 12,
    "entities": 6,
    "max_chars": 4000,
}

# Rows fetched per kind before ranking. Storage helpers return the newest rows
# first, so fetching only `limit` rows would let any newer low-confidence rows
# push older high-confidence ones (e.g. the owner profile) out of the packet.
CANDIDATE_POOL_SIZE = 200


def retrieval_limits(overrides: Optional[Dict[str, int]] = None) -> Dict[str, int]:
    limits = dict(DEFAULT_LIMITS)
    for key, value in (overrides or {}).items():
        if key not in limits:
            continue
        try:
            n = int(value)
        except Exception:
            continue
        limits[key] = max(0, min(n, 10000 if key == "max_chars" else 100))
    return limits


def _float(row: Dict[str, Any], key: str, default: float = 0.0) -> float:
    try:
        return float(row.get(key, default) or default)
    except Exception:
        return default


def _int(row: Dict[str, Any], key: str, default: int = 0) -> int:
    try:
        return int(row.get(key, default) or default)
    except Exception:
        return default


def _candidate_limit(limit: int) -> int:
    return max(int(limit), CANDIDATE_POOL_SIZE)


def rank_typed_memory_rows(kind: str, rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    k = gov.normalize_memory_kind(kind)
    active = [r for r in rows if gov.can_retrieve_row(r)]

    if k == "preference":
        return sorted(active, key=lambda r: (_float(r, "strength"), _float(r, "confidence"), _int(r, "id")), reverse=True)

    if k == "goal":
        return sorted(active, key=lambda r: (_float(r, "priority"), _float(r, "confidence"), _int(r, "id")), reverse=True)

    if k in {"project_state", "fact", "entity"}:
        return sorted(active, key=lambda r: (_float(r, "confidence"), _int(r, "id")), reverse=True)

    return sorted(active, key=lambda r: _int(r, "id"), reverse=True)


PROJECT_FACT_QUOTA = 4


def _apply_project_fact_quota(ranked: List[Dict[str, Any]], limit: int) -> List[Dict[str, Any]]:
    """Keep up to PROJECT_FACT_QUOTA project-knowledge facts (source_kind=project_audit) in the packet.

    Owner/profile facts usually have higher confidence and would otherwise fill every slot.
    Unused project slots go back to the other facts; ranking order is preserved within each group.
    """
    project = [f for f in ranked if (f.get("source_kind") or "") == "project_audit"]
    other = [f for f in ranked if (f.get("source_kind") or "") != "project_audit"]
    take_project = min(len(project), PROJECT_FACT_QUOTA, limit)
    take_other = min(len(other), limit - take_project)
    take_project = min(len(project), limit - take_other)
    return other[:take_other] + project[:take_project]


def collect_typed_memory_packet(
    project: str,
    *,
    user_id: Optional[str] = None,
    context_path: Optional[str] = None,
    query: Optional[str] = None,
    limits: Optional[Dict[str, int]] = None,
    scope: str = "exact",
) -> Dict[str, Any]:
    lim = retrieval_limits(limits)

    if scope != "exact":
        return {
            "project": project,
            "user_id": user_id,
            "context_path": context_path,
            "query": query,
            "scope": scope,
            "preferences": [],
            "project_states": [],
            "goals": [],
            "facts": [],
            "entities": [],
            "counts": {
                "preferences": 0,
                "project_states": 0,
                "goals": 0,
                "facts": 0,
                "entities": 0,
            },
            "policy": {
                "status": "unsupported_scope",
                "supported_scope": "exact",
                "retrievable_statuses": gov.RETRIEVABLE_STATUSES,
            },
        }

    preferences = rank_typed_memory_rows(
        "preference",
        typed.list_preferences(project, user_id=user_id, context_path=context_path, status="active", limit=_candidate_limit(lim["preferences"])),
    )[: lim["preferences"]]

    project_states = rank_typed_memory_rows(
        "project_state",
        typed.list_project_states(project, context_path=context_path, status="active", limit=_candidate_limit(lim["project_states"])),
    )[: lim["project_states"]]

    goals = rank_typed_memory_rows(
        "goal",
        typed.list_goals(project, user_id=user_id, context_path=context_path, status="active", limit=_candidate_limit(lim["goals"])),
    )[: lim["goals"]]

    facts = _apply_project_fact_quota(
        rank_typed_memory_rows(
            "fact",
            typed.list_facts(project, user_id=user_id, context_path=context_path, status="active", limit=_candidate_limit(lim["facts"])),
        ),
        lim["facts"],
    )

    entities = rank_typed_memory_rows(
        "entity",
        typed.list_entities(project, user_id=user_id, context_path=context_path, status="active", limit=_candidate_limit(lim["entities"])),
    )[: lim["entities"]]

    return {
        "project": project,
        "user_id": user_id,
        "context_path": context_path,
        "query": query,
        "scope": scope,
        "preferences": preferences,
        "project_states": project_states,
        "goals": goals,
        "facts": facts,
        "entities": entities,
        "counts": {
            "preferences": len(preferences),
            "project_states": len(project_states),
            "goals": len(goals),
            "facts": len(facts),
            "entities": len(entities),
        },
        "policy": {
            "status": "ok",
            "scope": "exact",
            "retrievable_statuses": gov.RETRIEVABLE_STATUSES,
            "limits": lim,
        },
    }


def _append_line(lines: List[str], line: str, max_chars: int) -> bool:
    if sum(len(x) + 1 for x in lines) + len(line) + 1 > max_chars:
        return False
    lines.append(line)
    return True


def format_typed_memory_packet(packet: Dict[str, Any], *, max_chars: int = 4000) -> str:
    try:
        budget = max(0, int(max_chars))
    except Exception:
        budget = 4000

    if budget <= 0:
        return ""

    if not packet or (packet.get("policy") or {}).get("status") != "ok":
        return ""

    lines: List[str] = []
    _append_line(lines, "Typed Memory (active, scoped):", budget)

    preferences = packet.get("preferences") or []
    if preferences:
        _append_line(lines, "Preferences:", budget)
        for r in preferences:
            line = f"- {r.get('preference_key')}={r.get('preference_value')} (confidence={r.get('confidence')})"
            if not _append_line(lines, line, budget):
                return "\n".join(lines)

    states = packet.get("project_states") or []
    if states:
        _append_line(lines, "Project State:", budget)
        for r in states:
            line = f"- {r.get('state_key')}={r.get('state_value')} (confidence={r.get('confidence')})"
            if not _append_line(lines, line, budget):
                return "\n".join(lines)

    goals = packet.get("goals") or []
    if goals:
        _append_line(lines, "Goals:", budget)
        for r in goals:
            title = r.get("title")
            desc = r.get("description")
            line = f"- {title}"
            if desc:
                line += f" — {desc}"
            if not _append_line(lines, line, budget):
                return "\n".join(lines)

    facts = packet.get("facts") or []
    if facts:
        _append_line(lines, "Facts:", budget)
        for r in facts:
            line = f"- {r.get('subject')} {r.get('predicate')} {r.get('object')}"
            text = r.get("text")
            if text:
                line += f" — {text}"
            if not _append_line(lines, line, budget):
                return "\n".join(lines)

    entities = packet.get("entities") or []
    if entities:
        _append_line(lines, "Entities:", budget)
        for r in entities:
            line = f"- {r.get('entity_type')}:{r.get('entity_key')} = {r.get('display_name')}"
            if not _append_line(lines, line, budget):
                return "\n".join(lines)

    if len(lines) == 1:
        return ""

    return "\n".join(lines)
