#!/usr/bin/env python3
"""Looks over the rows of a table for what spoils a count: doubled rows, empty cells, one thing written in several ways.

The program counts it and tells the model beside the file. A model that looks at the first rows only finds none of it,
and then a sum is wrong without anybody hearing of it."""
from __future__ import annotations

import csv
import io
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Sequence

import plain_text_runtime

MOST_BYTES = 30 * 2 ** 20
MOST_ROWS = 300_000
MOST_LINES = 12  # told of one file
FEW = 4  # examples of one kind
# How a program gets along with it: a small model that thinks this out by itself loses its way.
ONLY_ONCE = " (seen = set() before the loop; in it, for each row as it was read: key = tuple(row), if key in seen: continue, seen.add(key))"
ALIKE = (". No column gives each row a number of its own, so nobody can tell whether they were written twice by mistake or happened twice. "
         "They stay in the result; tell the person how many they are and what the result were without them")
ALL_ONE = ' (" ".join(value.split()).casefold() is the same for all ways of one thing: count by that, and show the way that stands there most often)'
_COMMA = re.compile(r"[+-]?\d+,\d+")
# With decimals or a unit: 004 and 70173 may be names of something.
_SAID_NUMBER = re.compile(r"[+-]?\d{1,3}(?:[.,   ]?\d{3})*(?:[.,]\d{1,2}|(?:[.,]\d+)?\s*(?:€|\$|£|₽|%|EUR|USD))")


def _rows(path: Path) -> Dict[str, List[Sequence[Any]]]:
    """The rows by the name of their sheet; {} for what is no table."""
    kind = path.suffix.lower()
    if path.stat().st_size > MOST_BYTES:
        return {}
    if kind in (".xlsx", ".xlsm"):
        import openpyxl

        book = openpyxl.load_workbook(path, read_only=True, data_only=True)
        try:
            return {sheet.title: [row for _, row in zip(range(MOST_ROWS), sheet.iter_rows(values_only=True))]
                    for sheet in book.worksheets}
        finally:
            book.close()
    if kind not in (".csv", ".tsv"):
        return {}
    text = plain_text_runtime.decoded(path.read_bytes())[0]
    return {"": [row for _, row in zip(range(MOST_ROWS), csv.reader(io.StringIO(text), delimiter=_between(text)))]}


def _between(text: str) -> str:
    """The sign between two columns."""
    return max("\t;,|", key=text.partition("\n")[0].count)


def _shape(value: str) -> str:
    """How a value with digits is written: 2026-06-05 and 04.09.2026 are two shapes, 4 and 38 are one."""
    if re.search(r"[^\W\d_]", value):
        return ""
    parts = re.split(r"\d+", value.lstrip("+-"))
    if len(parts) < 4:  # a number: only its comma or point counts
        return "".join(dict.fromkeys(re.sub(r"[^.,]", "", value)))
    return re.sub(r"\d+", lambda one: "9" * min(len(one.group()), 4), value) if len(set(parts[1:-1])) == 1 else ""


def _of_column(name: str, values: List[str], at: List[int]) -> List[str]:
    """What is odd in one column. `at`: the number of the row of each value."""
    told, empty = [], [row for row, value in zip(at, values) if not value.strip()]
    if empty and len(empty) * 2 < len(values):
        told.append(f"«{name}» is empty in {len(empty)} of {len(values)} rows, first in row {', '.join(map(str, empty[:FEW]))}")
    ways, shapes = defaultdict(Counter), defaultdict(list)
    for value in values:
        if value.strip():
            ways[" ".join(value.casefold().split())][value] += 1
            shapes[_shape(value.strip())].append(value.strip())
    several = [list(one) for one in ways.values() if len(one) > 1]
    if several:
        told.append(f"«{name}» has the same thing written in several ways ({len(several)}): "
                    + "; ".join(" = ".join(f"«{way}»" for way in one[:FEW]) for one in several[:FEW]) + ALL_ONE)
    wholes = shapes.pop("", [])
    dated = {shape: found for shape, found in shapes.items() if "9" in shape}
    if len({re.sub("9+", "9", shape) for shape in dated}) > 1:
        told.append(f"«{name}» is written in several forms: " + ", ".join(f"{found[0]} ({len(found)} times)"
                                                                         for found in list(dated.values())[:FEW]))
    numbers = [value for value in wholes if re.fullmatch(r"[+-]?\d+", value)]
    count = len(numbers) + sum(len(found) for shape, found in shapes.items() if shape not in dated)
    words = [value for value in wholes if not re.fullmatch(r"[+-]?\d+", value)]
    if words and count > 9 * len(words):
        told.append(f"«{name}» holds numbers, but in {len(words)} rows something else: "
                    + ", ".join(f"«{value[:40]}»" for value in dict.fromkeys(words[:50]))[:200])
    return told


def of_rows(rows: List[Sequence[Any]]) -> List[str]:
    """What is odd in rows whose first full one holds the names of the columns."""
    full = [(at, ["" if value is None else str(value) for value in row]) for at, row in enumerate(rows, 1)
            if any(value not in (None, "") for value in row)]
    if len(full) < 4:
        return []
    names, body = full[0][1], full[1:]
    told = []
    first: Dict[tuple, int] = {}
    doubled = [(at, first[tuple(row)]) for at, row in body if first.setdefault(tuple(row), at) != at]
    told.append(f"{len(body)} rows below the names of the columns" + ("" if doubled else ", and none of them stands there twice"))
    if doubled:
        # Two sales of the same thing on one day are alike as well: only a number of its own tells them from a slip.
        numbered = next((name for column, name in enumerate(names)
                         if name and len({row[column] for row in first if column < len(row)}) == len(first)), "")
        told.append(f"{len(doubled)} rows stand there twice, exactly alike: "
                    + ", ".join(f"row {at} is row {before} again" for at, before in doubled[:FEW])
                    + (f". «{numbered}» gives every other row a number of its own, so they were written twice by mistake: such a row counts once" + ONLY_ONCE
                       if numbered else ALIKE))
    for column, name in enumerate(names):
        there = [(at, row[column]) for at, row in body if column < len(row)]
        told += _of_column(name or f"column {column + 1}", [value for _, value in there], [at for at, _ in there])
    return told


def form_of(path: Path) -> str:
    """How a table that is plain text has to be read, for the program that will read it; "" for other files."""
    if path.suffix.lower() not in (".csv", ".tsv") or path.stat().st_size > MOST_BYTES:
        return ""
    text = plain_text_runtime.decoded(path.read_bytes())[0]
    rows = [row for row in csv.reader(io.StringIO(text), delimiter=_between(text)) if any(row)]
    if len(rows) < 2:
        return ""
    told = f"It is UTF-8 text, the sign between the columns is {_between(text)!r}. The first row: {rows[0]!r}."
    commas = [name for at, name in enumerate(rows[0])
              if sum(bool(_COMMA.fullmatch(row[at].strip())) for row in rows[1:] if at < len(row)) * 2 > len(rows) - 1]
    if commas:
        told += f" The numbers in {', '.join(map(repr, commas))} have a comma before the decimals, which float() does not read."
    return told


def numbers_as_text(path: Path) -> str:
    """What is wrong with a made table whose numbers are only words, so that nobody can count with them."""
    if path.suffix.lower() not in (".xlsx", ".xlsm"):
        return ""
    try:
        sheets = _rows(path)
    except Exception:  # noqa: BLE001 - whether it can be opened is seen elsewhere
        return ""
    for name, rows in sheets.items():
        for column in range(max(map(len, rows), default=0)):
            values = [row[column] for row in rows[1:] if column < len(row) and row[column] not in (None, "")]
            words = [value for value in values if isinstance(value, str) and _SAID_NUMBER.fullmatch(value.strip())]
            if words and len(words) * 2 > len(values):
                return (f"In the sheet «{name}» the numbers of column {column + 1} are text, such as {words[0]!r}: nobody can count with them "
                        "there. Write numbers into the cells, and the unit and the places by cell.number_format.")
    return ""


def of_file(path: Path) -> str:
    """What is odd in a table, in words for the model; "" for other files and where nothing can be said."""
    try:
        sheets = _rows(path)
        told = {name: of_rows(rows) for name, rows in sheets.items()}
    except Exception:  # noqa: BLE001 - a broken file is met by the program that reads it
        return ""
    lines = [f"- {f'sheet «{name}»: ' if name else ''}{line}" for name, found in told.items() for line in found]
    return "\n".join(lines[:MOST_LINES])
