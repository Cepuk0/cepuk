#!/usr/bin/env python3
"""Marks what Cepuk only assumes about a person of the family, so that it never sounds like a fact.

The honesty rules (chat_honesty_runtime.model_rules) teach the model to mark the
origin of concretes about family people: «помню: ты говорил 3 ноября», «по списку
покупок», «предполагаю», «например (выдумано)». This module is the guard of the
answer after the model, with no model call: in a sentence that names a family
person (a name or nickname from family_runtime.members), every concrete detail —
a date («12 марта», «12.03»), «N лет», a number, a place named after a preposition
— is looked up in the text the model really received (llm_runtime.llm_auto stores
it into meta["prompt_text"]). What the prompt does not contain and what the model
did not mark itself («предполагаю», «например», «выдумано») gets the short phrase
annotation_phrase(language) appended to that sentence, and one JSON line is
appended to files/mind/provenance.jsonl (the self-confidence metric of /mind
reads it back).

Ordinary speech is untouched: a sentence without a family name has no person
concretions («Рождество 25 декабря»), and a reply without cases comes back
byte-identical.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Pattern, Tuple

import cepuk_mentor_runtime
import family_runtime
from foundation_runtime import OWNER_USER_ID

JOURNAL_FILE_NAME = "provenance.jsonl"

# Reflect mode (allowed drift): the whole answer carries this one banner instead of
# per-phrase marks, and it is sampled hotter than an ordinary answer (the usual 0.3).
REFLECT_BANNERS: Dict[str, str] = {
    "ru": "Размышление — это гипотезы, не факты",
    "de": "Nur laut gedacht — Vermutungen, keine Fakten",
    "en": "Thinking out loud — guesses, not facts",
}
REFLECT_TEMPERATURE = 0.8

ANNOTATION_PHRASES: Dict[str, str] = {
    "ru": "(предположение — в памяти этого нет)",
    "de": "(Vermutung — nicht in der Erinnerung)",
    "en": "(assumption — not in memory)",
}

# The words the person (or the model) marks an assumption with: no extra mark then.
ASSUMPTION_MARKERS = (
    "предполагаю", "предположим", "допустим", "например", "выдумано",
    "suppose", "assume", "for example", "e.g.", "made up", "imaginar",
    "vermute", "annehme", "angenommen", "zum beispiel", "beispielsweise", "ausgedacht",
)

_MONTHS = (
    "января|февраля|марта|апреля|мая|июня|июля|августа|сентября|октября|ноября|декабря"
    "|january|february|march|april|may|june|july|august|september|october|november|december"
    "|jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dez"
    "|januar|februar|märz|mai|juni|juli|oktober|dezember"
)

_MONTH_DATE = re.compile(r"\d{1,2}\.?\s+(?:" + _MONTHS + r")\b", re.I)
_DATE_NUM = re.compile(r"\b\d{1,2}\.\d{1,2}(?:\.\d{2,4})?\b")
_AGE = re.compile(r"\b\d{1,3}\s*(?:лет|года|годов|год\b|years?\b|jahre?n?)", re.I)
_PLACE = re.compile(r"\b(?:в|на|из|до|у|около|in|at|to|from)\s+[А-ЯЁA-Z][а-яёa-z]{2,}\b")
_BARE_NUMBER = re.compile(r"\b\d{1,4}\b")

_CONCRETION_PATTERNS = (_MONTH_DATE, _DATE_NUM, _AGE, _PLACE, _BARE_NUMBER)

# A sentence ends on .!?… not gluing a number together («12.03» stays one token).
_SENTENCE_END = re.compile(r"(?:[!?…]+|[.]+(?!\d))[\"»)\]]*\s*")

_NAME_RES: Dict[str, Optional[Pattern[str]]] = {}


def _phrase_language(language: Optional[str]) -> str:
    lang = str(language or "en").strip().lower()
    return lang if lang in ANNOTATION_PHRASES else "en"


def annotation_phrase(language: Optional[str]) -> str:
    """The short mark appended to an unsourced sentence, in that language."""
    return ANNOTATION_PHRASES[_phrase_language(language)]


def _norm(text: Any) -> str:
    """Compare form: casefolded, runs of whitespace collapsed to one space."""
    return re.sub(r"\s+", " ", str(text or "").strip()).casefold()


def family_person_names(project: str) -> List[str]:
    """Names and nicknames of the family people (family.json) plus the owner's name."""
    names: List[str] = []

    def _add(value: Any) -> None:
        if isinstance(value, (list, tuple)):
            for item in value:
                _add(item)
            return
        word = str(value or "").strip()
        if word and word not in names:
            names.append(word)

    members = family_runtime.members(project)
    for entry in members.values():
        entry = entry if isinstance(entry, dict) else {}
        _add(entry.get("name"))
        for field in ("nick", "nicknames", "alias", "aka"):
            _add(entry.get(field))
    owner = family_runtime.display_name(project, OWNER_USER_ID)
    if owner.casefold() not in {uid.casefold() for uid in members}:
        _add(owner)
    return names


def _name_regex(name: str) -> Optional[Pattern[str]]:
    """Match a Russian name in any inflected form («Мария» hits «Марии», «Маше»)."""
    if name in _NAME_RES:
        return _NAME_RES[name]
    n = re.sub(r"\s+", " ", str(name or "")).strip().lower()
    regex: Optional[Pattern[str]] = None
    if n:
        esc = re.escape(n)
        if re.fullmatch(r"[а-яё ]+", n):
            parts: List[str] = []
            for word in n.split():
                w = re.escape(word)
                if len(word) >= 4:
                    parts.append(f"{w}|{w[:-1]}[а-яё]{{1,4}}")
                elif len(word) == 3:
                    parts.append(f"{w}|{w}[а-яё]")
                else:
                    parts.append(w)
            regex = re.compile(r"(?<![а-яё0-9-])(?:" + r"\s+".join(parts) + r")(?![а-яё0-9-])")
        else:
            regex = re.compile(r"(?<![a-z0-9-])" + esc + r"(?![a-z0-9])", re.I)
    _NAME_RES[name] = regex
    return regex


def _split_sentences(text: str) -> List[str]:
    """Sentence chunks that re-join to exactly the original text."""
    parts: List[str] = []
    start = 0
    for m in _SENTENCE_END.finditer(text):
        parts.append(text[start:m.end()])
        start = m.end()
    if start < len(text):
        parts.append(text[start:])
    return parts


def _matched_name(sentence: str, names: List[str]) -> str:
    low = sentence.lower()
    for name in names:
        regex = _name_regex(name)
        if regex and regex.search(low):
            return str(name)
    return ""


def _concretes_in(sentence: str, names: List[str]) -> List[str]:
    """Concrete details in one sentence; longer patterns mask spans for shorter ones."""
    work = sentence
    found: List[str] = []
    for pattern in _CONCRETION_PATTERNS:
        for m in list(pattern.finditer(work)):
            concrete = m.group(0).strip()
            if not concrete:
                continue
            if pattern is _PLACE:
                word = concrete.split()[-1]
                if any(regex and regex.search(word.lower()) for regex in map(_name_regex, names)):
                    continue
            found.append(concrete)
            work = work[:m.start()] + "\x00" * (m.end() - m.start()) + work[m.end():]
    return found


def person_concretions(reply: str, names: List[str]) -> List[Dict[str, str]]:
    """Concretions that stand in the same sentence as a family person's name."""
    out: List[Dict[str, str]] = []
    seen = set()
    for sentence in _split_sentences(str(reply or "")):
        if not sentence.strip():
            continue
        name = _matched_name(sentence, names or [])
        if not name:
            continue
        for concrete in _concretes_in(sentence, names or []):
            key = (name, _norm(concrete), _norm(sentence))
            if key in seen:
                continue
            seen.add(key)
            out.append({"name": name, "concrete": concrete, "sentence": sentence})
    return out


def is_sourced(concrete: str, prompt_text: str) -> bool:
    """True when the prompt the model really got contains this concrete."""
    needle = _norm(concrete)
    if not needle:
        return False
    return needle in _norm(prompt_text)


def has_assumption_marker(sentence: str) -> bool:
    """True when the sentence itself marks its content as an assumption."""
    low = str(sentence or "").casefold()
    return any(marker in low for marker in ASSUMPTION_MARKERS)


def _annotate_sentence(chunk: str, phrase: str) -> str:
    """Append the mark to one sentence chunk, before its final punctuation."""
    m = re.search(r"(?:[!?…]+|[.]+)[\"»)\]]*(\s*)$", chunk)
    if m:
        return f"{chunk[:m.start()]} {phrase}{chunk[m.start():]}"
    return f"{chunk} {phrase}"


def annotate_concretions(reply: str, prompt_text: str, names: List[str],
                         language: str = "ru") -> Tuple[str, List[Dict[str, str]]]:
    """Mark every unsourced, unmarked person concretion; return (text, cases)."""
    text = str(reply or "")
    lang = _phrase_language(language)
    cases: List[Dict[str, str]] = []
    marked_sentences: List[str] = []
    for item in person_concretions(text, names):
        if is_sourced(item["concrete"], prompt_text):
            continue
        if has_assumption_marker(item["sentence"]):
            continue
        cases.append({"name": item["name"], "concrete": item["concrete"],
                      "original_sentence": item["sentence"], "language": lang,
                      "sourced": False, "annotated": True})
        if item["sentence"] not in marked_sentences:
            marked_sentences.append(item["sentence"])
    if not cases:
        return text, []
    phrase = annotation_phrase(lang)
    parts = [_annotate_sentence(chunk, phrase) if chunk in marked_sentences else chunk
             for chunk in _split_sentences(text)]
    return "".join(parts), cases


def provenance_journal_path(project: str) -> Path:
    """files/mind/provenance.jsonl — next to the other mind journals."""
    return cepuk_mentor_runtime.mind_dir(project) / JOURNAL_FILE_NAME


def log_cases(project: str, cases: List[Dict[str, Any]], mode: str = "facts") -> Path:
    """Append one JSON line per case: ts, mode, name, concrete, sourced, annotated
    (a reflect-mode line carries a `hypothesis` instead of a concrete)."""
    path = provenance_journal_path(project)
    ts = time.strftime("%Y-%m-%dT%H:%M:%S")
    with path.open("a", encoding="utf-8") as fh:
        for case in cases or []:
            row = {"ts": ts, "mode": str(mode or "facts"),
                   "name": (case or {}).get("name"), "concrete": (case or {}).get("concrete"),
                   "sourced": bool((case or {}).get("sourced")),
                   "annotated": bool((case or {}).get("annotated"))}
            if "hypothesis" in (case or {}):
                row["hypothesis"] = str((case or {}).get("hypothesis") or "")[:400]
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    return path


DAY_SECONDS = 24 * 3600


def _row_epoch(value: Any) -> Optional[float]:
    """A journal ts in either form it really arrives: the ISO string log_cases writes,
    or a numeric epoch (an externally written / backfilled line)."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        pass
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S"):
        try:
            return time.mktime(time.strptime(text, fmt))
        except (ValueError, OverflowError):
            continue
    return None


def day_metrics(project: str, now: Optional[float] = None) -> Dict[str, Any]:
    """The self-confidence metric of the last 24h the owner reads on /mind: over
    facts-mode journal lines — concrete_claims made about people, how many were
    sourced in the prompt, how many the check annotated, the unsourced_unmarked
    share (0.0 when there are no claims) — plus the drift measure: the share
    drift_unsourced (and the whole drift_unsourced_claims) of claims that had
    neither a source nor a mark, and reflect_count, the reflect-mode (hypothesis)
    journal lines of the day."""
    moment = time.time() if now is None else float(now)
    path = provenance_journal_path(project)
    claims = sourced = annotated = reflect_count = 0
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if not isinstance(row, dict):
                continue
            mode = str(row.get("mode") or "facts").strip().lower()
            if mode not in ("facts", "reflect"):
                continue
            when = _row_epoch(row.get("ts"))
            if when is None or moment - when > DAY_SECONDS:
                continue
            if mode == "reflect":
                reflect_count += 1
                continue
            claims += 1
            sourced += 1 if row.get("sourced") else 0
            annotated += 1 if row.get("annotated") else 0
    share = (claims - sourced - annotated) / claims if claims else 0.0
    share = float(min(1.0, max(0.0, share)))
    return {"concrete_claims": claims, "sourced": sourced, "annotated": annotated,
            "unsourced_unmarked": share,
            "drift_unsourced": share,
            "drift_unsourced_claims": max(0, claims - sourced - annotated),
            "reflect_count": reflect_count}


def with_reflect_banner(reply: str, language: Optional[str] = None) -> str:
    """The whole-answer mark of reflect mode: the reply starts with the banner
    (the line is prepended when the model did not begin with it itself)."""
    banner = REFLECT_BANNERS[_phrase_language(language)]
    text = str(reply or "").strip()
    if text.startswith(banner):
        return text
    return f"{banner}\n\n{text}" if text else banner


def apply_provenance_check(reply: str, prompt_text: str, project: str, user_id: str,
                           language: str, mode: str = "facts") -> str:
    """The after-answer guard of the chat path; reflect mode leaves the reply alone."""
    if str(mode or "facts").strip().lower() == "reflect":
        return reply
    names = family_person_names(project)
    if not names:
        return reply
    out, cases = annotate_concretions(str(reply or ""), prompt_text, names, language)
    if cases:
        log_cases(project, cases, mode=mode)
    return out
