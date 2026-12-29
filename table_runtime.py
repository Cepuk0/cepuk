#!/usr/bin/env python3
"""Shows an Excel table as text: its formulas, what is odd about them, and the cells with their letters and numbers."""

from __future__ import annotations

import re
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Tuple

import table_count_runtime as counting

MOST_CELLS = 200_000
MOST_FILE = 15 * 1024 * 1024
_FAR = "NTP500000"  # from here every reference that is relative stays inside the sheet
_NUMBER_AS_TEXT = re.compile(r"\s*[-+]?\d+(?:[.,]\d+)?\s*")
_RANGE = re.compile(r"(?<![\w!'\]:])\$?([A-Z]{1,3})\$?(\d+):\$?([A-Z]{1,3})\$?(\d+)(?![\w(:])")


def formula_of(cell: Any) -> str:
    value = cell.value
    text = getattr(value, "text", None) if not isinstance(value, str) else value
    return text if isinstance(text, str) and text.startswith("=") and len(text) > 1 else ""


def _pattern(formula: str, place: str) -> str:
    """The formula as it would stand in one far cell: the same for all cells it was filled into."""
    from openpyxl.formula.translate import Translator

    try:
        return Translator(formula, origin=place).translate_formula(_FAR)
    except Exception:  # noqa: BLE001 - a formula openpyxl cannot take apart is its own pattern
        return formula


def _filled_on(formula: str, place: str, to: str) -> str:
    """The formula as it stands in the cell `to` when a person drags it there."""
    from openpyxl.formula.translate import Translator

    try:
        return Translator(formula, origin=place).translate_formula(to)
    except Exception:  # noqa: BLE001 - as above
        return formula


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _runs(cells: Dict[Tuple[int, int], Tuple[str, str]]) -> List[Dict[str, Any]]:
    """Formulas of one pattern standing one below another, and such columns side by side, as one block."""
    runs: List[Dict[str, Any]] = []
    for (column, row), (formula, pattern) in sorted(cells.items()):
        last = runs[-1] if runs else None
        if last and last["left"] == column and last["bottom"] == row - 1 and last["pattern"] == pattern:
            last["bottom"] = row
        else:
            runs.append({"left": column, "right": column, "top": row, "bottom": row, "formula": formula, "pattern": pattern})
    blocks: List[Dict[str, Any]] = []
    for run in runs:
        beside = next((block for block in blocks if block["right"] == run["left"] - 1 and all(
            block[key] == run[key] for key in ("top", "bottom", "pattern"))), None)
        if beside:
            beside["right"] = run["right"]
        else:
            blocks.append(run)
    return blocks


def _name(left: int, top: int, right: int, bottom: int) -> str:
    from openpyxl.utils import get_column_letter as letter

    first, last = f"{letter(left)}{top}", f"{letter(right)}{bottom}"
    return first if first == last else f"{first}:{last}"


ODD = {
    "differs": "{cell} holds {held}, but going by the cells above and below it would be {other}",
    "typed": "{cell} holds {held}, a number typed in by hand, but going by the cells above and below it would be {other}",
    "text": "{cell} is the text «{held}», not a number: sums leave it out",
    "error": "{cell} shows the error {held}",
    "leaves_out": "{cell} {held} leaves out {other}, which looks like one more value of the same kind",
}


def _odd(cells: Dict[Tuple[int, int], Tuple[str, str]], values: Dict[Tuple[int, int], Any],
         raw: Dict[Tuple[int, int], Any]) -> List[Dict[str, str]]:
    """What a careful reader would stop at. Facts of the sheet, not a judgement whether they are mistakes."""
    from openpyxl.utils import column_index_from_string as number

    found: List[Dict[str, str]] = []

    def stop(kind: str, column: int, row: int, held: Any, other: str = "") -> None:
        one = {"kind": kind, "cell": _name(column, row, column, row), "held": str(held), "other": other}
        if one not in found:
            found.append(one)

    for (column, row), value in sorted(raw.items()):
        above, below = cells.get((column, row - 1)), cells.get((column, row + 1))
        here = cells.get((column, row))
        if above and below and above[1] == below[1] and (here[1] != above[1] if here else _is_number(value)):
            stop("differs" if here else "typed", column, row, here[0] if here else value,
                 _filled_on(above[0], _name(column, row - 1, column, row - 1), _name(column, row, column, row)))
        elif isinstance(value, str) and not here and _NUMBER_AS_TEXT.fullmatch(value) and any(
                _is_number(raw.get((column, near))) for near in (row - 1, row + 1)):
            stop("text", column, row, value)
        shown = values.get((column, row))
        if here and str(shown or "").startswith("#"):
            stop("error", column, row, shown)
    for (column, row), (formula, _) in sorted(cells.items()):
        for left, top, right, bottom in _RANGE.findall(formula):
            if left != right:
                continue
            col, top, bottom = number(left), int(top), int(bottom)
            if bottom - top > MOST_CELLS:
                continue
            inside = {cells[(col, r)][1] if (col, r) in cells else "number" for r in range(top, bottom + 1)
                      if (col, r) in cells or _is_number(raw.get((col, r)))}
            for near in (top - 1, bottom + 1):
                kind = cells[(col, near)][1] if (col, near) in cells else "number" if _is_number(raw.get((col, near))) else None
                if kind in inside and (col, near) != (column, row):
                    stop("leaves_out", column, row, formula, _name(col, near, col, near))
    return found


def odd_in(raw: Dict[Tuple[int, int], Any], results: Dict[Tuple[int, int], Any], formulas: Dict[Tuple[int, int], str]) -> List[Dict[str, str]]:
    """The same for a sheet that has just been made."""
    return _odd({place: (formula, _pattern(formula, _name(*place, *place))) for place, formula in formulas.items()}, results, raw)


def read_table(path: Path) -> str:
    """The table as text: first the formulas and what is odd about them, then the cells with their letters and numbers."""
    from openpyxl import load_workbook
    from openpyxl.utils import get_column_letter as letter

    results = load_workbook(filename=path, read_only=True, data_only=True)
    try:
        sheets = {name: {(cell.column, cell.row): cell.value for row in results[name].iter_rows() for cell in row
                         if cell.value is not None} for name in results.sheetnames if hasattr(results[name], "iter_rows")}
    finally:
        results.close()
    formulas: Dict[str, Dict[Tuple[int, int], Tuple[str, str]]] = {}
    raws: Dict[str, Dict[Tuple[int, int], Any]] = {}
    looked = path.stat().st_size <= MOST_FILE
    if looked:
        book = load_workbook(filename=path)
        for sheet in book.worksheets:
            held = [cell for row in sheet.iter_rows() for cell in row if cell.value is not None]
            raws[sheet.title] = {(cell.column, cell.row): cell.value for cell in held}
            formulas[sheet.title] = {(cell.column, cell.row): (formula_of(cell), _pattern(formula_of(cell), cell.coordinate))
                                     for cell in held if formula_of(cell)}
        # A file no Excel has ever saved holds the formulas and no results: they are counted here.
        uncounted = {name: [place for place in cells if place not in sheets.get(name, {})] for name, cells in formulas.items()}
        here = counting.count(raws)[0] if any(uncounted.values()) else {}
        for name, places in uncounted.items():
            sheets.setdefault(name, {}).update((place, here[name][place]) for place in places if place in here[name])
    out = [] if looked else ["(The file is large: its formulas were not looked at, only the results.)"]
    for name, cells in formulas.items():
        if not cells:
            continue
        out.append(f"# Formulas of the sheet «{name}»")
        for block in _runs(cells):
            where = _name(block["left"], block["top"], block["right"], block["bottom"])
            out.append(f"{where}: {block['formula']}" + (" (filled on in the same way)" if ":" in where else ""))
        out += ["Odd: " + ODD[one["kind"]].format(**one) for one in _odd(cells, sheets.get(name, {}), raws[name])]
        if uncounted[name]:
            out.append("The file held no results of these formulas: they are counted here, Excel counts them when it opens the file.")
    if looked and not any(formulas.values()):
        out.append("(No cell of this file holds a formula, only values.)")
    if looked:
        with zipfile.ZipFile(path) as packed:
            charts = sum(bool(re.fullmatch(r"xl/charts/chart\d*\.xml", name)) for name in packed.namelist())
        out.append(f"(Charts in this file: {charts or 'none'}.)")
    for name, values in sheets.items():
        shown = {**{place: formula for place, (formula, _) in formulas.get(name, {}).items()}, **values}
        out.append(f"## {name}")
        if not shown:
            continue
        columns = range(min(column for column, _ in shown), max(column for column, _ in shown) + 1)
        out.append("\t".join(["", *(letter(column) for column in columns)]))
        for row in sorted({row for _, row in shown}):
            out.append("\t".join([str(row), *(counting.shown(shown.get((column, row))) for column in columns)]).rstrip())
    return "\n".join(out)
