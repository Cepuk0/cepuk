"""Text-to-speech for chat answers: agent-core only calls the host OpenAI-compatible speech server over HTTP."""
import os
import re

import httpx

import mp3_audio_runtime

DEFAULT_TTS_URL = "http://127.0.0.1:8091"
DEFAULT_TTS_MODEL = "tts-1"
DEFAULT_TTS_VOICE = "alloy"
DEFAULT_TTS_CONTENT_TYPE = "audio/mpeg"
TTS_TIMEOUT = 120
MAX_INPUT_CHARS = 4000
# A sentence ends at sentence-ending punctuation, and a closing quote belongs to that sentence; a line
# break on its own is a boundary too, so the next sentence is not swallowed into the previous one.
# A dot standing between two digits belongs to the number (date, decimal), so it is not a boundary:
# "12.11.2026" or "1.5" stay inside their sentence, while "21:30. Завтра" still ends the sentence.
_SENTENCE_BREAK = re.compile(r"(?<=[.!?…]\")|(?<=[!?…])(?![\"'])|(?<=\.)(?![\"'])(?!(?<=\d\.)\d)|[\r\n]+")


# A speech server reads words; everything else is decoration. A link or a path is not a word, so
# it is dropped whole and replaced by a space (a pause), exactly like a table bar "|".
_URL_PATH = re.compile(r"(?:https?://|www\.|files:)\S+", re.I)
# «Folder on the computer: /home/…»: a line that only names a place on the disk is for the eyes.
_PLACE_LINE = re.compile(r"(?m)^[^\n:/\\]{0,60}:[ \t]*(?:/\w|[A-Za-z]:\\)[^\n]*$")
# A bullet at the start of a line is a marker, not a hyphen inside a word ("по-русски" keeps its "-").
_LIST_BULLET = re.compile(r"(?m)^[ \t]*[-*+][ \t]+")
# Anything kept: letters and digits (\w, underscores already gone), whitespace, and the punctuation a
# sentence really needs to be read. Markdown stars, hashes, underscores, code brackets, emoji and every
# other sign outside this set become a space, so a decoration never glues two words together.
_DECORATION = re.compile(r"[^\w\s.,!?:;\-—…'«»\"()%/]", re.U)
_LETTER = re.compile(r"[^\W\d_]")


# A telephone number is said digit by digit: «+491701234567» was read as four hundred and ninety-one milliards (31.12.).
_TELEPHONE = re.compile(r"(?<![\w.,])(?:\+|00|0)\d(?:[ /()-]{0,2}\d){7,14}(?![\w])")


def _by_digits(found: re.Match) -> str:
    digits = re.sub(r"\D", "", found.group())
    groups = [digits[i:i + 3] for i in range(0, len(digits), 3)]
    return ", ".join(" ".join(one) for one in groups)


def words_only(text: str) -> str:
    """The text of an answer with only words left: letters, digits, spaces and the punctuation of a
    sentence survive; markdown marks, table bars, code brackets, links and paths, emoji and other
    decorations turn into a space (a pause). So "| Желтки | 2 шт. |" reads as "Желтки 2 шт." and a row
    of nothing but decorations such as "|---|---|" comes back with no letters to read."""
    s = _URL_PATH.sub(" ", _PLACE_LINE.sub(" ", str(text or "")))
    s = _TELEPHONE.sub(_by_digits, s)
    s = s.replace("|", " ").replace("_", "")
    s = _LIST_BULLET.sub(" ", s)
    s = _DECORATION.sub(" ", s)
    return re.sub(r"\s+", " ", s).strip()


def clean_text(text: str) -> str:
    """Drop markdown code blocks and inline code, keep only the words of each block, collapse
    whitespace inside it, cut to MAX_INPUT_CHARS. The blank line between blocks is kept: it is the
    structure the answer was written in, and the language decision reads that structure before anything
    is collapsed. A block that has no words left (a table separator, an emoji) is dropped."""
    blocks = [block for block in _PARAGRAPH_BREAK.split(str(text or "")) if block.strip()]
    cleaned = [b for b in (words_only(_strip_code(b)) for b in blocks) if b and _LETTER.search(b)]
    return "\n\n".join(cleaned)[:MAX_INPUT_CHARS]


def _strip_code(block: str) -> str:
    s = re.sub(r"```.*?```", " ", block, flags=re.DOTALL)
    if "```" in s:  # unclosed code block: everything from the fence is code
        s = s.split("```")[0]
    return re.sub(r"`[^`]*`", " ", s)


# Words that decide German. Stems, so inflected forms count too: haben/habe, welcher/welches.
# Only frequent service words, never content words of some text: a recipe must not decide German.
_GERMAN_WORDS = ("und", "ich", "nicht", "der", "die", "das", "ist", "ein", "eine", "mir", "wie", "wann", "warum", "weil",
                  "mit", "auf", "für", "von", "den", "dem", "des", "im", "zu", "auch", "aber", "oder", "sehr",
                  "bist", "sind", "wer", "du", "dir", "bitte", "es", "wo", "worum", "geht", "steht", "gibt",
                  "dieser", "diese", "dieses", "diesem", "diesen", "einen", "einem", "einer", "kein", "keine",
                  "sie", "uns", "noch", "schon", "nach", "bei", "zum", "zur", "sich", "mein", "meine", "dein", "deine")
_GERMAN_STEMS = ("wir", "hab", "morgen", "welch", "heut", "kann", "könn", "soll", "wetter")
_GERMAN_RE = re.compile(
    r"\b(?:" + "|".join(re.escape(w) for w in _GERMAN_WORDS) + r")\b"
    r"|\b(?:" + "|".join(re.escape(s) for s in _GERMAN_STEMS) + r")"
    # «am» alone is German («am Montag»), but «I am» is English: only count it as German
    # evidence when it is not the English copula after «I».
    r"|(?<!\bi\s)\bam\b",
    re.I,
)

# Own signs of English: frequent function words, so an English sentence is evidence for its neighbours too.
# «was» is no sign: «was fehlt hier?» is German.
# Checked after German, so a language sharing a word (in, an) still reads as German when German has its sign.
_ENGLISH_WORDS = ("the", "and", "of", "for", "with", "to", "is", "or", "are", "you", "your", "it", "its",
                  "we", "they", "this", "that", "there", "here", "on", "at", "by", "from", "as", "be", "can", "will")
_ENGLISH_RE = re.compile(r"\b(?:" + "|".join(re.escape(w) for w in _ENGLISH_WORDS) + r")\b", re.I)

# A paragraph is the block between blank lines: it is the closest surrounding a sentence has.
_PARAGRAPH_BREAK = re.compile(r"\n\s*\n")


def _own_sign(text: str) -> str | None:
    """The language this text has evidence of its own, or None when it has none.
    Cyrillic dominance decides ru by itself; German letters or its service words -> de; English function words -> en."""
    s = str(text or "")
    cyrillic = len(re.findall(r"[а-яё]", s, re.I))
    latin = len(re.findall(r"[a-z]", s, re.I))
    if cyrillic > latin:
        return "ru"
    if re.search(r"[äöüß]", s, re.I) or _GERMAN_RE.search(s):
        return "de"
    if _ENGLISH_RE.search(s):
        return "en"
    return None


def guess_language(text: str) -> str:
    """The script that dominates the text decides the voice: more Cyrillic than Latin letters -> ru,
    German letters or common German words -> de, English function words or no sign at all -> en.
    A mixed-script sentence belongs to the script its letters are mostly written in."""
    return _own_sign(text) or "en"


def split_sentences(text: str) -> list[str]:
    """Text cut into sentences: sentence-ending punctuation, also when the next sentence starts right after it
    or after a closing quote, and a line break on its own is a boundary too."""
    parts = [p for p in _SENTENCE_BREAK.split(str(text or "")) if p.strip()]
    return [re.sub(r"\s+", " ", p).strip()[:MAX_INPUT_CHARS] for p in parts]


def _context_language(sentence_index: int, para_of: list[int], signs: list[str | None]) -> str:
    """The voice for a sentence that has no sign of its own: first the language of its paragraph
    (the block between blank lines), then the language of the nearest sentence that has signs.
    Evidence works only inside the same script: a Cyrillic sentence cannot decide a Latin one and
    vice versa, so here only de/en signs count. On a tie between a German and an English neighbour
    a Latin sentence keeps its base default (en); with no evidence anywhere it keeps en as now."""
    allowed = {"de", "en"}
    own_paragraph = {signs[j] for j, p in enumerate(para_of) if p == para_of[sentence_index] and signs[j] in allowed}
    if len(own_paragraph) == 1:
        return next(iter(own_paragraph))
    nearest: dict[str, int] = {}
    for j in range(len(signs)):
        if j == sentence_index or signs[j] not in allowed:
            continue
        distance = abs(j - sentence_index)
        if signs[j] not in nearest or distance < nearest[signs[j]]:
            nearest[signs[j]] = distance
    if not nearest:
        return "en"
    best_distance = min(nearest.values())
    tied = sorted(lang for lang, distance in nearest.items() if distance == best_distance)
    return "en" if len(tied) > 1 else tied[0]


def sentence_groups(text: str) -> list[dict]:
    """Every sentence is read aloud in its own request, so every group is one sentence and the speech
    server records exactly one input per group, and the input it records is this group text as it is.
    A sentence never swallows a neighbour, so numbers,
    dates and times stay inside the sentence they belong to. The voice comes from the surroundings:
    the sentence's own signs first, else the language of its paragraph, else the nearest sentence
    with signs, else en as now."""
    raw = str(text or "")
    blocks = [block for block in _PARAGRAPH_BREAK.split(raw) if block.strip()]
    paragraphs = []
    for block in blocks:
        sentences = [s for s in _SENTENCE_BREAK.split(_strip_code(block)) if s.strip()]
        # a sentence with no words left (a table separator, an emoji) is not read aloud and is not a group
        word_groups = [g for g in (clean_text(sentence) for sentence in sentences) if g]
        if word_groups:
            paragraphs.append(word_groups)
    if not paragraphs:
        return []
    flat = [sentence for para in paragraphs for sentence in para]
    para_of = [p for p, para in enumerate(paragraphs) for _ in para]
    signs = [_own_sign(sentence) for sentence in flat]
    groups = []
    for i, sentence in enumerate(flat):
        language = signs[i] or _context_language(i, para_of, signs)
        groups.append({"text": sentence, "language": language})
    return groups


def synthesize_mixed(text: str) -> dict:
    out = {"ok": False, "audio": b"", "parts": [], "content_type": DEFAULT_TTS_CONTENT_TYPE, "error": None}
    groups = sentence_groups(text)
    if not groups:
        out["error"] = "tts: nothing to read aloud, text is empty after cleaning"
        return out

    # a chunk that cannot be voiced (empty audio, server error, a voice missing for its language) is skipped,
    # not fatal: the rest of the answer still sounds. Only when NO chunk succeeded is there nothing to play.
    parts: list[bytes] = []
    last_error: str | None = None
    for group in groups:
        result = synthesize(group["text"], group["language"])
        if not result["ok"]:
            last_error = result["error"]
            continue
        if not parts:
            out["content_type"] = result["content_type"]
        parts.append(result["audio"])

    if not parts:
        out["error"] = last_error or "tts: no chunk of the answer could be voiced"
        return out

    # one file per run of the same sample rate, in the order the sentences were read: sound of different rates is
    # never glued into one file. `audio` is that file when the whole answer has one rate.
    files = mp3_audio_runtime.merge_parts(parts)
    out.update(ok=True, parts=files, audio=b"".join(files))
    return out


def _model(language: str | None) -> str:
    # Piper voices are one model per language (e.g. speaches-ai/piper-ru_RU-irina-medium), so the model can be set per language too
    if language:
        per_language = os.environ.get(f"AGENT_CORE_TTS_MODEL_{str(language).strip().upper()}")
        if per_language:
            return per_language
    return os.environ.get("AGENT_CORE_TTS_MODEL", DEFAULT_TTS_MODEL)


def _voice(language: str | None) -> str:
    if language:
        per_language = os.environ.get(f"AGENT_CORE_TTS_VOICE_{str(language).strip().upper()}")
        if per_language:
            return per_language
    return os.environ.get("AGENT_CORE_TTS_VOICE", DEFAULT_TTS_VOICE)


def synthesize(text: str, language: str | None = None) -> dict:
    out = {"ok": False, "audio": b"", "content_type": DEFAULT_TTS_CONTENT_TYPE, "error": None}

    cleaned = clean_text(text)
    if not cleaned:
        out["error"] = "tts: nothing to read aloud, text is empty after cleaning"
        return out

    language = language or guess_language(cleaned)
    url = os.environ.get("AGENT_CORE_TTS_URL", DEFAULT_TTS_URL).rstrip("/")
    payload = {
        "model": _model(language),
        "input": cleaned,
        "voice": _voice(language),
        "response_format": "mp3",
        "language": str(language).strip().lower(),
    }

    try:
        response = httpx.post(f"{url}/v1/audio/speech", json=payload, timeout=TTS_TIMEOUT)
        response.raise_for_status()
    except Exception as e:  # noqa: BLE001  server down or HTTP error: report, do not raise
        out["error"] = f"tts server unavailable at {url}: {e}"
        return out

    if not response.content:
        out["error"] = f"tts server returned empty audio from {url}"
        return out

    out.update(ok=True, audio=response.content, content_type=response.headers.get("content-type") or DEFAULT_TTS_CONTENT_TYPE)
    return out
