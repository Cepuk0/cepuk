#!/usr/bin/env python3
"""The tool make_table: reads what the model wrote for a table, tries it out, makes it, and tells the person in words."""

from __future__ import annotations

import json
import logging
import re
import shutil
import tempfile
from pathlib import Path, PurePosixPath
from typing import Any, Dict, List

import closed_python_runtime
import made_files_runtime
from core_context import within_files
from table_make_runtime import CHARTS, NOT_A_TABLE, checked_formula, is_formula, make_table
from table_runtime import ODD

_LOGGER = logging.getLogger(__name__)

NO_SOURCE = "There is no such file to make the table from"
CANNOT = "This table cannot be made"
TWICE = ('The rows {rows} stand in the source already and come along by themselves: leave "rows" out, and say only what is '
         'new with "cells" and "chart"')

ROOM = ('the new rows come in from row {0} on, above the total, which now begins in row {1}; the formulas of the rows and the total go on '
        'by themselves. Leave {2} out of "cells", unless it should hold something else')
UNSEEN = "the chart leaves out {cells}, which looks like one more value of the same kind: take it in, unless the person wants only a part"
TAKEN = ("column {columns} of the source would be lost under the new one: what is new goes into the first free column, {free}")
BLOCKS = ("the formula in {cells} puts a whole range where Excel wants one value, so it gives nothing: use SUMIF, COUNTIF or AVERAGEIF, "
          'such as =SUMIF(A$2:A$9,A2,C$2:C$9)')
WORKSHOP = ('If one row for every name, month or article is wanted, use the tool workshop instead, with the source in "files" and the new '
            'file in "makes"')
WENT_ON = ('the talk has gone on since then: {name} was made from this file, with all that was changed. Take "source": "{name}" to '
           "go on with it, and say only what is new; take the first file only if the person wants to begin again from it")

# What the model has to know about the tool, for either size of model.
MODEL_RULE = (
    'make_table(path, source, rows, cells, sheet, chart) makes a real Excel file, "result.xlsx", with formulas and a chart. '
    '"source": a file .xlsx or .csv that the new one continues, itself it stays as it is; its rows come along by themselves. "rows": the rows of a new table, or only the rows to add (they come in above a total), '
    '[["Point", "Target", "Actual"], ["P1", 5.2, 5.21]]. "cells": what stands in a cell or in every row of a range, '
    '{"D1": "Deviation", "D2:D9": "=C2-B2"}. "chart": {"type": "column", "title": "Deviations", "names": "A2:A9", '
    '"values": "D2:D9"}, the type is line, column, bar, scatter or pie. Never count yourself: every result is a formula, '
    "with the English function names. Under every answer that names a file of the person stands a button to download it, and beside a page (.html) one that opens it at once: "
    "to the question where a file is, answer in mode chat with its name, its whole folder on the computer and that button; "
    "make no new one, and never speak of mounts.")


def beside_the_message(files: List[Dict[str, Any]]) -> str:
    """What the program found in the Excel file they talk about, right beside the message: a small model does not
    come back to it when it stands far above, and says that it can only read."""
    for one in files:
        text = str(one.get("text") or "")
        if one.get("kind") != "xlsx" or not text or not one.get("path"):
            continue
        odd = [line[5:] for line in text.split("\n") if line.startswith("Odd: ")][:8]
        return (
            f"(The program has read {one.get('name') or one['path']} and looked at every formula in it. "
            + ("What is odd there: " + "; ".join(odd) + ". " if odd else "It found nothing odd. ")
            + "If the message asks whether the table is right, answer in mode chat: name each of these cells, what is wrong "
            "there and the right formula, and offer a corrected file. If the message wants this very table corrected, continued "
            f"or drawn as a chart, use mode plan with make_table and \"source\": \"{one['path']}\": all rows and formulas come "
            "along by themselves, so give no \"rows\"; put a wrong formula right with \"cells\". If the message wants a new "
            "table about something else, give its \"rows\" and no \"source\". In all other cases forget this note.)")
    return ""


JUST_BELOW = ('the new table would hold all rows of the source as they are and below them this: {words}. To count something for '
              "every name or month, to sort or to pick out rows, use the tool workshop instead, with the source in \"files\" and the new file "
              'in "makes". If the person really wants nothing but this row added, send the same once more')
COUNT_THE_ROWS = ("the first of \"rows\" is row 1 of the sheet and holds the names of the columns, so the values begin in row 2: "
                  "put such names on top if they are missing, and make every formula take in all the values")


def _said(value: Any, kinds: tuple, what: str) -> Any:
    """An argument a model may have written as JSON inside a text."""
    if isinstance(value, str) and value.strip()[:1] in ("[", "{"):
        try:
            value = json.loads(value)
        except ValueError as error:
            raise ValueError(f'"{what}" is not valid JSON') from error
    if value in (None, "", [], {}):
        return None
    if not isinstance(value, kinds):
        raise ValueError(f'"{what}" has the wrong shape')
    return value


def _path_said(value: Any) -> str:
    path = str(within_files(value) or "").strip().replace("\\", "/")
    return re.sub(r"^(?:\./)?(?:files:/*|files/)", "", path)


def validate_make_table(args: Dict[str, Any]) -> Dict[str, Any]:
    """The arguments in one shape; ValueError says to the model what is wrong with them. With rows for a file of the person
    it is told of the workshop too: a small model often tries to sum by name here, and gives up when the shape is wrong."""
    try:
        return _in_shape(args)
    except ValueError as error:
        if not (args.get("source") and args.get("rows") and closed_python_runtime.possible()):
            raise
        raise ValueError(f"{error}. {WORKSHOP}") from error


def _in_shape(args: Dict[str, Any]) -> Dict[str, Any]:
    path = _path_said(args.get("path"))
    source = _path_said(args.get("source"))
    if not path:
        raise ValueError('make_table needs "path", the name of the new file, such as "result.xlsx"')
    if source and Path(source).suffix.lower() not in (".xlsx", ".xlsm", ".csv"):
        raise ValueError(NOT_A_TABLE)
    path = re.sub(r"\.(?:xlsx?|xlsm|csv|ods)$", "", path, flags=re.I) + ".xlsx"
    if Path(path).name.lower() == Path(source).name.lower():
        # Two files of one name in different folders are taken for each other: the new one stands beside the old and says so.
        stem, _, number = re.fullmatch(r"(.*?)( \((\d+)\))?", Path(source).stem, re.S).groups()
        path = str(PurePosixPath(source).with_name(f"{stem} ({int(number or 1) + 1}).xlsx"))
    rows = _said(args.get("rows"), (list,), "rows")
    if rows and all(isinstance(row, dict) for row in rows):
        heads = list(dict.fromkeys(key for row in rows for key in row))
        rows = [heads, *([row.get(head) for head in heads] for row in rows)]
    if rows and len(rows) > 1 and rows[0] == rows[1]:
        rows = rows[1:]  # the names of the columns, written twice
    if rows and not all(isinstance(row, list) for row in rows):
        raise ValueError('"rows" is a list of rows, and every row is a list of cells: [["Point", "Target"], ["P1", 5.2]]')
    cells = _said(args.get("cells"), (dict, list), "cells")
    if isinstance(cells, list):
        if not all(isinstance(one, dict) for one in cells):
            raise ValueError('"cells" names a cell or a range and what stands there: {"D2:D9": "=C2-B2"}')
        cells = {one.get("cell") or one.get("range") or one.get("address"): one.get("value", one.get("formula"))
                 for one in cells} if all("value" in one or "formula" in one for one in cells) else {
                     key: value for one in cells for key, value in one.items()}
    for value in [*(cell for row in rows or [] for cell in row), *(cells or {}).values()]:
        if is_formula(value):
            checked_formula(value)
        elif not (value is None or isinstance(value, (str, int, float))):
            raise ValueError("A cell holds one text, one number or one formula")
    charts = _said(args.get("chart"), (dict, list), "chart")
    for one in charts if isinstance(charts, list) else [charts] if charts else []:
        if not isinstance(one, dict) or str(one.get("type") or "column").strip().lower() not in CHARTS or not one.get("values"):
            raise ValueError(f'"chart" is {{"type": one of {", ".join(CHARTS)}, "title", "names": "A2:A9", "values": "D2:D9"}}')
    if not (source or rows or cells):
        raise ValueError('The table is empty: give "rows", or a "source" file')
    if source and not (rows or cells or charts):
        raise ValueError('This would only copy the file: say with "cells", "rows" or "chart" what is new in it')
    out = {"path": path, "source": source, "rows": rows, "cells": cells, "sheet": str(args.get("sheet") or "").strip(), "chart": charts}
    return {key: value for key, value in out.items() if value}


def once_each(actions: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """A plan without the same table a second time, and without reading a table it has only just made: the person
    sees that one anyway."""
    tables: Dict[str, Dict[str, Any]] = {}
    out = []
    typed = {_name_of(one["args"].get("path")).casefold() for one in actions if one["name"] == "make_table" and not one["args"].get("source")}
    counted = {_name_of(name).casefold() for one in actions if one["name"] == "workshop" and one["args"].get("files")
               for name in one["args"].get("makes") or []}
    for action in actions:
        args = action["args"]
        made = {_name_of(name).casefold() for name in args.get("makes") or []} if action["name"] == "workshop" else set()
        if made and made <= typed - counted:
            continue  # the same table once more, out of nothing but the words that stand in it already
        if action["name"] == "make_table" and not args.get("source") and _name_of(args.get("path")).casefold() in counted:
            continue  # the workshop counts it out of the file; typed by hand its numbers would be guessed
        name = _name_of(args.get("path")).casefold()
        if action["name"] == "make_table" and name in tables and not args.get("source"):
            if args.get("chart"):
                tables[name].setdefault("chart", args["chart"])
            continue
        if action["name"] == "read_file" and name in tables:
            continue
        if action["name"] == "make_table":
            tables[name] = args
        out.append(action)
    return out


def _made(project: str, args: Dict[str, Any], target: Path) -> Dict[str, Any]:
    from infra.tools import _get_root, _persons_path

    source = _persons_path(project, _get_root(project, "files"), made_files_runtime.place_of(project, args["source"])) if args.get(
        "source") else None
    if source and not source.is_file():
        raise ValueError(NO_SOURCE)
    return make_table(target, source=source, **{key: args.get(key) for key in ("rows", "cells", "chart")}, sheet=args.get("sheet", ""))


_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
NOBODYS = ("nobody told you these numbers: {numbers}. Leave out what is not known, with its column, unless the person asks "
           "for numbers that you know or plan yourself")


def _numbers_in(text: str) -> set:
    joined = re.sub(r"(?<=\d)[ \u00a0\u202f.,'](?=\d{3}(?!\d))", "", text)  # 1 200 and 1.200 are 1200
    return {float(one.replace(",", ".")) for whole in (text, joined) for one in _NUMBER.findall(whole)}


def numbers_of_nobody(args: Dict[str, Any], said: str) -> List[str]:
    """The numbers typed into a table that stand nowhere in the talk; counting on from one is no such number."""
    known, found = _numbers_in(said), []
    rows = args.get("rows") or []
    numbering = {(row, column) for column in range(max(map(len, rows), default=0)) for first in (0, 1)
                 for row in range(first, len(rows))
                 if all(len(rows[at]) > column and rows[at][column] in (at - first + 1, str(at - first + 1)) for at in range(first, len(rows)))}
    held = [cell for row, cells in enumerate(rows) for column, cell in enumerate(cells) if (row, column) not in numbering]
    for cell in [*held, *(args.get("cells") or {}).values()]:
        text = str(cell).strip().lstrip("+-")
        if not isinstance(cell, bool) and _NUMBER.fullmatch(text) and float(text.replace(",", ".")) not in known | {0.0}:
            found.append(str(cell))
    return list(dict.fromkeys(found))


def faults_of(project: str, args: Dict[str, Any], said: str = "") -> str:
    """What would go wrong with this table, said to the model before anything is made; "" when it comes out well."""
    with tempfile.TemporaryDirectory(prefix="cepuk-table-") as folder:
        try:
            made = _made(project, args, Path(folder) / "try.xlsx")
            # What is odd in the person's own table is told to the person; in a table the model wrote it puts it right itself.
            nobodys = numbers_of_nobody(args, said) if said else []
            odd = [] if args.get("source") else [ODD[one["kind"]].format(**one) for one in made["odd"]]
            newer = made_files_runtime.newest_from(project, args["source"]) if args.get("source") else ""
            words = [str(cell) for row in args.get("rows") or [] for cell in row if cell not in (None, "")]
            # Words alone, or the names of the columns once more, are no row for this table: a new one was meant.
            heads = {str(cell).strip().casefold() for cell in made["seen"][0]} if made["seen"] else set()
            heads_again = bool(words) and any(str(cell).strip().casefold() in heads for cell in args["rows"][0])
            only_words = not args.get("cells") and not args.get("chart") and not any(is_formula(word) or _NUMBER.search(word) for word in words)
            just_below = (closed_python_runtime.possible() and args.get("source") and words and (heads_again or only_words)
                          and all(len(row) < made["columns"] for row in args["rows"]))
            wrong_way = [*([TAKEN.format(columns=", ".join(f"{one} \u00ab{held}\u00bb" for one, held in made["taken"]), free=made["free"])]
                           if made["taken"] else []), *([BLOCKS.format(cells=", ".join(made["blocks"][:3]))] if made["blocks"] else [])]
            if wrong_way and args.get("source") and closed_python_runtime.possible():
                wrong_way.append(WORKSHOP)
            return "; ".join([*made["faults"], *wrong_way, *([JUST_BELOW.format(words=", ".join(words[:8]))] if just_below else []), *([WENT_ON.format(name=newer)] if newer else []),
                              *([ROOM.format(*made["room"], ", ".join(made["clash"]))] if made["clash"] else []),
                              *([UNSEEN.format(cells=", ".join(made["unseen"]))] if made["unseen"] else []), *([TWICE.format(rows=", ".join(made["twice"][:5]))] if made["twice"] else []),
                              *odd, *([COUNT_THE_ROWS] if odd else []),
                              *([NOBODYS.format(numbers=", ".join(nobodys[:12]))] if nobodys and not just_below else [])])
        except ValueError as error:
            if str(error) != NO_SOURCE:
                return str(error)
            from infra.tools import what_is_there

            there = what_is_there(project, args["source"])
            return f"{NO_SOURCE}: {args['source']}" + (f". What is there, in the folder {there}" if there else "")
        except Exception as error:  # noqa: BLE001
            return f"{CANNOT}: {type(error).__name__}"


def tool_make_table(project: str, path: str, source: str = "", rows: Any = None, cells: Any = None, sheet: str = "",
                    chart: Any = None) -> str:
    """Makes the file and tells in JSON where it is and what stands in it."""
    from infra.tools import _get_root, _persons_path

    root = _get_root(project, "files")
    target = _persons_path(project, root, path)
    with tempfile.TemporaryDirectory(prefix="cepuk-table-") as folder:
        made = Path(folder) / "made.xlsx"
        try:
            done = _made(project, {"source": source, "rows": rows, "cells": cells, "sheet": sheet, "chart": chart}, made)
        except Exception as error:  # noqa: BLE001 - the person hears it in plain words
            _LOGGER.warning("the table %s could not be made: %r", path, error)
            raise ValueError(str(error) if str(error) in (NO_SOURCE, NOT_A_TABLE) else CANNOT) from error
        target.parent.mkdir(parents=True, exist_ok=True)
        stem, number = target.stem, 2
        while target.exists():
            target, number = target.with_name(f"{stem} ({number}).xlsx"), number + 1
        shutil.move(made, target)
    return json.dumps({"path": target.relative_to(root.resolve()).as_posix(), **done}, ensure_ascii=False)


# ------------------------------------------------------------------ what the person hears

_WORDS = {
    "ru": {"will": "сделаю таблицу Excel {name}", "from": "сделаю из {source} новую таблицу Excel {name}, сам {source} не изменится",
           "done": "таблица Excel {name}, файл здесь под ответом", "more": "Показано начало, всего строк: {rows}.",
           "chart": "Диаграмма внутри файла.", "faults": "Посмотри сюда, здесь формула не считается: {faults}.",
           "odd": "Обрати внимание:", "differs": "в {cell} стоит {held}, а по образцу соседних клеток было бы {other}.",
           "typed": "в {cell} число {held} вписано рукой, а по образцу соседних клеток была бы формула {other}.",
           "text": "в {cell} «{held}» записано как текст, в суммы оно не входит.",
           "leaves_out": "формула в {cell}, {held}, не берёт {other}.",
           "charts": "диаграммы", "pictures": "картинки", "macros": "макросы",
           "left_out": "Из прежнего файла в новый не перешло: {what}. В прежнем файле всё на месте."},
    "de": {"will": "erstelle die Excel-Tabelle {name}",
           "from": "erstelle aus {source} die neue Excel-Tabelle {name}, {source} selbst bleibt unverändert",
           "done": "Excel-Tabelle {name}, die Datei steht hier unter der Antwort", "more": "Das ist der Anfang, insgesamt {rows} Zeilen.",
           "chart": "Das Diagramm steht in der Datei.", "faults": "Schau hier hin, diese Formel lässt sich nicht rechnen: {faults}.",
           "odd": "Bitte ansehen:", "differs": "In {cell} steht {held}, nach dem Muster der Zellen darüber und darunter wäre es {other}.",
           "typed": "In {cell} ist die Zahl {held} von Hand eingetragen, nach dem Muster der Zellen darüber und darunter wäre es {other}.",
           "text": "In {cell} steht «{held}» als Text, Summen lassen es aus.",
           "leaves_out": "Die Formel in {cell}, {held}, lässt {other} aus.",
           "charts": "Diagramme", "pictures": "Bilder", "macros": "Makros",
           "left_out": "Aus der bisherigen Datei nicht übernommen: {what}. In der bisherigen Datei ist alles noch da."},
    "en": {"will": "make the Excel table {name}",
           "from": "make the new Excel table {name} from {source}, {source} itself stays as it is",
           "done": "Excel table {name}, the file is here below the answer", "more": "This is the beginning, {rows} rows in all.",
           "chart": "The chart is inside the file.", "faults": "Look here, this formula gives no result: {faults}.",
           "odd": "Please check:", "differs": "{cell} holds {held}, going by the cells above and below it would be {other}.",
           "typed": "the number {held} in {cell} is typed in by hand, going by the cells above and below it would be {other}.",
           "text": "«{held}» in {cell} is written as text, sums leave it out.",
           "leaves_out": "the formula in {cell}, {held}, leaves out {other}.",
           "charts": "charts", "pictures": "pictures", "macros": "macros",
           "left_out": "Not taken over from the old file: {what}. In the old file everything is still there."},
}


def _name_of(path: Any) -> str:
    return str(path or "").rsplit("/", 1)[-1]


def will_do(args: Dict[str, Any], language: str) -> str:
    words = _WORDS.get(language, _WORDS["en"])
    return words["from" if args.get("source") else "will"].format(name=_name_of(args.get("path")), source=_name_of(args.get("source")))


def was_done(output: Any, language: str) -> str:
    """The new table for the eyes of the person: its name, its beginning with the results, and what is not in it."""
    words = _WORDS.get(language, _WORDS["en"])
    made = json.loads(str(output))
    rows = [[" ".join(cell.split()).replace("|", "/") for cell in row] for row in made["seen"]]
    lines = [words["done"].format(name=_name_of(made["path"])) + ".", ""]
    if rows:
        lines += ["| " + " | ".join(row) + " |" for row in [rows[0], ["---"] * len(rows[0]), *rows[1:]]] + [""]
    if made["rows"] > len(rows):
        lines.append(words["more"].format(rows=made["rows"]))
    if made["charts"]:
        lines.append(words["chart"])
    if made["faults"]:
        lines.append(words["faults"].format(faults=", ".join(fault.split()[0] for fault in made["faults"])))
    lines += [words["odd"] + " " + words[one["kind"]].format(**one) for one in made["odd"]]
    if made["left_out"]:
        lines.append(words["left_out"].format(what=", ".join(words[what] for what in made["left_out"])))
    return "\n".join(lines).strip()
