"""New owner statements supersede outdated profile facts.

Example from production: the profile said "the family is expecting a son"; the owner then said the son was born.
Only a note was added, the old fact stayed active and the model counted three children. Here the model gets the
active profile facts with ids plus the owner's message and answers which ids are outdated and what the new facts
are; ids are validated against what it was shown, the old facts become 'stale', the new ones point to them.
"""
import time
from typing import Any, Dict, List, Optional

import infra.db as dbi
import main_parsing_runtime
import memory_typed_runtime as mtr
import speed_journal_runtime
from infra import tool_runtime
from memory_schema_runtime import ensure_typed_memory_schema
from semantic_writeback_runtime import has_assertion


def ollama_chat(messages, **kw):
    """The model call, resolved at call time through the module that owns the transport,
    so whichever `ollama_chat` a test replaces is the one this pass really calls."""
    return tool_runtime.ollama_chat(messages, **kw)

PROMPT = """You update the owner's profile. Below are the CURRENT profile facts (id: text) and a NEW message from the
owner. Decide which facts the message makes outdated or wrong, and which new facts it states.
Answer ONLY JSON: {"supersede": [ids of outdated facts], "new_facts": ["short fact in the owner's language", ...]}
Rules: use only ids from the list, and only of facts the message itself speaks about and contradicts;
every new fact is one natural sentence in the language of the message, as a person would say it, never a key and a value; new facts only from what the owner said about
themselves, their family or home and that stays true (names, place, likes, plans, work), never a request or a question; if nothing changes: {"supersede": [], "new_facts": []}"""

STILL_TRUE_PROMPT = """You keep facts about a person. One EARLIER fact and what the person says NOW are below.
Can the earlier fact still be true today, together with what the person says now? Two statements about different
things are both true. It is not true any more only when the new words say the opposite or a newer state of the same thing.
Answer ONLY JSON: {"both_true": true} or {"both_true": false}"""


def _active_owner_facts(project: str, user_id: str) -> List[tuple]:
    ensure_typed_memory_schema(project)
    conn = dbi.db_conn(project)
    try:
        return conn.execute(
            "SELECT id, text FROM memory_facts WHERE user_id=? AND subject='user' AND status='active' "
            "AND predicate NOT LIKE 'lesson:%' ORDER BY id", (user_id,)).fetchall()
    finally:
        conn.close()


def _ask(system: str, user: str, model: Optional[str]) -> Dict[str, Any]:
    """The JSON of one model call; {} when the model or its answer cannot be used.

    The speed journal measures the call; the hooks sit at the call site, and the model is reached
    through the owning module's attribute, so a test that replaces `tool_runtime.ollama_chat`
    replaces it here too."""
    try:
        speed_journal_runtime.model_call_started()
        call_started = time.perf_counter()
        try:
            raw = ollama_chat([{"role": "system", "content": system}, {"role": "user", "content": user}],
                              model=model)
        finally:
            speed_journal_runtime.model_call_done(time.perf_counter() - call_started)
        return main_parsing_runtime.parse_model_json(raw) or {}
    except Exception:  # noqa: BLE001  a failure of the model changes no fact
        return {}


def _is_outdated(fact: str, user_msg: str, model: Optional[str]) -> bool:
    """A fact goes only when the model, asked about this one pair alone, says so again: picking
    ids from a list, a small model also names facts the message never spoke about."""
    return _ask(STILL_TRUE_PROMPT, f"EARLIER: {fact}\nNOW: {user_msg}", model).get("both_true") is False


def update_owner_facts(project: str, user_id: str, user_msg: str, *, model: Optional[str] = None,
                       add_new: bool = True) -> Dict[str, Any]:
    """`add_new=False`: the statement is already kept in the person's own words, only what it
    makes outdated is looked for."""
    empty: Dict[str, Any] = {"superseded": [], "added": []}
    if not has_assertion(user_msg):
        return empty
    facts = _active_owner_facts(project, user_id)
    if not facts and not add_new:
        return empty
    listing = "\n".join(f"{fid}: {text}" for fid, text in facts) or "(none yet)"
    data = _ask(PROMPT, f"Profile facts:\n{listing}\n\nOwner's new message:\n{user_msg}", model)
    shown = {int(fid): text for fid, text in facts}
    named = [int(x) for x in data.get("supersede") or [] if str(x).lstrip("-").isdigit() and int(x) in shown]
    old = [fid for fid in dict.fromkeys(named) if _is_outdated(shown[fid], user_msg, model)]
    new = [str(x).strip() for x in data.get("new_facts") or [] if isinstance(x, str) and 0 < len(x.strip()) <= 300]
    if not add_new:
        new = []
    for fid in old:
        mtr.update_fact_status(project, fid, "stale", user_id=user_id, reason="superseded by owner statement")
    added = [mtr.add_fact(project, "user", "is", text, text, user_id=user_id, confidence=0.95,
                          source_kind="user_explicit", source_ref="owner_message", reason="owner statement",
                          supersedes_id=old[0] if old else None) for text in new]
    return {"superseded": old, "added": added}
