#!/usr/bin/env python3
"""Who lives in this home, and who said what.

One shared project memory for a family: every fact stays attributed to the person
who said it (user_id = device identity of that person). Members are read from
``projects/<project>/family.json``; if the file is missing the project has only
the owner.

It only reads: facts are written by memory_typed_runtime.
"""

from __future__ import annotations

import json
import pathlib
from datetime import date
from typing import Any, Dict, List

import cepuk_settings_runtime
import infra.db as dbi
from core_context import project_dir
from foundation_runtime import OWNER_USER_ID, _p, _uid
from memory_schema_runtime import ensure_typed_memory_schema

# Used only when family.json is missing or unreadable: somebody lives here, the name is not known.
DEFAULT_MEMBERS: Dict[str, Dict[str, str]] = {OWNER_USER_ID: {"name": "", "role": "owner"}}
# How an owner without a written name is called.
OWNER_WORDS = {"ru": "хозяин", "de": "Besitzer", "en": "owner"}

FAMILY_FILE_NAME = "family.json"

BABY_YEARS = 3
CHILD_YEARS = 14
_CHILD_ROLES = ("child", "daughter", "son")


def family_path(project: str) -> pathlib.Path:
    return project_dir(_p(project)) / FAMILY_FILE_NAME


def members(project: str) -> Dict[str, Any]:
    path = family_path(project)
    if not path.is_file():
        return dict(DEFAULT_MEMBERS)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return dict(DEFAULT_MEMBERS)
    if not isinstance(raw, dict):
        return dict(DEFAULT_MEMBERS)
    out: Dict[str, Any] = {}
    for key, entry in raw.items():
        uid = _uid(str(key))
        if not uid:
            continue
        out[uid] = entry if isinstance(entry, dict) else {"name": str(entry), "role": ""}
    return out or dict(DEFAULT_MEMBERS)


def display_name(project: str, user_id: str, language: str = "") -> str:
    """The name for people to read; without a language it is the one of the home."""
    uid = _uid(user_id)
    entry = members(project).get(uid)
    name = str((entry or {}).get("name") or "").strip()
    if not name and uid == OWNER_USER_ID:
        return OWNER_WORDS.get(language or cepuk_settings_runtime.language(), OWNER_WORDS["en"])
    return name or uid


def known_name(project: str, user_id: str) -> str:
    """The name written in family.json, "" when nobody wrote one: an id or "owner" is not a name."""
    entry = members(project).get(_uid(user_id))
    name = str((entry or {}).get("name") or "").strip()
    return "" if name.lower() in {word.lower() for word in OWNER_WORDS.values()} else name


def person_kind(entry: Any, today: date) -> str:
    """"baby", "child" or "adult": by the birthday, and by the role when none is written."""
    entry = entry if isinstance(entry, dict) else {}
    try:
        born = date.fromisoformat(str(entry.get("birthday") or "").strip())
    except ValueError:
        role = str(entry.get("role") or "").strip().lower()
        return "baby" if role == "baby" else "child" if role in _CHILD_ROLES else "adult"
    years = today.year - born.year - ((today.month, today.day) < (born.month, born.day))
    return "baby" if years < BABY_YEARS else "child" if years < CHILD_YEARS else "adult"


def home_kinds(project: str, today: date) -> List[str]:
    """Who lives in this home, each kind once; the person who asks is always there."""
    found = {person_kind(entry, today) for entry in members(project).values()} | {"adult"}
    return [kind for kind in ("adult", "child", "baby") if kind in found]


def family_facts(project: str, for_user_id: str, limit: int = 20) -> List[str]:
    """Active profile facts of the OTHER family members, as '<display name>: <text>'."""
    project_name = _p(project)
    uid = _uid(for_user_id)
    others = sorted(m for m in members(project) if m != uid)
    if not others:
        return []

    ensure_typed_memory_schema(project_name)
    conn = dbi.db_conn(project_name)
    try:
        found: List[Any] = []
        for member in others:
            for row in conn.execute(
                "SELECT user_id, confidence, id, text FROM memory_facts "
                "WHERE project=? AND user_id=? AND subject='user' AND status='active' "
                "AND predicate NOT LIKE 'lesson:%' "
                "ORDER BY confidence DESC, id DESC LIMIT ?",
                (project_name, member, int(limit)),
            ).fetchall():
                found.append(row)
        found.sort(key=lambda r: (float(r["confidence"]), int(r["id"])), reverse=True)
        return [f"{display_name(project_name, r['user_id'])}: {r['text']}" for r in found[:int(limit)]]
    finally:
        conn.close()
