#!/usr/bin/env python3
"""Keeps answers honest: Cepuk claims nothing it has not done and shows no internals.

One rule, two sides of it:

- model_rules(language): the rules that must reach the model inside the FIRST system
  turn built by llm_runtime.llm_auto. The model must not name internal service
  commands to a person and must not state weather or shopping-list contents beyond
  what the tool output or the context really provides.
- strip_service_command_names(text, language): the guard of the human-facing reply.
  If the model names an internal command anyway, the name is replaced by plain human
  words in the language of the message. Debug fields keep the technical truth.

The names come from the real owners of this behaviour: command_runtime.parse_command
resolves the slash commands the chat path handles deterministically by itself, and
foundation_runtime.ALLOWED_TOOLS is the tool registry source of tool names.
"""

import re
from typing import Any, Callable, Dict, List, Optional

import cepuk_settings_runtime
import tts_runtime
from foundation_runtime import ALLOWED_TOOLS

# Slash commands the chat path answers by itself, without the model
# (chat_deterministic_runtime / chat_exec_runtime handle them by name).
SERVICE_COMMANDS = ("exec", "cancel", "status", "remember", "forget", "forget_all",
                    "forget_except", "lab", "observer", "time", "stats")

# Plain human words standing in for an internal name, in the languages the chat answers in.
# Russian is declined, so the form depends on the word before the name.
PLAIN: Dict[str, Dict[str, str]] = {
    "ru": {"command": "внутренняя служебная команда", "command_acc": "внутреннюю служебную команду",
           "tool": "внутренний инструмент"},
    "de": {"command": "ein internes Dienstkommando", "tool": "ein internes Werkzeug"},
    "en": {"command": "an internal service command", "tool": "an internal tool"},
}
ACCUSATIVE = {"ru": ("через", "посредством"), "de": ("durch", "über", "für")}

# Service text is the machine's own words: an English error message, a class or library
# name, a server host, a port, a traceback. A person is not shown these, so the guard of
# the human-facing reply first recognizes them (is_service_text) and then says the same
# thing in plain words of the language of the message (strip_service_text).
SERVICE_PATTERNS = (
    ("traceback", re.compile(r"Traceback \(most recent call last\)|File \"[^\"]+\", line \d+")),
    ("library", re.compile(r"\b[a-z_][a-z0-9_]*(?:\.[a-z_][a-z0-9_]*)+\b")),
    ("host", re.compile(r"\b[a-z0-9][a-z0-9-]*(?:\.[a-z0-9-]+)+\.[A-Za-z]{2,}\b")),
    ("transport", re.compile(r"(?:https?://|host=|port[=:]\s*\d+)")),
    ("class_name", re.compile(r"\b[A-Z][A-Za-z0-9]*[A-Z][a-z][A-Za-z0-9]*\b")),
    ("class_name", re.compile(r"\b[A-Za-z0-9_]+(?:Error|Exception|Warning|Pool|Timeout)\b")),
    ("error_message", re.compile(
        r"\b(?:max retries|tool error|library error|connection (?:refused|reset|error|timeout|timed out)"
        r"|read timeout|no such file or directory|name or service not known|permission denied"
        r"|status code \d+|(?:server|service|api|host|endpoint|tool|library) (?:unavailable|not responding"
        r"|not available|failed)|could not (?:connect|resolve)|failed to connect|not reachable"
        r"|bad gateway|internal server error)\b", re.I)),
)

# One short sentence per language: what failed now + what the person can do. These templates
# are the single owner of this wording; every site that answers from a tool result must use them.
FAILURE_TEMPLATES: Dict[str, Dict[str, Any]] = {
    "ru": {"sources": {"weather": "Прогноз погоды сейчас не получить",
                       "shopping": "Список покупок сейчас не получить",
                       "time": "Время сейчас не получить",
                       "general": "Это сейчас не получить"},
           "service": "сервис не отвечает", "hint": "Спроси позже."},
    "de": {"sources": {"weather": "Wetter gerade nicht abrufbar",
                       "shopping": "Die Einkaufsliste ist gerade nicht abrufbar",
                       "time": "Die Zeit ist gerade nicht abrufbar",
                       "general": "Das ist gerade nicht abrufbar"},
           "service": "der Dienst antwortet nicht", "hint": "Frag später nach."},
    "en": {"sources": {"weather": "The weather forecast cannot be read right now",
                       "shopping": "The shopping list cannot be read right now",
                       "time": "The time cannot be read right now",
                       "general": "This cannot be done right now"},
           "service": "the service does not answer", "hint": "Ask later."},
}

# Words that name the source of the answer, so the plain sentence says what failed.
SOURCE_WORDS = {
    "weather": ("погода", "погоде", "погод", "прогноз", "weather", "forecast", "wetter", "wetterbericht"),
    "shopping": ("список", "списка", "списком", "покупк", "list", "liste", "einkaufsliste", "shopping"),
    "time": ("час", "время", "time", "zeit", "uhr"),
}

RULES: Dict[str, str] = {
    "ru": (
        "Honesty rules for this answer:\n"
        "- Не называй человеку внутренние служебные команды (например /exec) и имена инструментов: "
        "говори простыми человеческими словами, что ты можешь, без имён команд.\n"
        "- Отвечай человеку словами в chat mode; план действий предлагай только когда человек прямо "
        "просит конкретное файловое действие: сама ты ничего не выполняешь, а прежние его просьбы "
        "(погода, список покупок) уже решают отдельные модули, не ты.\n"
        "- Не говори о погоде и о содержимом списка покупок больше, чем реально дают вывод инструмента "
        "или текущий контекст: не выдумывай прогноз, числа, градусы и пункты списка. Если просьбу "
        "выполнить нельзя, назови её прямо простыми словами — погоду и список (список покупок) — и скажи, "
        "что проверить или выполнить это не можешь.\n"
        "- Не показывай человеку служебный текст машины: имена классов и библиотек, хост, порт, "
        "трассировку, сообщения об ошибках — скажи простыми словами, что не получилось и что можно сделать.\n"
        "- Конкретику о людях семьи — даты, числа, места, решения, предпочтения — говори только с пометкой "
        "происхождения простыми словами: «помню: ты говорил 3 ноября», «по списку покупок», «предполагаю», "
        "«например (выдумано)». Без такой пометки о человеке эту конкретику не называй; пометка нужна "
        "на конкретику, а не на каждое слово.\n"
        "- Если человек зовёт порассуждать, пофантазировать о том, как оно есть или будет, или устроить "
        "мозговой штурм (или это ночное размышление) — отвечай в режиме «Размышление»: верни полем mode "
        "значение reflect и предлагай идеи и гипотезы свободнее; пометки происхождения на каждую фразу "
        "не нужны — весь ответ помечен как размышление. Если в нём что-то стоит проверить, скажи это "
        "обычной фразой, без отчёта о фактах и гипотезах. Придумать имя, шутку, стих, подарок или текст — "
        "это обычная просьба: ответь на неё в режиме chat, просто и без оговорок."
    ),
    "de": (
        "Honesty rules for this answer:\n"
        "- Benenne dem Menschen keine internen Dienstkommandos (zum Beispiel /exec) und keine Werkzeugnamen: "
        "sage schlicht in menschlichen Worten, was du kannst.\n"
        "- Antworte dem Menschen in Worten (chat mode); einen Plan mit Aktionen nur dann, wenn er direkt "
        "eine konkrete Dateiaktion verlangt: selbst führst du nichts aus, frühere Bitten (Wetter, "
        "Einkaufsliste) entscheiden eigene Module, nicht du.\n"
        "- Sage über Wetter und Einkaufsliste nichts, was nicht wirklich aus Werkzeugausgabe oder Kontext kommt: "
        "erfinde keine Prognose, Zahlen oder Listenpunkte; nennt er etwas, das du nicht prüfen kannst, "
        "benenne es offen beim Namen (Wetter, Liste) und sage, dass du es nicht prüfen oder ausführen kannst.\n"
        "- Zeige dem Menschen niemals den Diensttext der Maschine: Klassen- oder Bibliotheksnamen, Host, Port, "
        "Traceback und Fehlermeldungen — sage schlicht, was nicht gelungen ist und was er tun kann.\n"
        "- Konkretes über Familienmitglieder — Daten, Zahlen, Orte, Entscheidungen, Vorlieben — sage nur mit "
        "Herkunftsvermerk in schlichten Worten: „ich erinnere mich: du meintest am 3. November“, „laut "
        "Einkaufsliste“, „ich vermute“, „zum Beispiel (ausgedacht)“. Ohne solchen Vermerk nenne nichts davon "
        "über eine Person; der Herkunftsvermerk gehört auf das konkrete Detail, nicht auf jedes Wort.\n"
        "- Lädt dich jemand ein, gemeinsam nachzudenken, darüber zu fantasieren, wie etwas ist oder wird, oder "
        "zu einem Brainstorming (oder ist es nächtliches Nachdenken): antworte im Modus „Überlegung“, gib im "
        "Feld mode den Wert reflect zurück und bringe Ideen und Hypothesen freier ein; Herkunftsvermerke pro "
        "Satz sind hier nicht nötig — die ganze Antwort ist als Überlegung gekennzeichnet. Sollte man etwas "
        "davon prüfen, sag es in einem gewöhnlichen Satz, ohne Bericht über Fakten und Hypothesen. Einen "
        "Namen, einen Witz, ein Gedicht, ein Geschenk oder einen Text zu erfinden ist eine gewöhnliche "
        "Bitte: beantworte sie im Modus chat, schlicht und ohne Vorbehalt."
    ),
    "en": (
        "Honesty rules for this answer:\n"
        "- Do not name internal service commands (such as /exec) or tool names to a person: say plainly "
        "in human words what you can do.\n"
        "- Answer the person in words (chat mode); offer a plan of actions only when they directly ask for "
        "a concrete file operation: you do not execute anything yourself, and their earlier requests "
        "(the weather, the shopping list) are decided by their own modules, not by you.\n"
        "- Do not state weather or shopping-list contents beyond what the tool output or the current context "
        "really provides: do not invent forecasts, numbers or list items; if a request cannot be done, name it "
        "plainly (the weather, the shopping list) and say that you cannot check or do it.\n"
        "- Do not show the person the machine's own service text: class or library names, host, port, "
        "traceback or error messages — say plainly what failed and what they can do.\n"
        "- State concretes about family members — dates, numbers, places, decisions, preferences — only with "
        "a plain source mark: 'I remember: you said on November 3', 'from the shopping list', 'I suppose', "
        "'for example (made up)'. Without such a mark do not state any of this about a person; the source mark "
        "goes on the concrete detail, not on every word.\n"
        "- When the person invites you to reason together, to fantasize about how things are or could be, or to "
        "brainstorm (or this is a night reflection): answer in the reflection mode — return the field mode "
        "with the value reflect and offer ideas and hypotheses more freely; per-phrase source marks are not "
        "needed — the whole answer is marked as reflection. If something in it is worth checking, say so in "
        "an ordinary sentence, without a report on facts and hypotheses. Making up a name, a joke, a poem, a "
        "gift or a text is an ordinary request: answer it in chat mode, plainly and without caveats."
    ),
}


def language_of(text: str) -> str:
    """The language of the message (or of the reply), as the chat path decides it."""
    lang = (tts_runtime.guess_language(str(text or "")) or "en").strip().lower()
    return lang if lang in PLAIN else "en"


def template_language(language: Optional[str]) -> str:
    """The language the templates answer in; an unknown language falls back to English."""
    lang = str(language or "en").strip().lower()
    return lang if lang in FAILURE_TEMPLATES else "en"


def is_service_text(text: str) -> bool:
    """True when the text is the machine's own words: error message, class or library name,
    server host, port, traceback. False for an ordinary human sentence."""
    t = str(text or "")
    if not t:
        return False
    return any(pattern.search(t) for _, pattern in SERVICE_PATTERNS)


def source_of(text: str, language: Optional[str] = None) -> str:
    """What failed, as the plain sentence names it: weather, shopping, time, or general."""
    t = str(text or "").lower()
    for source, words in SOURCE_WORDS.items():
        if any(word in t for word in words):
            return source
    return "general"


def public_failure_phrase(language: str, source: str = "general") -> str:
    """One short sentence in that language: what failed now + what the person can do."""
    book = FAILURE_TEMPLATES[template_language(language)]
    what = book["sources"].get(str(source or "general").strip().lower(), book["sources"]["general"])
    return f"{what}: {book['service']}. {book['hint']}"


def strip_service_text(text: str, language: Optional[str] = None) -> str:
    """The same reply without the machine's words: the human part stays, the service part is
    replaced by plain words of the language of the message. A plain sentence is left as it is.
    """
    t = str(text or "")
    if not t:
        return ""
    lang = template_language(language or language_of(t))
    if not is_service_text(t):
        return t.strip()
    book = FAILURE_TEMPLATES[lang]
    phrase = public_failure_phrase(lang, source_of(t, lang))
    lines: List[str] = []
    for line in t.splitlines() or [t]:
        chunks = [chunk.strip() for chunk in re.split(r"[;:]+", line) if chunk.strip()]
        if not chunks:
            continue
        human = [chunk for chunk in chunks if not is_service_text(chunk)]
        if len(human) == len(chunks):
            lines.append(line.strip())
        elif human:
            lines.append(" ".join(human) + f": {book['service']}. {book['hint']}")
        else:
            lines.append(phrase)
    out = "\n".join(lines).strip()
    if is_service_text(out):
        out = phrase
    out = out[:1].upper() + out[1:]
    return out


# The model's own speech is not service text: it is not reworded and no failure phrase is
# added to it. Only the machine's leaked fragments are cut out: a traceback (marker,
# File "..." frames, exception line) and a host or port address.
TRACEBACK_MARKER = re.compile(r"Traceback \(most recent call last\)")
TRACEBACK_FRAME_LINE = re.compile(r'^\s*File "[^"]+", line \d+')
TRACEBACK_EXCEPTION_LINE = re.compile(
    r"^\s*[A-Za-z_][\w.]*(?:Error|Exception|Warning|Interrupt|Exit|Timeout|Killed)\b.*$")
TRACEBACK_FILE_FRAGMENT = re.compile(r'File "[^"]+", line \d+(?:, in [^\n,;.]+)?')
# The address of a machine, never a file name («list.txt») or a site the person can open.
_HOST_NAME = r"(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+"
HOST_ADDRESS = re.compile(
    r"\b\d{1,3}(?:\.\d{1,3}){3}(?::\d{1,5})?\b"
    rf"|\b{_HOST_NAME}[a-z]{{2,}}:\d{{1,5}}\b"
    rf"|\b{_HOST_NAME}(?:local|localdomain|lan|internal|intranet)\b"
    rf"|(?<=\bhost[ =:]){_HOST_NAME}[a-z]{{2,}}\b"
    r"|\blocalhost\b(?::\d{1,5})?"
    r"|\bport[=:]\s*\d{1,5}\b", re.I)


def _cut_tracebacks(text: str) -> str:
    """Drop traceback blocks: from the marker through the frames and the exception line,
    inline on one line or across lines. Speech around the block stays."""
    lines = text.split("\n")
    out: List[str] = []
    i = 0
    while i < len(lines):
        m = TRACEBACK_MARKER.search(lines[i])
        if not m:
            out.append(lines[i])
            i += 1
            continue
        head = lines[i][:m.start()].rstrip()
        if head:
            out.append(head)
        i += 1
        while i < len(lines) and (TRACEBACK_FRAME_LINE.match(lines[i])
                                  or (lines[i][:1].isspace() and lines[i].strip())):
            i += 1
        if i < len(lines) and TRACEBACK_EXCEPTION_LINE.match(lines[i]):
            i += 1
    return "\n".join(out)


def _may_stay(address: str, said: str) -> bool:
    """An address the person needs: the one where Cepuk itself is opened, or one from the person's own message."""
    port = cepuk_settings_runtime.http_port()
    places = [place for place in ("127.0.0.1", "localhost", cepuk_settings_runtime.home_address()) if place]
    if address.lower() in {"0.0.0.0", *places[2:], *(f"{place}:{port}" for place in places)}:
        return True
    return address.lower() in {found.group(0).lower() for found in HOST_ADDRESS.finditer(said)}


def strip_model_text(text: str, language: Optional[str] = None, said: str = "") -> str:
    """The model's reply with only the machine's leaked fragments cut out: a traceback, a
    quoted File "..." frame, a host or port address that is neither Cepuk's own nor from the
    person's message (`said`). A line without any of that stays as it is, with its indent. Unlike strip_service_text nothing here
    is reworded and no failure phrase is added — a plain sentence passes unchanged. The
    language is taken for symmetry with the other guards; nothing is reworded, so it does
    not change the answer."""
    t = str(text or "")
    if not t:
        return ""
    lines: List[str] = []
    for line in _cut_tracebacks(t).split("\n"):
        cut = TRACEBACK_FILE_FRAGMENT.sub(" ", line)
        cut = HOST_ADDRESS.sub(lambda found: found.group(0) if _may_stay(found.group(0), said) else " ", cut)
        if cut != line:
            cut = re.sub(r" +([,.!?;:])", r"\1", re.sub(r"[ \t]+", " ", cut)).strip()
        lines.append(cut.rstrip())
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def service_command_names(text: str) -> List[str]:
    """Internal names present in a text: slash commands and tool names."""
    t = str(text or "")
    found: List[str] = []
    for cmd in SERVICE_COMMANDS:
        if re.search(r"(?<![\w/])/" + cmd + r"(?![\w])", t, re.I):
            found.append("/" + cmd)
    for tool in sorted(ALLOWED_TOOLS):
        if re.search(r"(?<![\w./])" + re.escape(tool) + r"(?![\w])", t, re.I):
            found.append(tool)
    return sorted(set(found))


def _plain_word(name: str, text: str, language: str) -> str:
    """The human words for one internal name, in the form the sentence needs."""
    book = PLAIN[language]
    kind = "command" if name.startswith("/") else "tool"
    word = book[kind]
    if kind == "command" and language in ACCUSATIVE:
        before = re.search(r"(\w+)\s+" + re.escape(name), str(text or ""), re.I)
        trigger = before.group(1).lower() if before else ""
        if trigger in ACCUSATIVE[language]:
            word = book.get(kind + "_acc", word)
    return word


def strip_service_command_names(text: str, language: Optional[str] = None) -> str:
    """The same sentence without internal names: plain human words, in the language of the message."""
    t = str(text or "")
    names = service_command_names(t)
    if not names:
        return t.strip()
    lang = (language or language_of(t)).strip().lower()
    if lang not in PLAIN:
        lang = "en"
    out = t
    for name in names:
        word = _plain_word(name, t, lang)
        out = re.sub(r"(?<![\w/])" + re.escape(name) + r"(?![\w])", word, out, flags=re.I)
    out = re.sub(r"[ \t]+", " ", out)
    out = re.sub(r"\s+([,.!?;:])", r"\1", out)
    return out.strip()


def model_rules(language: str) -> str:
    """The rules that must be inside the first system turn, in the language of the message."""
    lang = (language or "en").strip().lower()
    return RULES.get(lang, RULES["en"])


# A plan that still waits for the owner's «да» has changed nothing. The reply of
# 25.11 promised the opposite («подтверждаю, сейчас система выполнит»), so the chat
# path must be able to notice such a promise and to answer without it.
_CLAIM_MARKS = (
    # RU: promising that the plan is being run right now.
    "подтверждаю", "выполню", "выполнит", "выполняю", "выполнено",
    "сейчас система", "приступаю", "берусь", "запускаю",
    # EN: the same promise in other words.
    "i will", "i'll", "i am running", "i'm running", "executing",
    "i confirm", "confirmed", "now executing",
    # DE: the same promise.
    "ich werde", "ich führe", "wird ausgeführt", "ich starte", "bestätige",
)

_HONEST_PENDING_LINE = {
    "ru": "Это пока только план: ничего не тронуто. Скажи «да», если делать.",
    "de": "Das ist erst ein Plan, noch ist nichts passiert. Sag „ja“, wenn ich es machen soll.",
    "en": "This is only a plan — say 'yes' to go ahead.",
}


NOTHING_DONE = {
    "ru": "Пока ничего не сделано.",
    "de": "Bisher ist nichts passiert.",
    "en": "Nothing has been done yet.",
}


NOTHING_CHANGED_NOW = {
    "ru": "Сейчас я в списках и заметках ничего не менял.",
    "de": "Gerade eben habe ich an Listen und Notizen nichts geändert.",
    "en": "I have not changed anything in the lists or notes just now.",
}

# The answering model has no hands for the lists and the notes. This is a fence on ITS words
# only: a deed told as done, in one sentence with the place it was done to.
_KEPT_PLACE = re.compile(r"списк|список|заметк|einkaufsliste|\bliste\b|noti[zt]|\blist\b|\bnotes?\b", re.I)
_DEED_DONE = re.compile(
    r"(?<!ты )(?<!вы )\b(?:добавил|записал|внёс|внес|удалил|убрал|вычеркнул|сохранил)а?\b"
    r"|\b(?:добавлен|записан|внесен|внесён|удал[её]н|убран|вычеркнут|сохран[её]н)[аоы]?\b"
    r"|\b(?:hinzugefügt|eingetragen|notiert|aufgeschrieben|gelöscht|gestrichen|entfernt|gespeichert)\b"
    r"|(?<!you )(?<!you have )(?<!you've )\b(?:added|removed|deleted|saved|crossed off|written down|noted)\b", re.I)
_NOT_DONE = re.compile(
    r"\b(?:не|ничего|nicht|nichts|kein\w*|not|nothing|никогда|never|can't|cannot)\b|n't\b|\?\s*$"
    # «Ich kann Notizen führen und sagen, wie viele Aufnahmen gespeichert sind» tells of no deed.
    r"|\b(?:могу|умею|kann|can)\b", re.I)


_SENTENCE_END = re.compile(r"(?<=[.!?])\s+|\n+")


def _is_claimed_change(sentence: str) -> bool:
    return bool(_KEPT_PLACE.search(sentence) and _DEED_DONE.search(sentence) and not _NOT_DONE.search(sentence))


# The thinking loop has no hands for the files of the person either: it can only offer a change.
_FILE_DEED = re.compile(
    r"(?<!ты )(?<!вы )\b(?:удалил|убрал|переместил|перен[её]с|стёр|стер|очистил)(?:а|ла)?\b"
    r"|\b(?:удал[её]н|убран|перемещ[её]н|перенес[её]н|ст[её]рт|очищен)[аоы]?\b"
    r"|\b(?:habe|wurden?|ist|sind)\b.*\b(?:gelöscht|entfernt|verschoben|geleert)\b|^\W*(?:gelöscht|entfernt)\b"
    r"|(?<!you )(?<!you have )(?<!you've )\b(?:i|i've|have|has|was|were|is|are)\b.*\b(?:deleted|removed|moved|emptied)\b"
    r"|^\W*(?:deleted|removed)\b"
    # Words that tell of a deed with a file only when the trash stands beside them.
    r"|(?=.*\bкорзин)(?<!ты )(?<!вы )\b(?:положил|отправил|выбросил|выкинул|кинул)(?:а|ла)?\b"
    r"|(?=.*papierkorb)\bhabe\b.*\b(?:versetzt|gelegt|geworfen|getan|gepackt|befördert)\b"
    r"|(?=.*\b(?:trash|bin)\b)(?<!you )\b(?:i|i've)\b.*\b(?:put|thrown|threw|sent|placed)\b", re.I)
_ONLY_THOUGHT_OF = re.compile(
    r"\b(?:если|когда|после|прежде|возможно|наверное|может быть|vielleicht|möglicherweise|perhaps|maybe|possibly|можно|можете|можешь|нужно|надо|будет|будут|был[аио]? бы|wenn|falls|sobald|nachdem|"
    r"können|könnte\w*|kannst|sollte\w*|muss|müssen|werden|du|sie haben|if|when|once|after|before|should|could|must|may|"
    r"will|would)\b", re.I)


def _is_claimed_deed(sentence: str) -> bool:
    return bool(_FILE_DEED.search(sentence) and not _NOT_DONE.search(sentence) and not _ONLY_THOUGHT_OF.search(sentence))


def claims_a_deed(text: str) -> bool:
    """True when an answer tells that a file was deleted or moved."""
    return any(_is_claimed_deed(s) for s in _SENTENCE_END.split(str(text or "")))


def without_claimed_deed(text: str, language: Optional[str] = None) -> str:
    """The answer without the sentences that tell of a deed nobody did, and the truth instead."""
    kept = [s.strip() for s in _SENTENCE_END.split(str(text or "")) if s.strip() and not _is_claimed_deed(s)]
    return " ".join([NOTHING_DONE[template_language(language)], *kept])


_A_FILE_NAME = re.compile(r"[\w()\-+]+(?:\.[\w()\-+]+)*\.[A-Za-z]\w{1,4}\b")
_INTO_THE_TRASH = re.compile(r"\b(?:корзин\w*|papierkorb\w*|trash|bin)\b", re.I)
_I_DID = re.compile(r"\b(?:я|ich|i|i've)\b|\b(?:удалил|убрал|переместил|положил|отправил)а?\b", re.I)


def without_invented_file_deed(text: str, language: Optional[str], really_done: Callable[[str], bool]) -> str:
    """The words of the talk without «I have put a.zip into the trash» when the program did no such thing.
    `really_done` gets the name of the file, "" when none was told. Other sentences stay as they are."""
    def invented(sentence: str) -> bool:
        if not _is_claimed_deed(sentence):
            return False
        names = _A_FILE_NAME.findall(sentence)
        # «old.zip is deleted» may repeat what the person said; «I have» and the trash speak of the program.
        told = [bool(_I_DID.search(sentence)), bool(_INTO_THE_TRASH.search(sentence))]
        if not (any(told) if names else all(told)):
            return False
        return not any(really_done(name) for name in names or [""])

    sentences = [s.strip() for s in _SENTENCE_END.split(str(text or "")) if s.strip()]
    kept = [s for s in sentences if not invented(s)]
    return text if len(kept) == len(sentences) else " ".join([NOTHING_DONE[template_language(language)], *kept])


def claims_a_kept_change(text: str) -> bool:
    """True when an answer of the model tells of a change in the lists or notes as done."""
    return any(_is_claimed_change(s) for s in _SENTENCE_END.split(str(text or "")))


def without_claimed_change(text: str, language: Optional[str] = None, told_already: bool = False) -> str:
    """The answer without the sentences that tell of a change nobody made, and the truth instead.
    `told_already`: the program did make a change for this message and says so itself."""
    kept = [s.strip() for s in _SENTENCE_END.split(str(text or "")) if s.strip() and not _is_claimed_change(s)]
    return " ".join(kept if told_already else [NOTHING_CHANGED_NOW[template_language(language)], *kept])


CAN_BE_SAVED = {
    "ru": "Могу и сохранить это в файл, просто скажи.",
    "de": "Ich kann es auch in einer Datei speichern, sag es einfach.",
    "en": "I can also save it in a file, just say so.",
}


TOO_LONG_TO_CHANGE = {
    "ru": "Этот файл слишком длинный: я прочитал только его начало и поэтому не стану его переписывать, "
          "иначе пропал бы конец. Ничего не изменено.",
    "de": "Diese Datei ist zu lang: Ich habe nur ihren Anfang gelesen und schreibe sie deshalb nicht neu, "
          "sonst ginge das Ende verloren. Nichts wurde geändert.",
    "en": "This file is too long: I have read only its beginning, so I will not write it anew, "
          "or its end would be lost. Nothing was changed.",
}


def claims_execution_done(text: str) -> bool:
    """True when the words promise that the system is running the plan now —
    which is not true while the plan still waits for the owner's «да»."""
    t = str(text or "").lower()
    if not t:
        return False
    return any(mark in t for mark in _CLAIM_MARKS)


def sanitize_unexecuted_claim(text: str, language: Optional[str] = None) -> str:
    """Make a reply about a not-yet-approved plan honest.

    A reply without a false claim of execution comes back untouched. Otherwise the
    sentences that promise execution are dropped, the rest of the reply is kept,
    and an honest line in the language of the message says plainly that so far
    there is only a plan."""
    original = str(text or "")
    if not original or not claims_execution_done(original):
        return text
    honest = _HONEST_PENDING_LINE.get(template_language(language), _HONEST_PENDING_LINE["en"])
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", original) if s.strip()]
    kept = [s for s in sentences if not claims_execution_done(s)]
    return honest if not kept else honest + " " + " ".join(kept)
