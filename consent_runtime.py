#!/usr/bin/env python3
"""Decides whether a short reply means yes, no, or neither.

It is the single place for this, so every confirmation in the project (shopping clear, note delete, action plans, the web
page) reads «yes» the way a family actually says it: «ага», «угу», «давай», «конечно»,
«ja klar», «sure» mean yes; «не надо», «lass das», «nope» mean no; an interjection
(«ну», «блин», «hmm») or a long or doubting phrase is never an action — at most a re-ask.

The rule is the WHOLE short line, never a substring: «давай» inside «давай завтра
обсудим этот вопрос подробнее» is not a confirmation.
"""
from typing import FrozenSet, Optional

# ru / de /en words and short phrases a person says for yes. One list for everyone.
YES_WORDS: FrozenSet[str] = frozenset({
    # Russian
    "да", "ага", "угу", "да-да", "ага-ага", "ну да", "давай", "конечно", "хорошо", "ладно",
    # English
    "ok", "okay", "yes", "y", "yep", "yeah", "sure",
    # German
    "ja", "klar", "ja klar", "genau", "gerne", "passt",
    # explicit commands
    "exec", "execute",
})

# Words and short phrases a person says for no. One list for everyone.
NO_WORDS: FrozenSet[str] = frozenset({
    # Russian
    "нет", "нет-нет", "не надо", "не нужно", "нельзя", "отмена", "отмени",
    # English
    "no", "nope", "cancel", "stop",
    # German
    "nein", "lass", "nicht", "lass das",
})

_PUNCT = "!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~ \t\r\n"


def _normalize(text: str) -> str:
    """Lower case, commas to spaces, inner whitespace collapsed, edge punctuation stripped."""
    s = str(text or "").strip().lower().replace(",", " ")
    s = " ".join(s.split())
    return s.strip(_PUNCT)


def classify_consent(text: str, language: Optional[str] = None) -> str:
    """'yes' | 'no' | 'other' for a whole short reply.

    `language` is accepted for the single-source call sites but does not narrow the word
    lists: these everyday words are understood in every language the family speaks.
    A line with a question mark, or longer than three words, is never a confirmation.
    """
    if text is None:
        return "other"
    if "?" in str(text):
        return "other"
    s = _normalize(text)
    if not s:
        return "other"
    if len(s.split()) > 3:
        return "other"
    if s in YES_WORDS:
        return "yes"
    if s in NO_WORDS:
        return "no"
    return "other"
