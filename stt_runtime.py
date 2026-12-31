"""Speech-to-text for chat voice messages: agent-core only calls the host OpenAI-compatible transcription server over HTTP.

Quiet audio is normalized first through audio_normalize_runtime and the answer is asked for as
verbose_json so the confidence numbers can be read. An asked language is not the language of the
speech: when it scores low_confidence the clip is asked for once without language, so the server
auto-detects. A result with
no_speech_prob at or above NO_SPEECH_PROB_MIN, with an avg_logprob below MIN_AVG_LOGPROB, with no segment
left after noise segments are dropped, or that is only an interjection, is treated as an empty transcript:
nothing was said on the clip. A stock phrase that is the whole transcript of a short clip is the fallback
rule for the same thing.
"""
import os
import re
import struct
from pathlib import Path

import httpx

import audio_normalize_runtime
import consent_runtime

DEFAULT_STT_URL = "http://127.0.0.1:8090"
DEFAULT_STT_MODEL = "whisper-1"
STT_TIMEOUT = 300
MAX_AUDIO_BYTES = 25 * 1024 * 1024

HALLUCINATION_MAX_SECONDS = 2.0
NO_SPEECH_ERROR = "no_speech"
LOW_CONFIDENCE_ERROR = "low_confidence"
INTERJECTION_ERROR = "interjection"

HALLUCINATION_MAX_SECONDS = 2.0
NO_SPEECH_PROB_MIN = 0.6
MIN_AVG_LOGPROB = -1.0
INTERJECTION_MAX_WORDS = 2
SHORT_CLIP_MAX_SECONDS = 2.0
INTERJECTION_WORDS = frozenset({
    "ну", "ну-ну", "а", "м", "э", "блин", "гм", "ага", "угу", "да-да",
    "hm", "hmm", "ah", "oh", "mm",
})
HALLUCINATED_PHRASES = frozenset({
    "thank you", "thanks", "thank you very much", "thank you so much", "many thanks",
    "спасибо", "спасибо за внимание", "благодарю",
    "danke", "vielen danke", "danke schoen", "merci",
    # the strings the lab proved Whisper writes out of noise after loudnorm (19.11 clips):
    "редактор субтитров о голубкина", "редактор субтитров и бойкова", "ретакторы всего страны",
})

EBML_CONTAINERS = {
    bytes([0x1A, 0x45, 0xDF, 0xA3]),  # EBML header
    bytes([0x18, 0x49, 0xD9, 0x63]),  # Segment
    bytes([0x15, 0x49, 0xAE]),        # Info
}
EBML_DURATION_ID = bytes([0x3E, 0x76])


def _normalized_phrase(text: str) -> str:
    """Lowercase, punctuation removed, single spaces: the form a stock phrase is compared in."""
    without_punctuation = re.sub(r"[^\w\s]", "", str(text).lower(), flags=re.UNICODE)
    return " ".join(without_punctuation.split())


def is_whole_stock_phrase(text: str) -> bool:
    """The transcript is only a stock phrase — nothing was said on the clip."""
    return _normalized_phrase(text) in HALLUCINATED_PHRASES


def is_interjection(text: str) -> bool:
    """The transcript is one or two filler words only ("ну", "ну-ну", "блин"): no phrase was said.

    Words keep their inner separators, so "ну-ну" stays one word; edge punctuation is dropped.
    """
    words = [t.strip(".,!?;:«»\"'()") for t in re.split(r"\s+", str(text).lower()) if t.strip(".,!?;:«»\"'()")]
    return 0 < len(words) <= INTERJECTION_MAX_WORDS and all(w in INTERJECTION_WORDS for w in words)


def language_for_clip(language: str | None, duration: float | None, fallback: str | None) -> str | None:
    """A clip shorter than SHORT_CLIP_MAX_SECONDS in an unknown language is asked for in the language
    of the person first: auto-detection turns a one-word «Да» into «Duck».

    A language the page already knows is never overridden, and a clip of unknown length proves
    nothing — the server keeps its auto-detect there.
    """
    if language:
        return language
    try:
        seconds = float(duration)
    except (TypeError, ValueError):
        return language
    return fallback if seconds < SHORT_CLIP_MAX_SECONDS else language


def _waiting_consent(text: str, language: str | None, expecting_answer: bool) -> bool:
    """A one-word «ага» is only worth keeping when a question of this person waits for an answer.

    Without a waiting question the interjection rule stays exactly as it was; a filler that is
    not a consent («блин», «ну», «hmm») is never rescued by it.
    """
    if not expecting_answer:
        return False
    return consent_runtime.classify_consent(text, language) == "yes"


def is_hallucination(text: str, duration: float | None = None) -> bool:
    """A stock phrase that is the whole transcript of a clip shorter than 2 s is a Whisper hallucination.

    Without a known duration nothing can be called a hallucination: "Thank you." said on a long clip
    is what the owner really said.
    """
    if duration is None:
        return False
    try:
        seconds = float(duration)
    except (TypeError, ValueError):
        return False
    if seconds >= HALLUCINATION_MAX_SECONDS:
        return False
    return is_whole_stock_phrase(text)


def _ebml_vint(data: bytes, i: int) -> tuple[int | None, int]:
    """EBML variable size: the marker bit in the first byte says how many bytes the number takes."""
    if i >= len(data):
        return None, 0
    first = data[i]
    for length in range(1, 9):
        if first & (0x80 >> (length - 1)):
            value = first & (0x7F >> (length - 1))
            for j in range(1, length):
                if i + j >= len(data):
                    return None, 0
                value = (value << 8) | data[i + j]
            return value, length
    return None, 0


def _ebml_number(data: bytes, start: int, length: int) -> float | None:
    raw = data[start:start + length]
    if length == 4:
        return float(struct.unpack(">f", raw)[0])
    if length == 8:
        return float(struct.unpack(">d", raw)[0])
    value = 0
    for b in raw:
        value = (value << 8) | b
    return float(value)


def _ebml_duration(data: bytes) -> float | None:
    """Duration of a WebM/EBML file: walk the element tree through the containers that can hold it."""
    stack = [len(data)]
    i = 0
    while i < len(data) and stack:
        if i >= stack[-1]:
            stack.pop()
            continue
        id_start = i
        while i < len(data) and not data[i] & 0x80:
            i += 1
        if i >= len(data):
            return None
        element_id = data[id_start:i]
        size, size_len = _ebml_vint(data, i)
        if size is None:
            return None
        i += size_len
        if element_id == EBML_DURATION_ID:
            return _ebml_number(data, i, size)
        if element_id in EBML_CONTAINERS:
            stack.append(i + size)
            if len(stack) > 6:
                return None
        else:
            i += size
    return None


def _wav_duration(data: bytes) -> float | None:
    """Duration of a WAV file: the data chunk size divided by the bytes per second from the fmt chunk."""
    if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        return None
    fmt_pos = data.find(b"fmt ")
    data_pos = data.find(b"data")
    if fmt_pos < 0 or data_pos < 0:
        return None
    fmt_size = int.from_bytes(data[fmt_pos + 4:fmt_pos + 8], "little")
    fmt = data[fmt_pos + 8:fmt_pos + 8 + fmt_size]
    if len(fmt) < 16 or len(data) < data_pos + 8:
        return None
    bytes_per_second = int.from_bytes(fmt[8:12], "little")
    data_size = int.from_bytes(data[data_pos + 4:data_pos + 8], "little")
    if not bytes_per_second:
        return None
    return data_size / bytes_per_second


def audio_duration(path: str) -> float | None:
    """Seconds of the clip read from the file itself; None when the container cannot be read."""
    try:
        data = Path(path).read_bytes()
    except Exception:  # noqa: BLE001  unreadable file: no duration, no hallucination claim
        return None
    return _wav_duration(data) if data[:4] == b"RIFF" else _ebml_duration(data)


def _number(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _segments(payload: dict) -> list:
    return [s for s in (payload.get("segments") or []) if isinstance(s, dict)]


def _kept_segments(payload: dict) -> list:
    """Segments that really carry speech: one with no_speech_prob at or above the threshold is noise."""
    kept = []
    for segment in _segments(payload):
        prob = _number(segment.get("no_speech_prob"))
        if (prob is None or prob < NO_SPEECH_PROB_MIN) and not is_loop(str(segment.get("text") or "")):
            kept.append(segment)
    return kept


def is_loop(text: str) -> bool:
    """«я не знаю, что это такое» thirty times: Whisper goes round in circles on noise, nobody speaks so."""
    said = _normalized_phrase(text).split()
    if len(said) < 16:
        return False
    fours = [tuple(said[n:n + 4]) for n in range(len(said) - 3)]
    return len(set(fours)) < 0.4 * len(fours)


def _speech_text(payload: dict, kept: list) -> str:
    """What was really said: the kept segments when there are any, otherwise the plain answer."""
    if kept:
        parts = [str(s.get("text") or "").strip() for s in kept if str(s.get("text") or "").strip()]
        return " ".join(parts)
    return str(payload.get("text") or "").strip()


def _avg_logprob(payload: dict, kept: list) -> float | None:
    value = _number(payload.get("avg_logprob"))
    if value is not None:
        return value
    values = [_number(s.get("avg_logprob")) for s in kept]
    values = [v for v in values if v is not None]
    return sum(values) / len(values) if values else None


def _names_known_here() -> str:
    """The words for the ear, and the names of the apps Cepuk has been in on the phone."""
    import phone_help_runtime
    import phone_places_runtime

    try:
        at_a_computer = [HEARD_AT_A_COMPUTER] if phone_help_runtime.computer_open() else []
        return ", ".join([HEARD_HERE, *at_a_computer, *phone_places_runtime.been_in()])
    except Exception:  # noqa: BLE001  without them it hears as before
        return HEARD_HERE


def _transcribe_once(audio: Path, url: str, model: str, language: str | None, seconds: float | None,
                     expecting_answer: bool = False) -> dict:
    """One request to the transcription server, evaluated into the answer shape."""
    out = {"ok": False, "text": "", "language": None, "error": None}

    data = {"model": model, "response_format": "verbose_json", "prompt": _names_known_here()}
    if language:
        data["language"] = language

    try:
        response = httpx.post(
            f"{url}/v1/audio/transcriptions",
            files={"file": (audio.name, audio.read_bytes(), "application/octet-stream")},
            data=data,
            timeout=STT_TIMEOUT,
        )
        response.raise_for_status()
    except Exception as e:  # noqa: BLE001  a request that timed out is not a dead server: word it honestly, never raise
        out["error"] = f"stt server {_transport_reason(e)} at {url}: {e}"
        return out

    try:
        payload = response.json()
    except Exception as e:  # noqa: BLE001  bad JSON: report, do not raise
        out["error"] = f"stt server bad json from {url}: {e}"
        return out
    if not isinstance(payload, dict):
        out["error"] = f"stt server bad json from {url}: expected an object"
        return out

    segments = _segments(payload)
    kept = _kept_segments(payload)

    if payload.get("error") == NO_SPEECH_ERROR:
        out["error"] = NO_SPEECH_ERROR
        return out

    top_prob = _number(payload.get("no_speech_prob"))
    if top_prob is not None and top_prob >= NO_SPEECH_PROB_MIN:
        out["error"] = NO_SPEECH_ERROR
        return out
    if segments and not kept:
        out["error"] = NO_SPEECH_ERROR
        return out

    text = _speech_text(payload, kept)
    if not text or is_loop(text):
        # nothing left after the noise segments are dropped: the clip said nothing
        out["error"] = NO_SPEECH_ERROR
        return out

    logprob = _avg_logprob(payload, kept)
    if logprob is not None and logprob < MIN_AVG_LOGPROB:
        out["error"] = LOW_CONFIDENCE_ERROR
        return out

    if is_interjection(text) and not _waiting_consent(text, language, expecting_answer):
        out["error"] = INTERJECTION_ERROR
        return out

    if is_hallucination(text, seconds):
        out["error"] = f"stt hallucination: {text!r} is only the stock phrase on a {seconds}s clip, treated as empty"
        return out

    out.update(ok=True, text=normalize_name(text), language=payload.get("language"))
    return out


def transcribe(path: str, language: str | None = None, duration: float | None = None,
               expecting_answer: bool = False) -> dict:
    """Recognize the clip; a language that scores low_confidence is asked for once WITHOUT language.

    The language of the interface is not the language of the speech (the family speaks ru and de):
    forcing it drags a right transcript under MIN_AVG_LOGPROB. The retry without language lets the
    server auto-detect; if it succeeds its result is what the owner gets, if it also scores low the
    clip stays a low_confidence error and the file is kept.

    expecting_answer=True means a question of this person waits for an answer: a one-word consent
    («ага», «угу», «да-да») is then the answer itself and is not thrown away as an interjection.
    """
    out = {"ok": False, "text": "", "language": None, "error": None}
    url = os.environ.get("AGENT_CORE_STT_URL", DEFAULT_STT_URL).rstrip("/")
    model = os.environ.get("AGENT_CORE_STT_MODEL", DEFAULT_STT_MODEL)

    audio = Path(audio_normalize_runtime.normalize(path))
    original = Path(path)
    try:
        if not audio.is_file():
            out["error"] = f"file not found: {path}"
            return out
        size = audio.stat().st_size
        if size > MAX_AUDIO_BYTES:
            limit_mb = MAX_AUDIO_BYTES // (1024 * 1024)
            out["error"] = f"audio too large: {size} bytes, limit is {limit_mb} MB"
            return out

        seconds = duration if duration is not None else audio_duration(path)

        out = _transcribe_once(audio, url, model, language, seconds, expecting_answer)
        if out["error"] == LOW_CONFIDENCE_ERROR and language:
            retry = _transcribe_once(audio, url, model, None, seconds, expecting_answer)
            if retry["ok"]:
                return retry
            out = retry
        return out
    finally:
        # the working copy dies with the recognition: the clip stays, only our temporary wav goes
        if audio.resolve() != original.resolve():
            try:
                audio.unlink()
            except OSError:
                pass


def _transport_reason(error) -> str:
    """Wording for a transport failure so a timeout is not reported as a dead server.

    httpx raises TimeoutException for a request that got no answer within STT_TIMEOUT and a
    different error when the server is unreachable; both arrive here as the same generic exception,
    so the reason is read back from the caught object rather than from a second except arm.
    """
    if isinstance(error, httpx.TimeoutException):
        return f"timeout after {STT_TIMEOUT}s"
    return "unavailable"


def error_reason(error) -> str | None:
    """One machine-readable reason for a recognition failure; the page shows a human line per reason.

    Silence is reported only for the server's real no-speech answer, never guessed from anything
    else. A failure that is not silence and not one of the named cases gets the shared ``other``.
    """
    if error is None:
        return None
    if error == NO_SPEECH_ERROR:
        return "silence"
    text = str(error)
    if text.startswith("audio too large"):
        return "too_long"
    if text.startswith("stt server timeout"):
        return "timeout"
    if text.startswith("stt server unavailable"):
        return "unavailable"
    if text.startswith("stt server bad json"):
        return "bad_response"
    return "other"


# The owner's name is always the Latin "Cepuk". Whisper and the translators do not know
# the word and write Cyrillic look-alikes, so the request carries it as a vocabulary hint and every
# transcript is normalized back to it.
NAME_HINT = "Cepuk"
# The words the ear would not know; the server reads them in the field "prompt" (30.12.: "cpuq.de", "Schiffgröße", "klein anzeigen").
HEARD_HERE = f"{NAME_HINT}, cepuk.de, Schriftgröße, Einstellungen, Kleinanzeigen, Startbildschirm, размер шрифта, настройки"
# Only while a computer's screen is open (31.12., on the owner's own words: "Scheidflasche" for Schaltfläche, "ZWM" for CMD).
HEARD_AT_A_COMPUTER = "Schaltfläche, Taste, Fenster, Browser, CMD-Fenster, Eingabeaufforderung, Maximieren, окно, кнопка, вкладка, командная строка"
NAME_PATTERN = re.compile(r"\b[цс][ыеэё]п[уо][кх](?:ами|ах|ам|ов|ом|а|у|е|и)?\b", re.IGNORECASE)


def normalize_name(text: str) -> str:
    """Rewrite the Cyrillic look-alikes of the owner's name as the indeclinable Latin "Cepuk".

    Whisper and the translators do not know the word and write Цыпук/Цепук/Цэпук/Сепук/Цепок in any
    case or case-form (Цепука/Цепуку/Цепуком/Цепуке/Цепухе ...); the owner wants the Latin "Cepuk"
    everywhere a person reads. Only the name as a whole word is rewritten — the [уо] right after п is
    what keeps ordinary look-alikes (цепочка, цепной, цепкий, цеплять, цель, цепь) untouched — and it
    becomes an uninflected Latin word, never a mixed form like "Cepukу".
    """
    return NAME_PATTERN.sub(NAME_HINT, str(text))
