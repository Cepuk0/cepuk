"""Turns older parts of the talks into short digests, so that they can still be recalled later."""

import json
from typing import Optional, List, Dict, Any
from datetime import datetime

from foundation_runtime import _uid
from infra.db import db_conn
from main_parsing_runtime import parse_model_json
from memory_secrets_runtime import redact_secrets
from memory_topics_runtime import parse_topics
from infra.tool_runtime import ollama_chat


def llm_summarize(text: str) -> dict:
    """
    Summarize text using LLM and return structured result with summary, topics and importance.
    Returns dict with keys: summary, topics (list), importance (0.0-1.0)
    """
    # Truncate text to ~12000 characters
    if len(text) > 12000:
        text = text[:12000]
    
    messages = [
        {
            "role": "system",
            "content": (
                "You keep the diary of a home assistant. Read the text and return ONLY JSON: "
                '{"summary": "1-3 sentences: what it was about and what was decided", '
                '"topics": ["one", "two"], "importance": 0.0-1.0}\n'
                "Do not retell code or logs. Topics are short lower-case key words, 1 to 5 of them. "
                "Write in the language the person uses in the text.")
        },
        {
            "role": "user",
            "content": text
        }
    ]
    
    try:
        response = ollama_chat(messages)
        
        result = parse_model_json(response) or {}
        return {
            'summary': result.get('summary') or text[:300],
            'topics': result.get('topics') or [],
            'importance': max(0.0, min(1.0, result.get('importance', 0.5))),
        }
    except Exception:
        # If model is not available or any error occurs, return fallback
        return {
            'summary': text[:300],
            'topics': [],
            'importance': 0.5
        }


def build_digests(project: str, user_id: str, *, session_id: Optional[str] = None, chunk_size: int = 20, min_age_seconds: int = 3600, summarize=None, max_digests: Optional[int] = None) -> int:
    """
    Build digests from cool (older than min_age_seconds) episodes.
    Idempotent: repeated calls with the same params create 0 new digests.
    max_digests: create at most this many digests in this call (catch-up in portions);
    None -> no limit. The rest of the uncovered episodes stay for the next call.
    Returns number of digests created.
    """
    user_id = _uid(user_id)
    conn = db_conn(project)
    try:
        now_ts = int(datetime.now().timestamp())
        min_age_ts = now_ts - min_age_seconds
        ctx_path = session_id or 'base'

        # Exclude episodes already covered by ANY existing digest range for this project/user
        sql = """
            SELECT id, ts, role, content, session_id
            FROM episodes
            WHERE user_id = ?
            AND ts < ?
            AND id NOT IN (
                SELECT e2.id
                FROM episodes e2
                JOIN memory_digests md
                  ON e2.id BETWEEN md.episode_id_first AND md.episode_id_last
                WHERE md.project = ? AND md.user_id = ? AND md.context_path = ?
            )
        """
        params: list = [user_id, min_age_ts, project, user_id, ctx_path]

        if session_id is not None:
            sql += " AND session_id = ?"
            params.append(session_id)

        sql += " ORDER BY ts ASC"

        rows = conn.execute(sql, params).fetchall()
        # service lines (old «Uploaded to …»/`[upload]` pairs) are not turns of the person:
        # they never enter a digest
        from memory_runtime import is_service_episode

        rows = [r for r in rows if not is_service_episode(r["content"])]

        if not rows:
            return 0

        created_count = 0

        for i in range(0, len(rows), chunk_size):
            if max_digests is not None and created_count >= max_digests:
                # Portion limit reached: the remaining uncovered episodes wait for the next call.
                break
            chunk = rows[i:i + chunk_size]
            if not chunk:
                continue

            first_id = chunk[0]['id']
            last_id = chunk[-1]['id']

            chunk_text = "\n".join(f"[{r['role']}]: {r['content']}" for r in chunk)
            chunk_text = redact_secrets(chunk_text)

            if summarize is None:
                result = llm_summarize(chunk_text)
                summary = result.get('summary', '')
                topics = result.get('topics', [])
                importance = result.get('importance', 0.5)
            else:
                result = summarize(chunk_text)
                summary = result.get('summary', '')
                topics = result.get('topics', [])
                importance = result.get('importance', 0.5)

            conn.execute("""
                INSERT INTO memory_digests
                (project, user_id, context_path, episode_id_first, episode_id_last, summary, topics, importance)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (project, user_id, ctx_path, first_id, last_id,
                  summary, json.dumps(topics, ensure_ascii=False), importance))

            conn.commit()
            created_count += 1

        return created_count

    finally:
        conn.close()


def list_digests(project: str, user_id: str, *, limit: int = 10) -> List[Dict[str, Any]]:
    """The digests of one person, newest first."""
    conn = db_conn(project)
    try:
        rows = conn.execute("""
            SELECT id, project, user_id, context_path, episode_id_first, episode_id_last,
                   summary, topics, importance, created_ts
            FROM memory_digests
            WHERE project=? AND user_id=?
            ORDER BY created_ts DESC, id DESC LIMIT ?
        """, (project, _uid(user_id), limit)).fetchall()
        return [{**dict(row), "topics": parse_topics(row["topics"])} for row in rows]
    finally:
        conn.close()


def demote_unused(project: str, user_id: str, *, older_than_days: int = 30, factor: float = 0.9, floor: float = 0.05) -> int:
    """
    Demote importance of digests and topics that haven't been recalled recently.
    
    Digests and topics where COALESCE(last_recalled_ts, created_ts) is older than
    older_than_days get importance = max(floor, importance * factor).
    
    Returns number of records modified (not counting records already at floor).
    """
    user_id = _uid(user_id)
    conn = db_conn(project)
    try:
        # Calculate timestamp threshold (older_than_days ago)
        now = int(datetime.now().timestamp())
        threshold_ts = now - (older_than_days * 24 * 3600)
        
        # Update memory_digests
        rows_updated_digests = conn.execute("""
            UPDATE memory_digests 
            SET importance = max(?, importance * ?)
            WHERE project=? AND user_id=?
            AND COALESCE(last_recalled_ts, created_ts) < ?
            AND importance > ?
        """, (floor, factor, project, user_id, threshold_ts, floor)).rowcount
        
        # Update memory_topics
        rows_updated_topics = conn.execute("""
            UPDATE memory_topics 
            SET importance = max(?, importance * ?)
            WHERE project=? AND user_id=?
            AND COALESCE(last_recalled_ts, created_ts) < ?
            AND importance > ?
        """, (floor, factor, project, user_id, threshold_ts, floor)).rowcount
        
        conn.commit()
        
        return rows_updated_digests + rows_updated_topics
    finally:
        conn.close()
