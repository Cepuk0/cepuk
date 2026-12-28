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


_AFTER_A_STRING = re.compile(r'\s*(?:$|[}\]:]|,\s*["{\[\d\-tfn])')


def _with_inner_quotes(text: str) -> str:
    """The text with the quotation marks inside its strings told apart from those that end them.

    German and Russian open with „ and a model often closes with the plain mark, which ends the
    string for JSON: a good answer was then thrown away as broken."""
    out, in_string, escaped, opened = [], False, False, False
    for place, char in enumerate(text):
        if char == '"' and not escaped:
            if in_string and opened:
                char, opened = "“", False
            elif in_string and not _AFTER_A_STRING.match(text, place + 1):
                char = '\\"'
            else:
                in_string = not in_string
        elif in_string and char in "„“”":
            opened = char == "„"
        escaped = in_string and char == "\\" and not escaped
        out.append(char)
    return "".join(out)


def parse_model_json(raw: Any, whole: bool = False) -> Optional[Dict[str, Any]]:
    """The first JSON object in the answer, whatever the model wrote around it, or None.

    `whole` is for an answer that is carried out at once: one that was cut off is refused."""
    text = str(raw or "")
    start = re.search(r'\{\s*["}]', text)
    if not start:
        return None
    text = text[start.start():]
    quoted = _with_inner_quotes(text)
    for read in (json.JSONDecoder(strict=False).raw_decode,
                 lambda said: (json.loads(_with_right_brackets(said, whole), strict=False),)):
        for said in (text, quoted):
            try:
                return read(said)[0]
            except ValueError:
                pass
    return None


_CALL = re.compile(r"<function=([\w.\-]+)>(.*?)</function>", re.S)
_CALL_PART = re.compile(r"<parameter=([\w.\-]+)>\n?(.*?)\n?</parameter>", re.S)
_CALL_AS_JSON = re.compile(r"<tool_call>\s*(\{.*?\})\s*</tool_call>", re.S)


def native_calls(raw: Any) -> List[Dict[str, Any]]:
    """Calls written in the form a model was trained to, <function=name><parameter=path>… or JSON
    between <tool_call> marks, as actions of our schema. One that was cut off is none."""
    text = str(raw or "")
    calls = [{"tool": name, "args": dict(_CALL_PART.findall(inside))} for name, inside in _CALL.findall(text)]
    for said in _CALL_AS_JSON.findall(text):
        call = parse_model_json(said, whole=True) or {}
        if call.get("name") or call.get("tool"):
            calls.append({"tool": call.get("name") or call["tool"], "args": call.get("arguments") or call.get("args") or {}})
    return calls


def listed(value: Any, by_comma: bool = False) -> List[str]:
    """The entries of a list field. A model writes a single entry as a plain string now and then;
    read letter by letter it would become twenty notes of one letter each."""
    if isinstance(value, str):
        value = value.split(",") if by_comma else [value]
    if not isinstance(value, (list, tuple)):
        return []
    return [str(entry).strip() for entry in value if entry is not None and str(entry).strip()]
