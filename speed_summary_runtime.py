#!/usr/bin/env python3
"""Speed summary over the rows speed_journal_runtime wrote.

`summary(project, hours=24)` is pure data: per path `count`, `median_seconds`, `p90_seconds`,
plus the `slowest` answers sorted by seconds down. `percentile(values, p)` is nearest rank:
the value at position ceil(p / 100 * len(values)) in the sorted values. `median(values)` is
the middle value for an odd count and the average of the two middle values for an even count.

Rows are read through `speed_journal_runtime.speed_journal_rows`, so the window is respected
and nothing here re-implements the journal. `speed_card(project)` is the card data: the median
and the slowest answer of the current day at home. `render_speed_page` builds the
page for people in the shared dress of `home_page_runtime.document_page`. A DB that cannot be opened returns None, and the route answers with
the honest error.
"""
from __future__ import annotations

import math
from datetime import datetime
from html import escape
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

import chat_honesty_runtime
import speed_journal_runtime
import weather_runtime
from foundation_runtime import _p


def _home_zone() -> ZoneInfo:
    return ZoneInfo(weather_runtime.timezone())
SLOWEST_LIMIT = 5
P90 = 90
# The words of the page, in the language of the household or of this visit.
PAGE_WORDS = {
    "ru": {"title": "Скорость ответов", "slowest": "Самые долгие ответы", "paths": "За последние {hours} ч",
           "empty": "За это время ответов не было.", "seconds": "секунд", "voice": "из них голос",
           "path": "чем отвечал", "time": "когда", "count": "ответов", "median": "обычно, с",
           "p90": "почти всегда до, с", "no_data": "Память недоступна: нет данных для сводки скорости."},
    "de": {"title": "Antwortzeiten", "slowest": "Die längsten Antworten", "paths": "In den letzten {hours} Std.",
           "empty": "In dieser Zeit gab es keine Antworten.", "seconds": "Sekunden", "voice": "davon Sprache",
           "path": "Antwortweg", "time": "wann", "count": "Antworten", "median": "meist, s",
           "p90": "fast immer bis, s", "no_data": "Der Speicher ist nicht erreichbar: keine Daten zu den Antwortzeiten."},
    "en": {"title": "Answer speed", "slowest": "The longest answers", "paths": "In the last {hours} h",
           "empty": "There were no answers in this time.", "seconds": "seconds", "voice": "of it voice",
           "path": "answered by", "time": "when", "count": "answers", "median": "usually, s",
           "p90": "almost always within, s", "no_data": "The memory cannot be read: no data on the speed."},
}


def median(values: List[float]) -> Optional[float]:
    vals = sorted(float(v) for v in values)
    if not vals:
        return None
    n = len(vals)
    if n % 2:
        return vals[n // 2]
    return (vals[n // 2 - 1] + vals[n // 2]) / 2


def percentile(values: List[float], p: float) -> Optional[float]:
    """Nearest rank: the value at position ceil(p / 100 * len(values)) in the sorted values."""
    vals = sorted(float(v) for v in values)
    if not vals or p <= 0:
        return None
    rank = min(int(math.ceil(p / 100 * len(vals))), len(vals))
    return vals[max(rank, 1) - 1]


def path_stats(values: List[float]) -> Dict[str, Any]:
    return {
        "count": len(values),
        "median_seconds": median(values),
        "p90_seconds": percentile(values, P90),
    }


def _answer_rows(project: str, hours: int) -> Optional[List[Any]]:
    project = _p(project)
    speed_journal_runtime.ensure_speed_journal_schema(project)
    return speed_journal_runtime.speed_journal_rows(project, hours)


def _waited_rows(rows: List[Any]) -> List[Any]:
    """The rows that answer a wait: a `memory_write` pass runs after the answer is
    delivered — nobody waits for it, so it belongs in `paths` but never in `slowest`."""
    return [r for r in rows if str(r["path"]) != speed_journal_runtime.MEMORY_WRITE_PATH]


def _home_time(ts: Any) -> str:
    return datetime.fromtimestamp(int(ts), _home_zone()).isoformat()


def summary(project: str, hours: int = 24) -> Optional[Dict[str, Any]]:
    rows = _answer_rows(project, hours)
    if rows is None:
        return None
    by_path: Dict[str, List[float]] = {}
    for row in rows:
        by_path.setdefault(str(row["path"]), []).append(float(row["total_seconds"]))
    slowest = sorted(_waited_rows(rows), key=lambda r: float(r["total_seconds"]), reverse=True)[:SLOWEST_LIMIT]
    return {
        "paths": {path: path_stats(values) for path, values in sorted(by_path.items())},
        "slowest": [
            {
                "time": _home_time(row["ts"]),
                "path": str(row["path"]),
                "total_seconds": float(row["total_seconds"]),
                "stt_seconds": float(row.get("stt_seconds") or 0.0),
            }
            for row in slowest
        ],
    }


def speed_card(project: str, hours: int = 24) -> Optional[Dict[str, Any]]:
    """Today's median and today's slowest answer, in the time of the home, same definitions as summary."""
    rows = _answer_rows(project, hours)
    if rows is None:
        return None
    zone = _home_zone()
    today = datetime.now(zone).date()
    todays = [row for row in _waited_rows(rows)
              if datetime.fromtimestamp(int(row["ts"]), zone).date() == today]
    if not todays:
        return {"median_seconds": None, "slowest": None}
    slowest = max(todays, key=lambda r: float(r["total_seconds"]))
    return {
        "median_seconds": median([float(r["total_seconds"]) for r in todays]),
        "slowest": {
            "path": str(slowest["path"]),
            "total_seconds": float(slowest["total_seconds"]),
            "time": _home_time(slowest["ts"]),
        },
    }


def _num(value: Any) -> str:
    return "0" if value is None else f"{float(value):g}"


def _table(heads: List[str], rows: List[List[str]]) -> str:
    return ("<table><tr>" + "".join(f"<th>{escape(head)}</th>" for head in heads) + "</tr>"
            + "".join("<tr>" + "".join(f"<td>{escape(cell)}</td>" for cell in row) + "</tr>" for row in rows)
            + "</table>")


def render_speed_page(project: str, hours: int = 24, language: str = "ru") -> Optional[str]:
    import home_page_runtime

    data = summary(project, hours)
    if data is None:
        return None
    lang = chat_honesty_runtime.template_language(language)
    words = PAGE_WORDS[lang]
    empty = f'<p class="time">{escape(words["empty"])}</p>'
    # The slowest answers lead the page: it is opened to see where the seconds went.
    slowest = [[_num(entry["total_seconds"]), _num(entry["stt_seconds"]), entry["path"],
                datetime.fromisoformat(entry["time"]).strftime("%d.%m. %H:%M")] for entry in data["slowest"]]
    paths = [[path, str(stats["count"]), _num(stats["median_seconds"]), _num(stats["p90_seconds"])]
             for path, stats in data["paths"].items()]
    body = (
        f'<section data-group="slowest"><h2>{escape(words["slowest"])}</h2>'
        + (_table([words[key] for key in ("seconds", "voice", "path", "time")], slowest) if slowest else empty)
        + f'</section><section data-group="paths"><h2>{escape(words["paths"].format(hours=hours))}</h2>'
        + (_table([words[key] for key in ("path", "count", "median", "p90")], paths) if paths else empty)
        + "</section>")
    return home_page_runtime.document_page(words["title"], body, lang, here="me")
