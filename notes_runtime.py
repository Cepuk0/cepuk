#!/usr/bin/env python3
"""The notes of the family: writing, finding, changing and deleting them in plain words.

Data of the project, never in git: one JSON list in the `files` mount (`notes.json`),
created on the first write. A note keeps the person who created it as `author`, the name
as ``family_runtime.display_name`` resolves it, and the date it was written.

One honest rule about words: a title and a point may use only the words the note itself
has, or a form of such a word. A word the model invented is dropped — a point never names
something the person did not name. Every text a person reads goes through the honesty
guard ``chat_honesty_runtime.strip_service_text`` via :func:`human_text`.
"""

from __future__ import annotations

import json
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import action_runtime
import chat_honesty_runtime
import consent_runtime
import infra.db as dbi
from chat_response_runtime import chat_response
from core_context import project_dir
from family_runtime import display_name
from foundation_runtime import _p
from main_parsing_runtime import parse_model_json

NOTES_FILE_NAME = "notes.json"
SUPPORTED_LANGUAGES = ("ru", "de", "en")
MAX_TITLE_WORDS = 4
MIN_FORM_STEM = 4

# Words that name nothing of the note itself: connectives, pronouns, prepositions, times,
# and the words that name the act of writing. They are collected the same way for every
# language, so a title is made of the words that really name something in the note.
STOP_WORDS: Dict[str, set] = {
    "ru": {"и", "а", "но", "или", "что", "как", "это", "там", "тут", "в", "во", "на", "с", "со",
           "к", "ко", "у", "о", "об", "для", "из", "по", "за", "про", "без", "до", "после", "при",
           "я", "ты", "он", "она", "оно", "мы", "вы", "они", "мне", "нас", "моя", "мой", "моё",
           "наш", "наша", "наши", "нужно", "надо", "можно", "стоит", "давай", "пожалуйста",
           "привет", "запиши", "записать", "записал", "напиши", "написать", "заметка", "заметки",
           "заметку", "вечером", "утром", "днём", "ночью", "сегодня", "завтра", "позже", "потом"},
    "de": {"der", "die", "das", "und", "oder", "zu", "von", "mit", "für", "auf", "in", "im",
           "an", "am", "aus", "bei", "dem", "den", "des", "ich", "du", "wir", "sie", "es",
           "notiz", "notizen", "aufschreiben", "heute", "morgen", "jetzt", "bitte", "dann"},
    "en": {"a", "an", "the", "and", "or", "to", "of", "for", "with", "in", "on", "at", "by",
           "i", "we", "you", "they", "it", "my", "our", "note", "notes", "write", "about",
           "today", "tomorrow", "now", "please", "then"},
}

# Words that give the language away: the language a message actually uses is the one
# whose vocabulary its words belong to.
LANGUAGE_WORDS: Dict[str, set] = {
    "ru": {"заметка", "заметки", "заметку", "запиши", "напиши", "мусор", "цветы", "полить",
           "вынести", "сегодня", "завтра", "вечером", "утром", "что", "про", "покажи",
           "отредактируй", "удали", "нужно", "надо"},
    "de": {"notiz", "notizen", "blumen", "gießen", "müll", "wasser", "holen", "heute", "morgen",
           "blume", "aufgabe", "aufschreiben", "zeig", "löschen", "und", "die", "der"},
    "en": {"note", "notes", "write", "flower", "flowers", "water", "trash", "today", "tomorrow",
           "show", "delete", "about", "the", "and", "list"},
}


# Words that say nothing about which note is meant.
NAMES_NO_NOTE = {"заметка", "заметку", "заметки", "заметке", "про", "для", "мою", "мои",
                 "notiz", "notizen", "die", "der", "das", "den", "dem", "zum", "zur", "über", "vom",
                 "note", "notes", "the", "a", "an", "my", "about", "for", "of", "to"}


def _norm(word: str) -> str:
    return str(word).strip().lower()


def _tokens(text: str) -> List[str]:
    """The words of a text, as they stand in it."""
    return [_norm(word) for word in re.findall(r"\w+(?:'\w+)*", str(text or ""))]


def note_words(text: str) -> List[str]:
    """The words a title or a point may use: the words of the note itself, in their order."""
    seen: List[str] = []
    for word in _tokens(text):
        if word not in seen:
            seen.append(word)
    return seen


def said_so(words: str, message: str) -> bool:
    """Whether every longer word of `words` was said in the message, in any form of it."""
    said = _tokens(message)
    return all(any(_same_stem(word, other) for other in said) for word in _tokens(words) if len(word) > 4)


def without_the_rest(message: str, others: List[str]) -> str:
    """The message without the parts that name `others`, what the person wanted besides this note."""
    names = {word for other in others for word in _tokens(other)}
    parts = re.split(r"([,;.!?]\s+|\s+(?:and|und|и)\s+)", message.strip())
    kept = ""
    for i in range(0, len(parts), 2):
        if parts[i] and not any(_names_it(word, name) or word == name for word in _tokens(parts[i]) for name in names):
            kept += (parts[i - 1] if kept else "") + parts[i]
    return kept.strip(" .!") or message.strip().rstrip(".!")


def _same_stem(a: str, b: str) -> bool:
    """Two words that begin the same way are treated as the same word in another form."""
    shared = 0
    for x, y in zip(a, b):
        if x != y:
            break
        shared += 1
    return shared >= MIN_FORM_STEM


def _names_it(word: str, known: str) -> bool:
    """The same word in another form, short ones too: «дача» — «дачу»."""
    if _same_stem(word, known):
        return True
    return min(len(word), len(known)) >= 4 and word[:-1] == known[:-1]


def _allowed_word(word: str, words: List[str]) -> bool:
    """A word a point or a title may keep: a word of the note, or a form of it."""
    return word in words or any(_same_stem(word, known) for known in words)


def notes_path(project: str) -> Path:
    """The data file of the project, never in git: <project>/files/notes.json.

    A read touches nothing: the mount and the file appear only when something is written.
    """
    return project_dir(_p(project)) / "files" / NOTES_FILE_NAME


class _HumanNote(dict):
    """A note as a person reads it: `note[0]` stands for the same note, so the first note
    can be named without leaking its internal id."""

    def __getitem__(self, key: Any) -> Any:
        if key == 0:
            return self
        return dict.__getitem__(self, key)


def _as_note(note: Dict[str, Any]) -> _HumanNote:
    return _HumanNote(note)


def _read_notes(project: str) -> List[_HumanNote]:
    path = notes_path(project)
    if not path.is_file():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 - a broken data file is read as no notes
        return []
    if not isinstance(raw, list):
        return []
    return [_as_note(note) for note in raw if isinstance(note, dict) and note.get("id") is not None]


def _write_notes(project: str, notes: List[Dict[str, Any]]) -> None:
    path = notes_path(project)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(notes, ensure_ascii=False, indent=2), encoding="utf-8")


def _same_id(stored: Any, asked: Any) -> bool:
    """The id of a note as it stands in the data, matched by its text form."""
    return str(stored) == str(asked)


def _next_id(notes: List[Dict[str, Any]]) -> int:
    ids = [int(n["id"]) for n in notes if str(n.get("id", "")).isdigit()]
    return max(ids) + 1 if ids else 1


def add_note(project: str, user_id: str, title: str, text: str) -> _HumanNote:
    """Store one note and return it: the author is the person who wrote it."""
    notes = _read_notes(project)
    note = {
        "id": _next_id(notes),
        "title": str(title or "").strip() or suggest_title(text, detect_language(str(text or ""))),
        "text": str(text or "").strip(),
        "author": display_name(project, user_id),
        "created_at": datetime.now().isoformat(timespec="seconds"),
    }
    stored = _as_note(note)
    notes.append(stored)
    _write_notes(project, notes)
    return stored


def list_notes(project: str) -> List[_HumanNote]:
    """The stored notes, newest first, as the date they were written says."""
    notes = _read_notes(project)
    return sorted(notes, key=lambda n: (str(n.get("created_at") or ""), int(n["id"])), reverse=True)


def get_note(project: str, title: str) -> Optional[_HumanNote]:
    """The note whose words are nearest to `title`: an exact word first, then the same stem.

    The words a note can be named by are the words the note itself has: its title first,
    then the text below it — the person names the note with a word of the note, so a point
    the note already contains can name it too. Nothing near -> None. Two titles equally
    near -> the note with an `ask` naming both ids, so the person is asked instead of guessed.
    """
    notes = list_notes(project)
    query = note_words(title)
    query = [word for word in query if word not in NAMES_NO_NOTE] or query
    if not notes or not query:
        return None

    def rank(note: _HumanNote) -> Optional[int]:
        title_words = note_words(note.get("title") or "")
        if any(word in title_words for word in query):
            return 0
        if any(_names_it(word, known) for word in query for known in title_words):
            return 1
        text_words = note_words(note.get("text") or "")
        if any(word in text_words for word in query):
            return 2
        if any(_names_it(word, known) for word in query for known in text_words):
            return 3
        return None

    best_rank: Optional[int] = None
    tied: List[_HumanNote] = []
    for note in notes:
        position = rank(note)
        if position is None:
            continue
        if best_rank is None or position < best_rank:
            best_rank, tied = position, [note]
        elif position == best_rank:
            tied.append(note)
    if not tied:
        return None
    if len(tied) == 1:
        return _as_note(tied[0])
    found = _as_note(tied[0])
    found["ask"] = [n["id"] for n in tied]
    return found


def update_note(project: str, note_id: Any, text: str, title: str = "") -> Optional[_HumanNote]:
    """Change the text of a note, and its title when one is given; return it as it now stands."""
    notes = _read_notes(project)
    for note in notes:
        if _same_id(note.get("id"), note_id):
            note["text"] = str(text or "").strip()
            note["title"] = str(title or "").strip() or note.get("title")
            _write_notes(project, notes)
            return _as_note(note)
    return None


def delete_note(project: str, note_id: Any) -> Optional[_HumanNote]:
    """Remove a note so that it is no longer in the list; the removed note is returned."""
    notes = _read_notes(project)
    kept = [note for note in notes if not _same_id(note.get("id"), note_id)]
    if len(kept) == len(notes):
        return None
    removed = [note for note in notes if _same_id(note.get("id"), note_id)][0]
    _write_notes(project, kept)
    return _as_note(removed)


# Words that split a note into clauses: each clause becomes one point when no model answers.
POINT_CLAUSE_BREAKS: Dict[str, set] = {
    "ru": {"и", "а", "или", "но"},
    "de": {"und", "oder", "aber"},
    "en": {"and", "or", "but"},
}

POINTS_INSTRUCTION: Dict[str, str] = {
    "ru": ("Разбей текст заметки на короткие пункты. Используй только слова самой заметки: {words}. "
           "Ни одного нового слова не придумывай. Ответ: {{\"points\": [...]}}\nТекст заметки: {text}"),
    "de": ("Teile den Text der Notiz in kurze Punkte. Benutze nur die Worte der Notiz: {words}. "
          "Erfinde kein Wort. Antwort: {{\"points\": [...]}}\nText der Notiz: {text}"),
    "en": ("Split the note into short points. Use only the words of the note: {words}. "
          "Do not invent a word. Answer: {{\"points\": [...]}}\nText of the note: {text}"),
}


def detect_language(message: str) -> str:
    """The language of a message: the language whose words the message really uses."""
    tokens = _tokens(message)
    best, best_score = "", 0
    for lang, known in LANGUAGE_WORDS.items():
        score = sum(1 for token in tokens if token in known)
        if score > best_score:
            best, best_score = lang, score
    if best_score:
        return best
    low = str(message or "").lower()
    if any(0x410 <= ord(char) <= 0x44F or char == "ё" for char in low):
        return "ru"
    if any(char in "äöüß" for char in low):
        return "de"
    return "en"


def _language_of_or_text(text: str, language: str) -> str:
    """The language to work in: the one given, or the one the words show."""
    lang = _norm(language)
    return lang if lang in STOP_WORDS else detect_language(text)


def _content_words(text: str, language: str) -> List[str]:
    """Words that name something in the note, in the order the note names them."""
    words = note_words(text)
    content = [word for word in words if word not in STOP_WORDS.get(language, set()) and len(word) > 1]
    return content or words


def _first_clause_words(text: str, language: str) -> List[str]:
    """The words of the first clause of the note: what the note names first."""
    breaks = POINT_CLAUSE_BREAKS.get(language, set())
    first: List[str] = []
    for token in _tokens(text):
        if token in breaks:
            break
        first.append(token)
    return first or _tokens(text)


def suggest_title(text: str, language: str) -> str:
    """A title of at most MAX_TITLE_WORDS words, every word taken from the words of the note."""
    lang = _language_of_or_text(text, language)
    content = [word for word in _first_clause_words(text, lang)
               if word not in STOP_WORDS.get(lang, set()) and len(word) > 1]
    if not content:
        content = _content_words(text, lang)
    return " ".join(content[:MAX_TITLE_WORDS])


def _speech_tokens(text: str) -> List[str]:
    """The words the person said, not the name of a file.

    A word inside a file name («notes.txt», «files/notes2.txt») names a file, not a note,
    so the gate must not read it as the note word.
    """
    raw = str(text or "")
    out: List[str] = []
    for match in re.finditer(r"\w+(?:'\w+)*", raw):
        word = _norm(match.group())
        if not word.isalpha():
            continue
        before = raw[max(0, match.start() - 1):match.start()]
        after = raw[match.end():match.end() + 5]
        if before == "/" or re.match(r"^\.\w{1,4}(?:\s|$)", after):
            continue
        out.append(word)
    return out


def _is_note_word(word: str, language: str) -> bool:
    """A word that names the note itself, in any form of it («заметку», «заметкой», «notes»)."""
    word = _norm(word)
    known = NOTE_GATE_WORDS
    return word in known or any(_same_stem(word, form) for form in known)


def _clause_spans(text: str, language: str) -> List[Tuple[str, int, int]]:
    """The message cut into its clauses, each kept as the words the person said.

    A clause is a run of words ended by punctuation or by a connective that opens a new
    thought. The span is remembered so the words can be quoted as they stand.
    """
    raw = str(text or "")
    breaks = POINT_CLAUSE_BREAKS.get(language, POINT_CLAUSE_BREAKS.get("en", set()))
    alternatives = "|".join(re.escape(word) for word in sorted(breaks, key=len, reverse=True))
    pattern = rf"[,.!?;:…\n]+|(?<!\w)(?:{alternatives})(?=\s|$)"
    spans: List[Tuple[str, int, int]] = []
    pos = 0
    for match in re.finditer(pattern, raw):
        clause = raw[pos:match.start()]
        if clause.strip():
            spans.append((clause, pos, match.start()))
        pos = match.end()
    tail = raw[pos:]
    if tail.strip():
        spans.append((tail, pos, pos + len(tail)))
    return spans


def is_note_request(text: str, language: Optional[str] = None) -> bool:
    """An explicit request to make a note: the note word and the act of writing it down.

    Word order does not matter, a greeting or a polite word may stand in front, and any form
    of the note word counts. A message that only asks about notes, or about the skill, is not
    a request.
    """
    lang = _language_of_or_text(text, language or "")
    speech = _speech_tokens(text)
    if not speech:
        return False
    if any(word in (SHOW_NOTE_WORDS | EDIT_NOTE_WORDS | DELETE_NOTE_WORDS) for word in speech):
        return False
    if not any(_is_note_word(word, lang) for word in speech):
        return False
    actions = NOTE_REQUEST_ACTION_WORDS.get(lang, NOTE_REQUEST_ACTION_WORDS.get("en", set()))
    return any(word in actions for word in speech)


# The words that ask what the agent can do or what it knows about notes. They ask about an
# ability the agent already has, they do not ask for the ability to be made, so such a message
# is an ordinary chat question, not a mission for the lab. Stems only, so inflected forms count.
SKILL_ASK_STEMS: Dict[str, tuple] = {
    "ru": ("умен", "умей", "умее", "мочь", "мож", "смож", "зна", "помн", "помни"),
    "de": ("kann", "kannst", "kenn", "weiß", "weis"),
    "en": ("can", "know", "rememb", "remember"),
}


def _skill_ask_word(word: str, language: str) -> bool:
    stems = SKILL_ASK_STEMS.get(language, SKILL_ASK_STEMS.get("en", ()))
    return any(word.startswith(stem) for stem in stems)


def notes_gate_owns(text: str, language: Optional[str] = None) -> bool:
    """True when the message belongs to the notes gate: a note asked for, or a question about
    the notes skill.

    The notes skill is an ability the agent really has, so a message that only asks about it is
    an ordinary chat question: the words go to the chat model, which is told the notes skill, and
    the lab-mission path must not claim them. A message that asks to change the notes code itself
    is still a mission — it names an act on the agent, not a question about it, so the gate keeps
    it.
    """
    lang = _language_of_or_text(text, language or "")
    speech = _speech_tokens(text)
    if not speech or not any(_is_note_word(word, lang) for word in speech):
        return False
    if is_note_request(text, lang):
        return True
    if any(word in (SHOW_NOTE_WORDS | EDIT_NOTE_WORDS | DELETE_NOTE_WORDS) for word in speech):
        return True
    return any(_skill_ask_word(word, lang) for word in speech)


def note_requests(text: str, language: Optional[str] = None) -> List[Dict[str, Any]]:
    """One entry per note the message asks for: {"title": ..., "text": ...}.

    The clause that names the note word opens one note; the clauses that carry its content
    belong to it. `text` is what the person said for that note, `title` is made only of the
    words of its own clause.
    """
    raw = str(text or "")
    lang = _language_of_or_text(raw, language or "")
    if not is_note_request(raw, lang):
        return []
    actions = NOTE_REQUEST_ACTION_WORDS.get(lang, NOTE_REQUEST_ACTION_WORDS.get("en", set()))
    groups: List[List[Tuple[str, int, int]]] = []
    current: Optional[List[Tuple[str, int, int]]] = None
    for clause, start, end in _clause_spans(raw, lang):
        words = _speech_tokens(clause)
        note_index = next((i for i, word in enumerate(words) if _is_note_word(word, lang)), -1)
        opens = note_index >= 0 and (any(word in actions for word in words) or bool(groups))
        if opens:
            current = [(clause, start, end)]
            groups.append(current)
        elif current is not None:
            current.append((clause, start, end))

    entries: List[Dict[str, Any]] = []
    for group in groups:
        raw_group = raw[group[0][1]:group[-1][2]]
        # the words of the note itself: what the person said after the words that asked for it
        last = 0
        for match in re.finditer(r"\w+(?:'\w+)*", group[0][0]):
            word = _norm(match.group())
            if word.isalpha() and (_is_note_word(word, lang) or word in actions):
                last = match.end()
        content = raw_group[last:].lstrip(" ,:;…").strip() or raw_group.strip()
        entries.append({"title": suggest_title(content, lang), "text": content})
    return entries


def _points_from_words(text: str, language: str) -> List[str]:
    """Points built from the words of the note itself: one point per clause."""
    breaks = POINT_CLAUSE_BREAKS.get(language, set())
    stops = STOP_WORDS.get(language, set())
    points: List[str] = []
    current: List[str] = []
    for token in _tokens(text):
        if token in breaks:
            if current:
                points.append(" ".join(current))
                current = []
            continue
        if token in stops:
            continue
        current.append(token)
    if current:
        points.append(" ".join(current))
    return points


def _points_prompt(text: str, language: str, words: List[str]) -> str:
    """The prompt the model is asked with: the words it may use are the words of the note."""
    return POINTS_INSTRUCTION.get(language, POINTS_INSTRUCTION["en"]).format(
        words=", ".join(words), text=str(text or "")
    )


def bullet_points(text: str, language: str, llm_call: Optional[Callable[[str], str]] = None) -> List[str]:
    """Points of the note: every word is a word of the note or a form of it.

    A word the model invented is dropped from the point; a point left with no word of the
    note is dropped as a whole. Without a model the points come from the note's own words.
    """
    words = note_words(text)
    if not words:
        return []
    lang = _language_of_or_text(text, language)
    given: List[str] = []
    if llm_call:
        parsed = parse_model_json(str(llm_call(_points_prompt(text, lang, words)) or ""))
        raw = (parsed or {}).get("points")
        if isinstance(raw, str):
            raw = [raw]
        given = [str(point) for point in (raw or []) if str(point).strip()]
    if not given:
        given = _points_from_words(text, lang)
    points: List[str] = []
    for raw_point in given:
        kept = [word for word in _tokens(raw_point) if _allowed_word(word, words)]
        if kept:
            points.append(" ".join(kept))
    return points


def human_text(text: str, language: Optional[str] = None) -> str:
    """The only form a note text is shown to a person: through the honesty guard of the chat."""
    t = str(text or "")
    return chat_honesty_runtime.strip_service_text(t, language or detect_language(t))


PENDING_SOURCE = "notes_pending"
PENDING_ANSWER_SECONDS = 120
PENDING_KIND_QUESTION = "question"
PENDING_KIND_CONFIRM_DELETE = "confirm_delete"
NOTE_GATE_WORDS = {"заметка", "заметки", "заметку", "notiz", "notizen", "note", "notes"}
ANSWER_KIND_WORDS = {
    "question": {"ru": {"дословно", "по пунктам", "пунктам", "пункты"}, "de": {"wortlich", "punkte"}, "en": {"verbatim", "points"}},
    "confirm_delete": {"ru": {"да", "нет"}, "de": {"ja", "nein"}, "en": {"yes", "no"}},
}
SHOW_NOTE_WORDS = {"покажи", "показать", "покажи заметки", "покажи заметку", "zeige", "show"}
EDIT_NOTE_WORDS = {"отредактируй", "правь", "исправь", "измени", "edit", "change"}
DELETE_NOTE_WORDS = {"удали", "стереть", "убери", "delete", "remove"}
ADD_NOTE_WORDS = {"запиши", "напиши", "записать", "написать", "schreib", "write"}


# The words that ask for the note to be made: the act of writing it down. A word that only
# asks about the skill («ты умеешь создавать заметки?») is not an act, so it is not here.
NOTE_REQUEST_ACTION_WORDS: Dict[str, set] = {
    "ru": ADD_NOTE_WORDS | {"сделай", "сделать", "создай", "создать", "оформи", "оформить",
                            "напомни", "напомнить", "добавь", "добавить", "внеси", "внести",
                            "сформулируй", "сформулировать", "назови", "назвать"},
    "de": ADD_NOTE_WORDS | {"mache", "machen", "erstelle", "erstellen", "nenne", "genannt"},
    "en": ADD_NOTE_WORDS | {"make", "create", "remind", "mention", "call"},
}


def _now_ts() -> int:
    return int(time.time())


_TEXTS: Dict[str, Dict[str, str]] = {
    "ru": {
        "none": "Заметок пока нет.",
        "list": "Заметки: {titles}.",
        "which": "Какая из них? {titles}.",
        "not_found": "Заметки «{title}» у меня нет. Есть: {titles}.",
        "one": "В заметке про {title}: {text}.",
        "others": " Рядом: {titles}.",
        "edited": "Изменил заметку: {text}.",
        "was": " Было: {text}.",
        "delete_one": "Удалить заметку «{title}»?",
        "delete_many": "Удалить {count} {word}: {titles}? Да/Нет",
        "how_one": "Сохранить дословно или по пунктам заметку «{title}»?",
        "how_many": "Сохранить дословно или по пунктам: заметки {titles}?",
        "saved_one": "Сохранил: {text}.",
        "saved_many": "Сохранил заметки: {titles}.",
        "deleted_many": "Удалил {count} {word}.",
        "deleted_one": "Удалил {title}.",
        "kept_many": "Не удаляю {count} {word}.",
        "kept_one": "Не удаляю {title}.",
    },
    "de": {
        "none": "Es gibt noch keine Notizen.",
        "list": "Notizen: {titles}.",
        "which": "Welche davon? {titles}.",
        "not_found": "Eine Notiz „{title}“ habe ich nicht. Es gibt: {titles}.",
        "one": "Notiz „{title}“: {text}.",
        "others": " Außerdem: {titles}.",
        "edited": "Notiz geändert: {text}.",
        "was": " Vorher: {text}.",
        "delete_one": "Notiz „{title}“ löschen?",
        "delete_many": "{count} {word} löschen: {titles}? Ja/Nein",
        "how_one": "Die Notiz „{title}“ wörtlich oder in Punkten speichern?",
        "how_many": "Wörtlich oder in Punkten speichern: die Notizen {titles}?",
        "saved_one": "Gespeichert: {text}.",
        "saved_many": "Notizen gespeichert: {titles}.",
        "deleted_many": "{count} {word} gelöscht.",
        "deleted_one": "Gelöscht: {title}.",
        "kept_many": "{count} {word} bleiben.",
        "kept_one": "„{title}“ bleibt.",
    },
    "en": {
        "none": "No notes yet.",
        "list": "Notes: {titles}.",
        "which": "Which one? {titles}.",
        "not_found": "I have no note \"{title}\". There are: {titles}.",
        "one": "Note {title}: {text}.",
        "others": " Also: {titles}.",
        "edited": "Edited note: {text}.",
        "was": " It was: {text}.",
        "delete_one": "Delete note \"{title}\"?",
        "delete_many": "Delete {count} {word}: {titles}? Yes/No",
        "how_one": "Store the note verbatim or as points: {title}?",
        "how_many": "Store verbatim or as points for the notes {titles}?",
        "saved_one": "Saved: {text}.",
        "saved_many": "Saved the notes: {titles}.",
        "deleted_many": "Deleted {count} {word}.",
        "deleted_one": "Deleted {title}.",
        "kept_many": "Not deleting {count} {word}.",
        "kept_one": "Not deleting {title}.",
    },
}
# How many titles a question about deleting several notes names.
TITLES_IN_QUESTION = 8
_QUOTES = {"ru": "«{}»", "de": "„{}“", "en": '"{}"'}


def _said(language: str, key: str, **values: Any) -> str:
    return _TEXTS.get(language, _TEXTS["en"])[key].format(**values)


def _notes_word(count: int, language: str) -> str:
    """The word «заметка» in the form a speaker of the language expects after the number."""
    if language == "de":
        return "Notiz" if int(count) == 1 else "Notizen"
    if language != "ru":
        return "note" if int(count) == 1 else "notes"
    mod10, mod100 = int(count) % 10, int(count) % 100
    if mod10 == 1 and mod100 != 11:
        return "заметку"
    if 2 <= mod10 <= 4 and not 12 <= mod100 <= 14:
        return "заметки"
    return "заметок"


def _delete_card_reply(titles: List[str], language: str) -> str:
    """The question names what would go: a number alone hides which notes these are."""
    quote = _QUOTES.get(language, _QUOTES["en"])
    named = ", ".join(quote.format(t) for t in titles[:TITLES_IN_QUESTION])
    if len(titles) > TITLES_IN_QUESTION:
        named += " …"
    return _said(language, "delete_many", count=len(titles), word=_notes_word(len(titles), language), titles=named)


def request_delete_confirmation(project: str, user_id: str, session_id: Optional[str], cpath: str,
                                user_message: str, note_ids: List[Any],
                                language: Optional[str] = None) -> Dict[str, Any]:
    """Ask once before removing several stored notes at the request of the owner. The notes stay
    untouched until the person answers; the ids are remembered so a «Да» removes exactly them."""
    ids = [nid for nid in (note_ids or []) if nid is not None]
    if not ids:
        raise ValueError("нет сохранённых заметок для удаления")
    lang = str(language or "").strip().lower() or detect_language(str(user_message or ""))
    titles = {str(n.get("id")): str(n.get("title") or "").strip() for n in list_notes(project)}
    reply = _delete_card_reply([titles.get(str(nid), "") for nid in ids], lang)
    meta = {"source": PENDING_SOURCE, "kind": PENDING_KIND_CONFIRM_DELETE, "text": "",
            "language": lang, "asked_ts": _now_ts(), "note_ids": ids}
    action_set_id = action_runtime.save_action_set(
        project=project, session_id=session_id, user_id=user_id, context_path=cpath,
        user_message=user_message, reply=reply, needs_approval=True, actions=[],
        status="pending", meta=meta,
    )
    return {"reply": reply, "pending": True, "action_set_id": int(action_set_id), "language": lang}


def request_delete(project: str, user_id: str, session_id: Optional[str], cpath: str,
                   user_message: str, title: str = "", language: str = "ru") -> Dict[str, Any]:
    """Ask before deleting: the one note the person named, or all of them when none was named.
    A name that fits no note, or several, never grows into «delete everything»."""
    notes = list_notes(project)
    if not notes:
        return {"reply": _said(language, "none")}
    if not note_words(title):
        return request_delete_confirmation(project, user_id, session_id, cpath, user_message,
                                           [n.get("id") for n in notes], language=language)
    found = get_note(project, title)
    if not found:
        titles = ", ".join(str(n.get("title") or "").strip() for n in notes)
        return {"reply": _said(language, "not_found", title=title, titles=titles)}
    if found.get("ask"):
        return _show_reply(project, language, title)
    name = str(found.get("title") or "")
    reply = _said(language, "delete_one", title=name)
    action_set_id = _save_pending(project, user_id, session_id, cpath, user_message, reply,
                                  PENDING_KIND_CONFIRM_DELETE, "", language, title=name,
                                  note_id=found.get("id"))
    return {"reply": reply, "pending": True, "action_set_id": action_set_id}


def _save_pending(project: str, user_id: str, session_id: Optional[str], cpath: str,
                  user_message: str, reply: str, kind: str, text: str,
                  language: str, title: Optional[str] = None,
                  note_id: Optional[Any] = None) -> int:
    meta = {"source": PENDING_SOURCE, "kind": kind, "text": str(text or ""),
            "language": language, "asked_ts": _now_ts()}
    if title:
        meta["title"] = title
    if note_id is not None:
        meta["note_id"] = note_id
    return action_runtime.save_action_set(
        project=project,
        session_id=session_id,
        user_id=user_id,
        context_path=cpath,
        user_message=user_message,
        reply=reply,
        needs_approval=True,
        actions=[],
        status="pending",
        meta=meta,
    )


def _pending_rows(project: str, user_id: str, session_id: Optional[str]) -> List[Dict[str, Any]]:
    """Every pending note of this message: one row was saved per note the person asked for."""
    conn = dbi.db_conn(project)
    try:
        rows = conn.execute(
            "SELECT id, ts, user_id, session_id, status, meta_json "
            "FROM action_sets WHERE user_id=? AND session_id=? AND status='pending' AND meta_json LIKE ? "
            "ORDER BY id",
            (user_id, session_id, "%" + PENDING_SOURCE + "%"),
        ).fetchall()
        found: List[Dict[str, Any]] = []
        for row in rows:
            meta = json.loads(row["meta_json"] or "{}")
            if str(meta.get("source") or "") != PENDING_SOURCE:
                continue
            found.append({"id": int(row["id"]), "ts": int(row["ts"] or 0), "status": row["status"], "meta": meta})
        return found
    finally:
        conn.close()


def _clean_answer(answer: str, language: str) -> bool:
    low = str(answer or "").strip().lower()
    if not low:
        return False
    if consent_runtime.classify_consent(answer) in ("yes", "no"):
        return True
    words = ANSWER_KIND_WORDS.get("question", {}).get(language, set()) | ANSWER_KIND_WORDS.get("confirm_delete", {}).get(language, set())
    return any(low == word or low.startswith(word) for word in words)


def _request_text(raw_msg: str, language: str) -> str:
    parts = str(raw_msg or "").split(":", 1)
    if len(parts) > 1:
        return parts[1].strip()
    tokens = _tokens(raw_msg)
    skip = ADD_NOTE_WORDS.get(language, ADD_NOTE_WORDS.get("en", set())) | NOTE_GATE_WORDS | SHOW_NOTE_WORDS | EDIT_NOTE_WORDS | DELETE_NOTE_WORDS
    return " ".join(word for word in tokens if word not in skip)


_CLOSED_QUESTION_REPLY = {
    "ru": "Уже поздно: прежний вопрос по заметкам отменён, надо спросить заново.",
    "de": "Zu spät: Die frühere Notizfrage wurde abgesagt, bitte erneut fragen.",
    "en": "Too late: the earlier note question was canceled, please ask again.",
}


def _cancel_notice(count: int, language: str) -> str:
    """The sentence a person always hears when a waiting note question was closed by their words."""
    if language == "ru":
        return "Прежний вопрос по заметкам отменён." if count == 1 else f"Прежние вопросы по заметкам ({count}) отменены."
    if language == "de":
        return "Die frühere Notizfrage wurde abgesagt." if count == 1 else f"Die früheren Notizfragen ({count}) wurden abgesagt."
    return "The earlier note question was canceled." if count == 1 else f"The earlier note questions ({count}) were canceled."


def _chat(out: Dict[str, Any], cpath: str, canceled: int = 0) -> Any:
    reply = human_text(str(out.get("reply") or ""), str(out.get("language") or detect_language(out.get("reply") or "")))
    if canceled:
        reply = f"{reply} {_cancel_notice(int(canceled), str(out.get('language') or 'en'))}".strip()
    return chat_response(
        reply=reply,
        mode="chat",
        needs_approval=bool(out.get("pending")),
        action_set_id=out.get("action_set_id"),
        actions=[],
        tool_calls=[],
        memory_writes={},
        context_path=cpath,
    )


def _show_reply(project: str, language: str, query: str = "") -> Dict[str, Any]:
    notes = list_notes(project)
    if not notes:
        return {"reply": _said(language, "none")}
    titles = ", ".join(str(n.get("title") or "").strip() for n in notes)
    found = get_note(project, query) if query else None
    if not found:
        return {"reply": _said(language, "list", titles=titles)}
    if found.get("ask"):
        asked = [str(n.get("title") or "") for n in notes if int(n.get("id")) in [int(x) for x in found["ask"]]]
        return {"reply": _said(language, "which", titles=", ".join(asked))}
    reply = _said(language, "one", title=str(found.get("title") or ""), text=str(found.get("text") or ""))
    others = [str(n.get("title") or "") for n in notes if not _same_id(n.get("id"), found.get("id"))]
    if others:
        reply += _said(language, "others", titles=", ".join(others))
    return {"reply": reply}


def change_note(project: str, title: str, text: str, language: str, add: bool = False) -> str:
    """Replace the text of the note the person named, or add to it, and answer. No such note, or
    several: say which there are. A replaced text is named in the answer, so nothing is lost."""
    found = get_note(project, title)
    if not found:
        notes = list_notes(project)
        if not notes:
            return _said(language, "none")
        titles = ", ".join(str(n.get("title") or "") for n in notes)
        return _said(language, "not_found", title=title, titles=titles)
    if found.get("ask"):
        return str(_show_reply(project, language, title)["reply"])
    before = str(found.get("text") or "").strip()
    if add:
        note = update_note(project, found["id"], f"{before}; {text}" if before else text)
        return _said(language, "edited", text=str(note["text"]))
    # A title made of the old text would now name something the note no longer says.
    named = note_words(found.get("title") or "")
    outdated = not set(named) & set(note_words(text)) and set(named) <= set(note_words(before))
    update_note(project, found["id"], text, title=text if outdated else "")
    return _said(language, "edited", text=text) + (_said(language, "was", text=before) if before else "")


def handle_notes_request(raw_msg: str, project: str, user_id: str,
                         session_id: Optional[str], cpath: str,
                         llm_call: Optional[Callable[[str], str]] = None) -> Any:
    language = detect_language(raw_msg)
    tokens = set(_tokens(raw_msg))
    pending = _pending_rows(project, user_id, session_id)
    owns_gate = any(_is_note_word(word, language) for word in _speech_tokens(raw_msg))
    if pending and _clean_answer(raw_msg, language):
        out = apply_notes_answer(project, user_id, raw_msg, session_id=session_id, language=language, llm_call=llm_call)
        if out.get("handled") or out.get("reply"):
            return _chat(out, cpath)
        if len(_pending_rows(project, user_id, session_id)) < len(pending):
            # the message closed the waiting question (late, or not an answer to it): say so —
            # a question a person was asked must never disappear in silence
            out = {"reply": _CLOSED_QUESTION_REPLY.get(language, _CLOSED_QUESTION_REPLY["en"]),
                   "language": language}
            return _chat(out, cpath)
    if pending and not owns_gate:
        # neither an answer nor a note of its own: the question stays open, the chat answers
        return None
    canceled = len(pending)
    for row in pending:
        action_runtime.update_action_set_status(project, int(row["id"]), "canceled")

    if not owns_gate:
        return None

    if tokens & SHOW_NOTE_WORDS:
        if "заметки" in tokens or "notes" in tokens or "notizen" in tokens:
            out = _show_reply(project, language)
        else:
            out = _show_reply(project, language, " ".join(tokens))
        out["language"] = language
        return _chat(out, cpath, canceled)

    if tokens & EDIT_NOTE_WORDS:
        found = get_note(project, " ".join(tokens))
        if not found or found.get("ask"):
            return _chat({**_show_reply(project, language), "language": language}, cpath, canceled)
        new_text = _request_text(raw_msg, language)
        updated = update_note(project, found.get("id"), new_text)
        if not updated:
            return None
        out = {"reply": _said(language, "edited", text=updated.get("text")), "language": language}
        return _chat(out, cpath, canceled)

    if tokens & DELETE_NOTE_WORDS:
        found = get_note(project, " ".join(tokens))
        if not found or found.get("ask"):
            return None
        out = {**request_delete(project, user_id, session_id, cpath, raw_msg, " ".join(tokens), language),
               "language": language}
        return _chat(out, cpath, canceled)

    if is_note_request(raw_msg, language):
        entries = note_requests(raw_msg, language)
        if not entries:
            return None
        titles = [str(entry.get("title") or "") for entry in entries]
        if len(titles) == 1:
            question = _said(language, "how_one", title=titles[0])
        else:
            quote = _QUOTES.get(language, _QUOTES["en"])
            question = _said(language, "how_many", titles=", ".join(quote.format(title) for title in titles))
        action_set_ids = [
            _save_pending(project, user_id, session_id, cpath, raw_msg, question, PENDING_KIND_QUESTION,
                          str(entry.get("text") or ""), language, title=str(entry.get("title") or ""))
            for entry in entries
        ]
        out = {"reply": question, "language": language, "pending": True,
              "action_set_id": action_set_ids[0], "action_set_ids": action_set_ids}
        return _chat(out, cpath, canceled)

    return None


def apply_notes_answer(project: str, user_id: str, answer: str,
                       session_id: Optional[str] = None, language: Optional[str] = None,
                       llm_call: Optional[Callable[[str], str]] = None) -> Dict[str, Any]:
    pending = _pending_rows(project, user_id, session_id)
    if not pending:
        return {"handled": False, "action_set_id": None, "reply": "", "language": language or "en"}
    lang = str(pending[0]["meta"].get("language") or language or detect_language(answer))
    asked_ts = int(pending[0]["meta"].get("asked_ts") or pending[0]["ts"])
    if abs(_now_ts() - asked_ts) >= int(PENDING_ANSWER_SECONDS):
        for row in pending:
            action_runtime.update_action_set_status(project, int(row["id"]), "canceled")
        return {"handled": False, "action_set_id": int(pending[0]["id"]), "reply": "", "language": lang}
    low = str(answer or "").strip().lower()
    kind = str(pending[0]["meta"].get("kind") or "")

    if kind == PENDING_KIND_QUESTION:
        verbatim = ANSWER_KIND_WORDS.get("question", {}).get(lang, set()) & {"дословно", "как есть", "текст", "verbatim", "wort"}
        points = ANSWER_KIND_WORDS.get("question", {}).get(lang, set()) & {"по пунктам", "пунктам", "пункты", "punkte", "points"}
        if any(low == word or low.startswith(word) for word in verbatim):
            mode = "verbatim"
        elif any(low == word or low.startswith(word) for word in points):
            mode = "points"
        else:
            for row in pending:
                action_runtime.update_action_set_status(project, int(row["id"]), "canceled")
            return {"handled": False, "action_set_id": int(pending[0]["id"]), "reply": "", "language": lang}
        saved: List[Dict[str, Any]] = []
        for row in pending:
            meta = row["meta"]
            text = str(meta.get("text") or "")
            title = str(meta.get("title") or "") or suggest_title(text, lang)
            if mode == "verbatim":
                note = add_note(project, user_id, title, text)
            else:
                parts = bullet_points(text, lang, llm_call)
                note = add_note(project, user_id, title, "\n".join(parts) if parts else text)
            action_runtime.update_action_set_status(project, int(row["id"]), "done")
            saved.append(note)
        if len(saved) == 1:
            reply = _said(lang, "saved_one", text=saved[0].get("text"))
        else:
            named = "; ".join(f"{n.get('title')}: {n.get('text')}" for n in saved)
            reply = _said(lang, "saved_many", titles=named)
        return {"handled": True, "action_set_id": int(pending[0]["id"]), "reply": reply,
                "language": lang, "note": saved[0], "notes": saved}

    if kind == PENDING_KIND_CONFIRM_DELETE:
        meta = pending[0]["meta"]
        title = str(meta.get("title") or "")
        note_ids = meta.get("note_ids")
        answer_consent = consent_runtime.classify_consent(answer)
        if answer_consent == "yes":
            if isinstance(note_ids, list) and note_ids:
                removed = [n for nid in note_ids if (n := delete_note(project, nid))]
                if not removed:
                    action_runtime.update_action_set_status(project, int(pending[0]["id"]), "canceled")
                    return {"handled": False, "action_set_id": int(pending[0]["id"]), "reply": "", "language": lang}
                action_runtime.update_action_set_status(project, int(pending[0]["id"]), "done")
                reply = _said(lang, "deleted_many", count=len(removed), word=_notes_word(len(removed), lang))
                return {"handled": True, "action_set_id": int(pending[0]["id"]), "reply": reply,
                        "language": lang, "notes": removed}
            deleted = delete_note(project, meta.get("note_id"))
            action_runtime.update_action_set_status(project, int(pending[0]["id"]), "done")
            if not deleted:
                action_runtime.update_action_set_status(project, int(pending[0]["id"]), "canceled")
                return {"handled": False, "action_set_id": int(pending[0]["id"]), "reply": "", "language": lang}
            reply = _said(lang, "deleted_one", title=deleted.get("title") or title)
            return {"handled": True, "action_set_id": int(pending[0]["id"]), "reply": reply, "language": lang, "note": deleted}
        if answer_consent == "no":
            action_runtime.update_action_set_status(project, int(pending[0]["id"]), "canceled")
            if isinstance(note_ids, list) and note_ids:
                reply = _said(lang, "kept_many", count=len(note_ids), word=_notes_word(len(note_ids), lang))
            else:
                reply = _said(lang, "kept_one", title=title)
            return {"handled": True, "action_set_id": int(pending[0]["id"]), "reply": reply, "language": lang}
        action_runtime.update_action_set_status(project, int(pending[0]["id"]), "canceled")
        return {"handled": False, "action_set_id": int(pending[0]["id"]), "reply": "", "language": lang}

    for row in pending:
        action_runtime.update_action_set_status(project, int(row["id"]), "canceled")
    return {"handled": False, "action_set_id": int(pending[0]["id"]), "reply": "", "language": lang}
