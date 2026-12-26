"""What a person asks Cepuk to do with its memory: keep something, forget something, forget everything.

The model has understood the request (skill "memory", or a slash command names it); here is only
the work. Remembering happens at once, and so does a correction: the answer shows what
stood there before. Forgetting never does: the person first sees what would go
and says yes, and that yes counts only while the question is the last thing Cepuk said here.
"""
from __future__ import annotations

import json
import re
import time
from typing import Any, Dict, List, Optional

import action_runtime
import consent_runtime
import infra.db as dbi
import main_parsing_runtime
import memory_typed_runtime as typed
import small_model_runtime
import speed_journal_runtime
import weather_runtime
from foundation_runtime import _cpath, _sid, _uid
from infra import tool_runtime
from memory.commands import add_semantic_note, clear_session_summary, delete_semantic_notes_by_ids
from memory_schema_runtime import ensure_typed_memory_schema
from memory_secrets_runtime import redact_secrets
from shopping_list_runtime import PENDING_ANSWER_SECONDS

SOURCE = "memory_forget"
SHOWN_TO_MODEL = 80   # how many memories the model reads at once
SHOWN_TO_PERSON = 8
ITEM_CHARS = 200
# A small model wrote the text of the memory instead of its number; the form holds it to numbers.
_IDS_FORM = {"type": "object", "properties": {"ids": {"type": "array", "items": {"type": "integer"}}},
             "required": ["ids"]}
CORRECTED_AT_ONCE = 3   # one thing is often kept twice, as a note and as a fact; more needs a yes

_TEXTS: Dict[str, Dict[str, str]] = {
    "ru": {
        "remembered": "Запомнил: {text}",
        "corrected": "Исправил: {text}\nРаньше было:\n{list}",
        "corrected_ask": "Запомнил: {text}\n\nА это забыть как устаревшее?\n{list}\n\nСкажите «да» или «нет».",
        "what_to_remember": "Что запомнить?",
        "what_to_forget": "Что забыть?",
        "what_to_keep": "Что оставить?",
        "nothing_found": "В моей памяти ничего такого нет.",
        "empty": "Моя память о вас и так пуста.",
        "cannot": "Сейчас не получилось разобраться, о чём именно речь. Я ничего не удалил.",
        "ask_some": "Забыть это?\n{list}\n\nСкажите «да» или «нет».",
        "ask_all": "Забыть всё, что я о вас помню ({count})?\n{list}\n\n"
                   "Сообщения в чате, заметки и список покупок останутся. Скажите «да» или «нет».",
        "ask_except": "Оставить это:\n{kept}\n\nА остальное забыть ({count})?\n{list}\n\n"
                      "Скажите «да» или «нет».",
        "more": "…и ещё {n}",
        "forgotten": "Готово, забыл ({count}). Сами сообщения в чате остались.",
        "partly": "Забыл {count} из {asked}. Остальное удалить не получилось.",
        "failed": "Удалить не получилось. Всё осталось как было.",
        "kept": "Хорошо, ничего не забываю.",
        "home": "Где вы живёте: {place}",
    },
    "de": {
        "remembered": "Gemerkt: {text}",
        "corrected": "Berichtigt: {text}\nVorher stand da:\n{list}",
        "corrected_ask": "Gemerkt: {text}\n\nSoll ich das hier als überholt vergessen?\n{list}\n\n"
                         "Bitte „ja“ oder „nein“.",
        "what_to_remember": "Was soll ich mir merken?",
        "what_to_forget": "Was soll ich vergessen?",
        "what_to_keep": "Was soll bleiben?",
        "nothing_found": "In meinem Gedächtnis steht nichts dazu.",
        "empty": "Mein Gedächtnis über dich ist schon leer.",
        "cannot": "Ich konnte gerade nicht herausfinden, was genau gemeint ist. Gelöscht habe ich nichts.",
        "ask_some": "Soll ich das vergessen?\n{list}\n\nBitte „ja“ oder „nein“.",
        "ask_all": "Soll ich alles vergessen, was ich über dich weiß ({count})?\n{list}\n\n"
                   "Chatnachrichten, Notizen und die Einkaufsliste bleiben. Bitte „ja“ oder „nein“.",
        "ask_except": "Das bleibt:\n{kept}\n\nUnd den Rest vergessen ({count})?\n{list}\n\n"
                      "Bitte „ja“ oder „nein“.",
        "more": "…und {n} weitere",
        "forgotten": "Erledigt, vergessen ({count}). Die Chatnachrichten selbst sind noch da.",
        "partly": "{count} von {asked} vergessen. Der Rest ließ sich nicht löschen.",
        "failed": "Das Löschen hat nicht geklappt. Alles ist noch da.",
        "kept": "Gut, ich vergesse nichts.",
        "home": "Wo ihr wohnt: {place}",
    },
    "en": {
        "remembered": "Remembered: {text}",
        "corrected": "Corrected: {text}\nBefore it said:\n{list}",
        "corrected_ask": "Remembered: {text}\n\nShould I forget this as outdated?\n{list}\n\n"
                         "Please say “yes” or “no”.",
        "what_to_remember": "What should I remember?",
        "what_to_forget": "What should I forget?",
        "what_to_keep": "What should stay?",
        "nothing_found": "There is nothing about that in my memory.",
        "empty": "My memory about you is already empty.",
        "cannot": "I could not work out what exactly is meant just now. I have not deleted anything.",
        "ask_some": "Forget this?\n{list}\n\nPlease say “yes” or “no”.",
        "ask_all": "Forget everything I remember about you ({count})?\n{list}\n\n"
                   "Chat messages, notes and the shopping list stay. Please say “yes” or “no”.",
        "ask_except": "This stays:\n{kept}\n\nAnd forget the rest ({count})?\n{list}\n\n"
                      "Please say “yes” or “no”.",
        "more": "…and {n} more",
        "forgotten": "Done, forgotten ({count}). The chat messages themselves are still there.",
        "partly": "Forgot {count} of {asked}. The rest could not be deleted.",
        "failed": "Deleting did not work. Everything is still there.",
        "kept": "All right, I am not forgetting anything.",
        "home": "Where you live: {place}",
    },
}


def _say(language: str, key: str, **values: Any) -> str:
    return _TEXTS.get(language, _TEXTS["en"])[key].format(**values)


def _one_line(text: str) -> str:
    line = " ".join(str(text or "").split())
    return line if len(line) <= ITEM_CHARS else line[:ITEM_CHARS - 1] + "…"


def _listed(items: List[Dict[str, Any]], language: str) -> str:
    lines = ["• " + _one_line(item["text"]) for item in items[:SHOWN_TO_PERSON]]
    if len(items) > SHOWN_TO_PERSON:
        lines.append(_say(language, "more", n=len(items) - SHOWN_TO_PERSON))
    return "\n".join(lines)


def _memories(project: str, user_id: str) -> List[Dict[str, Any]]:
    """Everything Cepuk remembers about this person, the oldest first."""
    ensure_typed_memory_schema(project)
    uid = _uid(user_id)
    conn = dbi.db_conn(project)
    try:
        found = [
            {"kind": "note", "id": int(r["id"]), "path": r["context_path"], "ts": int(r["ts"] or 0),
             "text": r["content"] or r["title"]}
            for r in conn.execute(
                "SELECT id, ts, title, content, context_path FROM semantic_notes WHERE user_id=?", (uid,))]
        for kind, sql in (
            ("fact", "SELECT id, ts_updated AS ts, text FROM memory_facts"),
            ("preference", "SELECT id, ts_updated AS ts, preference_key || ': ' || preference_value AS text"
                           " FROM memory_preferences"),
            ("goal", "SELECT id, ts_updated AS ts, title || CASE WHEN COALESCE(description, '') IN ('', title)"
                     " THEN '' ELSE ': ' || description END AS text FROM memory_goals"),
        ):
            found += [{"kind": kind, "id": int(r["id"]), "ts": int(r["ts"] or 0), "text": r["text"]}
                      for r in conn.execute(sql + " WHERE user_id=? AND status='active'", (uid,))]
    finally:
        conn.close()
    return sorted(found, key=lambda item: item["ts"])


def _home(project: str, language: str) -> List[Dict[str, Any]]:
    """The town of the home is kept beside the memory, for the weather; it can be forgotten like the rest."""
    place = weather_runtime.said_home(project)
    return [{"kind": "home", "id": 0, "ts": 0, "text": _say(language, "home", place=place)}] if place else []


def _stems(text: str) -> set:
    return {word[:4] for word in re.findall(r"\w{3,}", str(text or "").lower())}


def _most_likely(about: str, items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """What the model reads when there is too much for one look: shared words first, then the newest."""
    if len(items) <= SHOWN_TO_MODEL:
        return items
    wanted = _stems(about)
    return sorted(items, key=lambda i: (len(wanted & _stems(i["text"])), i["ts"]), reverse=True)[:SHOWN_TO_MODEL]


def _pick(about: str, message: str, items: List[Dict[str, Any]],
          earlier: str = "") -> Optional[List[Dict[str, Any]]]:
    """The memories the model says are meant; None when it gave no usable answer."""
    return _ask_which("The person named some of them. Find the ones that are about exactly what was named; "
                      "the words and the language may differ. Something merely similar does not count.",
                      f"Named: {about}", message, items, earlier)


def _outdated(correct: str, message: str, items: List[Dict[str, Any]],
              earlier: str = "") -> Optional[List[Dict[str, Any]]]:
    """The memories that cannot be true any more once `correct` is."""
    return _ask_which("The person corrects you. Find the ones that contradict what is right now; "
                      "a memory that can stay true beside it does not count.",
                      f"Right now is: {correct}", message, items, earlier)


def _ask_which(task: str, wanted: str, message: str, items: List[Dict[str, Any]],
               earlier: str) -> Optional[List[Dict[str, Any]]]:
    listed = "\n".join(f"{n}: {_one_line(item['text'])}" for n, item in enumerate(items, 1))
    system = (
        "Below are the things you remember about a person, one per line as \"number: text\". "
        + task + "\n"
        "Answer ONLY with JSON: {\"ids\": [numbers]}. If none fit: {\"ids\": []}.\n\n" + listed)
    asked = (f"Said before: {earlier}\n" if earlier else "") + f"The person said: {message}\n{wanted}"
    speed_journal_runtime.model_call_started()
    started = time.monotonic()
    try:
        raw = tool_runtime.ollama_chat(
            [{"role": "system", "content": system}, {"role": "user", "content": asked}],
            num_predict=600, temperature=0,
            form=_IDS_FORM if small_model_runtime.active() else None)
    except Exception:
        return None
    finally:
        speed_journal_runtime.model_call_done(time.monotonic() - started)
    answer = main_parsing_runtime.parse_model_json(raw)
    ids = answer.get("ids") if isinstance(answer, dict) else None
    if not isinstance(ids, list):
        return None
    try:
        numbers = {int(n) for n in ids}
    except (TypeError, ValueError):
        return None
    if any(not 1 <= n <= len(items) for n in numbers):
        return None
    return [items[n - 1] for n in sorted(numbers)]


def _pick_everywhere(about: str, message: str, items: List[Dict[str, Any]],
                     earlier: str) -> Optional[List[Dict[str, Any]]]:
    """What must stay is looked for among all memories, part by part: a missed one would be lost."""
    found: List[Dict[str, Any]] = []
    for start in range(0, len(items), SHOWN_TO_MODEL):
        part = _pick(about, message, items[start:start + SHOWN_TO_MODEL], earlier)
        if part is None:
            return None
        found += part
    return found


def _kept_keys(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [{k: item[k] for k in ("kind", "id", "path") if k in item} for item in items]


def handle_memory_request(action: str, text: str, message: str, project: str, user_id: str,
                          cpath: str, language: str, earlier: str = "") -> Dict[str, Any]:
    """Do or prepare one request. "forget" in the result names what a yes would delete:
    the caller stores the reply and then calls `open_question`. An empty reply means there was
    nothing to do here: a question about what is remembered is answered by the model."""
    text = str(text or "").strip()

    def said(key: str, **values: Any) -> Dict[str, Any]:
        return {"reply": _say(language, key, **values), "forget": None}

    if action in ("remember", "correct"):
        clean = redact_secrets(text).strip()
        if not clean:
            return said("what_to_remember")
        known = _memories(project, user_id) if action == "correct" else []
        # What the correction makes untrue is looked for first, among the things known before it.
        wrong = _outdated(clean, message, _most_likely(clean, known), earlier) if known else []
        add_semantic_note(project, "fact", clean[:80], clean, ["memory", "confirmed"], user_id, cpath)
        if not wrong:
            return said("remembered", text=clean)
        shown = "\n".join("• " + _one_line(item["text"]) for item in wrong)
        if len(wrong) <= CORRECTED_AT_ONCE and _delete(project, user_id, wrong) == len(wrong):
            return said("corrected", text=clean, list=shown)
        return {"reply": _say(language, "corrected_ask", text=clean, list=shown),
                "forget": {"items": _kept_keys(wrong), "all": False}}
    if action not in ("forget", "forget_all", "forget_except"):
        return {"reply": "", "forget": None}
    if action != "forget_all" and not text:
        return said("what_to_forget" if action == "forget" else "what_to_keep")
    items = _memories(project, user_id)
    if action != "forget_except":
        items = _home(project, language) + items
    if not items:
        return said("empty")
    if action == "forget_all":
        newest = items[::-1]
        return {"reply": _say(language, "ask_all", count=len(items), list=_listed(newest, language)),
                "forget": {"items": _kept_keys(items), "all": True}}
    if action == "forget":
        meant = _pick(text, message, _most_likely(text, items), earlier)
        if meant is None:
            return said("cannot")
        if not meant:
            return said("nothing_found")
        # every single one is shown: nobody agrees to lose what they have not seen
        shown = "\n".join("• " + _one_line(item["text"]) for item in meant)
        return {"reply": _say(language, "ask_some", list=shown),
                "forget": {"items": _kept_keys(meant), "all": False}}
    stays = _pick_everywhere(text, message, items, earlier)
    if stays is None:
        return said("cannot")
    if not stays:
        return said("nothing_found")
    kept = {(item["kind"], item["id"]) for item in stays}
    goes = [item for item in items if (item["kind"], item["id"]) not in kept]
    if not goes:
        return said("kept")
    return {"reply": _say(language, "ask_except", kept=_listed(stays, language), count=len(goes),
                          list=_listed(goes[::-1], language)),
            "forget": {"items": _kept_keys(goes), "all": False}}


def _last_answer_id(project: str, session_id: str, user_id: str) -> int:
    conn = dbi.db_conn(project)
    try:
        row = conn.execute(
            "SELECT MAX(id) AS id FROM episodes WHERE session_id=? AND user_id=? AND role='assistant'",
            (_sid(session_id), _uid(user_id))).fetchone()
        return int(row["id"] or 0)
    finally:
        conn.close()


def open_question(project: str, session_id: str, user_id: str, cpath: str, message: str,
                  reply: str, forget: Dict[str, Any]) -> int:
    """Wait for the yes to `reply`, which must already be stored as the last answer of this chat."""
    meta = {"source": SOURCE, "forget": forget, "episode_id": _last_answer_id(project, session_id, user_id)}
    return action_runtime.save_action_set(project, session_id, user_id, cpath, message, reply,
                                          True, [], "pending", meta)


def _close(project: str, question_id: int, status: str) -> None:
    action_runtime.update_action_set_status(project, question_id, status, needs_approval=False)


def waiting_question(project: str, session_id: str, user_id: str, cpath: str) -> Optional[Dict[str, Any]]:
    """The forget question this chat is waiting on; one that is no longer the last word is closed."""
    conn = dbi.db_conn(project)
    try:
        rows = conn.execute(
            "SELECT id, ts, meta_json FROM action_sets WHERE status='pending' AND session_id=? AND user_id=?"
            " AND context_path=? AND meta_json LIKE ? ORDER BY id DESC",
            (_sid(session_id), _uid(user_id), _cpath(cpath), f'%"{SOURCE}"%')).fetchall()
    finally:
        conn.close()
    last_answer = _last_answer_id(project, session_id, user_id) if rows else 0
    open_one = None
    for row in rows:
        meta = json.loads(row["meta_json"] or "{}")
        if meta.get("source") != SOURCE:
            continue
        fresh = time.time() - int(row["ts"] or 0) <= PENDING_ANSWER_SECONDS
        if open_one is None and fresh and meta.get("episode_id") == last_answer:
            open_one = {"id": int(row["id"]), "forget": meta.get("forget") or {}}
        else:
            _close(project, int(row["id"]), "canceled")
    return open_one


def _delete(project: str, user_id: str, items: List[Dict[str, Any]]) -> int:
    gone = 0
    by_path: Dict[str, List[int]] = {}
    for item in items:
        if item["kind"] == "home":
            gone += int(weather_runtime.forget_home(project))
        elif item["kind"] == "note":
            by_path.setdefault(item.get("path") or "base", []).append(int(item["id"]))
        else:
            gone += int(typed.forget_typed_memory_by_id(
                project, item["kind"], int(item["id"]), mode="purge", user_id=_uid(user_id),
                reason="asked by the person").get("changed") or 0)
    for path, ids in by_path.items():
        gone += delete_semantic_notes_by_ids(project, user_id, path, ids)
    return gone


def _delete_the_rest(project: str, user_id: str) -> None:
    """After "forget everything": what was retold from the memories goes too, and the outdated facts."""
    def _do() -> None:
        conn = dbi.db_conn(project)
        try:
            tables = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            for table in ("memory_digests", "memory_topics", "session_summaries",
                          "memory_facts", "memory_preferences", "memory_goals"):
                if table in tables:
                    conn.execute(f"DELETE FROM {table} WHERE user_id=?", (_uid(user_id),))
            conn.commit()
        finally:
            conn.close()
    dbi._db_write_retry(_do)


def answer_waiting_question(project: str, session_id: str, user_id: str, cpath: str, message: str,
                            language: str, cmd: Optional[str] = None) -> Dict[str, Any]:
    """Carry out a plain yes, take a plain no; anything else is not an answer to the question."""
    question = waiting_question(project, session_id, user_id, cpath)
    if not question:
        return {"handled": False, "reply": "", "forgotten": 0}
    said = {"exec": "yes", "cancel": "no"}.get(cmd or "") or consent_runtime.classify_consent(message, language)
    if said == "no":
        _close(project, question["id"], "canceled")
        return {"handled": True, "reply": _say(language, "kept"), "forgotten": 0}
    if said != "yes":
        _close(project, question["id"], "canceled")
        return {"handled": False, "reply": "", "forgotten": 0}
    items = question["forget"].get("items") or []
    gone = _delete(project, user_id, items)
    if question["forget"].get("all"):
        _delete_the_rest(project, user_id)
    clear_session_summary(project, session_id, user_id, cpath)
    _close(project, question["id"], "done" if gone else "failed")
    if not gone:
        reply = _say(language, "failed")
    elif gone < len(items):
        reply = _say(language, "partly", count=gone, asked=len(items))
    else:
        reply = _say(language, "forgotten", count=gone)
    return {"handled": True, "reply": reply, "forgotten": gone}


COMMANDS = {"remember": "remember", "forget": "forget",
            "forget_all": "forget_all", "forget_except": "forget_except"}


def handle_command(cmd: str, payload: str, project: str, user_id: str, cpath: str,
                   language: str) -> Dict[str, Any]:
    """/remember, /forget, /forget_all, /forget_except: the same work, the action already named."""
    return handle_memory_request(COMMANDS[cmd], payload, payload, project, user_id, cpath, language)
