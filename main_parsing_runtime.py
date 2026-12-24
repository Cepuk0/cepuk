#!/usr/bin/env python3
"""Reads the JSON a model returned, also when it is slightly broken."""

import json
import re
from typing import Any, Dict, List, Optional

_CLOSES = {"{": "}", "[": "]"}


def _with_right_brackets(text: str, whole: bool = False) -> str:
    """The first object of the text with its brackets put right.

    A small model answers correctly and then forgets or doubles a bracket. The strings stay
    untouched. "" when the text breaks off before a bracket closed: half an answer is none.
    `whole`: a text that ends with a bracket still open counts as broken off, too."""
    out, open_ones, in_string, escaped = [], [], False, False
    for char in text:
        if in_string:
            in_string = escaped or char != '"'
            escaped = char == "\\" and not escaped
        elif char == '"':
            in_string = True
        elif char in _CLOSES:
            open_ones.append(_CLOSES[char])
        elif char in _CLOSES.values():
            if char not in open_ones:
                continue
            while open_ones[-1] != char:
                out.append(open_ones.pop())
            open_ones.pop()
        out.append(char)
        if not open_ones:
            return "".join(out)
    said = "".join(out).rstrip()
    broken_off = whole or in_string or not said.endswith(("]", "}"))
    return "" if broken_off else said + "".join(reversed(open_ones))


def parse_model_json(raw: Any, whole: bool = False) -> Optional[Dict[str, Any]]:
    """The first JSON object in the answer, whatever the model wrote around it, or None.

    `whole` is for an answer that is carried out at once: one that was cut off is refused."""
    text = str(raw or "")
    start = re.search(r'\{\s*["}]', text)
    if not start:
        return None
    text = text[start.start():]
    try:
        return json.JSONDecoder(strict=False).raw_decode(text)[0]
    except ValueError:
        pass
    try:
        return json.loads(_with_right_brackets(text, whole), strict=False)
    except ValueError:
        return None


def listed(value: Any, by_comma: bool = False) -> List[str]:
    """The entries of a list field. A model writes a single entry as a plain string now and then;
    read letter by letter it would become twenty notes of one letter each."""
    if isinstance(value, str):
        value = value.split(",") if by_comma else [value]
    if not isinstance(value, (list, tuple)):
        return []
    return [str(entry).strip() for entry in value if entry is not None and str(entry).strip()]
