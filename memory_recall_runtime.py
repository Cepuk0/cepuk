"""Recalls old talks when the question is about the past: digests first, then the words themselves.
"""

import re

from foundation_runtime import _uid
from infra.db import db_conn
from memory_secrets_runtime import redact_secrets
from memory_topics_runtime import parse_topics


_STOP_WORDS = {
    "что", "чего", "это", "этот", "эта", "этом", "когда", "почему", "зачем", "как", "какой", "какая",
    "мы", "нас", "наш", "про", "about", "what", "when", "why", "did", "the", "that", "this",
    "помнишь", "вспомни", "решили", "решение", "раньше", "прошлый", "было", "была", "были",
    "remember", "decide", "decided",
    "wann", "warum", "wieso", "haben", "hatten", "waren", "über", "damals", "erinnerst", "weißt",
    "noch", "entschieden", "beschlossen",
}

_PAST_PATTERNS = [
    r"\bпомнишь\b", r"\bвспомни", r"что\s+(мы\s+)?решили", r"почему\s+мы", r"когда\s+мы",
    r"\bраньше\b", r"в\s+прошлый\s+раз", r"\b(do|can|did)\s+you\s+remember\b", r"\bremember\s+(when|what|how|who|where|why)\b", r"\bdid\s+we\b", r"what\s+did\s+we\s+decide",
]


_SAVE_COMMAND = re.compile(
    r"^\s*(запомни(те)?\b|сохрани(те)?\s+в\s+память\b|remember(\s+that\b|\s+my\b|\s*:)|merke?\s+dir\b)", re.I)


def _is_save_command(message: str) -> bool:
    """A «запомни/remember that/merk dir X» instruction is a save request, never a question
    about the past, even when X itself speaks of the past."""
    return bool(_SAVE_COMMAND.match(message or ""))


def needs_deep_recall(message: str) -> bool:
    low = (message or "").lower()
    if _is_save_command(low):
        return False
    if any(re.search(p, low) for p in _PAST_PATTERNS):
        return True
    # The conversation router may have already decided this message is about the past
    # (the model understood a dated question the rules above do not match). Trust it.
    try:
        import chat_conversation_router_runtime as _router
    except Exception:
        return False
    cached = _router.cached_route(message)
    return bool(cached) and cached.get("route") == "past"


_MONTHS = [
    (1, r"январ|januar|january"), (2, r"феврал|februar|february"), (3, r"март|märz|maerz|march"),
    (4, r"апрел|april"), (5, r"\bма[йяею]\b|\bmai\b|\bmay\b(?!\s+(?:i|we|you|he|she|it|they|be|have)\b)"), (6, r"июн|juni\b|june"), (7, r"июл|juli\b|july"),
    (8, r"август|august"), (9, r"сентябр|september"), (10, r"октябр|oktober|october"),
    (11, r"ноябр|november"), (12, r"декабр|dezember|december"),
]


def parse_time_hint(query, *, now=None):
    import datetime as _dt
    q = (query or "").lower()
    n = _dt.datetime.fromtimestamp(now or _dt.datetime.now().timestamp())
    day0 = _dt.datetime(n.year, n.month, n.day)
    if "вчера" in q or "yesterday" in q or "gestern" in q:
        a = day0 - _dt.timedelta(days=1); return (int(a.timestamp()), int(day0.timestamp()))
    if "сегодня" in q or "today" in q or "heute" in q:
        return (int(day0.timestamp()), int((day0 + _dt.timedelta(days=1)).timestamp()))
    for m, rx in _MONTHS:
        if re.search(rx, q):
            y = n.year if m <= n.month else n.year - 1
            a = _dt.datetime(y, m, 1); b = _dt.datetime(y + (m == 12), m % 12 + 1, 1)
            return (int(a.timestamp()), int(b.timestamp()))
    return None


def _word_stem(word):
    """The beginning a word keeps in its other forms: «автопилот» — «автопилота»."""
    return word[:5] if len(word) >= 6 else word[:4]


def _stems(text):
    return {_word_stem(w) for w in re.findall(r"\w{4,}", (text or "").lower())}


def recall_deep(project, user_id, query, *, max_digests=3, max_episodes=40):
    user_id = _uid(user_id)
    hint = parse_time_hint(query)
    q = query or ""
    if hint:
        for _, rx in _MONTHS:
            q = re.sub(rf"(?:{rx})\w*", " ", q, flags=re.I)
    conn = db_conn(project)
    try:
        words = {_word_stem(w) for w in re.findall(r"\w{4,}", q.lower()) if w not in _STOP_WORDS}
        rows = conn.execute("SELECT id, summary, topics, importance, episode_id_first, episode_id_last FROM memory_digests "
                            "WHERE project=? AND user_id=?", (project, user_id)).fetchall()
        def in_range(d):
            if not hint:
                return True
            return conn.execute("SELECT 1 FROM episodes WHERE id BETWEEN ? AND ? AND ts>=? AND ts<? LIMIT 1",
                                (d["episode_id_first"], d["episode_id_last"], hint[0], hint[1])).fetchone() is not None
        cand = [d for d in rows if in_range(d)]
        scored = []
        for d in cand:
            summ, tops = _stems(d["summary"]), _stems(" ".join(parse_topics(d["topics"])))
            sc = sum(2 if w in tops else (1 if w in summ else 0) for w in words)
            scored.append((sc, d["importance"] or 0, d["id"], d))
        if words and any(x[0] > 0 for x in scored):
            scored = [x for x in scored if x[0] > 0]
        elif words and not hint:
            scored = []
        scored.sort(key=lambda x: (-x[0], -x[1], -x[2]))
        digests, episodes, sources = [], [], []
        from memory_runtime import is_service_episode
        for sc, _, _, d in scored[:max_digests]:
            digests.append({"id": d["id"], "summary": d["summary"], "topics": parse_topics(d["topics"]),
                            "episode_id_first": d["episode_id_first"], "episode_id_last": d["episode_id_last"], "score": float(sc)})
            conn.execute("UPDATE memory_digests SET last_recalled_ts=?, importance=min(1.0, importance + 0.1) WHERE id=?",
                         (int(__import__("time").time()), d["id"]))
            for ep in conn.execute("SELECT id, role, content, ts FROM episodes WHERE id BETWEEN ? AND ? AND user_id=? ORDER BY ts, id",
                                   (d["episode_id_first"], d["episode_id_last"], user_id)):
                if len(episodes) >= max_episodes:
                    break
                if is_service_episode(ep["content"] or ""):
                    continue
                episodes.append({"id": ep["id"], "role": ep["role"], "content": redact_secrets(ep["content"]), "ts": ep["ts"]})
                sources.append(ep["id"])
        conn.commit()
        return {"query": query, "digests": digests, "episodes": episodes, "sources": sources}
    finally:
        conn.close()
