#!/usr/bin/env python3
"""Looks over the formulas of a table that a program has written, and puts their results beside them.

A program only writes a formula down, it never sees what becomes of it: Excel calls a file damaged whose formulas are
written as the person would type them in German or Russian, and a phone that cannot count shows empty cells."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, List

import table_count_runtime as counting
import table_make_runtime as making

TABLES = (".xlsx", ".xlsm")
MOST_BYTES = 5 * 2 ** 20
FEW = 3  # examples of one kind


def _not_so_in_a_file(formula: str) -> str:
    """Why Excel would not take this formula out of a file, or nothing."""
    from openpyxl.formula import Tokenizer
    from openpyxl.utils import FORMULAE

    bare = re.sub(r"\{[^{}]*\}", "", re.sub(r"'(?:[^']|'')*'!", "", re.sub(r'"(?:[^"]|"")*"', '""', formula)))
    if ";" in bare:
        return "has ; between the values"
    try:
        tokens = Tokenizer(formula).items
    except Exception:  # noqa: BLE001 - whatever the tokenizer stumbles over is not a formula
        return "is not a formula"
    if bare.count("(") != bare.count(")"):
        return "has a bracket too many or too few"
    for token in tokens:
        name = token.value[:-1].upper()
        if (token.type == "FUNC" and token.subtype == "OPEN" and not name.startswith("_XL")
                and name not in FORMULAE and name not in making.KNOWN_AS_WELL):
            return f"has the unknown function {name}"
    return ""


def _book(path: Path) -> Any:
    from openpyxl import load_workbook

    if path.suffix.lower() not in TABLES or path.stat().st_size > MOST_BYTES:
        return None
    try:
        return load_workbook(path)
    except Exception:  # noqa: BLE001 - whether it can be opened is seen elsewhere
        return None


def faults(path: Path) -> str:
    """What is wrong with the formulas of a made table, for the model that wrote the program."""
    book = _book(path)
    if book is None:
        return ""
    held = making._held(book)
    wrong: List[str] = []
    for name, cells in held.items():
        for place, value in cells.items():
            why = _not_so_in_a_file(value) if making.is_formula(value) and value != "=?" else ""
            if why:
                wrong.append(f"{name}!{making._place(*place)} {value[:120]} {why}")
    if wrong:
        return (f"Excel does not take these formulas and calls the file «{path.name}» damaged: " + "; ".join(wrong[:FEW])
                + ". In the file every formula is written in English with commas and a decimal point, whatever language the person "
                'speaks, =IF(A2>0.5,"x","y"): Excel shows it in the language of the person by itself. A function younger than 2007 '
                "needs _xlfn. before its name, =_xlfn.STDEV.S(A2:A9).")
    results, circles = counting.count(held)
    bad = [f"{name}!{making._place(*place)} {held[name][place][:120]} gives {result}" for name, cells in results.items()
           for place, result in cells.items() if isinstance(result, counting.CellError)]
    bad += [f"{name}!{making._place(*place)} {held[name][place][:120]} needs its own result" for name, places in circles.items() for place in places]
    return (f"In «{path.name}» the person would see an error in place of a result: " + "; ".join(bad[:FEW])
            + ". Correct the formula, or let it show nothing while a value is missing.") if bad else ""


_IN_ALL = re.compile(r"\W*(?:общий |общая )?(?:итого|итог|всего|сумма)\W*|\W*(?:in)?sgesamt\W*|\W*(?:gesamt)?summe\W*|\W*gesamt\W*|\W*(?:grand |sub)?total\W*|\W*sum\W*", re.I)


def total_off(path: Path) -> str:
    """A row that sums up the rows above it and does not come out as their sum: mostly it stands on the last of them."""
    book = _book(path)
    if book is None:
        return ""
    held = making._held(book)
    results, _ = counting.count(held)
    for name, cells in held.items():
        values = {**cells, **results.get(name, {})}
        for (first, row), label in sorted(cells.items()):
            if not isinstance(label, str) or not _IN_ALL.fullmatch(label):
                continue
            for column in sorted(at for at, line in values if line == row and at > first):
                own, above, line = values[column, row], [], row - 1
                while _is_number(values.get((column, line))) and not _IN_ALL.fullmatch(str(values.get((first, line), ""))):
                    above.append(values[column, line])
                    line -= 1
                # An average or the largest value lies between them, and subtotals further up are a matter of their own.
                if not _is_number(own) or not above or _is_number(values.get((column, line))) or min(above) <= own <= max(above):
                    continue
                # A year as the head of a column is a number too.
                if all(abs(own - sum(those)) > max(0.006 * len(above), 1e-6 * abs(own)) for those in (above, above[:-1])):
                    return (f"In «{path.name}» the row {row} «{label.strip()[:40]}» says {own:.10g} in {making._place(column, row)}, but the {len(above)} "
                            f"numbers above it add up to {sum(above):.10g}. Mostly that row was written over the last row of the values: then it belongs one row lower.")
    return ""


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _one_higher(sheet: Any, place: str, row: Any) -> str:
    """How a chart gets the head of its column for a name, where it took the first value for it."""
    from openpyxl.utils.cell import coordinate_from_string, column_index_from_string

    letter, line = coordinate_from_string(place)
    last = re.search(r"(\d+)$", row.val.numRef.f if row.val is not None and row.val.numRef is not None else "")
    column, head = column_index_from_string(letter), sheet[f"{letter}{line - 1}"].value if line > 1 else None
    if not isinstance(head, str) or not head.strip():
        return "Take titles_from_data=True out of add_data."
    return (f"The Reference for add_data has to begin one row higher, in the row {line - 1} with the head «{head[:60]}»: Reference(ws, min_col={column}, min_row={line - 1}"
            + (f", max_row={last[1]}" if last else "") + "). The Reference for set_categories stays as it is.")


def hidden(path: Path) -> str:
    """What a person would not see in a made table, because a chart lies on it or has no axes, for the model that wrote the program."""
    from openpyxl.utils import get_column_letter

    book, found, lost, bare = _book(path), [], [], ""
    for sheet in book.worksheets if book is not None else []:
        for chart in sheet._charts:  # an axis that says nothing about it is hidden by newer Excel as well
            told = getattr(chart, "dLbls", None) or any(row.dLbls for row in chart.series)
            gone = [name for name in ("x_axis", "y_axis") if (axis := getattr(chart, name, None)) is not None and axis.delete is not False
                    and not (name == "y_axis" and told)]
            bare = bare or (f"In «{path.name}» a chart is shown without " + ("the names below it" if gone == ["x_axis"] else "the numbers at its side" if gone == ["y_axis"]
                            else "the names below it and the numbers at its side") + ": " + " and ".join(f"chart.{name}.delete = False" for name in gone) + " brings them back.") if gone else bare
        for row in (row for chart in sheet._charts for row in chart.series if row.tx is not None and row.tx.strRef is not None):
            where, _, place = row.tx.strRef.f.replace("$", "").rpartition("!")
            named = where.strip("'").replace("''", "'")
            value = book[named][place].value if named in book.sheetnames and re.fullmatch(r"[A-Z]+[0-9]+", place) else None
            if isinstance(value, (int, float)):
                lost.append((value, place, _one_higher(book[named], place, row)))
        filled = [(cell.row, cell.column) for row in sheet.iter_rows() for cell in row if cell.value is not None]
        for chart in sheet._charts:
            start, ext = chart.anchor._from, getattr(chart.anchor, "ext", None)
            wide, high = (ext.cx / 9525, ext.cy / 9525) if ext else (0, 0)  # picture points
            last = start.col + 1
            while wide > (own := (sheet.column_dimensions[get_column_letter(last)].width or 8.43) * 7 + 5):
                wide, last = wide - own, last + 1
            under = {column for row, column in filled if start.row < row <= start.row + 1 + high // 20 and start.col < column <= last}
            if under:
                found.append(f"{sheet.title}!{get_column_letter(start.col + 1)}{start.row + 1} covers the columns {', '.join(map(get_column_letter, sorted(under)[:6]))}: "
                             f"put it at {get_column_letter(max(column for _, column in filled) + 2)}2")
    said = [f"In «{path.name}» a chart lies on values, so nobody can read them. The one at " + "; the one at ".join(found[:FEW]) + "."] if found else []
    return " ".join(said + [bare] * bool(bare) + [f"In «{path.name}» a chart takes the value {value} in {place} for the name of its row, so that value is missing in the chart. {how}"
                            for value, place, how in lost[:1]])


def with_results(path: Path) -> None:
    """Puts the results of the formulas into the file, for everything that shows a table and cannot count."""
    book = _book(path)
    if book is None:
        return
    held = making._held(book)
    if any(making.is_formula(value) for cells in held.values() for value in cells.values()):
        making._with_results(path, book, counting.count(held)[0])
