"""The catalogue of topics a person has talked about, built from the digests."""

import json
import re
from typing import Optional, List, Dict, Any, Callable

from foundation_runtime import _uid
from infra.db import db_conn


def parse_topics(value: Any) -> List[str]:
    """Topics of one digest row, whatever form the row carries.

    This runtime stores `memory_digests.topics` as a JSON array; rows written earlier hold the
    topic as plain text ('автопилот') or as a separated list ('пчёлы, пасека'). Reading only JSON
    raised on those rows and dropped the whole topic catalog from the prompt, so both forms are
    parsed: JSON array when it decodes, else split on , ; | (a single word is one topic).
    """
    if isinstance(value, (list, tuple)):
        return [str(v).strip() for v in value if str(v).strip()]
    text = str(value or "").strip()
    if not text:
        return []
    try:
        decoded = json.loads(text)
    except Exception:  # noqa: BLE001  plain text is not JSON
        decoded = None
    if isinstance(decoded, list):
        return [str(v).strip() for v in decoded if str(v).strip()]
    if isinstance(decoded, str) and decoded.strip():
        return [decoded.strip()]
    return [part.strip() for part in re.split(r"[,;|]+", text) if part.strip()]


def parse_topic_ids(value: Any) -> List[int]:
    """Digest ids of one topic row, as stored: JSON array of ints, or plain '5' / '5,6'."""
    if isinstance(value, (list, tuple)):
        return [int(v) for v in value if str(v).strip()]
    text = str(value or "").strip()
    if not text:
        return []
    try:
        decoded = json.loads(text)
    except Exception:  # noqa: BLE001  plain text is not JSON
        decoded = None
    if isinstance(decoded, (int, float)):
        return [int(decoded)]
    if isinstance(decoded, list):
        return [int(v) for v in decoded if str(v).strip()]
    return [int(part) for part in re.split(r"[,;|]+", text) if part.strip().isdigit()]


def normalize_topic_name(name: str) -> str:
    """Merge key only: lowercase, trim edges, multiple spaces -> one, 'ё' -> 'е'.
    The human spelling of a topic is kept as it was first seen (see first_seen_spellings)."""
    return ' '.join(name.lower().replace('ё', 'е').split())


def first_seen_spellings(project: str, user_id: str) -> Dict[str, str]:
    """normalized merge key -> the first spelling of that topic as it was written
    (digests ordered by created_ts, id), so 'Пчёлы' stays 'Пчёлы' for display."""
    user_id = _uid(user_id)
    conn = db_conn(project)
    try:
        return _first_seen_spellings(conn, project, user_id)
    finally:
        conn.close()


def _first_seen_spellings(conn, project: str, user_id: str) -> Dict[str, str]:
    spellings: Dict[str, str] = {}
    rows = conn.execute("""
        SELECT topics FROM memory_digests
        WHERE project=? AND user_id=?
        ORDER BY created_ts ASC, id ASC
    """, (project, user_id)).fetchall()
    for row in rows:
        for topic in parse_topics(row['topics']):
            key = normalize_topic_name(topic)
            if key and key not in spellings:
                spellings[key] = topic.strip()
    return spellings


def rebuild_topics(project: str, user_id: str, *, summarize_topic: Optional[Callable] = None) -> int:
    """
    Rebuilds the whole topic catalog for one user: exactly one row per normalized topic.
    Accepts optional summarize_topic(digests: list[dict]) -> dict(title, summary).
    importance = max of its digests; digest_ids_json = all its digests ascending by id;
    title = the normalized merge key, the human spelling is available via first_seen_spellings;
    description = from summarize_topic if given, else up to 3 distinct summaries ordered by
    importance desc (newer id wins ties), joined with '; ', at most 300 chars.
    Returns number of topics. Repeated calls give the same result.
    """
    user_id = _uid(user_id)
    conn = db_conn(project)
    try:
        # Get all digests for this project/user
        rows = conn.execute("""
            SELECT id, project, user_id, context_path, episode_id_first, episode_id_last,
                   summary, topics, importance, created_ts
            FROM memory_digests
            WHERE project=? AND user_id=?
            ORDER BY created_ts ASC, id ASC
        """, (project, user_id)).fetchall()

        # Group digests by normalized topic
        topic_to_digests = {}

        for row in rows:
            topics = parse_topics(row['topics'])
            digest = {
                'id': row['id'],
                'project': row['project'],
                'user_id': row['user_id'],
                'context_path': row['context_path'],
                'episode_id_first': row['episode_id_first'],
                'episode_id_last': row['episode_id_last'],
                'summary': row['summary'],
                'topics': topics,
                'importance': row['importance'],
                'created_ts': row['created_ts'],
            }

            for topic in topics:
                key = normalize_topic_name(topic)
                if key not in topic_to_digests:
                    topic_to_digests[key] = []
                topic_to_digests[key].append(digest)

        # Full rebuild: memory_topics is derived data, stale/unnormalized rows are dropped
        conn.execute("DELETE FROM memory_topics WHERE project=? AND user_id=?", (project, user_id))

        for topic, digests in sorted(topic_to_digests.items()):
            # Description: callback wins, else top-3 distinct summaries by importance desc
            # (newer digest on tie), joined with '; ', capped at 300 chars
            if summarize_topic is not None:
                summary_result = summarize_topic(digests)
                summary = summary_result.get('summary', '')
            else:
                ordered = sorted(digests, key=lambda d: (-d['importance'], -d['id']))
                distinct = []
                for d in ordered:
                    if d['summary'] and d['summary'] not in distinct:
                        distinct.append(d['summary'])
                        if len(distinct) >= 3:
                            break
                summary = '; '.join(distinct)

            if len(summary) > 300:
                summary = summary[:300]

            # importance = max of its digests
            importance = max(d['importance'] for d in digests)

            # All digest IDs for this topic, ascending
            digest_ids = sorted(d['id'] for d in digests)
            digest_ids_json = json.dumps(digest_ids)

            conn.execute("""
                INSERT INTO memory_topics 
                (project, user_id, context_path, title, summary, digest_ids_json, importance)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (project, user_id, 'base', topic, summary, digest_ids_json, importance))

        conn.commit()
        return len(topic_to_digests)

    finally:
        conn.close()


def list_topics(project: str, user_id: str, *, limit: int = 20) -> List[Dict[str, Any]]:
    """Returns list of topics ordered by importance desc; ties: the topic whose newest
    digest (larger max digest id) comes first. Each entry contains at least:
    title, summary, importance, digest_ids; display_title = the spelling as first written."""
    user_id = _uid(user_id)
    conn = db_conn(project)
    try:
        rows = conn.execute("""
            SELECT id, project, user_id, context_path, title, summary, digest_ids_json, importance, created_ts
            FROM memory_topics
            WHERE project=? AND user_id=?
        """, (project, user_id)).fetchall()
        spellings = _first_seen_spellings(conn, project, user_id)

        topics = [
            {
                'title': row['title'],
                'display_title': spellings.get(normalize_topic_name(row['title']), row['title']),
                'summary': row['summary'],
                'importance': row['importance'],
                'digest_ids': parse_topic_ids(row['digest_ids_json']),
            }
            for row in rows
        ]

        topics.sort(key=lambda t: (-t['importance'], -max(t['digest_ids'] or [0])))
        return topics[:limit]

    finally:
        conn.close()