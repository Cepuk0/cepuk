"""Short natural phrases the agent says while it is working, per language, for the hands-free talk mode."""
import hashlib
import pathlib
import random

import tts_runtime
from core_context import project_dir

LANGUAGES = ("ru", "de", "en")
CACHE_SUBDIR = "voice/fillers"

PHRASES = {
    "start": {
        "ru": [
            "Секунду, думаю…",
            "Сейчас посмотрю.",
            "Так, дай мне минутку.",
            "Подожди секунду.",
            "Дай мне секунду, проверяю.",
            "Сейчас, я думаю.",
        ],
        "de": [
            "Moment, ich schaue nach.",
            "Sekunde, ich denke nach…",
            "Einen Moment bitte.",
            "Lass mich kurz prüfen.",
            "Ich schaue gleich nach.",
            "Gleich, ich denke noch.",
        ],
        "en": [
            "One second, let me think.",
            "Let me check for a moment.",
            "Give me a second.",
            "Hold on, thinking…",
            "Just a moment, checking.",
            "One moment, please.",
        ],
    },
    "progress": {
        "ru": [
            "Ещё ищу, почти готово.",
            "Я ещё здесь, проверяю.",
            "Почти готово.",
            "Ещё думаю, скоро.",
            "Я с тобой, заканчиваю.",
            "Осталось немного.",
        ],
        "de": [
            "Bin gleich so weit.",
            "Ich bin noch dran, fast fertig.",
            "Noch kurz, dann bin ich fertig.",
            "Ich prüfe noch, bald bin ich so weit.",
            "Bin noch hier, fast geschafft.",
            "Gleich bin ich soweit.",
        ],
        "en": [
            "Still on it, almost there.",
            "Still here, checking.",
            "Almost done, one moment.",
            "Still working on it.",
            "I am still here, nearly finished.",
            "Just a bit more.",
        ],
    },
}


def phrase_pool(group: str, language: str) -> list[str]:
    """The phrases of one group in one language."""
    return list((PHRASES.get(group) or {}).get(language) or [])


def parse_recent(raw: str, group: str, language: str) -> list[str]:
    """A comma-separated list of recently said phrases. A phrase can itself contain commas,
    so parts are re-joined greedily until they form a known phrase of the pool."""
    pool = set(phrase_pool(group, language))
    parts = [p for p in str(raw or "").split(",") if p]
    recent: list[str] = []
    i = 0
    while i < len(parts):
        phrase = parts[i]
        j = i + 1
        while j < len(parts) and phrase not in pool:
            phrase = f"{phrase},{parts[j]}"
            j += 1
        recent.append(phrase)
        i = j
    return recent


def pick(group: str, language: str, recent: list) -> str:
    """One phrase of the group in the conversation language, never one of the last 3 recently said."""
    pool = phrase_pool(group, language)
    if not pool:
        return ""
    forbidden = set(recent[-3:]) if recent else set()
    candidates = [p for p in pool if p not in forbidden]
    return random.choice(candidates)


def cache_dir(project: str = "agent_core") -> pathlib.Path:
    return (project_dir(project) / "files" / CACHE_SUBDIR).resolve()


def cache_path(phrase: str, language: str, project: str = "agent_core") -> pathlib.Path:
    digest = hashlib.sha1(f"{language}\n{phrase}".encode("utf-8")).hexdigest()
    return cache_dir(project) / f"{digest}.mp3"


def audio_for(phrase: str, language: str, project: str = "agent_core") -> dict:
    """Audio of one filler phrase: synthesized once through tts_runtime and kept as a file;
    a cached phrase is read from the file without a new TTS request."""
    out = {"ok": False, "audio": b"", "content_type": tts_runtime.DEFAULT_TTS_CONTENT_TYPE,
           "error": None, "path": str(cache_path(phrase, language, project)), "cached": False}

    path = cache_path(phrase, language, project)
    if path.is_file():
        out.update(ok=True, audio=path.read_bytes(), cached=True)
        return out

    result = tts_runtime.synthesize(phrase, language)
    if not result["ok"]:
        out["error"] = result["error"]
        return out

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(result["audio"])
    out.update(ok=True, audio=result["audio"], content_type=result.get("content_type") or out["content_type"])
    return out
