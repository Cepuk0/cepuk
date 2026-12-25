#!/usr/bin/env python3
"""Finds the skill folder that fits a message and gives its instructions to the model."""

import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

SKILL_CONTEXT_MAX_CHARS = 6000
MIN_STEM_LEN = 3

RU_ENDINGS = sorted(
    ["ами", "ями", "ого", "его", "их", "ех", "ах", "ох", "ам", "ом", "ем", "им",
     "ов", "ев", "ей", "ий", "ой", "ать", "еть", "ить", "оть", "ти", "ть",
     "ы", "и", "а", "о", "е", "у", "ю", "я"], key=len, reverse=True)
DE_ENDINGS = sorted(
    ["ung", "em", "en", "er", "es", "et", "st", "e", "s", "n", "t"], key=len, reverse=True)
STOPWORDS = {
    "как", "дело", "дела", "привет", "здравствуй", "пока", "спасибо", "пожалуйста",
    "что", "чем", "кому", "когда", "где", "кто", "почему", "сколько", "это", "есть",
    "моя", "мой", "моё", "мое", "на", "не", "ни", "да", "нет", "ну", "вот", "в", "к",
    "нужна", "нужен", "нужно", "просто", "очень", "хочу", "want",
    "wie", "was", "wer", "wann", "wo", "warum", "bitte", "danke", "hallo", "geht",
    "gehen", "ich", "du", "und", "nicht", "mit", "mir", "mein", "meine", "ja", "nein",
    "durch", "jeden", "jeder", "alle", "mehr", "sehr", "beim", "fur", "für", "uber",
    "über", "von", "den", "dem", "des", "die", "der", "das", "zum", "zur", "am", "im",
    "auch", "noch", "dann", "wenn", "als", "zum", "the", "and", "you", "your", "to",
    "how", "what", "when", "where", "who", "why", "for", "of", "is", "are", "my",
}


def skills_dir() -> Path:
    env = os.environ.get("AGENT_CORE_SKILLS_DIR")
    if env:
        return Path(env)
    return Path(__file__).resolve().parent / "skills"


@lru_cache(maxsize=256)  # keyed by the text itself, so an edited skill is read anew
def _split_frontmatter(text: str):
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, text
    for i, line in enumerate(lines[1:], 1):
        if line.strip() == "---":
            frontmatter = yaml.safe_load("\n".join(lines[1:i])) or {}
            if not isinstance(frontmatter, dict):
                frontmatter = {}
            return frontmatter, "\n".join(lines[i + 1:])
    return {}, text


def _words(text: str) -> List[str]:
    t = (text or "").lower().replace("ё", "е")
    return [w for w in re.split(r"[^a-zäöüßа-я]+", t) if w]


@lru_cache(maxsize=20000)  # the same skill texts are stemmed again for every message
def _stem(word: str) -> str:
    for ending in RU_ENDINGS + DE_ENDINGS:
        if len(word) > len(ending) and len(word) - len(ending) >= MIN_STEM_LEN and word.endswith(ending):
            return word[: len(word) - len(ending)]
    return word


def _shared_prefix_len(a: str, b: str) -> int:
    n = 0
    for x, y in zip(a, b):
        if x != y:
            break
        n += 1
    return n


def list_skills() -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for path in sorted(skills_dir().glob("*/SKILL.md")):
        text = path.read_text(encoding="utf-8")
        frontmatter, _body = _split_frontmatter(text)
        out.append({
            "name": str(frontmatter.get("name") or path.parent.name),
            "description": str(frontmatter.get("description") or ""),
            "path": str(path.parent),
        })
    return out


@lru_cache(maxsize=256)
def _keyword_prefixes(keywords_text: str) -> frozenset:
    """First four letters of every stemmed keyword: a shared prefix of 4+ is this equality."""
    stems = (_stem(w) for w in _words(keywords_text) if len(w) >= MIN_STEM_LEN)
    return frozenset(st[:4] for st in stems if len(st) >= 4)


def _score_skill(frontmatter: Dict[str, Any], keywords_text: str, words: List[str]) -> int:
    triggers = [_stem(str(t).lower().replace("ё", "е")) for t in (frontmatter.get("triggers") or [])]
    prefixes = _keyword_prefixes(keywords_text)
    score = 0
    for word in words:
        if word in STOPWORDS:
            continue
        stem = _stem(word)
        if any(
            _shared_prefix_len(stem, t) >= max(3, min(len(t), 5))
            for t in triggers if t not in STOPWORDS
        ):
            score += 2
        elif len(stem) >= 4 and stem[:4] in prefixes:
            score += 1
    # One chance word in common with a whole book («Platz» and «Plateau») is no request for it.
    return 0 if triggers and score < 2 else score


def select_skill(message: str) -> Optional[Dict[str, Any]]:
    words = _words(message)
    if not words:
        return None
    best: Optional[Dict[str, Any]] = None
    best_score = 0
    for skill in list_skills():
        folder = Path(skill["path"])
        text = (folder / "SKILL.md").read_text(encoding="utf-8")
        frontmatter, body = _split_frontmatter(text)
        keywords_text = str(frontmatter.get("description") or "") + "\n" + body
        cheatsheet = folder / "cheatsheet.md"
        if cheatsheet.is_file():
            keywords_text += "\n" + cheatsheet.read_text(encoding="utf-8")
        score = _score_skill(frontmatter, keywords_text, words)
        if score > best_score:
            best, best_score = skill, score
    return best if best_score > 0 else None


def skill_context(skill: Dict[str, Any]) -> str:
    folder = Path(skill["path"])
    body = _split_frontmatter((folder / "SKILL.md").read_text(encoding="utf-8"))[1].strip()
    parts = [body]
    cheatsheet = folder / "cheatsheet.md"
    if cheatsheet.is_file():
        parts.append(cheatsheet.read_text(encoding="utf-8").strip())
    return "\n\n".join(parts)[:SKILL_CONTEXT_MAX_CHARS]
