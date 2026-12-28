#!/usr/bin/env python3
"""
Shopping list runtime — household helper, no LLM, no tools, no confirmation
except for clearing the whole list.

The shared family list is a plain text file under the project files mount
(``LIST_FILE_NAME``), one item per line. The author is recorded at add time as
``<item> (<display name>)`` via ``family_runtime.display_name``.
Add/list/remove happen immediately; clear needs confirmation. The answer built
by ``format_reply`` is a short human sentence in the language of the message,
without technical tokens (no id, Context:, Actions:, tool names, /exec).
"""

from __future__ import annotations

import itertools
import os
import pathlib
import re
import time
from typing import Any, Dict, List

import json
from typing import Optional

import infra.db as dbi
from core_context import project_dir
from foundation_runtime import _p, _sid, _uid
from family_runtime import display_name
from main_parsing_runtime import listed, parse_model_json
from infra.tool_runtime import ollama_chat

LIST_FILE_NAME = "shopping_list.txt"
SUPPORTED_LANGUAGES = ("ru", "de", "en")
# One marker for every pending row of the list code: the clear confirmation and the
# answer of a list question are read by the same reader, by the kind kept in the meta.
PENDING_SOURCE = "shopping_list_pending"
PENDING_KIND_CLEAR = "clear"
PENDING_KIND_QUESTION = "question"
# How long the answer of a list question stays the answer of that question.
PENDING_ANSWER_SECONDS = 120
# Words that decline an answer, besides the yes/no sets of command_runtime.
DECLINE_WORDS: Dict[str, set] = {"ru": {"ничего", "никогда"}, "de": {"nichts"}, "en": {"nothing"}}


def list_path(project: str) -> pathlib.Path:
    pdir = project_dir(_p(project))
    (pdir / "files").mkdir(parents=True, exist_ok=True)
    return (pdir / "files" / LIST_FILE_NAME)


def _read_lines(project: str) -> List[str]:
    path = list_path(project)
    if not path.is_file():
        return []
    return [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


ACTIONS = ("add", "list", "remove", "clear", "none")


# Words that soften a request but name nothing: they are recognized the same way in
# every language, so a service word of one language is never a good of another.
SERVICE_WORDS: set = {"nam", "бы", "забыть", "пожалуйста", "bitte", "слушай", "короче",
                      "agent", "алиса"}
# Words that place a bought verb in a narrative past: a story about what was bought
# is not a request to change the list.
PAST_MARKERS: Dict[str, set] = {
    "ru": {"вчера", "позавчера", "раньше", "ранее", "прежде", "тогда"},
    "de": {"gestern", "vorgestern", "früher", "vorher", "damals"},
    "en": {"yesterday", "previously", "before", "then"},
}
def _norm(word: str) -> str:
    return str(word).strip().lower()


def _stem(word: str, stem_len: int = 5) -> str:
    """The stem a word is judged by: its first stem_len letters."""
    return _norm(word)[:stem_len]


def _claimed_elsewhere(word: str, group: set, v: Optional[Dict[str, set]]) -> bool:
    """The word is exactly a known word of another group, so it keeps that meaning.

    Only a word unknown to the code can be read as a form of a group word: «купи» is the
    request to buy and not the past «купили», «покупок» names the list and not the bought
    things. Without the language vocabulary nothing is claimed, and the stem rule works as
    before (that is how a model item is matched to a word of the message).
    """
    if not v:
        return False
    w = _norm(word)
    return bool(w) and any(w in g for g in v.values())


def _match(word: str, group, stem_len: int = 5, v: Optional[Dict[str, set]] = None) -> bool:
    """Is the word a form of a word of the group?

    No phrase table here: a word matches when it is the group word itself, when one of
    them is a prefix of the other (the stem the person wrote), or when both share the
    first stem_len letters. Short words (2-3 letters) match exactly only, so «мед» stays
    a good and not a match of «me». A word that the code knows exactly as a word of
    another group keeps that meaning and is not read as a stem form.
    """
    w = _norm(word)
    if not w:
        return False
    if any(w == str(entry).strip().lower() for entry in group):
        return True
    if _claimed_elsewhere(w, group, v):
        return False
    for entry in group:
        e = str(entry).strip().lower()
        if len(w) >= stem_len and len(e) >= stem_len and _stem(w, stem_len) == _stem(e, stem_len):
            return True
        if len(w) >= 4 and len(e) >= 4:
            shorter, longer = (w, e) if len(w) <= len(e) else (e, w)
            if longer.startswith(shorter):
                return True
    return False


VOCAB: Dict[str, Dict[str, set]] = {
    "ru": {
        "add": {"добавь", "добави", "добавить", "добавляй", "добавим", "добавьте", "добавлю",
                "добавили", "прибавь",
                "припиши", "приписать", "внеси", "внести", "внесём", "внесу", "занеси", "занести",
                "положи", "положить", "запиши", "записать", "напиши", "написать"},
        "buy": {"купить", "купи", "куплю", "купим", "купите", "закупить", "закупим", "закуплю",
                "накупить", "накупим", "докупить", "докупи", "докупим", "прикупить", "прикупи", "прикупим"},
        "bought": {"купили", "купил", "купила", "приобрели", "покупали", "закупили", "накупили"},
        "need": {"нужно", "надо", "нужны", "нужен", "нужная", "нужное"},
        "remove": {"убери", "убрать", "убирай", "удали", "удалить", "вычеркни", "вычеркнуть",
                   "убрали", "удалили", "вычеркнули"},
        "clear": {"очисти", "очистить", "очистим", "очистите", "обнулить", "обнули", "вычистить"},
        "show": {"покажи", "показ", "посмотри", "посмотреть", "посмотрим", "покажем"},
        "question": {"что", "какой", "какие", "кто"},
        "context": {"список", "списка", "списку", "списком", "списки", "списков", "списочек",
                    "покупки", "покупок", "покупка", "покупкам", "покупками", "закупиться",
                    "закупка", "закупки"},
         "stop": {"запись", "записи", "записью", "записей", "записям", "записях",
                   "привет", "здравствуйте", "добрый", "доброе", "пожалуйста", "пока", "давай",
                   "мы", "я", "ты", "он", "она", "оно", "они", "нас", "меня", "мне", "нам", "тебе",
                   "вам", "им", "с", "со", "из", "в", "на", "для", "у", "о", "по", "к", "ко", "за",
                   "чем", "как", "это", "тут", "там", "есть", "был", "была", "было", "были", "мой",
                   "не", "ни", "про", "об", "при", "без", "до", "после", "сам", "сама",
                   "моя", "моё", "наш", "наша", "наше", "наши", "только", "сегодня", "завтра",
                   "сейчас", "там", "да", "нет",
                   "можно", "нельзя", "следует", "стоит", "могу", "можем", "можете"},
         "names": {"список", "списка", "списку", "списком", "списки", "списков", "списочек",
                   "покупки", "покупок", "покупка", "покупкам", "покупками",
                   "закупка", "закупки", "закупиться", "продукт", "продукты", "продуктов"},
           "conjunctions": {"и", "а", "но", "или"},
           "action": {"расскажи", "скажи", "сообщи", "ответь", "объясни"},
           "politeness": SERVICE_WORDS,
           "past": PAST_MARKERS["ru"],
     },
    "en": {
        "add": {"add", "append", "put", "write", "note", "jot"},
        "buy": {"buy", "shop", "shopping"},
        "bought": {"bought", "got"},
        "need": {"need", "needs", "must", "want"},
        "remove": {"remove", "delete", "drop"},
        "clear": {"clear", "empty", "wipe"},
        "show": {"show", "check"},
        "question": {"what", "which"},
        "context": {"list", "groceries"},
         "stop": {"i", "we", "me", "my", "our", "the", "a", "to", "on", "for", "is", "are", "please",
                   "hello", "hi", "can", "could", "do", "yes", "no",
                   "should", "may", "might", "would"},
         "names": {"list", "lists", "groceries", "product", "products"},
           "conjunctions": {"and", "or", "but"},
           "action": {"tell", "say", "answer", "explain"},
           "politeness": SERVICE_WORDS,
          "past": PAST_MARKERS["en"],
     },
    "de": {
        "add": {"hinzufügen", "füge", "fügen", "schreib", "schreiben", "schreibe", "setze", "setzen"},
        "buy": {"kaufen", "einkaufen", "besorgen"},
        "bought": {"gekauft", "eingekauft", "besorgt"},
        "need": {"brauchen", "müssen", "soll", "sollen"},
        "remove": {"entfernen", "entferne", "streichen", "gestrichen"},
        "clear": {"löschen", "leeren", "leere"},
        "show": {"zeige", "zeigen", "sehen"},
        "question": {"was", "welche", "welcher"},
        "context": {"liste", "einkaufsliste", "shoppzettel", "shoppingliste", "shopliste"},
         "stop": {"ich", "wir", "mir", "mein", "meine", "auf", "der", "die", "das", "dem", "den",
                  "zu", "zur", "für", "ist", "bitte", "hallo", "hi", "kann", "können", "ja", "nein",
                  "hinzu", "dazu", "seine", "ihre", "kannst", "du", "dir", "dich", "uns",
                    "sollte", "könnte", "würde", "von"},
          "names": {"liste", "listen", "produkte", "einkaufsliste", "einkaufslisten",
                    "shopliste", "shoppingliste", "shoppzettel"},
           "conjunctions": {"und", "oder", "aber"},
           "action": {"erzähl", "erzählen", "sag", "sagen", "antworten"},
           "politeness": SERVICE_WORDS,
          "past": PAST_MARKERS["de"],
     },
}


def _vocab(language: str) -> Dict[str, set]:
    return VOCAB.get((language or "ru").strip().lower(), VOCAB["ru"])


def _now_ts() -> int:
    return int(time.time())


def _current_words(current_items: Optional[Any]) -> set:
    """The words of the list as it is right now, lowercased.

    A word that equals an item of the current list is an item of the list, whoever
    the code knows it as: a service word, a name of the list, a verb. Multi-word
    items give their whole form and their words. An empty or absent current list
    changes nothing: the decision then works as it did without the list.
    """
    out: set = set()
    for raw in (current_items or []):
        s = str(raw).strip().lower()
        if not s:
            continue
        out.add(s)
        for w in re.findall(r"\w+(?:[-']\w+)*", s):
            out.add(w)
    return out


def _is_list_name(word: str) -> bool:
    """A word that names the list itself is never a good, whoever decided the item.

    Matching is case-insensitive over the list-name forms of every language in VOCAB.
    """
    w = str(word).strip().lower()
    return bool(w) and any(w in lang_v.get("names", set()) for lang_v in VOCAB.values())


def _explained(word: str, v: Dict[str, set], known_core: set) -> bool:
    """Is the word explained by the code (a service word or a known word), not a good?

    A politeness word is read by its stem of four letters, so «забыть» explains its forms
    «забыл» and «забыла», but «корочка» stays a good and not a form of «короче»."""
    low = str(word).strip().lower()
    return bool(low) and (_match(low, v.get("politeness", set()), 4, v) or _match(low, known_core, 5, v))


def _known_core(v: Dict[str, set]) -> set:
    """The known words that name no good, without the politeness group of its own stem rule.

    The need words are here too: «надо» and «нужно» ask for goods, they name nothing
    themselves, so they are never a good of the phrase. Words that name an action the
    person asks the agent to do (tell, answer) name no good either.
    """
    return (set().union(*(v[name] for name in REQUEST_WORD_SETS))
            | v.get("stop", set()) | v.get("context", set()) | v.get("names", set())
            | v.get("conjunctions", set()) | v.get("need", set()) | v.get("action", set()))


def _clauses(message: str, v: Dict[str, set]) -> List[List[str]]:
    # tokens keep the case as written; vocabulary matching is case-insensitive. Conjunctions
    # stay in the clause: they are the separators that split one goods run from another.
    clauses: List[List[str]] = []
    for chunk in re.split(r"[,.!?;:]+", message):
        clause = [t for t in re.findall(r"\w+(?:'\w+)*", chunk) if t]
        if clause:
            clauses.append(clause)
    return clauses


def _decide_action(clauses: List[List[str]], v: Dict[str, set]) -> str:
    words = {w.lower() for clause in clauses for w in clause}

    def hit(group: set, stem_len: int = 5) -> bool:
        return any(_match(w, group, stem_len, v) for w in words)

    has_context = hit(v["context"])
    if hit(v["clear"]) and has_context:
        return "clear"
    if hit(v["remove"]) or hit(v["bought"]):
        if hit(v["bought"]) and not hit(v["remove"]) and hit(v.get("past", set())):
            # a story about what was bought in the past names nothing for the list:
            # only a request to take something off the list removes it
            return "none"
        return "remove"
    if hit(v["add"]):
        return "add"
    if has_context and (hit(v["show"]) or hit(v["question"])):
        return "list"
    if hit(v["buy"]) and (has_context or hit(v["need"])):
        return "add"
    return "none"


def _goes_on(lowered: List[str], v: Dict[str, set]) -> bool:
    """Does this later clause carry the request on up to the name of the list?

    «Setz Milch, Brot und Kaffee auf die Einkaufsliste» does, «Add milk, then show me the
    list» asks for something else."""
    other = v["show"] | v["question"] | v["clear"] | v["action"]
    return (any(_match(low, v["context"] | v["names"], 5, v) for low in lowered)
            and not any(_match(low, other, 5, v) for low in lowered))


def _extract_items(clauses: List[List[str]], v: Dict[str, set], action: str,
                   current_items: Optional[Any] = None) -> List[str]:
    if action not in ("add", "remove"):
        return []
    current = _current_words(current_items)
    item_verbs = (v["add"] | v["buy"] | v["bought"] | v["remove"]) if action == "add" else (v["remove"] | v["bought"])
    known_core = _known_core(v)
    conjunctions = v.get("conjunctions", set())
    # a word that lies in the list right now is an item, so it names nothing as a service word
    items: List[str] = []
    run: List[str] = []
    trigger_seen = False

    def close_run() -> None:
        nonlocal run
        if run:
            items.append(" ".join(run))
            run = []

    for clause in clauses:
        lower = [w.lower() for w in clause]
        if any(_match(w, item_verbs - current, 5, v) for w in lower) or (trigger_seen and _goes_on(lower, v)):
            trigger_seen = True
            for word, low in zip(clause, lower):
                if low in current:
                    # a word of the message that lies in the list names its own item
                    close_run()
                    items.append(word)
                elif low in conjunctions:
                    # a conjunction splits one goods run from another
                    close_run()
                elif _explained(low, v, known_core):
                    # a service word of the code names no good
                    close_run()
                else:
                    run.append(word)
            close_run()
        elif trigger_seen and lower and all(low in current or low in conjunctions
                                            or not _explained(low, v, known_core) for low in lower):
            # a clause that names only goods, or words of the list itself: the punctuation
            # that split it from the request already separated it from the other goods
            for word, low in zip(clause, lower):
                if low in current:
                    close_run()
                    items.append(word)
                elif low in conjunctions:
                    close_run()
                else:
                    run.append(word)
            close_run()
    return items


def goods_in(message: str, action: str) -> List[str]:
    """The goods the rules read in the message, in its own words; more than goods may follow them."""
    v = _vocab(detect_language(message))
    return _extract_items(_clauses(message, v), v, action, [])


def _answer_items(message: str, language: str, current_items: Optional[Any] = None) -> List[str]:
    """The goods named by an answer that is only a list of words.

    Words the code knows as service words name nothing; a word that lies in the list
    right now names itself. Words unknown to the code that stand next to each other are
    ONE item, because an answer is not a clause with a request word — «зубную пасту» is
    one item, while words split by a conjunction are separate items.
    """
    v = _vocab(language)
    current = _current_words(current_items)
    known_core = _known_core(v)
    items: List[str] = []
    run: List[str] = []
    for chunk in re.split(r"[,.!?;:\n]+", message or ""):
        for word in re.findall(r"\w+(?:[-']\w+)*", chunk):
            low = word.lower()
            if low in v.get("conjunctions", set()):
                if run:
                    items.append(" ".join(run))
                    run = []
                continue
            if low in current or not _explained(low, v, known_core):
                run.append(word)
            elif run:
                items.append(" ".join(run))
                run = []
        if run:
            items.append(" ".join(run))
            run = []
    return items


def _echo_families(message: str, language: str, goods: Optional[Any] = None) -> List[set]:
    """The words the answer must not say again.

    A word the code explains as a word that names nothing (a politeness, an article, a
    preposition, a need, the verb of the request) only carried the request: the answer is
    the code's own sentence, so it does not repeat those words, and a word that carries a
    form of one of them is not used either. The goods and the name of the list are what
    the answer is about, so they may be named again.

    A single letter is not a word the answer could choose differently: it is a case marker
    inside the phrase (the Russian «в списке»), so it is not a word of the request the
    answer must say another way.
    """
    v = _vocab(language)
    known_core = _known_core(v)
    goods_words = {_norm(w) for g in (goods or []) for w in re.findall(r"\w+(?:[-']\w+)*", str(g))}
    families: List[set] = []
    for word in re.findall(r"\w+(?:[-']\w+)*", message or ""):
        low = _norm(word)
        if len(low) < 2 or low in goods_words or _is_list_name(low):
            continue
        if _explained(low, v, known_core):
            families.append(_word_family(low, v))
    return families


def _word_family(word: str, v: Dict[str, set]) -> set:
    """The family of a word as the code reads it.

    A word the code knows exactly is its own family: only this word is not said again. A
    word the code does not know is read as a form of the known word that explains it, so
    every form of that word belongs to the family and is not said again either.
    """
    low = _norm(word)
    if any(low in group for group in v.values()):
        return {low}
    fam = {low}
    for name, group in v.items():
        stem_len = 4 if name == "politeness" else 5
        for entry in group:
            e = _norm(entry)
            if _match(low, {e}, stem_len, v):
                fam.add(e)
                fam.update(w for w in group if _match(w, {e}, stem_len, v))
    return fam


def _is_echo(word: str, families: List[set]) -> bool:
    """The reply word is a word of the request the person used, or a form of it."""
    low = _norm(word)
    return any(low in fam for fam in families)


def _answer_phrase(key: str, language: str, families: List[set], **kw) -> str:
    """The code's own sentence for the slot, in a form that does not say a word of the
    request again: the plain phrasing when nothing would be repeated, else the first form
    of the pool that names only what the answer is about."""
    lang = (language or "ru").strip().lower()
    template = REPLY_TEMPLATES.get(lang, REPLY_TEMPLATES["ru"])[key]
    # the action sentence alone: the multi-request path states each action plainly and
    # names the list once at the end
    primary = template.split(". ")[0] + "." if key in ("add", "remove") else template
    for cand in [primary] + REPLY_VARIANTS.get(lang, {}).get(key, []):
        own = [w for w in re.findall(r"\w+(?:[-']\w+)*", re.sub(r"\{[^}]*\}", " ", cand))]
        if not any(_is_echo(w, families) for w in own):
            return cand.format(**kw)
    return primary.format(**kw)


def _answer_kind(message: str, language: str) -> str:
    """What the next message of the dialogue is: yes, a decline, goods, or a request of its own."""
    import command_runtime as command_runtime
    import consent_runtime

    # a voice message ends with a full stop: «Отмена.» is a decline, not a good
    low = str(message or "").strip().strip(".!,… ").lower()
    consent = consent_runtime.classify_consent(message, language)
    if consent == "yes":
        return "yes"
    v = _vocab(language)
    if consent == "no" or low in command_runtime.NO_WORDS or low in DECLINE_WORDS.get((language or "ru").strip().lower(), set()):
        return "no"
    words = {w.lower() for w in re.findall(r"\w+(?:[-']\w+)*", message or "")}
    request = set().union(*(v[name] for name in REQUEST_WORD_SETS))
    if any(_match(w, request, 5, v) for w in words):
        return "own_request"
    return "items"


ANSWER_INSTRUCTION = (
    "The assistant asked a person a question about the shopping list. Decide what the person's "
    'next message is. Reply one JSON object {"kind":"goods|decline|other"}. goods: it names '
    "things to buy or to take off the list. decline: the person takes the request back, wants "
    "nothing or says to forget it. other: anything else, such as a correction, a complaint that "
    "the assistant misunderstood, a new topic, a question. Nothing else."
)


def _model_answer_kind(message: str, question: str, llm_call: Optional[Any] = None) -> str:
    """What the model reads in the answer: goods, decline or other; empty when it cannot say."""
    prompt = f"{ANSWER_INSTRUCTION} Question: {question} Message: {message}"
    try:
        obj = parse_model_json(str((llm_call or _chat_model_call)(prompt) or ""))
    except Exception:  # noqa: BLE001  without the model the words are read by the rules
        return ""
    kind = str(obj.get("kind") or "").strip().lower() if isinstance(obj, dict) else ""
    return kind if kind in ("goods", "decline", "other") else ""


def parse_shopping_intent(message: str, language: str = "ru",
                          current_items: Optional[Any] = None) -> Dict[str, Any]:
    v = _vocab(language)
    clauses = _clauses(message or "", v)
    action = _decide_action(clauses, v)
    return {"action": action, "items": _extract_items(clauses, v, action, current_items)}


CLASSIFIER_INSTRUCTION = (
    "Decide what the message wants from the shared household shopping list (goods bought at the "
    'store). Reply one JSON object {"action":"add|list|remove|clear|none","items":[...]}. '
    "add when goods are named for that list, even if the list is not mentioned. "
    "list when it asks what is on the list. "
    "none when no store goods are named, another list, a program or a text is meant, or it only asks "
    "what to buy. Items in the message language. Nothing else."
)


def _list_named(clauses: List[List[str]], v: Dict[str, set]) -> bool:
    """The message names the shopping list itself («в список покупок», «в закупки», «auf die Einkaufsliste»)."""
    return any(_match(w.lower(), v["context"] | v["names"], 5, v) for clause in clauses for w in clause)


def _about_the_list(clauses: List[List[str]], v: Dict[str, set],
                    current_items: Optional[Any] = None) -> bool:
    """The words themselves say it is about buying: the list, a purchase, or a point of the list now."""
    current = _current_words(current_items)
    words = {w.lower() for clause in clauses for w in clause}
    return (_list_named(clauses, v) or bool(words & current)
            or any(_match(w, v["buy"], 5, v) for w in words))


# the plain word «list» is said about files and tasks as well; the other names are of the shopping list only
_ANY_LIST_STEMS = ("списо", "списк", "list", "liste")


# what stands before the list when something goes onto it or comes off it
_ONTO_OR_OFF = frozenset("в во на к из с со in into to onto on from off auf zu zur an von vom aus".split())


def _another_list(clauses: List[List[str]], v: Dict[str, set], current_items: Optional[Any]) -> bool:
    """Only the plain word «list» is said, and the message can well be about another one: «a script that sorts a list
    of names», «убери дубликаты из списка адресов», «запиши список гостей: Оля, Пётр». Such a list has a word of its own behind
    it, and nothing goes onto it or comes off it, or it is spoken of on both sides."""
    words = [w.lower() for clause in clauses for w in clause]
    if any(_match(w, v["buy"] | v["bought"], 5, v) or (_match(w, v["context"] | v["names"], 5, v) and not w.startswith(_ANY_LIST_STEMS)) for w in words):
        return False
    known = _known_core(v)
    current = _current_words(current_items)
    if any(w in current for w in words):
        return False
    lists = [at for at, w in enumerate(words) if w.startswith(_ANY_LIST_STEMS)]
    goods = [at for at, w in enumerate(words) if w not in _ONTO_OR_OFF and not _explained(w, v, known)]
    if not lists or not goods:
        return False
    end = next(at for at in itertools.accumulate(map(len, clauses)) if at > lists[0])  # of the clause with the list
    its_own = any(lists[0] < at < end for at in goods)
    return (its_own and not _ONTO_OR_OFF & set(words[max(0, lists[0] - 2):lists[0]])) or goods[0] < lists[0] < goods[-1]


def _rules_may_answer(clauses: List[List[str]], v: Dict[str, set], action: str,
                      current_items: Optional[Any] = None) -> bool:
    """A verb alone says nothing about WHAT is meant: «удали файл notes.txt», «Lösche die Datei»,
    «покажи список файлов» carry the verbs and even the noun of the list. The rules answer only
    when the words are about buying, and a look or a clearing only when every word is explained."""
    if not _about_the_list(clauses, v, current_items):
        return False
    words = [w.lower() for clause in clauses for w in clause]
    if action in ("add", "remove"):
        return not _another_list(clauses, v, current_items)
    if any(_match(w, v["context"] | v["names"], 5, v) and not w.startswith(_ANY_LIST_STEMS) for w in words):
        return True
    known = _known_core(v) | _current_words(current_items)
    return all(_explained(w, v, known) for w in words)


def _ambiguous(clauses: List[List[str]], v: Dict[str, set]) -> bool:
    """The rules cannot decide: a buy is named but the shopping list itself is not."""
    words = {w.lower() for clause in clauses for w in clause}
    buy = any(_match(w, v["buy"], 5, v) for w in words)
    context = any(_match(w, v["context"], 5, v) for w in words)
    return buy and not context


REQUEST_WORD_SETS = ("add", "buy", "bought", "remove", "clear", "show", "question")


def rules_confident(message: str, language: str = "ru",
                    current_items: Optional[Any] = None) -> bool:
    """Can the rules answer this message by themselves, without asking the model?

    A clause that carries a request word is read here, and so is a later one that names the
    list. Another later clause is goods of one word or only words known to the code: anything
    else may be said along the way, so the model reads it. Inside a request clause every word
    must be explained (known to the code), and a word unknown to the code is allowed only as
    a single good of the goods run that opens after the first request word — two goods words
    need a separator between them, and a word with an internal hyphen is one word only when
    every part of it is known. The ambiguous gate (a buy with no word about the list) stays
    a part of confidence. A word that is an item of the current list names an item on its
    own, whatever the code knows it as, so it does not need a separator.
    """
    v = _vocab(language)
    clauses = _clauses(message or "", v)
    if _ambiguous(clauses, v):
        return False
    current = _current_words(current_items)
    known_core = _known_core(v)
    request = set().union(*(v[name] for name in REQUEST_WORD_SETS))
    seen_request_clause = False
    for chunk in re.split(r"[,.!?;:\n]+", message or ""):
        tokens = [t for t in re.findall(r"\w+(?:[-']\w+)*", chunk) if t]
        lowered = [t.lower() for t in tokens]
        goes_on = seen_request_clause and _goes_on(lowered, v)
        if not goes_on and not any(_match(low, request, 5, v) or low in current for low in lowered):
            if seen_request_clause:
                goods = [low not in v["conjunctions"] and not _explained(low, v, known_core) for low in lowered]
                known = any(not good and low not in v["conjunctions"] for good, low in zip(goods, lowered))
                if any(goods) and (known or any(a and b for a, b in zip(goods, goods[1:]))):
                    return False
            continue
        if _another_wish_follows(lowered, v, known_core):
            return False
        seen_request_clause = True
        run_open = goes_on
        previous_is_good = False
        for word, low in zip(tokens, lowered):
            if low in current:
                # a word of the message that lies in the list now names an item by itself
                run_open = True
                previous_is_good = False
                continue
            if _match(low, request, 5, v):
                run_open = True
                previous_is_good = False
                continue
            if _explained(low, v, known_core):
                previous_is_good = False
                continue
            if "-" in word:
                parts = [p.lower() for p in word.split("-") if p]
                if any(not _explained(p, v, known_core) for p in parts):
                    return False
                previous_is_good = False
                continue
            # unknown to the code: a good, allowed only as one word inside the goods run
            if not run_open or previous_is_good:
                return False
            previous_is_good = True
    return seen_request_clause


def _asks_weather_or_time(text: str) -> bool:
    """Such a part has quick rules of its own, so nobody needs to ask the model about it."""
    import main_time_runtime
    import weather_runtime

    return main_time_runtime._is_time_question(text) or (
        weather_runtime.is_weather_request(text) and weather_runtime.is_plain_question(text))


def _another_wish_follows(lowered: List[str], v: Dict[str, set], known: set) -> bool:
    """«Put tea on the list and call the plumber»: the goods stand before the name of the list, and
    after it comes more than single goods. Then the rest may be another wish, which the model reads."""
    named = next((i for i, low in enumerate(lowered) if _match(low, v["context"] | v["names"], 5, v)), None)
    if named is None or all(_explained(low, v, known) for low in lowered[:named]):
        return False
    part: List[str] = []
    for low in [*lowered[named + 1:], ""]:
        if low and low not in v["conjunctions"]:
            part.append(low)
            continue
        unknown = [word for word in part if not _explained(word, v, known)]
        about_the_list = len(unknown) == 1 and any(_match(word, v["add"] | v["remove"], 5, v) for word in part)
        if len(part) > 1 and unknown and not about_the_list and not _asks_weather_or_time(" ".join(part)):
            return True
        part = []
    return False


def _same_word_form(a: str, b: str) -> bool:
    """Two forms of one word («паста»/«пасту», «сметана»/«сметану»): the same first 4 letters, lengths close."""
    return len(a) >= 4 and len(b) >= 4 and a[:4] == b[:4] and abs(len(a) - len(b)) <= 2


def model_items_ok(items: List[str], message: str, language: str = "ru",
                   current_items: Optional[Any] = None) -> bool:
    """Are the words of the model answer goods named in the message itself?

    Every item word must appear in the message as a word that the code does not
    know as a service word, in the goods run of a clause that carries a request
    word (a word before the first request word names nothing for the list). An
    item that the message never names is not a good of this message, so it does
    not pass. A word that names the list itself is rejected as in any path. A
    word with an internal hyphen counts as one word only when no part of it is a
    known service word — as in «что-нибудь», which names no good. A word that is
    an item of the current list names that item, whatever the code knows it as,
    but the message must still name it.
    """
    v = _vocab(language)
    current = _current_words(current_items)
    known_core = _known_core(v)
    request = set().union(*(v[name] for name in REQUEST_WORD_SETS))
    if not items:
        return False
    chunks = [re.findall(r"\w+(?:[-']\w+)*", chunk) for chunk in re.split(r"[,.!?;:\n]+", message or "")]
    lowered = [[t.lower() for t in chunk] for chunk in chunks]
    for raw in items:
        words = [w for w in re.findall(r"\w+(?:[-']\w+)*", str(raw)) if w]
        if not words:
            return False
        for word in words:
            low = word.lower()
            named_in = [(chunk, chunk_lower) for chunk, chunk_lower in zip(chunks, lowered)
                        if any(_match(low, {lw}) or _same_word_form(low, lw) for lw in chunk_lower)]
            if not named_in:
                return False
            if low in current:
                # this word IS a point of the list right now: it names that point
                continue
            if _is_list_name(word) or _explained(low, v, known_core):
                return False
            if "-" in low and any(not _explained(part, v, known_core) for part in low.split("-") if part):
                return False
            named = False
            # the message names the list or a need («нам нужны яйца и мука, добавь в список», «закинь в список
            # покупок кефир»): the good may stand before the request word, or no request word is known at all
            list_or_need = any(_match(lw, v["context"] | v["names"] | v["need"], 5, v)
                               for chunk_lower in lowered for lw in chunk_lower)
            if list_or_need:
                continue
            for chunk, chunk_lower in named_in:
                positions = [i for i, lw in enumerate(chunk_lower) if _match(low, {lw}) or _same_word_form(low, lw)]
                first_request = next((i for i, lw in enumerate(chunk_lower) if _match(lw, request)), None)
                if first_request is not None and any(pos > first_request for pos in positions):
                    named = True
                    break
            if not named:
                return False
    return True


CLARIFY_TEMPLATES: Dict[str, Dict[str, str]] = {
    "ru": {"add": "Что добавить в список?", "remove": "Что убрать из списка?",
           "list": "Что показать в списке?", "clear": "Какой список очистить?",
           "none": "Что именно?"},
    "de": {"add": "Was genau in die Liste?", "remove": "Was genau aus der Liste?",
           "list": "Was steht auf der Liste?", "clear": "Welche Liste löschen?",
           "none": "Was genau?"},
    "en": {"add": "What exactly should I add to the list?", "remove": "What exactly should I remove?",
           "list": "What is on the list?", "clear": "Which list should I clear?",
           "none": "What exactly?"},
}


def clarify_question(language: str, action: str, word: Optional[str] = None) -> str:
    """The short question that stands in place of an action when nothing is known.

    One line in the language of the message. When a word is named, the question
    shows it, so the person sees what the code could not name.
    """
    t = CLARIFY_TEMPLATES.get((language or "ru").strip().lower(), CLARIFY_TEMPLATES["ru"])
    base = t.get(str(action or "none")) or t["none"]
    if word:
        base = base.rstrip("? ") + f" — {word}?"
    return base


def _named_unexplained_word(message: str, language: str) -> Optional[str]:
    """A word of the message that the code cannot name, inside a request clause."""
    v = _vocab(language)
    known = set().union(*v.values())
    request = set().union(*(v[name] for name in REQUEST_WORD_SETS))
    for chunk in re.split(r"[,.!?;:\n]+", message or ""):
        tokens = [t for t in re.findall(r"\w+", chunk) if t]
        lowered = [t.lower() for t in tokens]
        first_request = next((i for i, lw in enumerate(lowered) if lw in request), None)
        if first_request is None:
            continue
        for i, lw in enumerate(lowered):
            if i > first_request and lw not in known:
                return tokens[i]
    return None


def _classifier_prompt(message: str, language: str) -> str:
    return f"{CLASSIFIER_INSTRUCTION} Message ({language}): {message}"


_MODEL_ANSWERS: Dict[str, Any] = {}  # prompt -> (time, answer): one message is decided once, not by every gate


def _chat_model_call(prompt: str, num_predict: int = 60) -> str:
    now = time.time()
    seen = _MODEL_ANSWERS.get(prompt)
    if seen and now - seen[0] < 120:
        return seen[1]
    answer = ollama_chat([{"role": "user", "content": prompt}], num_predict=num_predict)
    for key in [k for k, v in _MODEL_ANSWERS.items() if now - v[0] >= 120]:
        _MODEL_ANSWERS.pop(key, None)
    _MODEL_ANSWERS[prompt] = (now, answer)
    return answer


def _model_answer(raw: Any, current_items: Optional[Any] = None) -> Optional[Dict[str, Any]]:
    obj = raw if isinstance(raw, dict) else parse_model_json(str(raw or ""))
    if not isinstance(obj, dict):
        return None
    action = str(obj.get("action") or "").strip().lower()
    if action not in ACTIONS:
        return None
    items = listed(obj.get("items"), by_comma=True)
    current = _current_words(current_items)
    # a word that names the list is no good, unless it IS a point of the list right now
    items = [i for i in items if not _is_list_name(i) or i.lower() in current]
    return {"action": action, "items": items}


def resolve_shopping_intent(message: str, language: str = "ru",
                            llm_call: Optional[Any] = None,
                            current_items: Optional[Any] = None) -> Dict[str, Any]:
    """Decide what the message wants from the shopping list, and stay out of the rest.

    A verb alone («запиши», «добавь», «убери») is said about anything. The question of the
    list is asked only when the message names the list or a purchase, or the model has confirmed
    that the message is about it; otherwise the message is a talk and goes to the model.
    """
    decision = _decide_shopping_intent(message, language, llm_call, current_items)
    if decision.get("ask") and not decision.get("confirmed"):
        v = _vocab(language)
        clauses = _clauses(message or "", v)
        buying = any(_match(w, v["buy"], 5, v) for clause in clauses for w in clause)
        if not buying and not _list_named(clauses, v):
            return {"action": "none", "items": []}
    return decision


def _decide_shopping_intent(message: str, language: str = "ru",
                            llm_call: Optional[Any] = None,
                            current_items: Optional[Any] = None) -> Dict[str, Any]:
    """The decision itself: the rules first, then at most one question to the model.

    Rules decide first; the model is asked at most once, only when the rules cannot
    decide (a household buy with no word about the list). A model answer counts only
    when its items are goods actually named in the message; otherwise nothing is
    confidently known and the result is the short question, not an action. This
    function decides, it never writes the list. When the list as it is now is supplied,
    a word that lies in it names a point of the list; an action that names nothing is
    the short question, never a statement of an action.
    """
    v = _vocab(language)
    clauses = _clauses(message or "", v)
    action = _decide_action(clauses, v)
    rules = {"action": action, "items": _extract_items(clauses, v, action, current_items)}
    if rules_confident(message, language, current_items):
        if action != "none" and not _rules_may_answer(clauses, v, action, current_items):
            # «ты записал меня неправильно», «удали файл notes.txt»: the verb is there, yet
            # nothing says it is about buying, so the model reads it; silent, it is not ours
            answer = _model_answer((llm_call or _chat_model_call)(_classifier_prompt(message, language)), current_items)
            if (answer and answer["action"] != "none"
                    and (answer["items"] or answer["action"] not in ("add", "remove"))
                    and model_items_ok(answer["items"], message, language, current_items)):
                return answer
            return {"action": "none", "items": []}
        if rules["items"] or action not in ("add", "remove"):
            return rules
        if action == "add":
            # «напиши, что у меня в списке», «schreib mir die Einkaufsliste»: the verb that writes
            # a good down also asks to write the list out, and only the model can tell the two apart
            answer = _model_answer((llm_call or _chat_model_call)(_classifier_prompt(message, language)), current_items)
            if answer and answer["action"] == "list" and _list_named(clauses, v):
                return {"action": "list", "items": []}
            if (answer and answer["action"] == "add" and answer["items"]
                    and model_items_ok(answer["items"], message, language, current_items)):
                return answer
        if current_items is not None:
            # nothing of the message names a point of the list: nothing can be done
            word = _named_unexplained_word(message, language)
            return {"action": action, "items": [], "word": word,
                    "ask": clarify_question(language, action, word)}
        return rules
    known_core = _known_core(v)
    # the list is named, no verb is known, and some word is unknown to the code (a good, or the unknown verb)
    list_named_unknown_verb = (action == "none" and _list_named(clauses, v)
                               and any(not _explained(w.lower(), v, known_core) for clause in clauses for w in clause))
    may_answer = action == "none" or _rules_may_answer(clauses, v, action, current_items)
    if _ambiguous(clauses, v) or rules["items"] or list_named_unknown_verb or not may_answer:
        answer = _model_answer((llm_call or _chat_model_call)(_classifier_prompt(message, language)),
                               current_items)
        if answer is None:
            # a silent model: only what is said about buying in so many words is done without it
            return rules if may_answer else {"action": "none", "items": []}
        if answer["action"] == "none" and not may_answer:
            return answer
        if answer["action"] == "list":
            return {"action": "list", "items": []}
        if answer["action"] == "none":
            # If the rules already named a good that the message itself names, the
            # model confirming nothing does not make that good unnamed. The rules
            # answer for such facts instead of asking a question.
            if (_ambiguous(clauses, v) and rules["action"] in ("add", "remove") and rules["items"]
                    and model_items_ok(rules["items"], message, language, current_items)):
                return rules
            # The rules saw a request action with an unexplained word the model
            # could not name: nothing is confidently known, so the person gets the
            # short question instead of an action
            if rules["action"] in ("add", "remove") and rules["items"]:
                word = _named_unexplained_word(message, language)
                return {"action": rules["action"], "items": [], "word": word,
                        "ask": clarify_question(language, rules["action"], word)}
            return answer
        if model_items_ok(answer["items"], message, language, current_items):
            return answer
        word = _named_unexplained_word(message, language)
        return {"action": answer["action"], "items": [], "confirmed": True,
                "ask": clarify_question(language, answer["action"], word)}
    return rules


class ListEntry(dict):
    """One line of the list. Read as the words of the good itself, not as storage fields."""

    def __str__(self) -> str:
        return str(self.get("item") or "")

    def __repr__(self) -> str:
        return str(self)


def _parse_line(line: str) -> Dict[str, str]:
    m = re.match(r"^(.*?)(?:\s+\((.*)\))?$", line.strip())
    return ListEntry({"item": m.group(1).strip(), "added_by": (m.group(2) or "").strip()})


def add_items(project: str, items: List[str], user_id: str) -> List[str]:
    path = list_path(project)
    existing = _read_lines(project)
    seen = {entry["item"].lower() for entry in map(_parse_line, existing)}
    name = display_name(_p(project), _uid(user_id))
    added: List[str] = []
    for raw in items:
        item = str(raw).strip()
        if not item or item.lower() in seen:
            continue
        seen.add(item.lower())
        added.append(item)
    if not added:
        return []
    new_lines = [f"{item} ({name})" for item in added]
    out = "\n".join(existing + new_lines) + "\n"
    path.write_text(out, encoding="utf-8")
    return added


def list_items(project: str) -> List[Dict[str, str]]:
    return [_parse_line(line) for line in _read_lines(project)]


def _ending_differs(a: str, b: str) -> bool:
    """Only the ending is another one («курицу»/«курица», «Tomate»/«Tomaten»), not the word
    («сыр»/«сырки», «вода»/«водка»)."""
    if len(a.split()) != len(b.split()):
        return False
    for one, other in zip(a.split(), b.split()):
        same = len(os.path.commonprefix([one, other]))
        tail = max(len(one), len(other)) - same
        if tail and not (same >= 3 and tail == 1 or same >= 4 and tail == 2):
            return False
    return True


def remove_items(project: str, items: List[str], user_id: str) -> List[str]:
    """Take the named items off the list; returns the ones that really were on it."""
    entries = list_items(project)
    on_list = {entry["item"].lower() for entry in entries}
    targets = set()
    for name in {str(i).strip().lower() for i in items if str(i).strip()}:
        forms = {name} if name in on_list else {item for item in on_list if _ending_differs(name, item)}
        if len(forms) == 1:
            targets |= forms
    path = list_path(project)
    kept, removed = [], []
    for entry in entries:
        if entry["item"].lower() in targets:
            removed.append(entry["item"])
        else:
            kept.append(entry)
    path.write_text("".join(f"{e['item']} ({e['added_by']})\n" if e["added_by"] else f"{e['item']}\n"
                            for e in kept), encoding="utf-8")
    return removed


def clear_list(project: str, user_id: str, confirmed: bool = False) -> Dict[str, Any]:
    entries = list_items(project)
    items = [e["item"] for e in entries]
    if not confirmed:
        return {"pending": True, "count": len(items), "items": items, "confirmed": False}
    list_path(project).write_text("", encoding="utf-8")
    return {"pending": False, "count": len(items), "items": items, "confirmed": True}


def _list_part(project: str, extra: List[str], user_id: str, language: str) -> str:
    entries = list_items(project)
    seen = {e["item"].lower() for e in entries}
    show_authors = len({e["added_by"] for e in entries if e["added_by"]}) > 1
    parts = [e["item"] if show_authors and e["added_by"] else e["item"] for e in entries]
    for raw in extra:
        item = str(raw).strip()
        if not item or item.lower() in seen:
            continue
        seen.add(item.lower())
        name = display_name(_p(project), _uid(user_id))
        parts.append(f"{item} ({name})" if show_authors else item)
    return ", ".join(parts)


REPLY_TEMPLATES: Dict[str, Dict[str, str]] = {
    "ru": {"add": "Добавил {done}. В списке: {list}.", "list": "В списке: {list}.",
           "remove": "Убрал {done}. В списке: {list}.", "remove_empty": "Убрал {done}. В списке пусто.",
           "clear_pending": "Очистить список из {count} товаров? да/нет",
           "clear_done": "Список очищен.", "clear_kept": "Список не трогал.", "none": "Не понял, это не про список покупок.",
           "no_answer": "Хорошо, ничего не делаю.",
           "missing": "Такого в списке нет: {done}.",
           "empty": "В списке пусто."},
     "de": {"add": "Habe {done} hinzugefügt. Auf der Liste: {list}.", "list": "Auf der Liste: {list}.",
           "remove": "Habe {done} entfernt. Auf der Liste: {list}.", "remove_empty": "Habe {done} entfernt. Liste ist leer.",
           "clear_pending": "Liste mit {count} Artikeln löschen? ja/nein",
           "clear_done": "Die Liste ist geleert.", "clear_kept": "Die Liste bleibt erhalten.", "none": "Das ist nicht für die Einkaufsliste.",
           "no_answer": "Gut, ich mache nichts.",
           "missing": "Das steht nicht auf der Liste: {done}.",
           "empty": "Die Liste ist leer."},
     "en": {"add": "Added {done}. On the list: {list}.", "list": "On the list: {list}.",
           "remove": "Removed {done}. On the list: {list}.", "remove_empty": "Removed {done}. The list is empty.",
           "clear_pending": "Clear the list of {count} items? yes/no",
           "clear_done": "The list is cleared.", "clear_kept": "The list stays.", "none": "That is not about the shopping list.",
           "no_answer": "Okay, I do nothing.",
           "missing": "Not on the list: {done}.",
           "empty": "The list is empty."},
}

# Other forms of the same sentence, used when the person already used a word that the code
# reads as a word naming nothing: the answer keeps its own words for that slot. The plain
# phrasing is the first form, so a reply that names nothing forbidden stays as it is today.
REPLY_VARIANTS: Dict[str, Dict[str, List[str]]] = {
    "ru": {
        "add": ["Записал {done}.", "Приписал {done}.", "{done} записан."],
        "list": ["Список: {list}.", "Сейчас так: {list}.", "Вот: {list}."],
        "remove": ["Вычеркнул {done}.", "{done} вычеркнут.", "{done} убран."],
        "clear_pending": ["Список из {count} очистить? да/нет", "{count} позиций удалить? да/нет"],
        "clear_done": ["Список теперь пуст.", "Всё вычистил."],
        "clear_kept": ["Список оставил.", "Ничего не тронул."],
        "none": ["Это не про список покупок.", "Тут только список покупок."],
        "no_answer": ["Ладно, ничего не делаю.", "Оставил как есть."],
        "missing": ["Не нашёл: {done}."],
        "empty": ["Список пуст.", "Пока пусто."],
    },
    "de": {
        "add": ["Hab {done} eingetragen.", "{done} steht neu drauf.", "{done} neu dazu."],
        "list": ["Die Liste: {list}.", "Liste: {list}.", "Aktuell: {list}.", "Hier: {list}.",
                 "Auf dem Zettel: {list}."],
        "remove": ["Hab {done} rausgenommen.", "{done} ist raus.", "{done} raus."],
        "clear_pending": ["{count} Artikel löschen? ja/nein", "Alles von der Liste löschen? ja/nein"],
        "clear_done": ["Die Liste ist jetzt leer.", "Alles ist weg."],
        "clear_kept": ["Die Liste bleibt so.", "Es bleibt alles."],
        "none": ["Das gehört nicht zur Liste.", "Hier gehört nur die Einkaufsliste hin."],
        "no_answer": ["Okay, nichts gemacht.", "Lassen wir das so."],
        "missing": ["Nicht gefunden: {done}."],
        "empty": ["Die Liste ist jetzt leer.", "Aktuell nichts drauf."],
    },
    "en": {
        "add": ["Put {done} on it.", "Wrote {done} down.", "{done} noted."],
        "list": ["List: {list}.", "Right now: {list}.", "There: {list}."],
        "remove": ["Took {done} off.", "Deleted {done}.", "{done} off."],
        "clear_pending": ["Delete the {count} items? yes/no", "{count} items wipe? yes/no"],
        "clear_done": ["The list is now empty.", "Everything is gone."],
        "clear_kept": ["Nothing removed.", "The list stays as it was."],
        "none": ["That is not list business.", "Here only the shopping list is handled."],
        "no_answer": ["Nothing done.", "Leave it as it is."],
        "missing": ["Could not find {done}."],
        "empty": ["Nothing on it.", "Empty right now."],
    },
}

# The action sentence alone is the first sentence of the pool forms: the multi-request
# path states each action plainly and names the list once at the end.


def format_reply(decision: Dict[str, Any], project: str, user_id: str, language: str,
                 show_list: bool = True, message: Optional[str] = None) -> str:
    lang = (language or "ru").strip().lower()
    action = str(decision.get("action", "none"))
    items = [str(i).strip() for i in (decision.get("items") or []) if str(i).strip()]
    entries = list_items(project)
    # the words the answer is about: the goods it names may be named again
    families = _echo_families(message or "", lang, items + [e["item"] for e in entries])

    def phrase(key: str, **kw) -> str:
        return _answer_phrase(key, lang, families, **kw)

    if action == "clear":
        count = int(decision.get("count") or len(decision.get("items") or []) or len(entries))
        # clear always needs confirmation: without an explicit confirmed=True
        # the reply is the plain yes/no question, not a done statement.
        if decision.get("confirmed") is True:
            return phrase("clear_done")
        return phrase("clear_pending", count=count)
    done = ", ".join(items)
    missing = ", ".join(str(i).strip() for i in (decision.get("missing") or []) if str(i).strip())
    if missing:
        said = phrase("missing", done=missing)
        lst = _list_part(project, [], user_id, lang) if show_list else ""
        return said + " " + phrase("list", list=lst) if lst else said
    # an action stated without naming the list: used when several actions share one final list
    if not show_list and action in ("add", "remove") and items:
        return phrase(action, done=done)
    # a removed item must not appear in the shown remaining list
    lst = _list_part(project, [] if action == "remove" else items, user_id, lang)
    if action in ("add", "remove") and not items:
        # only the name of the list itself was named: nothing was written, so the reply
        # shows the list as it is and states no action
        return phrase("list", list=lst) if lst else phrase("empty")
    if not lst:
        if action == "remove":
            return phrase("remove", done=done) + " " + phrase("empty")
        return phrase("empty")
    if action in ("list", "none"):
        return phrase(action, list=lst) if action == "list" else phrase("none")
    return phrase(action, done=done) + " " + phrase("list", list=lst)


def detect_language(message: str) -> str:
    """Language of the message: which language's vocabulary it actually uses."""
    tokens = [t.lower() for t in re.findall(r"\w+(?:'\w+)*", message or "")]
    best, best_score = "", 0
    for lang, v in VOCAB.items():
        known = set().union(*v.values())
        score = sum(1 for t in tokens if t in known)
        if score > best_score:
            best, best_score = lang, score
    if best_score:
        return best
    low = (message or "").lower()
    if any(0x410 <= ord(c) <= 0x44F or c == "ё" for c in low):
        return "ru"
    if any(c in "äöüß" for c in low):
        return "de"
    return "en"


def _pending_clear_row(project: str, user_id: str, session_id: Optional[str] = None):
    """The pending row of the list code: the same reader reads the clear question and
    the open question of a dialogue, and both are for this person in this chat."""
    conn = dbi.db_conn(project)
    try:
        sid = _sid(session_id) if session_id else None
        return conn.execute(
            "SELECT id, ts, session_id, meta_json FROM action_sets"
            " WHERE user_id=? AND status='pending' AND meta_json LIKE ?"
            " AND (session_id=? OR ? IS NULL)"
            " ORDER BY id DESC LIMIT 1",
            (_uid(user_id), "%" + PENDING_SOURCE + "%", sid, sid),
        ).fetchone()
    finally:
        conn.close()


def _store_pending_clear(project: str, user_id: str, session_id: str, cpath: str,
                         raw_msg: str, reply: str, items: List[str],
                         kind: str = PENDING_KIND_CLEAR, action: str = "none",
                         word: Optional[str] = None) -> int:
    import action_runtime as action_runtime

    meta = {"source": PENDING_SOURCE, "kind": kind, "count": len(items), "items": items}
    if kind == PENDING_KIND_QUESTION:
        meta["action"] = action
        meta["word"] = word or ""
    return action_runtime.save_action_set(
        project, session_id, user_id, cpath, raw_msg, reply, True, [], status="pending", meta=meta,
    )


def close_stale_pending_questions(project: str) -> int:
    """One-time cleanup: every open question of the list code older than the answer
    window is closed (canceled). The list file itself is not touched — closing a
    question that nobody answered changes nothing, it only stops it from answering later.
    """
    import action_runtime as action_runtime

    conn = dbi.db_conn(project)
    try:
        rows = conn.execute(
            "SELECT id FROM action_sets"
            " WHERE status='pending' AND meta_json LIKE ? AND ts < ?",
            ("%" + PENDING_SOURCE + "%", _now_ts() - PENDING_ANSWER_SECONDS),
        ).fetchall()
    finally:
        conn.close()
    for row in rows:
        action_runtime.update_action_set_status(project, int(row["id"]), "canceled", needs_approval=0)
    return len(rows)


def _as_said(item: str, message: str) -> str:
    """The good in the words of the message: each word of the item takes the form the person used."""
    tokens = re.findall(r"\w+(?:[-']\w+)*", message or "")
    out = []
    for word in re.findall(r"\w+(?:[-']\w+)*", item or ""):
        low = word.lower()
        said = next((t for t in tokens if t.lower() == low), None) or next(
            (t for t in tokens if _same_word_form(low, t.lower())), None)
        out.append(said or word)
    return " ".join(out) if out else item


def handle_shopping_request(raw_msg: str, project: str, user_id: str,
                            session_id: str, cpath: str,
                            llm_call: Optional[Any] = None,
                            show_list: bool = True) -> Any:
    """Answer a chat message about the shopping list, or None if it is not about it."""
    from chat_response_runtime import chat_response

    language = detect_language(raw_msg)
    # the same reader answers what the list code asked: the clear question and the open
    # question of a dialogue, so the answer never reaches the general model phase
    answered = apply_shopping_confirmation(project, user_id, raw_msg, session_id=session_id, language=language,
                                           llm_call=llm_call)
    if answered.get("handled"):
        return chat_response(
            reply=str(answered.get("reply") or ""),
            mode="chat",
            needs_approval=False,
            actions=[],
            tool_calls=[],
            memory_writes={
                "source": "shopping_list",
                "action": answered.get("kind") or "",
                "language": language,
                "answer_of_question": True,
                "executor_called": False,
                "real_write_attempted": bool(answered.get("applied")),
                "human_confirmation_required": False,
            },
            context_path=cpath,
            action_set_id=answered.get("action_set_id"),
        )

    # the list as it is right now decides what is a point of the list
    current = [e["item"] for e in list_items(project)]
    decision = resolve_shopping_intent(raw_msg, language, llm_call=llm_call, current_items=current)
    action = str(decision.get("action", "none"))
    items = [_as_said(str(i).strip(), raw_msg) for i in (decision.get("items") or []) if str(i).strip()]
    decision = dict(decision, items=items)  # the reply names the goods as they are written
    if action == "none":
        return None

    # nothing can be said confidently: the short question stands in place of the
    # action, and nothing is written
    if decision.get("ask"):
        question = str(decision.get("ask"))
        # the question is stored as the pending row of the list code: the next message of
        # this person in this chat is read as its answer by the same reader
        action_set_id = _store_pending_clear(project, user_id, session_id, cpath, raw_msg, question,
                                             [], kind=PENDING_KIND_QUESTION, action=action,
                                             word=str(decision.get("word") or ""))
        return chat_response(
            reply=question,
            mode="chat",
            needs_approval=False,
            actions=[],
            tool_calls=[],
            memory_writes={
                "source": "shopping_list",
                "action": action,
                "language": language,
                "question_only": True,
                "executor_called": False,
                "real_write_attempted": False,
                "human_confirmation_required": False,
            },
            context_path=cpath,
            action_set_id=action_set_id,
        )

    action_set_id = None
    needs_approval = False

    if action == "clear":
        pending = clear_list(project, user_id, confirmed=False)
        count = int(pending.get("count") or 0)
        pending_items = [str(i) for i in (pending.get("items") or [])]
        reply = _answer_phrase("clear_pending", language, _echo_families(raw_msg, language, current), count=count)
        needs_approval = True
        action_set_id = _store_pending_clear(project, user_id, session_id, cpath, raw_msg, reply, pending_items)
    elif action == "add":
        add_items(project, items, user_id)
    elif action == "remove":
        # the reply names what really went, not what the request was read as
        removed = remove_items(project, items, user_id)
        decision = dict(decision, items=removed, missing=[] if removed else items)

    reply = format_reply(decision, project, user_id, language, show_list, message=raw_msg)
    return chat_response(
        reply=reply,
        mode="chat",
        needs_approval=needs_approval,
        action_set_id=action_set_id,
        actions=[],
        tool_calls=[],
        memory_writes={
            "source": "shopping_list",
            "action": action,
            "language": language,
            "executor_called": False,
            "real_write_attempted": False,
            "human_confirmation_required": needs_approval,
        },
        context_path=cpath,
    )


def apply_shopping_confirmation(project: str, user_id: str, answer: str,
                                session_id: Optional[str] = None,
                                language: Optional[str] = None,
                                llm_call: Optional[Any] = None) -> Dict[str, Any]:
    """Apply the answer of a pending row of the list code.

    One reader for both kinds of the row: the clear question is applied by 'да', a decline
    keeps the list; the open question of a dialogue is answered by the words it names, by
    'да' for the word named in the question, or by a decline that leaves the list as it is.
    """
    import command_runtime as command_runtime
    import action_runtime as action_runtime

    row = _pending_clear_row(project, user_id, session_id=session_id)
    if row is None:
        return {"applied": False, "reason": "no pending clear", "action_set_id": None}

    meta = json.loads(row["meta_json"] or "{}")
    kind = str(meta.get("kind") or PENDING_KIND_CLEAR)
    items = [str(i) for i in (meta.get("items") or [])]
    answer_n = str(answer or "").strip().lower()
    action_set_id = int(row["id"])
    lang = (language or detect_language(answer or "")).strip().lower()
    goods = [e["item"] for e in list_items(project)]
    # the words the answer is about: the goods it names may be named again
    families = _echo_families(answer, lang, items + goods)

    def say(key: str, **kw) -> str:
        return _answer_phrase(key, lang, families, **kw)

    out: Dict[str, Any] = {"applied": False, "action_set_id": action_set_id, "removed": [],
                            "count": len(items), "confirmed": False, "handled": False,
                            "kind": kind, "reply": ""}

    if kind != PENDING_KIND_QUESTION:
        # the clear question lives for PENDING_ANSWER_SECONDS too: a question that stayed
        # open longer is closed by its answer and never clears the family list
        stale = _now_ts() - int(row["ts"] or 0) > PENDING_ANSWER_SECONDS
        if answer_n in command_runtime.YES_WORDS:
            if stale:
                action_runtime.update_action_set_status(project, action_set_id, "canceled", needs_approval=0)
                out["reason"] = "the clear question is older than the answer window"
                return out
            result = clear_list(project, user_id, confirmed=True)
            action_runtime.update_action_set_status(project, action_set_id, "done", needs_approval=0)
            out.update({"applied": True, "removed": result.get("items") or [], "confirmed": True,
                        "handled": True, "reply": say("clear_done")})
            return out
        if answer_n in command_runtime.NO_WORDS:
            # a decline closes the question for good: a later «да» must not find it open
            action_runtime.update_action_set_status(project, action_set_id, "canceled", needs_approval=0)
            out.update({"handled": True, "kept": True, "reply": say("clear_kept")})
            return out
        out["reason"] = "answer is neither yes nor no"
        return out

    # the dialogue is open for this person in this chat only for PENDING_ANSWER_SECONDS
    if _now_ts() - int(row["ts"] or 0) > PENDING_ANSWER_SECONDS:
        action_runtime.update_action_set_status(project, action_set_id, "canceled", needs_approval=0)
        out["reason"] = "the question is older than the answer window"
        return out

    action = str(meta.get("action") or "none")
    word = str(meta.get("word") or "")
    current = goods
    decision = _answer_kind(answer, lang)
    if decision == "items":
        # any words at all look like goods to the rules: «нет, ты не понял» must not become
        # a line of the family list, so the model says what the person really answered
        read = _model_answer_kind(answer, clarify_question(lang, action, word), llm_call)
        decision = {"decline": "no", "other": "other"}.get(read, "items")

    if decision in ("own_request", "other"):
        # a message that carries its own request word, or a talk about something else, is
        # not an answer: the question is forgotten and the message goes its own way
        action_runtime.update_action_set_status(project, action_set_id, "canceled", needs_approval=0)
        out["reason"] = "the message is a request of its own, the question is forgotten"
        return out

    if decision == "no":
        action_runtime.update_action_set_status(project, action_set_id, "canceled", needs_approval=0)
        out.update({"handled": True, "kept": True, "reply": say("no_answer")})
        return out

    named = [word] if decision == "yes" and word else _answer_items(answer, lang, current)
    action_runtime.update_action_set_status(project, action_set_id, "done", needs_approval=0)
    if not named:
        # 'да' to a question that names no word changes nothing: only the list is shown
        out.update({"handled": True, "reply": format_reply({"action": action, "items": []}, project, user_id, lang, message=answer)})
        return out

    if action == "add":
        done = add_items(project, named, user_id)
    else:
        done = remove_items(project, named, user_id)
    missing = named if action == "remove" and not done else []
    out.update({"applied": bool(done), "removed": done, "handled": True,
                "reply": format_reply({"action": action, "items": done, "missing": missing}, project, user_id, lang, message=answer)})
    return out
