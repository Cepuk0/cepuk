#!/usr/bin/env python3
"""Makes Excel tables with formulas and a chart: a new one, or a copy of a file of the person with something added.

The model says what is wanted; the counting is done by the formulas themselves, never by the model. A file that
is there already is only read: what is made is always a new file."""

from __future__ import annotations

import csv
import io
import re
import zipfile
from copy import copy
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

import plain_text_runtime
import table_count_runtime as counting
from table_runtime import MOST_CELLS, formula_of, odd_in

CHARTS = ("line", "column", "bar", "scatter", "pie")
NOT_A_TABLE = "Only a table in the format .xlsx or .csv can be continued"
_NUMBER = re.compile(r"\s*([-+]?(?:0|[1-9]\d*)(?:[.,]\d+)?)\s*")
_DATE = re.compile(r"\s*(?:(\d{4})-(\d\d)-(\d\d)|(\d{1,2})\.(\d{1,2})\.(\d{4}))\s*")
_SHOWN_ROWS, _SHOWN_COLUMNS = 12, 8

# Excel keeps the English names in every file, whatever language it speaks to the person.
_ENGLISH = dict(pair.split("=") for pair in (
    "SUMME=SUM MITTELWERT=AVERAGE WENN=IF WENNFEHLER=IFERROR RUNDEN=ROUND AUFRUNDEN=ROUNDUP ABRUNDEN=ROUNDDOWN "
    "WURZEL=SQRT POTENZ=POWER ANZAHL=COUNT ANZAHL2=COUNTA ZÄHLENWENN=COUNTIF SUMMEWENN=SUMIF MITTELWERTWENN=AVERAGEIF "
    "STABW=STDEV STABW.S=STDEV STABW.N=STDEVP VARIANZ=VAR VAR.S=VAR VAR.P=VARP STDEV.S=STDEV STDEV.P=STDEVP "
    "UND=AND ODER=OR NICHT=NOT REST=MOD GANZZAHL=INT KÜRZEN=TRUNC VERKETTEN=CONCATENATE CONCAT=CONCATENATE "
    "BOGENMASS=RADIANS GRAD=DEGREES SUMMENPRODUKT=SUMPRODUCT QUADRATESUMME=SUMSQ ARCTAN=ATAN ARCTAN2=ATAN2 "
    "СУММ=SUM СРЗНАЧ=AVERAGE ЕСЛИ=IF ЕСЛИОШИБКА=IFERROR ОКРУГЛ=ROUND ОКРУГЛВВЕРХ=ROUNDUP ОКРУГЛВНИЗ=ROUNDDOWN "
    "КОРЕНЬ=SQRT СТЕПЕНЬ=POWER СЧЁТ=COUNT СЧЕТ=COUNT СЧЁТЗ=COUNTA СЧЕТЗ=COUNTA СЧЁТЕСЛИ=COUNTIF СЧЕТЕСЛИ=COUNTIF "
    "СУММЕСЛИ=SUMIF СРЗНАЧЕСЛИ=AVERAGEIF МИН=MIN МАКС=MAX МЕДИАНА=MEDIAN СТАНДОТКЛОН=STDEV СТАНДОТКЛОН.В=STDEV "
    "СТАНДОТКЛОН.Г=STDEVP СТАНДОТКЛОНП=STDEVP И=AND ИЛИ=OR НЕ=NOT ОСТАТ=MOD ЦЕЛОЕ=INT СЦЕПИТЬ=CONCATENATE "
    "РАДИАНЫ=RADIANS ГРАДУСЫ=DEGREES СУММПРОИЗВ=SUMPRODUCT СУММКВ=SUMSQ ПИ=PI").split())
KNOWN_AS_WELL = {"IFERROR", "AVERAGEIF", "AVERAGEIFS", "SUMIFS", "COUNTIFS"}


def is_formula(value: Any) -> bool:
    return isinstance(value, str) and value.startswith("=") and len(value) > 1


def checked_formula(formula: str) -> str:
    """The formula as Excel keeps it in the file; ValueError says to the model what cannot stand there."""
    from openpyxl.formula import Tokenizer
    from openpyxl.utils import FORMULAE

    pieces = re.split(r'("(?:[^"]|"")*")', formula)
    bare = "".join(pieces[::2])
    if "[" in bare or "|" in bare or "://" in bare:
        raise ValueError(f"A formula may only use cells of this file: {formula}")
    for number in range(0, len(pieces), 2):
        piece = pieces[number]
        if ";" in bare:  # written the German or Russian way: a comma is the decimal sign
            piece = re.sub(r"(?<=\d),(?=\d)", ".", piece).replace(";", ",")
        pieces[number] = re.sub(r"[^\W\d_][\w.]*(?=\()", lambda m: _ENGLISH.get(m[0].upper(), m[0].upper()), piece)
    formula = "".join(pieces)
    try:
        tokens = Tokenizer(formula).items
    except Exception as error:  # noqa: BLE001 - whatever the tokenizer stumbles over is not a formula
        raise ValueError(f"Not a formula: {formula}") from error
    if re.search(r"[-+*/^&=<>,(]\s*$", formula):
        raise ValueError(f"The formula stops in the middle: {formula}")
    if bare.count("(") != bare.count(")"):
        raise ValueError(f"The brackets of the formula do not match: {formula}")
    for token in tokens:
        name = token.value[:-1].upper().removeprefix("_XLFN.")
        if token.type == "FUNC" and token.subtype == "OPEN" and name not in FORMULAE and name not in KNOWN_AS_WELL:
            raise ValueError(f"Excel knows no function {name}; use the English names: AVERAGE, SUM, ROUND, IF")
        if token.type == "OPERAND" and token.subtype == "RANGE" and not re.fullmatch(
                r"(?:(?:'[^']+'|[^\W\d][\w.]*)!)?\$?[A-Za-z]{0,3}\$?\d*(?::\$?[A-Za-z]{0,3}\$?\d*)?", token.value):
            raise ValueError(f"Not a cell or a range of cells: {token.value}, in {formula}")
    return formula


def _value(value: Any, may_be_name: bool = False) -> Any:
    """What a person meant by it: "5,2" is a number and "27.12.2026" a day, but "1.1" in front may be a name."""
    if not isinstance(value, str):
        return value
    number, day = None if may_be_name else _NUMBER.fullmatch(value), _DATE.fullmatch(value)
    if number:
        plain = number[1].replace(",", ".")
        return float(plain) if "." in plain else int(plain)
    if day:
        parts = [int(part) for part in (day.group(1, 2, 3) if day[1] else day.group(6, 5, 4))]
        try:
            return date(*parts)
        except ValueError:
            return value
    return value


def _area(sheet: Any, place: Any) -> Tuple[int, int, int, int]:
    from openpyxl.utils import range_boundaries

    text = str(place).rpartition("!")[2].replace("$", "").strip().upper()
    try:
        left, top, right, bottom = range_boundaries(text)
    except Exception as error:  # noqa: BLE001
        raise ValueError(f"Not a cell or a range of cells: {place}") from error
    if None in (left, right):
        raise ValueError(f"Name the rows and the columns of the range: {place}")
    top, bottom = top or 1, bottom or sheet.max_row
    if (right - left + 1) * (bottom - top + 1) > MOST_CELLS:
        raise ValueError(f"The range is too large: {place}")
    return left, top, right, bottom


def _fill(sheet: Any, place: Any, value: Any, may_be_name: bool = False) -> None:
    from openpyxl.formula.translate import Translator
    from openpyxl.utils import get_column_letter as letter

    left, top, right, bottom = _area(sheet, place)
    formula = is_formula(value)
    if formula:
        value = checked_formula(value)
    elif not (value is None or isinstance(value, (str, int, float))):
        raise ValueError(f"The value for {place} must be a text, a number or a formula")
    else:
        value = _value(value, may_be_name)
    origin = f"{letter(left)}{top}"
    for row in range(top, bottom + 1):
        for column in range(left, right + 1):
            here = sheet.cell(row, column)
            if type(here).__name__ == "MergedCell":
                continue
            beside = sheet.cell(row, column - 1) if column > 1 else None
            if here.value is None and not here.has_style and beside is not None and beside.has_style:
                here._style = copy(beside._style)  # a new column looks like the one beside it, as in Excel
                if beside.is_date:
                    here.number_format = "General"
            here.value = Translator(value, origin=origin).translate_formula(here.coordinate) if formula else value
            if isinstance(value, date):
                here.number_format = "dd.mm.yyyy"


def _chart(sheet: Any, wanted: Dict[str, Any], below: int) -> None:
    from openpyxl.chart import BarChart, LineChart, PieChart, Reference, ScatterChart, Series
    from openpyxl.utils import get_column_letter as letter

    kind = str(wanted.get("type") or "column").strip().lower()
    if kind not in CHARTS:
        raise ValueError(f"A chart is one of {', '.join(CHARTS)}, not {kind}")
    chart = {"line": LineChart, "scatter": ScatterChart, "pie": PieChart}.get(kind, BarChart)()
    if kind in ("bar", "column"):
        chart.type = "bar" if kind == "bar" else "col"
    values = wanted.get("values")
    places = [one for one in (values if isinstance(values, list) else re.split(r"\s*[,;]\s*", str(values or ""))) if one]
    if not places:
        raise ValueError('The chart needs "values": the range of cells it shows, such as D2:D9')

    def heading(top: int, bottom: int, column: int) -> bool:
        first = sheet.cell(top, column).value
        return bottom > top and isinstance(first, str) and not is_formula(first)

    def reference(column: int, top: int, bottom: int) -> Any:
        return Reference(sheet, min_col=column, min_row=top, max_col=column, max_row=bottom)

    total = _results_below(sheet)

    def shown_part(place: Any) -> Tuple[int, int, int, int]:
        """The range without the empty rows after the table, and without the total: it would dwarf the values."""
        left, top, right, bottom = _area(sheet, place)
        last = total - 1 if top < total else sheet.max_row
        while total and last > top and all(cell.value is None for cell in sheet[last]):
            last -= 1
        return left, top, right, max(top, min(bottom, last))

    areas = [shown_part(place) for place in places]
    names = None
    if wanted.get("names"):
        left, top, _right, bottom = shown_part(wanted["names"])
        # Names and values of one row stand under each other, also when the heading was named with one of them.
        same = bottom - top - 1 == areas[0][3] - areas[0][1] - heading(areas[0][1], areas[0][3], areas[0][0])
        start = top + (1 if same and bottom > top else 0)
        shown = any(sheet.cell(row, left).value is not None for row in range(start, bottom + 1))
        # A column does not name itself, and the names "P1:P4" of four points are no cells far to the right.
        if shown and not any(area[0] <= left <= area[2] for area in areas):
            names = reference(left, start, bottom)
    if names is None and kind != "scatter":
        first, top, _right, bottom = areas[0]
        top += heading(top, bottom, first)
        named = next((column for column in range(1, first) if all(
            isinstance(sheet.cell(row, column).value, (str, date)) and not formula_of(sheet.cell(row, column))
            for row in range(top, bottom + 1))), None)
        names = reference(named, top, bottom) if named else None
    for left, top, right, bottom in areas:
        for column in range(left, right + 1):
            start = top + 1 if heading(top, bottom, column) else top
            head = sheet.cell(start - 1, column).value if start > 1 else None
            if not any(sheet.cell(row, column).value is not None for row in range(start, bottom + 1)):
                raise ValueError(f"The chart would be empty: no values in {letter(column)}{start}:{letter(column)}{bottom}")
            title = head if isinstance(head, str) and not is_formula(head) else None
            data = reference(column, start, bottom)
            chart.series.append(Series(data, names, title=title) if kind == "scatter" else Series(data, title=title))
    if names is not None and kind != "scatter":
        chart.set_categories(names)
    chart.title = str(wanted.get("title") or "")[:120] or None
    for axis in (getattr(chart, name, None) for name in ("x_axis", "y_axis")):
        if axis is not None:
            axis.delete = False  # without this newer Excel draws a chart without its axes
            axis.tickLblPos = "low"  # values below zero would run over the names otherwise
    if len(chart.series) == 1 and chart.title:
        chart.legend = None
    chart.width, chart.height = 18, 9
    sheet.add_chart(chart, f"{letter(sheet.max_column + 2)}{2 + below * 19}")


def _lost(source: Path) -> List[str]:
    """What of the source is not in the new file: openpyxl keeps cells and formats, not pictures and charts."""
    with zipfile.ZipFile(source) as packed:
        names = packed.namelist()
    return [word for word, part in (("charts", "xl/charts/"), ("pictures", "xl/media/"), ("macros", "xl/vbaProject"))
            if any(name.startswith(part) for name in names)]


def _rows_of_csv(path: Path) -> List[List[str]]:
    text = plain_text_runtime.decoded(path.read_bytes())[0]
    head = text.splitlines()[:20]
    signs = [sign for sign in ("\t", ";", ",") if head and all(sign in line for line in head if line.strip())]
    return [row for row in csv.reader(io.StringIO(text), delimiter=signs[0] if signs else ";") if any(row)]


def _opened(source: Path) -> Any:
    from openpyxl import load_workbook

    try:
        return load_workbook(source)
    except Exception as error:  # noqa: BLE001 - a broken or a locked file
        raise ValueError(NOT_A_TABLE) from error


def _with_results(target: Path, book: Any, results: Dict[str, Dict[Tuple[int, int], Any]]) -> None:
    """Writes the results beside the formulas, so that a phone or a preview that cannot count shows them too."""
    from openpyxl.utils import coordinate_to_tuple

    parts = {f"xl/worksheets/sheet{number}.xml": results.get(sheet.title, {}) for number, sheet in enumerate(book.worksheets, 1)}

    def filled(found: "re.Match[str]", held: Dict[Tuple[int, int], Any]) -> str:
        row, column = coordinate_to_tuple(found[1])
        kept = counting.cached(held.get((column, row)))
        if not kept:
            return found[0]
        kind = "" if kept[0] == "n" else f' t="{kept[0]}"'
        return f'<c r="{found[1]}"{found[2]}{kind}><f>{found[3]}</f><v>{kept[1]}</v></c>'

    done = target.with_name(target.name + ".new")
    with zipfile.ZipFile(target) as old, zipfile.ZipFile(done, "w", zipfile.ZIP_DEFLATED) as new:
        for item in old.infolist():
            data = old.read(item.filename)
            if parts.get(item.filename):
                held = parts[item.filename]
                data = re.sub(r'<c r="([A-Z]+\d+)"((?: s="\d+")?)><f>([^<]*)</f><v\s*(?:/>|></v>)</c>',
                              lambda found: filled(found, held), data.decode("utf-8")).encode("utf-8")
            new.writestr(item, data)
    done.replace(target)


def _seen(sheet: Any, results: Dict[Tuple[int, int], Any]) -> List[List[str]]:
    """The beginning of the table with its results, to be put before the person."""
    def text(row: int, column: int) -> str:
        cell = sheet.cell(row, column)
        value = results.get((column, row), "=" if formula_of(cell) else cell.value)
        places = re.fullmatch(r"(?:#,##)?0(?:\.(0+))?", cell.number_format or "")
        if isinstance(value, float) and places:
            return re.sub(r"^-(?=[0.]+$)", "", f"{value:.{len(places[1] or '')}f}")
        return counting.shown(round(value, 6) if isinstance(value, float) else value)[:40]

    rows = [[text(row, column) for column in range(1, min(sheet.max_column, _SHOWN_COLUMNS) + 1)]
            for row in range(1, min(sheet.max_row, _SHOWN_ROWS + 1) + 1)]
    return rows


def _where(sheet: Any, rows: List[List[Any]]) -> Tuple[int, List[List[Any]]]:
    """From which row on the rows go in: below the table, or over it when they are the same table once more."""
    def said(values: Iterable[Any]) -> List[str]:
        words = [" ".join(counting.shown(value).split()).casefold() for value in values]
        while words and not words[-1]:
            words.pop()
        return words

    top = 0
    for number in range(1, min(sheet.max_row, 30) + 1):
        held = said(cell.value for cell in sheet[number])
        if held and rows and held == said(rows[0])[:len(held)]:
            top = number
            break
    if not top:
        return sheet.max_row + 1, rows
    if len(rows) > 1 and said(rows[1])[:1] == said([sheet.cell(top + 1, 1).value]):
        return top, rows
    return sheet.max_row + 1, rows[1:]


def _twice(sheet: Any, rows: List[List[Any]]) -> List[str]:
    """The names in rows that only repeat a part of the rows the sheet has already: ["P1", 0.004] beside a whole P1."""
    def name(value: Any) -> str:
        return " ".join(str(value).split()).casefold() if isinstance(value, str) else ""

    there = {name(row[0]) for row in sheet.iter_rows(min_col=1, max_col=1, values_only=True)} - {""}
    brief = [row for row in rows if row and len(row) < sheet.max_column]
    return [str(row[0]) for row in brief] if len(brief) == len(rows) and all(name(row[0]) in there for row in brief) else []


_PLACES = re.compile(r"(\$?)([A-Z]{1,3})(\$?)(\d+)(?::(\$?)([A-Z]{1,3})(\$?)(\d+))?$")


def _moved_down(formula: str, own: str, page: str, at: int, more: int) -> str:
    """The formula after `more` rows came in at row `at` of the sheet `page`; a range that ended right above takes them in."""
    from openpyxl.formula import Tokenizer

    try:
        read = Tokenizer(formula)
    except Exception:  # noqa: BLE001 - what cannot be taken apart stays
        return formula
    for token in read.items:
        name, sign, place = token.value.rpartition("!")
        found = _PLACES.match(place.upper()) if token.type == "OPERAND" and token.subtype == "RANGE" else None
        if not found or (name.strip("'").replace("''", "'") if sign else own) != page:
            continue
        top, bottom = int(found[4]), int(found[8] or 0)
        first = f"{found[1]}{found[2]}{found[3]}{top + more * (top >= at)}"
        last = f":{found[5]}{found[6]}{found[7]}{bottom + more * (bottom >= at - (top < bottom))}" if bottom else ""
        token.value = name + sign + first + last
    return "=" + "".join(token.value for token in read.items)


def _results_below(sheet: Any) -> int:
    """The first of the last rows that only sum up what stands above them, such as a total; 0 when there are none."""
    first = 0
    for number in range(sheet.max_row, 2, -1):
        held = [cell for cell in sheet[number] if cell.value not in (None, "")]
        if held and not (any(formula_of(cell) for cell in held) and all(
                re.search(rf"\$?{cell.column_letter}\$?\d+:\$?{cell.column_letter}\$?\d+", formula_of(cell)) if formula_of(cell)
                else isinstance(cell.value, str) for cell in held)):
            break
        first = number if held or first else 0
    return first


def _made_room(book: Any, sheet: Any, more: int) -> int:
    """Lets rows in between the values and their total, as a person would: the formulas of the rows go on in the new
    ones and the total takes them in. Returns the first new row, or 0 when the table has no total at its end."""
    from openpyxl.formula.translate import Translator
    from openpyxl.utils import get_column_letter as letter

    at = _results_below(sheet)
    if at < 3 or not more or sheet.tables or any(area.max_row >= at for area in sheet.merged_cells.ranges):
        return 0
    sheet.move_range(f"A{at}:{letter(sheet.max_column)}{sheet.max_row}", rows=more)
    for page in book.worksheets:
        for row in page.iter_rows():
            for cell in row:
                if formula_of(cell) and isinstance(cell.value, str):
                    cell.value = _moved_down(cell.value, page.title, sheet.title, at, more)
    for column in range(1, sheet.max_column + 1):
        above = sheet.cell(at - 1, column)
        for number in range(at, at + more):
            here = sheet.cell(number, column)
            here._style = copy(above._style)
            if formula_of(above) and isinstance(above.value, str):
                here.value = Translator(above.value, origin=above.coordinate).translate_formula(here.coordinate)
    return at


def _looks_at_nothing(sheet: Any, formula: str) -> bool:
    """Every cell this formula takes is empty: it was meant for another row."""
    taken = re.findall(r"(?<![\w!'\]:])\$?([A-Z]{1,3})\$?(\d+)(?![\w(:])", formula)
    return bool(taken) and all(sheet[f"{column}{row}"].value is None for column, row in taken)


def _chart_leaves_out(sheet: Any, charts: List[Any], formulas: Dict[Tuple[int, int], str]) -> List[str]:
    """Values of the same kind right beside what a chart shows."""
    out = []
    for wanted in charts:
        values = wanted.get("values") if isinstance(wanted, dict) else wanted
        for place in values if isinstance(values, list) else re.split(r"\s*[,;]\s*", str(values or "")):
            if not place:
                continue
            left, top, _right, bottom = _area(sheet, place)
            found = odd_in({(column, row): sheet.cell(row, column).value for column in (left,) for row in range(1, sheet.max_row + 1)},
                           {}, {**{one: held for one, held in formulas.items() if one[0] == left},
                                (left, sheet.max_row + 5): f"=SUM({_place(left, top)}:{_place(left, bottom)})"})
            out += [one["other"] for one in found if one["kind"] == "leaves_out" and one["cell"] == _place(left, sheet.max_row + 5)]
    return out


def _without_noise(sheet: Any, results: Dict[Tuple[int, int], Any]) -> None:
    """10.004 - 10 is 0.0039999999999996 for a computer: such a result is shown with the places of the numbers it came from."""
    typed = [cell.value for row in sheet.iter_rows() for cell in row if isinstance(cell.value, float)]
    places = max((len(f"{value:.9f}".rstrip("0").split(".")[1]) for value in typed), default=0)
    for (column, row), result in results.items():
        here = sheet.cell(row, column)
        if (places and isinstance(result, float) and formula_of(here) and here.number_format == "General"
                and result != round(result, places) and abs(result - round(result, places)) < 1e-9):
            here.number_format = "0." + "0" * places


def make_table(target: Path, source: Optional[Path] = None, rows: Optional[Iterable[Iterable[Any]]] = None,
               cells: Optional[Dict[str, Any]] = None, sheet: str = "", chart: Any = None) -> Dict[str, Any]:
    """Make the file `target`: a copy of `source` or new `rows`, then `cells` filled in, then the chart.

    A formula given for a range goes on through it as when a person drags it down in Excel."""
    from openpyxl import Workbook
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter as letter

    rows = [list(row) for row in rows or []]
    if source and source.suffix.lower() == ".csv":
        held, source = _rows_of_csv(source), None
    else:
        held = []
    if not (source or held or rows or cells):
        raise ValueError('The table is empty: give "rows", or a "source" file')
    if source:
        book = _opened(source)
        if sheet and sheet not in book.sheetnames:
            raise ValueError(f"The file has no sheet «{sheet}», only: {', '.join(book.sheetnames)}")
        page = book[sheet] if sheet else book.active
        if page not in book.worksheets:
            raise ValueError(NOT_A_TABLE)
    else:
        book = Workbook()
        page = book.active
        page.title = re.sub(r"[\\/*?:\[\]]", " ", sheet).strip()[:31] or "Table"
    broken, whole = _faulty(book)
    wide = page.max_column if source else 0
    def put(first: int, block: List[List[Any]]) -> None:
        for number, row in enumerate(block, first):
            for column, value in enumerate(row, 1):
                here = page.cell(number, column)
                # A number for a cell that counts is only what the model read there: the formula stays.
                if value is None or value == "" or (formula_of(here) and not is_formula(value)):
                    continue
                _fill(page, here.coordinate, value, may_be_name=column == 1)

    put(1, held)
    free = letter(page.max_column + 1)
    twice = _twice(page, rows) if source or held else []
    first, rows = _where(page, rows) if source or held else (1, rows)
    room = _made_room(book, page, len(rows)) if source and first > page.max_row else 0
    put(room or first, rows)
    below = room and room + len(rows)
    moved = {(cell.column, formula_of(cell)) for row in page.iter_rows(min_row=below) for cell in row if formula_of(cell)} if room else set()
    clash = []
    taken = _taken(page, cells or {}) if source or held else []
    for place, value in (cells or {}).items():
        if value == "":
            continue  # a small model names a cell and has nothing for it: what stands there stays, only null empties it
        if room and is_formula(value):
            left, top, right, bottom = _area(page, place)
            if (left, checked_formula(value)) in moved and (left, top) == (right, bottom):
                continue  # the total, said for the place it had before the new rows came in
            if any(formula_of(page.cell(row, column)) for row in range(room, max(below, page.max_row) + 1) if top <= row <= bottom
                   for column in range(left, right + 1)) or (top > below and _looks_at_nothing(page, checked_formula(value))):
                clash.append(str(place))
        _fill(page, place, value)
    if not source and all(isinstance(cell.value, str) for cell in page[1] if cell.value is not None):
        for cell in page[1]:
            cell.font = Font(bold=True)
        page.freeze_panes = "A2"
    blocks: List[Tuple[str, Tuple[int, int]]] = []
    results, circles = counting.count(_held(book), blocks)
    _without_noise(page, results[page.title])
    for column in range(max(wide, 1), page.max_column + 1):
        if letter(column) in page.column_dimensions:
            continue
        widest = max((len(counting.shown(results[page.title].get((column, row)) or (
            "" if formula_of(page.cell(row, column)) else page.cell(row, column).value))) for row in range(1, min(page.max_row, 200) + 1)),
            default=0)
        page.column_dimensions[letter(column)].width = min(48, max(10, widest + 2))
    charts = chart if isinstance(chart, list) else [chart] if chart else []
    for number, wanted in enumerate(charts):
        _chart(page, wanted if isinstance(wanted, dict) else {"values": wanted}, number)
    book.calculation.fullCalcOnLoad = True
    book.save(target)
    _with_results(target, book, results)
    faults = [f"{_place(*place)} {page_of[place]} gives {result}" for name, held in results.items()
              for page_of in [_held(book)[name]] for place, result in held.items()
              if isinstance(result, counting.CellError) and (name, place) not in broken]
    faults += [f"{_place(*place)} needs its own result" for name, places in circles.items() for place in places
               if (name, place) not in broken]
    counts = {(cell.column, cell.row): formula_of(cell) for row in page.iter_rows() for cell in row if formula_of(cell)}
    odd = odd_in(_held(book)[page.title], results[page.title], counts)
    return {"rows": page.max_row, "columns": page.max_column,
            "room": [room, below] if room else [], "clash": clash, "taken": taken, "free": free,
            "blocks": [_place(*place) for name, place in blocks if (name, place) not in whole], "unseen": _chart_leaves_out(page, charts, counts),
            "formulas": len(counts), "odd": [one for one in odd if one["kind"] != "error"][:5], "twice": twice,
            "charts": len(charts), "left_out": _lost(source) if source else [], "faults": faults[:12],
            "seen": _seen(page, results[page.title])}


def _taken(page: Any, cells: Dict[str, Any]) -> List[Tuple[str, str]]:
    """The columns of the source that would get another name and other values: (letter, the name they have)."""
    from openpyxl.utils import get_column_letter as letter

    areas = [(_area(page, place), value) for place, value in cells.items() if value not in ("", None)]
    out = []
    for (left, top, right, bottom), value in areas:
        old = page.cell(top, left).value
        if (left, top) != (right, bottom) or is_formula(value) or not isinstance(old, str) or old.strip().casefold() == str(value).strip().casefold():
            continue
        below = [row for (first, begin, last, end), _new in areas if first <= left <= last for row in range(max(begin, top + 1), end + 1)]
        if len([row for row in below if page.cell(row, left).value is not None]) > 1:
            out.append((letter(left), old.strip()))
    return out


def _held(book: Any) -> Dict[str, Dict[Tuple[int, int], Any]]:
    # "=?" stands for a formula of a kind that is not counted here, such as one over a whole block.
    return {sheet.title: {(cell.column, cell.row): cell.value if isinstance(
        cell.value, (str, int, float, date, datetime)) or not hasattr(cell.value, "ref") else "=?"
        for row in sheet.iter_rows() for cell in row if cell.value is not None} for sheet in book.worksheets}


def _faulty(book: Any) -> Tuple[set, List[Tuple[str, Tuple[int, int]]]]:
    """The cells that show an error before anything is changed, and those that put a range where one value is wanted: they are
    not the doing of this table."""
    blocks: List[Tuple[str, Tuple[int, int]]] = []
    results, circles = counting.count(_held(book), blocks)
    return {(name, place) for name, held in results.items() for place, value in held.items()
            if isinstance(value, counting.CellError)} | {(name, place) for name, places in circles.items() for place in places}, blocks


def _place(column: int, row: int) -> str:
    from openpyxl.utils import get_column_letter as letter

    return f"{letter(column)}{row}"
