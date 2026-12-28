"""Dates that a made program takes as given, though nobody named them.

A model that is asked for the days until Easter writes the date it remembers into the program. The program then counts
rightly from a date that may be wrong, and everything it prints looks proven. The model is asked to say so; a small one
says instead that all is right. So the program is read here, and the person is told by the core which date to look up.
"""

import ast
import datetime
import re
from typing import List, Sequence, Set

_ISO = re.compile(r"(?<!\d)(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?!\d)")
_DAY_FIRST = re.compile(r"(?<!\d)(\d{1,2})[./-](\d{1,2})[./-](\d{4})(?!\d)")
_NUMBERS = re.compile(r"\d+")
_START_OF_EXCEL = datetime.date(1899, 12, 30)


def _date(year: object, month: object, day: object) -> Set[datetime.date]:
    try:
        return {datetime.date(int(year), int(month), int(day))}  # type: ignore[call-overload]
    except (TypeError, ValueError):
        return set()


def _dates_in(text: str) -> Set[datetime.date]:
    """Every date written in numbers; 03/04/2027 is read both ways."""
    found: Set[datetime.date] = set()
    for year, month, day in _ISO.findall(text):
        found |= _date(year, month, day)
    for one, other, year in _DAY_FIRST.findall(text):
        found |= _date(year, other, one) | _date(year, one, other)
    return found


def _set_in(program: str) -> Set[datetime.date]:
    """The dates that stand in a program as values: date(2027, 3, 28) or a text that is a date and nothing else."""
    try:
        tree = ast.parse(program)
    except (SyntaxError, ValueError):
        return set()
    found: Set[datetime.date] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, "attr", getattr(node.func, "id", "")) in ("date", "datetime"):
            parts = [part.value for part in node.args[:3] if isinstance(part, ast.Constant)]
            named = {part.arg: part.value.value for part in node.keywords if isinstance(part.value, ast.Constant)}
            parts += [named[name] for name in ("year", "month", "day")[len(node.args[:3]):] if name in named]
            found |= _date(*parts) if len(parts) == 3 else set()
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and len(node.value.strip()) <= 10:
            both = _dates_in(node.value)
            found |= both if len(both) == 1 else set()  # one that can be read in two ways says too little
    return found


def _ends_a_month(one: datetime.date) -> bool:
    return (one + datetime.timedelta(days=1)).day == 1


def dates(programs: Sequence[str], said: str, files: str, today: datetime.date) -> List[datetime.date]:
    """The dates in the programs that stand neither in the words of the person nor in the text of the files.

    «Until the 1st of May» names a date without its year, so a day that was said counts as named. The first day of a month,
    and its last one beside it, only say where a month or a year begins and ends."""
    named, numbers = _dates_in(said + "\n" + files), {int(one) for one in _NUMBERS.findall(said) if len(one) <= 2}
    there: Set[datetime.date] = set().union(*map(_set_in, programs)) if programs else set()
    return sorted(one for one in there if one not in named and one.day not in numbers and one.day != 1 and one not in (today, _START_OF_EXCEL)
                  and not (_ends_a_month(one) and any(other.day == 1 and other <= one for other in there)))


def written(one: datetime.date, language: str) -> str:
    return f"{one.day} {one:%B} {one.year}" if language == "en" else f"{one:%d.%m.%Y}"
