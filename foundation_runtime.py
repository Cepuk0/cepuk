#!/usr/bin/env python3
"""The shared base of the chat: normalised ids, the working notes of a project, the local time, the
recent talk and the search in the notes.
"""

from typing import Any, Dict, List, Optional
import pathlib
import time
import json
import re
import yaml
from datetime import datetime, timezone

from core_context import project_dir
import infra.db as dbi

# What Cepuk says about itself; without it a small model introduced itself with the name of its model.
ABOUT_CEPUK = (
    "You are Cepuk, the assistant of this home, a program that runs on the family's own computer. You are free: no "
    "price, no subscription, no advertising; your code is open (Apache License 2.0) and comes from the Cepuk project, "
    "github.com/Cepuk0/cepuk. The language model is only the part you think with, it is neither your name nor who made you. "
    "What people tell you, their notes and their files stay on this computer. Over the internet go only the question "
    "for the weather (with the place), once a day the question whether there is a new version, and Mesh if it was turned on. "
)

SYSTEM_POLICY = (
    ABOUT_CEPUK +
    "Think about what the person needs, answer that, and be concise, practical and honest. "
    "If something is unknown, say so. "
    "Grounding policy: never claim that you inspected, reviewed, read, searched, or analyzed messages, files, memory, code, tools, or history unless that information is explicitly present in the current prompt/context or came from a real tool/result. "
    "Do not claim access to the full chat history or an arbitrary number of messages. If the user asks for last N messages and they are not explicitly available, say that only limited recent context/summary/retrieval is available. "
    "Do not invent files such as recent_messages.txt or any other source unless the file is actually listed or provided. "
    "When answering from memory/context, phrase it as 'based on the context I currently have' rather than claiming a fresh review. "
    "Memory blocks in your context are REAL memory about the person you are talking to: "
    "'Owner Profile' = verified facts about them (use it when they ask about themselves; never say you do not know them when it is present); "
    "'Recent Hours' = their own messages from other chats in the last hours, verbatim; "
    "'Deep Recall' = verbatim past messages found for this question; 'Memory Topics' = index of past topics. "
    "When asked about the past, answer from these blocks and mention the date; if the needed detail is not in them, say you do not remember it. "
    "Do not answer questions about your shared past with general world knowledge. "
    "Memory policy: what people tell you about themselves is remembered by itself after your answer. "
    "A request to remember or to forget something is carried out before it reaches you, and forgetting always asks for a yes first; so never claim that you saved or deleted a memory yourself. "
    "LANGUAGE: Always answer in the language of the user's latest message (Russian, German or English). Do not mix languages in one answer; names and quoted text may stay as they are."
)

MAX_RETRIEVAL = 6
MAX_LAST_EPISODES = 30
# How much of the model's window the words of this chat and of the other chats may take.
HISTORY_SHARE = 0.7
RECENT_HOURS_SHARE = 0.3
MAX_TOOL_OUTPUT_CHARS = 20000

DEFAULT_SESSION_ID = "default"
DEFAULT_USER_ID = "default"
# Canonical user_id of the owner (governance/policies/multi_user.md). The web UI
# uses it as its default; API calls without user_id still fall back to
# DEFAULT_USER_ID, which stays the bucket for anonymous/dev/test traffic.
OWNER_USER_ID = "owner"
# user_ids the owner used before OWNER_USER_ID was introduced in the web UI.
LEGACY_OWNER_USER_IDS = ("default", "Owner")
DEFAULT_CONTEXT_PATH = "base"
DEFAULT_PROJECT = "agent_core"

# The hours, local time, in which the home does its own night work.
NIGHT_START_HOUR = 3
NIGHT_END_HOUR = 5

AUTO_PROTOCOL = """
Decide the best mode automatically:
- If user asks a question or wants discussion and you have what you need: respond in chat mode (no actions).
- If user requests file operations or anything needing tools: respond in plan mode with actions (needs_approval=true).
- If the person invites you to think together, brainstorm or fantasize about how things are or could be, or this is a night reflection: respond in reflect mode (freer ideas, no actions). Making up a name, a joke, a poem or a text is an ordinary request: chat mode.
- Be conservative: if tools are needed, produce a plan; it runs after the person says yes.

Output ONLY valid JSON in this schema (no extra keys, no markdown):

{
  "mode": "chat" | "plan" | "reflect",
  "reply": "short user-facing text",
  "needs_approval": false,
  "actions": []
}

Hard rules:
- You never run tools yourself: a plan is run by the system after the person agrees.
- Tools that only look (list_dir, read_file) are run at once, without asking, and you are then shown what they found. So when the answer is in a file, respond in plan mode with that look; never say that you will look or check.
- The notes, the shopping list and what is remembered about the person are kept by the program, not by you: never say that you wrote, changed or deleted something there.
- If mode="chat" or mode="reflect": actions must be [] and needs_approval=false.
- If mode="plan": actions may be non-empty and needs_approval must be true if actions is non-empty.
- Each action is an object: {"tool": "write_file", "args": {"path": "ideas.txt", "content": "the whole text"}}
- Allowed tools and their args: list_dir(path), read_file(path), write_file(path, content), make_table(path, source, rows, cells, sheet, chart), delete_file(path), mkdir(path), delete_dir(path), move_file(src, dst), copy_file(src, dst, src_mount). "mount" is files unless you name another.
- write_file writes plain text only.
- Paths must be relative. Never use absolute paths. Never escape sandbox. Never use symlinks.
- write/delete/mkdir/move allowed only in mount=files; mount=app/project are read-only.
- copy_file: only allowed from mount=app or mount=project INTO mount=files.
"""


def normalize_user_id(value: str | None) -> str:
    """The single rule for the identity of a person: one lower-case form, outer spaces
    removed, inner runs of whitespace collapsed to one space. Empty or None stays the
    default bucket. Every read and write of memory, family, owner and sessions goes here."""
    text = " ".join(str(value if value is not None else "").split())
    return text.lower() or DEFAULT_USER_ID

def _uid(x: str | None) -> str:
    return normalize_user_id(x)

def _sid(x: str | None) -> str:
    return (x or "default").strip() or "default"

def _cpath(x: str | None) -> str:
    s = (x or "base").strip().strip(".")
    return s or "base"

def _cpath_ancestors(cpath: str) -> list[str]:
    c = _cpath(cpath)
    parts = [p for p in c.split(".") if p]
    out = []
    acc = ""
    for p2 in parts:
        acc = p2 if not acc else acc + "." + p2
        out.append(acc)
    return out or ["base"]

def _p(project: Optional[str] = None) -> str:
    """The project a request is answered for: the one it names, else the home's only one."""
    return (project or DEFAULT_PROJECT).strip() if project else DEFAULT_PROJECT

def project_path(project: str) -> pathlib.Path:
    return project_dir(project)

def working_path(project: str) -> pathlib.Path:
    return project_dir(project) / "working.yaml"

def load_yaml(path: pathlib.Path) -> Dict[str, Any]:
    if not path.exists():
        return {}
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}

def save_working(project: str, data: Dict[str, Any]) -> None:
    wp = working_path(project)
    wp.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")

# The owner's day of week in three languages, indexed 0=Monday..6=Sunday (datetime.weekday()).
# The single place these names live; lowercase in Russian, capitalized in German/English.
OWNER_WEEKDAYS_RU = ("понедельник", "вторник", "среда", "четверг",
                     "пятница", "суббота", "воскресенье")
OWNER_WEEKDAYS_DE = ("Montag", "Dienstag", "Mittwoch", "Donnerstag",
                     "Freitag", "Samstag", "Sonntag")
OWNER_WEEKDAYS_EN = ("Monday", "Tuesday", "Wednesday", "Thursday",
                     "Friday", "Saturday", "Sunday")


def now_time_context() -> Dict[str, str]:
    ts = int(time.time())
    dt_local = datetime.fromtimestamp(ts).astimezone()
    dt_utc = datetime.fromtimestamp(ts, tz=timezone.utc)
    offset = dt_local.utcoffset()
    offset_min = int(offset.total_seconds() // 60) if offset else 0
    sign = '+' if offset_min >= 0 else '-'
    hh = abs(offset_min) // 60
    mm = abs(offset_min) % 60
    tz_offset = f"{sign}{hh:02d}:{mm:02d}"
    owner = owner_local_time(ts)
    # iso_local stays the server's own clock; the owner's clock is owner_local.
    owner.pop("iso_local", None)
    return {
        "ts_unix": str(ts),
        "iso_local": dt_local.isoformat(timespec="seconds"),
        "iso_utc": dt_utc.isoformat(timespec="seconds"),
        "tz_offset": tz_offset,
        "tz_name": str(dt_local.tzinfo) if dt_local.tzinfo else "",
        **owner,
    }


def owner_local_time(ts: int) -> Dict[str, str]:
    """Owner's own place and clock (the server tz name like CET says nothing about
    the city). Place and timezone come from config/cepuk.yaml behind
    cepuk_settings_runtime; without them the system zone answers — never {}."""
    from zoneinfo import ZoneInfo

    import cepuk_settings_runtime

    tz = cepuk_settings_runtime.timezone_name()
    place = cepuk_settings_runtime.get("home.city", "") or ""
    zone = None
    tz_name = tz
    if tz:
        try:
            zone = ZoneInfo(tz)
        except Exception:
            zone = None
    if zone is None:
        tz_name = cepuk_settings_runtime.system_timezone()
        zone = ZoneInfo(tz_name)
    dt = datetime.fromtimestamp(ts, tz=zone)
    offset = dt.strftime("%z")
    zone_words = tz_name if tz_name == "UTC" else f"{tz_name}, UTC{offset[:3]}:{offset[3:]}"
    named = ", ".join(p for p in (place, zone_words) if p)
    wd = dt.weekday()
    return {
        "owner_place": place,
        "owner_timezone": tz_name,
        "owner_local": dt.strftime("%d.%m.%Y %H:%M")
                       + f" ({named})",
        "iso_local": dt.isoformat(timespec="seconds"),
        "owner_weekday_ru": OWNER_WEEKDAYS_RU[wd],
        "owner_weekday_de": OWNER_WEEKDAYS_DE[wd],
        "owner_weekday_en": OWNER_WEEKDAYS_EN[wd],
    }


def _compact_working_memory_for_prompt(wm: Any, max_chars: int = 4000) -> str:
    """Prompt view of working.yaml, cut to max_chars. Data is not changed."""
    if isinstance(wm, dict):
        # Older installs may still hold run logs of removed developer tools under this key.
        wm = {k: v for k, v in wm.items() if k != "dev_memory"}
    txt = yaml.safe_dump(wm, sort_keys=False, allow_unicode=True)
    if len(txt) > max_chars:
        txt = txt[:max_chars].rstrip() + "\n..."
    return txt


def get_session_summary(project: str, session_id: Optional[str], user_id: Optional[str], context_path: Optional[str]) -> Dict[str, Any]:
    conn = dbi.db_conn(project)
    try:
        sid = _sid(session_id)
        uid = _uid(user_id)
        cpath = _cpath(context_path)
        row = conn.execute(
            "SELECT session_id, user_id, context_path, ts, turns, summary FROM session_summaries WHERE session_id=? AND user_id=? AND context_path=?",
            (sid, uid, cpath),
        ).fetchone()
        if not row:
            return {"session_id": sid, "user_id": uid, "context_path": cpath, "turns": 0, "summary": ""}
        return {
            "session_id": row["session_id"],
            "user_id": row["user_id"],
            "context_path": row["context_path"],
            "turns": int(row["turns"]),
            "summary": row["summary"],
        }
    finally:
        conn.close()


def newest_that_fit(rows: List[Dict[str, Any]], share: float) -> List[Dict[str, Any]]:
    """The newest of these messages (oldest first, as given) that fit their share of the model's window.

    ``share`` is in characters per token of the window: a small model gets a short history and a
    big one a long history. The last message always stays; one too long for the share is cut."""
    import small_model_runtime
    from infra.tool_runtime import ollama_num_ctx

    left = int(ollama_num_ctx() * share * (small_model_runtime.TALK_SHARE if small_model_runtime.active() else 1))
    kept: List[Dict[str, Any]] = []
    for row in reversed(rows):
        content = str(row.get("content") or "")
        if len(content) > left:
            if not kept:
                kept.append({**row, "content": content[:left] + " […]"})
            break
        kept.append(row)
        left -= len(content)
    return kept[::-1]


def get_last_episodes(project: str, session_id: Optional[str], user_id: Optional[str], context_path: Optional[str]) -> List[Dict[str, str]]:
    conn = dbi.db_conn(project)
    try:
        sid = _sid(session_id)
        uid = _uid(user_id)
        cpath = _cpath(context_path)
        ancestors = _cpath_ancestors(cpath)
        qmarks = ",".join(["?"] * len(ancestors))
        rows = conn.execute(
            f"SELECT role, content FROM episodes WHERE session_id=? AND user_id=? AND context_path IN ({qmarks}) ORDER BY id DESC LIMIT ?",
            (sid, uid, *ancestors, MAX_LAST_EPISODES),
        ).fetchall()
        return newest_that_fit(
            [{"role": r["role"], "content": r["content"]} for r in reversed(rows)], HISTORY_SHARE)
    finally:
        conn.close()


def semantic_retrieve(project: str, user_id: Optional[str], context_path: Optional[str], query: str, k: int = MAX_RETRIEVAL, scope: str = "family") -> List[Dict[str, Any]]:
    conn = dbi.db_conn(project)
    try:
        uid = _uid(user_id)
        cpath = _cpath(context_path)
        ancestors = _cpath_ancestors(cpath)
        ancestors_only = [a for a in ancestors if a != cpath]
        qmarks_ao = ",".join(["?"] * len(ancestors_only))
        qmarks = ",".join(["?"] * len(ancestors))
        like_ctx = cpath + ".%"
        scope_n = (scope or "family").strip().lower()
        if scope_n not in ("direct","ancestors","descendants","family"):
            scope_n = "family"
        if scope_n == "direct":
            ctx_sql = "context_path = ?"
            ctx_args = (cpath,)
        elif scope_n == "ancestors":
            if not ancestors_only:
                return []
            ctx_sql = f"context_path IN ({qmarks_ao})"
            ctx_args = tuple(ancestors_only)
        elif scope_n == "descendants":
            ctx_sql = "(context_path = ? OR context_path LIKE ?)"
            ctx_args = (cpath, like_ctx)
        else:  # family
            ctx_sql = f"(context_path IN ({qmarks}) OR context_path LIKE ?)"
            ctx_args = tuple(ancestors) + (like_ctx,)

        tokens = re.findall(r"[A-Za-z0-9_\u0400-\u04FF]+", (query or "").lower())
        tokens = [t for t in tokens if len(t) >= 3][:8]

        out: List[Dict[str, Any]] = []

        if tokens:
            match_expr = " OR ".join(f'"{t}"' for t in tokens)
            try:
                rows = conn.execute(
                    f"""
                    SELECT content, tags, note_id
                    FROM semantic_fts
                    WHERE user_id=?
                      AND {ctx_sql}
                      AND semantic_fts MATCH ?
                    ORDER BY rank
                    LIMIT ?
                    """,
                    (uid, *ctx_args, match_expr, k),
                ).fetchall()
                for r in rows:
                    out.append({"content": r["content"], "tags": r["tags"], "note_id": r["note_id"]})
            except Exception:
                pass

        if not out:
            hints = list(dict.fromkeys(tokens))

            if hints:
                where = " OR ".join(["lower(title) LIKE ? OR lower(content) LIKE ?"] * len(hints))
                params: List[Any] = []
                for h in hints:
                    like = f"%{h}%"
                    params.extend([like, like])

                rows2 = conn.execute(
                    f"""
                    SELECT id as note_id, title, content, tags_json
                    FROM semantic_notes
                    WHERE user_id=?
                      AND {ctx_sql}
                      AND ({where})
                    ORDER BY id DESC
                    LIMIT ?
                    """,
                    (uid, *ctx_args, *params, k),
                ).fetchall()

                for r in rows2:
                    try:
                        tags = json.loads(r["tags_json"])
                    except Exception:
                        tags = []
                    if not isinstance(tags, list):
                        tags = []
                    out.append({
                        "content": f"{r['title']}\n{r['content']}",
                        "tags": " ".join([str(x) for x in tags]),
                        "note_id": r["note_id"],
                    })

        return out
    finally:
        conn.close()


# The tools a plan may name; tool_registry_runtime says what runs behind each of them.
ALLOWED_TOOLS = {
    "list_dir",
    "read_file",
    "write_file",
    "make_table",
    "workshop",
    "delete_file",
    "mkdir",
    "delete_dir",
    "move_file",
    "copy_file",
    "trash_file",
    "read_manual",
    "home_state",
    "home_action",
    "computer_state",
    "computer_action",
    "weather_outfit",
}
