#!/usr/bin/env python3
"""Counts the formulas of an Excel table without Excel, so that Cepuk can tell the results and a phone can show them.

Only what is counted exactly as Excel counts it is counted at all: a cell with a function that is not known
here has no result, and nobody guesses one. Excel itself counts everything anew when it opens the file."""

from __future__ import annotations

import math
import re
import statistics
from datetime import date, datetime, time, timedelta
from decimal import ROUND_CEILING, ROUND_DOWN, ROUND_FLOOR, ROUND_HALF_UP, ROUND_UP, Decimal
from typing import Any, Callable, Dict, List, Optional, Tuple

Place = Tuple[int, int]  # (column, row)
MOST_FORMULAS = 20_000
_STEPS_DOWN = 60  # how far one formula may lead to the next before the count gives up on it


class CellError(Exception):
    """An error value of Excel, such as #DIV/0!; it goes on through every formula that uses the cell."""


class NotCounted(Exception):
    """This count cannot say the result; Excel can."""


WHOLE = "a whole range where one value is needed"
# Inside these Excel goes through a range value by value.
_TAKES_BLOCKS = re.compile(r"\b(?:SUMPRODUCT|FILTER|LOOKUP|XLOOKUP|INDEX|AGGREGATE|SORT|SORTBY|UNIQUE|LET|MMULT|TRANSPOSE)\s*\(", re.I)


class Circle(NotCounted):
    """The formula needs its own result."""


def _number(value: Any) -> float:
    if value is None or value == "":
        if value == "":
            raise CellError("#VALUE!")
        return 0
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, (datetime, date, time, timedelta)):
        from openpyxl.utils.datetime import to_excel

        return to_excel(value)
    if re.search(r"\d", str(value)):
        raise NotCounted("whether such a text counts as a number depends on the country set in Excel")
    raise CellError("#VALUE!")


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, float):
        if value != int(value):
            raise NotCounted("the decimal sign depends on the country set in Excel")
        value = int(value)
    if isinstance(value, (int, str)):
        return str(value)
    raise NotCounted("a date as text")


def _truth(value: Any) -> bool:
    if isinstance(value, str):
        raise CellError("#VALUE!")
    return bool(_number(value))


def _flat(args: List[Any]) -> List[Any]:
    out: List[Any] = []
    for arg in args:
        out += arg if isinstance(arg, list) else [arg]
    return out


def _numbers(args: List[Any]) -> List[float]:
    """What SUM and its like take: numbers; texts, truth values and empty cells of a range are passed over."""
    out: List[float] = []
    for arg in args:
        if isinstance(arg, list):
            out += [_number(v) for v in arg if v is not None and not isinstance(v, (bool, str))]
        else:
            out.append(_number(arg))
    return out


def _some(count: Callable[[List[float]], float], least: int = 1) -> Callable[..., float]:
    def run(*args: Any) -> float:
        numbers = _numbers(list(args))
        if len(numbers) < least:
            raise CellError("#DIV/0!")
        return count(numbers)
    return run


def _rounded(way: str) -> Callable[..., float]:
    def run(number: Any, places: Any = 0) -> float:
        # Through the shortest decimal of the number: 1.005 is rounded as it is written, like in Excel.
        step = Decimal(1).scaleb(-int(_number(places)))
        result = (Decimal(repr(_number(number))) / step).quantize(Decimal(1), rounding=way) * step
        return int(result) if result == int(result) else float(result)
    return run


def _meets(criterion: Any) -> Callable[[Any], bool]:
    """The condition of COUNTIF and SUMIF: a value, or a sign and a number such as ">0.02"."""
    sign, rest = re.match(r"(<=|>=|<>|<|>|=)?(.*)", _text(criterion) if not isinstance(criterion, float) else repr(criterion),
                          re.S).groups()
    if re.search(r"[*?~]", rest):
        raise NotCounted("a pattern in a condition")
    if not re.fullmatch(r"\s*[-+]?\d+(?:\.\d+)?\s*", rest):
        if sign not in (None, "=", "<>") or re.search(r"\d,\d", rest):
            raise NotCounted("a condition over texts")
        return lambda v: (_text(v).casefold() == rest.casefold()) != (sign == "<>") if isinstance(v, str) or v is None else sign == "<>"
    limit = float(rest)
    compare = {"<": lambda v: v < limit, ">": lambda v: v > limit, "<=": lambda v: v <= limit, ">=": lambda v: v >= limit}.get(
        sign or "", lambda v: v == limit)
    if sign == "<>":
        return lambda v: not (_plain(v) and v == limit)
    return lambda v: _plain(v) and compare(v)


def _plain(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _where(area: Any, criterion: Any, values: Any = None) -> List[Any]:
    meets = _meets(criterion)
    area = area if isinstance(area, list) else [area]
    values = area if values is None else values if isinstance(values, list) else [values]
    if len(area) != len(values):
        raise NotCounted("ranges of different size")
    return [value for tested, value in zip(area, values) if meets(tested)]


def _power(base: Any, exponent: Any) -> float:
    base, exponent = _number(base), _number(exponent)
    if base == 0 and exponent <= 0:
        raise CellError("#NUM!" if exponent == 0 else "#DIV/0!")
    result = base ** exponent
    if isinstance(result, complex):
        raise CellError("#NUM!")
    return result


def _divided(one: Any, other: Any) -> float:
    one, other = _number(one), _number(other)
    if other == 0:
        raise CellError("#DIV/0!")
    return one / other


def _remainder(one: Any, other: Any) -> float:
    one, other = _number(one), _number(other)
    if other == 0:
        raise CellError("#DIV/0!")
    return one - other * math.floor(one / other)


def _angle(x: Any, y: Any) -> float:  # Excel takes x first
    x, y = _number(x), _number(y)
    if x == y == 0:
        raise CellError("#DIV/0!")
    return math.atan2(y, x)


def _nth(largest: bool) -> Callable[..., float]:
    def run(area: Any, place: Any) -> float:
        numbers, place = sorted(_numbers([area]), reverse=largest), int(_number(place))
        if not 1 <= place <= len(numbers):
            raise CellError("#NUM!")
        return numbers[place - 1]
    return run


def _products(*areas: Any) -> float:
    lists = [area if isinstance(area, list) else [area] for area in areas]
    if len({len(one) for one in lists}) != 1:
        raise CellError("#VALUE!")
    return math.fsum(math.prod(_number(v) if _plain(v) else 0 for v in row) for row in zip(*lists))


def _one(count: Callable[[float], float]) -> Callable[[Any], float]:
    return lambda value: count(_number(value))


FUNCTIONS: Dict[str, Callable[..., Any]] = {
    "SUM": lambda *a: math.fsum(_numbers(list(a))), "AVERAGE": _some(lambda n: math.fsum(n) / len(n)),
    "MIN": lambda *a: min(_numbers(list(a)), default=0), "MAX": lambda *a: max(_numbers(list(a)), default=0),
    "COUNT": lambda *a: len([v for v in _flat(list(a)) if not isinstance(v, (bool, str)) and v is not None]),
    "COUNTA": lambda *a: len([v for v in _flat(list(a)) if v is not None]),
    "MEDIAN": _some(statistics.median), "STDEV": _some(statistics.stdev, 2), "STDEVP": _some(statistics.pstdev),
    "VAR": _some(statistics.variance, 2), "VARP": _some(statistics.pvariance),
    "SUMSQ": lambda *a: math.fsum(n * n for n in _numbers(list(a))), "PRODUCT": lambda *a: math.prod(_numbers(list(a))),
    "SUMPRODUCT": _products, "LARGE": _nth(True), "SMALL": _nth(False),
    "COUNTIF": lambda area, wanted: len(_where(area, wanted)),
    "SUMIF": lambda area, wanted, values=None: math.fsum(_numbers([_where(area, wanted, values)])),
    "AVERAGEIF": lambda area, wanted, values=None: FUNCTIONS["AVERAGE"](_where(area, wanted, values)),
    "ABS": _one(abs), "ROUND": _rounded(ROUND_HALF_UP), "ROUNDUP": _rounded(ROUND_UP), "ROUNDDOWN": _rounded(ROUND_DOWN),
    "TRUNC": _rounded(ROUND_DOWN), "INT": _one(math.floor), "SIGN": _one(lambda n: (n > 0) - (n < 0)),
    "SQRT": _one(math.sqrt), "EXP": _one(math.exp), "LN": _one(math.log), "LOG10": _one(math.log10),
    "LOG": lambda n, base=10: math.log(_number(n)) / math.log(_number(base)) if base != 10 else math.log10(_number(n)),
    "POWER": _power, "MOD": _remainder, "PI": lambda: math.pi, "RADIANS": _one(math.radians), "DEGREES": _one(math.degrees),
    "SIN": _one(math.sin), "COS": _one(math.cos), "TAN": _one(math.tan), "ASIN": _one(math.asin), "ACOS": _one(math.acos),
    "ATAN": _one(math.atan), "ATAN2": _angle,
    "AND": lambda *a: all(_truth(v) for v in _flat(list(a)) if v is not None and not isinstance(v, str)),
    "OR": lambda *a: any(_truth(v) for v in _flat(list(a)) if v is not None and not isinstance(v, str)),
    "NOT": lambda v: not _truth(v), "CONCATENATE": lambda *a: "".join(_text(v) for v in a),
    "LEN": lambda v: len(_text(v)), "ISBLANK": lambda v: v is None, "ISNUMBER": _plain, "TRUE": lambda: True, "FALSE": lambda: False,
}
_LAZY = ("IF", "IFERROR", "ISERROR")


def _compared(sign: str, one: Any, other: Any) -> bool:
    def rank(value: Any, beside: Any) -> Tuple[int, Any]:
        if value is None:
            value = "" if isinstance(beside, str) else False if isinstance(beside, bool) else 0
        if isinstance(value, bool):
            return 2, value
        # Excel compares fifteen digits, so 0.1+0.2 is 0.3 there.
        return (1, value.casefold()) if isinstance(value, str) else (0, float(f"{_number(value):.15g}"))

    left, right = rank(one, other), rank(other, one)
    return {"=": left == right, "<>": left != right, "<": left < right, ">": left > right,
            "<=": left <= right, ">=": left >= right}[sign]


_BINDS = {"=": 1, "<>": 1, "<": 1, ">": 1, "<=": 1, ">=": 1, "&": 2, "+": 3, "-": 3, "*": 4, "/": 4, "^": 5}


def _tree(tokens: List[Any]) -> Any:
    """The formula taken apart into nested tuples, by the order in which Excel counts."""
    place = 0

    def peek() -> Any:
        return tokens[place] if place < len(tokens) else None

    def take() -> Any:
        nonlocal place
        place += 1
        if place > len(tokens):
            raise NotCounted("the formula ends too early")
        return tokens[place - 1]

    def operand() -> Any:
        token = take()
        if token.type == "OPERATOR-PREFIX":
            return ("sign", token.value, operand())
        if token.type == "PAREN" and token.subtype == "OPEN":
            node = level(1)
            take()
        elif token.type == "FUNC" and token.subtype == "OPEN":
            name, args = token.value[:-1].upper().removeprefix("_XLFN."), []
            while peek() is not None and peek().subtype != "CLOSE":
                args.append(None if peek().type == "SEP" else level(1))
                if peek() is not None and peek().type == "SEP":
                    take()
                    if peek() is not None and peek().subtype == "CLOSE":
                        args.append(None)
            take()
            node = ("call", name, args)
        elif token.type == "OPERAND":
            node = (token.subtype, token.value)
        else:
            raise NotCounted("a formula of a kind not known here")
        while peek() is not None and peek().type == "OPERATOR-POSTFIX":
            take()
            node = ("percent", node)
        return node

    def level(least: int) -> Any:
        node = operand()
        while peek() is not None and peek().type == "OPERATOR-INFIX" and _BINDS.get(peek().value, 0) >= least:
            sign = take().value
            node = ("two", sign, node, level(_BINDS[sign] + 1))
        return node

    node = level(1)
    if peek() is not None:
        raise NotCounted("a formula of a kind not known here")
    return node


def count(sheets: Dict[str, Dict[Place, Any]], blocks: Optional[List[Tuple[str, Place]]] = None,
          ) -> Tuple[Dict[str, Dict[Place, Any]], Dict[str, List[Place]]]:
    """The results of all formulas that can be counted here, by sheet and cell (an error value is a `CellError`),
    and the cells whose formula needs its own result. `blocks` takes in the cells whose formula puts a whole range where
    Excel wants one value."""
    from openpyxl.formula import Tokenizer
    from openpyxl.utils import range_boundaries

    by_name = {name.casefold(): name for name in sheets}
    done: Dict[Tuple[str, Place], Any] = {}
    at_work: List[Tuple[str, Place]] = []
    circles: Dict[str, List[Place]] = {}

    def cell(sheet: str, place: Place) -> Any:
        value = sheets[sheet].get(place)
        if not (isinstance(value, str) and value.startswith("=") and len(value) > 1):
            return CellError(value) if isinstance(value, str) and value in _ERRORS else value
        key = (sheet, place)
        if key in done:
            return done[key]
        if key in at_work:
            raise Circle("circle")
        if len(at_work) > _STEPS_DOWN:
            raise NotCounted("too deep")
        at_work.append(key)
        try:
            result = single(value_of(_tree([t for t in Tokenizer(value).items if t.type != "WHITE-SPACE"]), sheet))
            done[key] = 0 if result is None else result
        except CellError as error:
            done[key] = error
        except (ValueError, OverflowError):  # the root of a negative number and the like
            done[key] = CellError("#NUM!")
        finally:
            at_work.pop()
        return done[key]

    def single(value: Any) -> Any:
        if isinstance(value, list):
            if len(value) != 1:
                raise NotCounted(WHOLE)
            value = value[0]
        if isinstance(value, CellError):
            raise value
        return value

    def area(name: str, sheet: str) -> List[Any]:
        before, _, name = name.rpartition("!")
        if before:
            sheet = by_name.get(before.strip("'").replace("''", "'").casefold(), "")
        if not sheet or not re.fullmatch(r"\$?[A-Za-z]{0,3}\$?\d*(:\$?[A-Za-z]{0,3}\$?\d*)?", name):
            raise NotCounted("a name or a cell of another file")
        left, top, right, bottom = range_boundaries(name.replace("$", ""))
        held = sheets[sheet]
        left, top = left or 1, top or 1
        right, bottom = right or max((c for c, _ in held), default=1), bottom or max((r for _, r in held), default=1)
        if (right - left + 1) * (bottom - top + 1) > 200_000:
            raise NotCounted("a very large range")
        return [cell(sheet, (column, row)) for row in range(top, bottom + 1) for column in range(left, right + 1)]

    def value_of(node: Any, sheet: str) -> Any:
        kind = node[0]
        if kind == "NUMBER":
            return float(node[1]) if re.search(r"[.eE]", node[1]) else int(node[1])
        if kind == "TEXT":
            return node[1][1:-1].replace('""', '"')
        if kind == "LOGICAL":
            return node[1].upper() == "TRUE"
        if kind == "ERROR":
            raise CellError(node[1])
        if kind == "RANGE":
            return area(node[1], sheet)
        if kind == "sign":
            value = _number(single(value_of(node[2], sheet)))
            return -value if node[1] == "-" else value
        if kind == "percent":
            return _number(single(value_of(node[1], sheet))) / 100
        if kind == "two":
            _, sign, one, other = node
            one, other = single(value_of(one, sheet)), single(value_of(other, sheet))
            if sign == "&":
                return _text(one) + _text(other)
            if _BINDS[sign] == 1:
                return _compared(sign, one, other)
            if sign in "/^":
                return (_divided if sign == "/" else _power)(one, other)
            one, other = _number(one), _number(other)
            return one * other if sign == "*" else _sum(one, other if sign == "+" else -other)
        return call(node[1], node[2], sheet)

    def call(name: str, args: List[Any], sheet: str) -> Any:
        if name in _LAZY:
            def of(number: int, otherwise: Any) -> Any:
                if len(args) <= number:
                    return otherwise
                return 0 if args[number] is None else single(value_of(args[number], sheet))

            if name == "IF":
                return of(1, True) if _truth(of(0, None)) else of(2, False)
            try:
                value = of(0, None)
                return False if name == "ISERROR" else value
            except (CellError, ValueError, OverflowError):
                return True if name == "ISERROR" else of(1, "")
        if name not in FUNCTIONS:
            raise NotCounted(name)
        values = []
        for arg in args:
            value = None if arg is None else value_of(arg, sheet)
            if isinstance(value, list):
                if len(value) == 1 and name in _OF_ONE:
                    value = value[0]
                for one in value if isinstance(value, list) else [value]:
                    if isinstance(one, CellError):
                        raise one
            values.append(value)
        if name in _OF_ONE and any(isinstance(value, list) for value in values):
            raise NotCounted(WHOLE)
        try:
            return FUNCTIONS[name](*values)
        except TypeError as error:
            raise NotCounted("wrong number of arguments") from error

    results: Dict[str, Dict[Place, Any]] = {name: {} for name in sheets}
    formulas = [(name, place) for name, held in sheets.items() for place, value in held.items()
                if isinstance(value, str) and value.startswith("=") and len(value) > 1]
    if len(formulas) > MOST_FORMULAS:
        return results, circles
    for name, place in sorted(formulas, key=lambda one: (one[0], one[1][1], one[1][0])):
        try:
            results[name][place] = cell(name, place)
        except Circle:
            circles.setdefault(name, []).append(place)
        except (NotCounted, RecursionError) as error:
            if blocks is not None and str(error) == WHOLE and not _TAKES_BLOCKS.search(sheets[name][place]):
                blocks.append((name, place))
        except Exception:  # noqa: BLE001 - a formula the tokenizer cannot read: Excel will say what it is
            continue
    return results, circles


def _sum(one: float, other: float) -> float:
    """Like Excel: a difference that is only the dust of the binary numbers is nothing."""
    result = one + other
    return 0 if result and abs(result) < 2 ** -49 * max(abs(one), abs(other)) else result


_ERRORS = ("#DIV/0!", "#N/A", "#NAME?", "#NULL!", "#NUM!", "#REF!", "#VALUE!")
_OF_ONE = frozenset(FUNCTIONS) - {
    "SUM", "AVERAGE", "MIN", "MAX", "COUNT", "COUNTA", "MEDIAN", "STDEV", "STDEVP", "VAR", "VARP", "SUMSQ", "PRODUCT",
    "SUMPRODUCT", "LARGE", "SMALL", "COUNTIF", "SUMIF", "AVERAGEIF", "AND", "OR"}


def shown(value: Any) -> str:
    """A result as a person reads it: without the dust of the binary numbers behind the tenth digit."""
    if value is None:
        return ""
    if isinstance(value, CellError):
        return str(value)
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, float):
        value = float(f"{value:.10g}")
        return str(int(value)) if value == int(value) and abs(value) < 1e15 else repr(value)
    if isinstance(value, datetime) and value.time() == time(0):
        value = value.date()
    return re.sub(r"[\t\r\n]+", " ", str(value))


def cached(value: Any) -> Optional[Tuple[str, str]]:
    """(kind, text) of a result as the file keeps it beside the formula; None when it cannot be kept."""
    from xml.sax.saxutils import escape

    if isinstance(value, CellError):
        return "e", escape(str(value))
    if isinstance(value, bool):
        return "b", str(int(value))
    if isinstance(value, (int, float)):
        return "n", repr(value)
    return ("str", escape(value)) if isinstance(value, str) else None
