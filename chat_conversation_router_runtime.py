#!/usr/bin/env python3
"""Decides whether a message is a short request, a question about the past or a long letter.

The family sends one voice message that can be a short command run, a question
about the past, or a long letter they just want talked through. The single-message
gates and the multi-request split read the words of a long letter as commands and
cut it apart, so a letter never reaches the model as the conversation it is.

This router decides first, with rules, which kind a message is, and only asks the
model for the messages the rules cannot tell apart (a short "hello"). The decision
of one message is remembered, the way ``shopping_list_runtime`` remembers one
classifier answer, so a message is decided once and not by every gate.
"""

import re
import time
from typing import Any, Dict, Optional

import infra.tool_runtime as tool_runtime
import main_time_runtime
import memory_recall_runtime
import notes_runtime
import shopping_list_runtime as shopping
import weather_runtime
import plugin_runtime

# A short voice command is a handful of words; a letter is prose, and prose is known by
# its shape (many characters, several sentences), not by counting one specific word.
SHORT_MAX_WORDS = 12
LONG_MIN_CHARS = 600
LONG_MIN_SENTENCES = 3

_MODEL_ANSWERS: Dict[str, Any] = {}  # key -> (time, decision): one message is decided once, not per gate
_CACHE_TTL = 120.0


def _key(message: str) -> str:
    return " ".join(re.findall(r"\w+", (message or "").lower()))


def _fresh(entry: Optional[Any]) -> bool:
    return bool(entry) and (time.time() - entry[0]) < _CACHE_TTL


def _cached(message: str) -> Optional[Dict[str, Any]]:
    entry = _MODEL_ANSWERS.get(_key(message))
    return entry[1] if _fresh(entry) else None


def cached_route(message: str) -> Optional[Dict[str, Any]]:
    """The router's remembered decision for this message, or None when unknown."""
    return _cached(message)


def _remember(message: str, decision: Dict[str, Any]) -> Dict[str, Any]:
    now = time.time()
    for stale in [k for k, v in _MODEL_ANSWERS.items() if now - v[0] >= _CACHE_TTL]:
        _MODEL_ANSWERS.pop(stale, None)
    _MODEL_ANSWERS[_key(message)] = (now, decision)
    return decision


def _words(message: str):
    return re.findall(r"\w+", message or "")


def _shopping_action(message: str, language: str) -> Optional[str]:
    # Rules only: never the model, so a router decision stays cheap and offline.
    v = shopping._vocab(language)
    action = shopping._decide_action(shopping._clauses(message or "", v), v)
    return action or None


def _known_command_gate(message: str, language: str) -> bool:
    if weather_runtime.is_weather_request(message):
        return True
    if main_time_runtime._is_time_question(message):
        return True
    if notes_runtime.is_note_request(message, language):
        return True
    if plugin_runtime.knows_message(message, language):
        return True
    action = _shopping_action(message, language)
    return bool(action) and action != "none"


def past_from_cache(message: str) -> bool:
    """True when the message is a question about the past.

    The remembered router decision is trusted first; when the message was never
    routed, the same past rules the rest of the system uses decide."""
    cached = _cached(message)
    if cached is not None:
        return cached.get("route") == "past"
    return bool(memory_recall_runtime.needs_deep_recall(message))


def short_commands_fast(message: str, language: str) -> bool:
    """True for a short run of commands the fast gates answer word by word.

    A message longer than a voice command, or a question about the past, is not a
    short command run: it is either a letter or a memory question."""
    if past_from_cache(message):
        return False
    words = _words(message)
    if not words or len(words) > SHORT_MAX_WORDS:
        return False
    return _known_command_gate(message, language)


def _is_long(message: str) -> bool:
    text = message or ""
    return len(text) > LONG_MIN_CHARS or _sentence_count(text) > LONG_MIN_SENTENCES


def _sentence_count(message: str) -> int:
    return sum(1 for part in re.split(r"[.!?…]+", message or "") if part.strip())


def is_long_letter(message: str, language: str) -> bool:
    """A long message that is neither a command run nor a question about the past."""
    if not _is_long(message):
        return False
    if past_from_cache(message):
        return False
    return not short_commands_fast(message, language)


def _prompt(message: str, language: str) -> str:
    return ("Say one word for this message: 'command' (a request to do or list something), "
            "'past' (a question about what happened before), or 'conversation' (just talking). "
            f"Message ({language}): {message}")


def _ask_model(message: str, language: str) -> str:
    try:
        raw = tool_runtime.ollama_chat(messages=[{"role": "user", "content": _prompt(message, language)}],
                                       num_predict=8) or ""
    except Exception:
        return "conversation"
    low = str(raw).lower()
    if "past" in low or "прошл" in low or "раньше" in low:
        return "past"
    if "command" in low or "cmd" in low or "действ" in low or "список" in low:
        return "command"
    return "conversation"


def route_message(message: str, language: str, allow_model: bool = True) -> Dict[str, Any]:
    """The route of one message: 'command', 'past' or 'conversation'.

    Rules decide first by shape: a long message is a letter and a letter is a
    conversation, whatever words it quotes inside itself («Помнишь…» can be a thought
    in prose, not a memory question). Only a short message is then read by words: a
    question about the past, a message whose words a command gate recognizes, all
    without the model. Only a short message none of the rules can place is asked of
    the model once, and that decision is remembered for the message. A caller that
    must not spend a model call (the chat gate) passes ``allow_model=False``: an
    unplaced message then stays with the existing fast path."""
    cached = _cached(message)
    if cached is not None:
        return cached
    if _is_long(message):
        # A letter is conversation, decided by its length BEFORE any word about the
        # past: one quoted «Помнишь…» inside prose must not send the whole letter to
        # the word gates, and it is never a command run or a weather request.
        return _remember(message, {"route": "conversation", "via": "rules"})
    if past_from_cache(message):
        return _remember(message, {"route": "past", "via": "rules"})
    if _known_command_gate(message, language):
        return _remember(message, {"route": "command", "via": "rules"})
    if not allow_model:
        return {"route": "command", "via": "fallthrough"}
    return _remember(message, {"route": _ask_model(message, language), "via": "model"})


# A meta-question names a file and asks where in it the fix belongs and what the next step is
# («где правильно исправить и что ты сделаешь?»). The owner wants the place and the step named,
# not the program run; running it produced «Execution failed: Not a directory» and ate the budget.
# A bare imperative on a path («удали файл temp.txt») is NOT this: it has no question mark and no
# change/approach word, so it keeps its own confirm flow below. Only all three — a real file path,
# a question, and a where/what-would-you-change word — make it a question to think through.
_META_PATH_RE = re.compile(
    r"(?:[\w.\-]+/)*[\w.\-]+\.(?:json|ya?ml|toml|ini|conf|cfg|py|md|markdown|txt|csv|log|jsonl"
    r"|ts|tsx|js|jsx|go|rs|java|kt|swift|c|cc|cpp|h|hpp|html|css|scss|sql|sh|rb|php|xml|env)",
    re.IGNORECASE,
)
_META_INTENT_RE = re.compile(
    r"\b(?:где|как|куда|исправ\w*|поправ\w*|правк\w*|измен\w*|настрой\w*|допил\w*|сделаешь|сделать)\b"
    r"|\b(?:что ты|что там|что нужн|что сдела)\b"
    r"|\b(?:wo|wozu|wie|was|welcher|welches|welche|ändern|änder\w*|korrigier\w*|anpass\w*|machst"
    r"|würde\w*|sollst|machen|tust|einsetz\w*|hinzufüg\w*)\b"
    r"|\b(?:where|which file|how|what will|what would|what do you|fix|change|chang\w*|modif\w*"
    r"|edit\w*|adjust\w*|patch\w*)\b",
    re.IGNORECASE,
)
_META_LANGS = {"ru", "de", "en"}

_META_PROMPT_BY_LANG = {
    "ru": ("на этом же языке, по-русски"),
    "de": ("auf derselben Sprache, auf Deutsch"),
    "en": ("in the same language, in English"),
}
_META_FALLBACK = {
    "ru": ("Я бы открыл файл {path}, нашёл в нём то место, где это правится, и правил именно там — "
           "сейчас я только обдумываю и ничего не меняю. Что именно там поправить?"),
    "de": ("Ich würde die Datei {path} öffnen, die Stelle darin suchen, wo das geändert wird, und "
           "genau dort ändern — gerade denke ich nur nach und ändere nichts. Was genau soll ich dort ändern?"),
    "en": ("I would open {path}, find the spot in it where this is fixed, and change exactly there — "
           "right now I am only thinking it through and changing nothing. What exactly should I change?"),
}


def meta_file_path(text: str) -> str:
    """The file path a meta-question names, or ''."""
    m = _META_PATH_RE.search(text or "")
    return m.group(0) if m else ""


def is_meta_question(text: str) -> bool:
    """True for a question that names a file path and asks where to fix it / what you would do."""
    t = text or ""
    if "?" not in t:
        return False
    if not _META_PATH_RE.search(t):
        return False
    return bool(_META_INTENT_RE.search(t))


def meta_reasoning(text: str, language: str) -> str:
    """Reason about the file the owner named: one short model answer that names the file and the
    next step. Never executes anything; falls back to an honest sentence that still names the file."""
    path = meta_file_path(text)
    lang = str(language or "ru").lower()[:2]
    if lang not in _META_LANGS:
        lang = "ru"
    prompt = (
        "Ты — Cepuk. Человек не просит выполнить команду, а спрашивает про файл: где в нём править "
        f"и что ты сделаешь. Файл: {path}. Вопрос: {text}\n"
        f"Ответь коротко (1-4 предложения) {_META_PROMPT_BY_LANG[lang]}: назови файл «{path}» и скажи, "
        "в каком месте файла правильнее всего править и какой шаг ты сделаешь дальше. "
        "Ничего не выполняй, не называй служебные команды и утилиты, не говори, что уже что-то сделал."
    )
    try:
        raw = tool_runtime.ollama_chat(messages=[{"role": "user", "content": prompt}],
                                       num_predict=240) or ""
    except Exception:
        raw = ""
    reply = " ".join(str(raw).split()).strip()
    reply = reply.strip("`").strip()
    base = path.split("/")[-1] if path else ""
    if not reply:
        reply = _META_FALLBACK[lang].format(path=path)
    elif path and path not in reply and base and base not in reply:
        label = {"ru": "Файл: ", "de": "Datei: ", "en": "File: "}[lang]
        reply = (reply + " " + label + path).strip()
    if len(reply) > 600:
        reply = reply[:600].rstrip()
    return reply
