#!/usr/bin/env python3
"""What to put on and what to take along, from the forecast of the hours that were asked about.

Canonical owner for deterministic clothing advice for one time window:
what each person wears and what to take along. No model call is involved:
every item comes from the rules of the window (feels-like band, rain, wind, UV,
sunset). The window itself comes from the wording of the request, so
"в 15:00", "afternoon" and "morgen früh" select different hours.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

import chat_honesty_runtime as honesty

DEFAULT_PEOPLE = ["adult"]

WIND_GUSTS_KMH = 40
RAIN_PROB_PERCENT = 50
RAIN_MM = 1.0
UV_INDEX = 3
HAT_BELOW_C = 15.0

RAIN_CODES = set(range(51, 66)) | {80, 81, 82}
SNOW_CODES = set(range(71, 78)) | {85, 86}
FOG_CODES = {45, 48}

BANDS = [
    (24.0, "light"),
    (18.0, "tshirt"),
    (12.0, "jacket"),
    (6.0, "warm"),
    (0.0, "winter"),
]
COLD_BAND = "cold"

WORDS: Dict[str, Dict[str, Any]] = {
    "ru": {
        "weekdays": ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"],
        "parts": ["утром", "днём", "вечером"],
        "bands": {
            "light": ["лёгкая одежда"],
            "tshirt": ["футболка", "лёгкий слой"],
            "jacket": ["куртка"],
            "warm": ["тёплая куртка", "закрытая обувь"],
            "winter": ["зимняя куртка", "шапка", "перчатки"],
            "cold": ["зимняя куртка", "термобельё", "шапка", "перчатки"],
        },
        "labels": {
            "line_start": "Окно",
            "weather_now": "Сейчас погода",
            "until": "До",
            "until_tomorrow": "До завтра {time}",
            "no_rain": "без дождя",
            "rain_possible": "возможен дождь",
            "window": "в окне",
            "feels": "ощущается как",
            "rain": "дождь",
            "wind": "ветер",
            "gusts": "порывы",
            "uv": "УФ",
            "kmh": "км/ч",
            "mm": "мм",
            "after_sunset": "после заката темно",
            "take": "взять",
            "wear": "что надеть",
            "bullet": "•",
            "day_word": "днём",
            "night_word": "ночью",
            "rain_at": "в",
            "forecast_only_for": "прогноз только на {n} дней",
            "people": {"adult": "взрослый", "child": "ребёнок", "baby": "младший"},
            "address": {"adult": "Тебе", "child": "Ребёнку", "baby": "Малышу"},
            "dry": "сухо",
            "cloudy": "облачно",
            "fog": "туман",
            "snow": "снег",
            "wind_light": "слабый ветер",
            "wind_strong": "сильный ветер",
        },
        "baby_extra": "ещё один слой",
        "baby_items": ["комбинезон", "конверт", "плед в коляску"],
        "child_items": ["непромокаемые ботинки"],
        "child_rain_items": ["дождевые штаны"],
        "hat": "шапка",
        "sun_hat": "солнечная шляпа",
        "shade": "тень",
        "rain_jacket": "дождевик",
        "boots": "сапоги",
        "pram_cover": "дождевой чехол на коляску",
        "windproof": "ветрозащитный слой",
        "no_umbrella": "без зонта при сильном ветре 40 км/ч и выше",
        "sunscreen": "солнцезащитный крем",
        "sunglasses": "солнечные очки",
        "reflective": "световозвращающий элемент",
        "no_data": "данных о погоде нет",
        "failure": "прогноз недоступен",
        "season_label": "сезон",
        "season_advice": "обычно в это время года",
        "seasons": {
            "winter": {"name": "зима", "items": ["тёплая куртка", "шапка", "перчатки", "сапоги"]},
            "spring": {"name": "весна", "items": ["куртка", "дождевик", "сапоги"]},
            "summer": {"name": "лето", "items": ["лёгкая одежда", "солнцезащитный крем", "солнечные очки"]},
            "autumn": {"name": "осень", "items": ["куртка", "дождевик", "сапоги", "шапка"]},
        },
    },
    "de": {
        "weekdays": ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"],
        "parts": ["morgens", "nachmittags", "abends"],
        "bands": {
            "light": ["leichte Kleidung"],
            "tshirt": ["T-Shirt", "dünne Schicht"],
            "jacket": ["Jacke"],
            "warm": ["warme Jacke", "geschlossene Schuhe"],
            "winter": ["Winterjacke", "Mütze", "Handschuhe"],
            "cold": ["Winterjacke", "Thermoschicht", "Mütze", "Handschuhe"],
        },
        "labels": {
            "line_start": "Fenster",
            "weather_now": "Wetter jetzt",
            "until": "Bis",
            "until_tomorrow": "Bis morgen {time}",
            "no_rain": "ohne Regen",
            "rain_possible": "Regen möglich",
            "window": "im Fenster",
            "feels": "gefühlt",
            "rain": "Regen",
            "wind": "Wind",
            "gusts": "Böen",
            "uv": "UV",
            "kmh": "km/h",
            "mm": "mm",
            "after_sunset": "nach Sonnenuntergang dunkel",
            "take": "mitnehmen",
            "wear": "was anziehen",
            "bullet": "•",
            "day_word": "tagsüber",
            "night_word": "nachts",
            "rain_at": "um",
            "forecast_only_for": "Prognose nur für {n} Tage",
            "people": {"adult": "Erwachsener", "child": "Kind", "baby": "Baby"},
            "address": {"adult": "Dir", "child": "Dem Kind", "baby": "Dem Baby"},
            "dry": "trocken",
            "cloudy": "bewölkt",
            "fog": "Nebel",
            "snow": "Schnee",
            "wind_light": "leichter Wind",
            "wind_strong": "starker Wind",
        },
        "baby_extra": "eine Schicht mehr als für Erwachsene",
        "baby_items": ["Snowoverall", "Fußsack", "Decke für den Kinderwagen"],
        "child_items": ["wasserdichte Schuhe"],
        "child_rain_items": ["Regenhose"],
        "hat": "Mütze",
        "sun_hat": "Sonnenhut",
        "shade": "Schatten",
        "rain_jacket": "Regenjacke",
        "boots": "Stiefel",
        "pram_cover": "Regenhülle für den Kinderwagen",
        "windproof": "winddichte Schicht",
        "no_umbrella": "kein Schirm bei Windstärke ab 40 km/h",
        "sunscreen": "Sonnencreme",
        "sunglasses": "Sonnenbrille",
        "reflective": "Reflektor",
        "no_data": "keine Wetterdaten",
        "failure": "Wetterdaten nicht verfügbar",
        "season_label": "Jahreszeit",
        "season_advice": "für diese Jahreszeit allgemein",
        "seasons": {
            "winter": {"name": "Winter", "items": ["Winterjacke", "Mütze", "Handschuhe", "Stiefel"]},
            "spring": {"name": "Frühling", "items": ["Jacke", "Regenjacke", "Stiefel"]},
            "summer": {"name": "Sommer", "items": ["leichte Kleidung", "Sonnencreme", "Sonnenbrille"]},
            "autumn": {"name": "Herbst", "items": ["Jacke", "Regenjacke", "Stiefel", "Mütze"]},
        },
    },
    "en": {
        "weekdays": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
        "parts": ["in the morning", "in the afternoon", "in the evening"],
        "bands": {
            "light": ["light clothing"],
            "tshirt": ["t-shirt", "light layer"],
            "jacket": ["jacket"],
            "warm": ["warm jacket", "closed shoes"],
            "winter": ["winter jacket", "hat", "gloves"],
            "cold": ["winter jacket", "thermal layer", "hat", "gloves"],
        },
        "labels": {
            "line_start": "Window",
            "weather_now": "Weather now",
            "until": "Until",
            "until_tomorrow": "Until tomorrow {time}",
            "no_rain": "no rain",
            "rain_possible": "rain possible",
            "window": "in the window",
            "feels": "feels like",
            "rain": "rain",
            "wind": "wind",
            "gusts": "gusts",
            "uv": "UV",
            "kmh": "km/h",
            "mm": "mm",
            "after_sunset": "dark after sunset",
            "take": "take along",
            "wear": "who wears what",
            "bullet": "•",
            "day_word": "during the day",
            "night_word": "at night",
            "rain_at": "at",
            "forecast_only_for": "forecast only for {n} days",
            "people": {"adult": "adult", "child": "child", "baby": "baby"},
            "address": {"adult": "You", "child": "Your child", "baby": "The baby"},
            "dry": "dry",
            "cloudy": "cloudy",
            "fog": "fog",
            "snow": "snow",
            "wind_light": "light wind",
            "wind_strong": "strong wind",
        },
        "baby_extra": "one more layer than adults",
        "baby_items": ["snowsuit", "sleepsack", "pram blanket"],
        "child_items": ["waterproof shoes"],
        "child_rain_items": ["rain trousers"],
        "hat": "hat",
        "sun_hat": "sun hat",
        "shade": "shade",
        "rain_jacket": "rain jacket",
        "boots": "boots",
        "pram_cover": "pram cover",
        "windproof": "windproof layer",
        "no_umbrella": "no umbrella when gusts reach 40 km/h",
        "sunscreen": "sunscreen",
        "sunglasses": "sunglasses",
        "reflective": "reflective element",
        "no_data": "no weather data",
        "failure": "forecast unavailable",
        "season_label": "season",
        "season_advice": "generally for this season",
        "seasons": {
            "winter": {"name": "winter", "items": ["warm jacket", "hat", "gloves", "boots"]},
            "spring": {"name": "spring", "items": ["jacket", "rain jacket", "boots"]},
            "summer": {"name": "summer", "items": ["light clothing", "sunscreen", "sunglasses"]},
            "autumn": {"name": "autumn", "items": ["jacket", "rain jacket", "boots", "hat"]},
        },
    },
}

PARTS_OF_DAY = [
    (("утро", "утра", "утром", "morning", "früh", "vormittag", "vormittags", "morgens"), 8, 12),
    (("после обеда", "день", "дня", "днём", "afternoon", "nachmittag", "nachmittags"), 12, 18),
    (("вечер", "вечера", "вечером", "evening", "abend", "abends"), 18, 21),
]
TOMORROW_WORDS = ("завтра", "tomorrow", "morgen")
CLOCK_WORDS = ("в", "um", "at")
NOW_WORDS = ("сейчас", "теперь", "jetzt", "gerade", "now", "right now")

SEASON_OF_MONTH = {
    12: "winter", 1: "winter", 2: "winter",
    3: "spring", 4: "spring", 5: "spring",
    6: "summer", 7: "summer", 8: "summer",
    9: "autumn", 10: "autumn", 11: "autumn",
}


def words(language: Optional[str]) -> Dict[str, Any]:
    return WORDS.get(str(language or "ru"), WORDS["ru"])


def season_of(dt: Any) -> str:
    month = dt.month if isinstance(dt, datetime) else datetime.now(_tz(None)).month
    return SEASON_OF_MONTH[month]


def season_advice(dt: Any, language: Optional[str] = None) -> Dict[str, Any]:
    """General advice for the season, used when the forecast itself is not available."""
    wordbook = words(language)
    key = season_of(dt)
    season = wordbook["seasons"][key]
    items = list(dict.fromkeys(season["items"]))
    return {
        "season": key,
        "season_name": season["name"],
        "items": items,
        "summary": f"{wordbook['season_label']} {season['name']}: {wordbook['season_advice']} — {', '.join(items)}",
    }


def _sentence(text: Any) -> str:
    """The text as one plain sentence of the language: capital start, ending with a period."""
    t = " ".join(str(text or "").split()).strip()
    if not t:
        return ""
    t = t.rstrip(".!?")
    return f"{t[:1].upper()}{t[1:]}." if t else ""


def failure_answer(error: Any, dt: Any, language: Optional[str] = None,
                   source: Optional[str] = None) -> str:
    """What the person is shown when the forecast is not available.

    The first line is the plain sentence owned by `chat_honesty_runtime` (what failed now and
    what the person can do), the second is the general advice for the season. The machine words
    of `error` never reach the person: they stay in the tool result and in the execution journal.
    `source` is what the caller knows it failed to read; without it the error text names it.
    """
    what = honesty.source_of(error, language) if not source else str(source)
    phrase = honesty.public_failure_phrase(language, what)
    advice = season_advice(dt, language)
    return f"{_sentence(phrase)}\n{_sentence(advice['summary'])}"


def band(feels_like: float) -> str:
    for limit, key in BANDS:
        if feels_like >= limit:
            return key
    return COLD_BAND


def _tz(tz: Optional[Any]) -> ZoneInfo:
    if isinstance(tz, ZoneInfo):
        return tz
    import weather_runtime  # it imports this module

    return ZoneInfo(str(tz or weather_runtime.timezone()))


def to_dt(value: Any, tz: ZoneInfo) -> Optional[datetime]:
    if isinstance(value, dict):
        value = value.get("start")
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=tz)
    text = str(value or "").strip()
    if not text:
        return None
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=tz)


def parse_window(message: Optional[str], now: Any = None, tz: Any = None) -> tuple:
    """The asked time window: the asked day, a named part of it, a clock time, else the next 3 hours."""
    zone = _tz(tz)
    start_now = to_dt(now, zone) or datetime.now(zone)
    text = str(message or "").lower()

    clock = re.search(r"\b(\d{1,2}):(\d{2})\b", text)
    if not clock:
        clock = re.search(r"\b(?:%s)\s+(\d{1,2})\b" % "|".join(CLOCK_WORDS), text)
    if clock:
        start = start_now.replace(hour=int(clock.group(1)), minute=0, second=0, microsecond=0)
        if start < start_now:
            start = start + timedelta(days=1)
        return start, start + timedelta(hours=3)

    asked_day = _asked_day(text, start_now)
    for keys, first, last in PARTS_OF_DAY:
        if any(_whole_word(text, key) and not _in_relative_phrase(text, key) for key in keys):
            day = asked_day or start_now
            if asked_day is None and day.hour >= last:
                day = day + timedelta(days=1)
            start = day.replace(hour=first, minute=0, second=0, microsecond=0)
            end = day.replace(hour=last, minute=0, second=0, microsecond=0)
            return start, end

    if asked_day is not None:
        start = asked_day
        end = start.replace(hour=23, minute=59, second=0, microsecond=0)
        return start, end

    return start_now, start_now + timedelta(hours=3)


def names_a_time(message: Optional[str], now: Any = None, tz: Any = None) -> bool:
    """Whether the message says when: a day, a part of one, a clock time or this moment."""
    zone = _tz(tz)
    base = to_dt(now, zone) or datetime.now(zone)
    return any(_whole_word(str(message or "").lower(), word) for word in NOW_WORDS) \
        or parse_window(message, base, zone) != (base, base + timedelta(hours=3))


# The day the person asked about. Whole words only: "сегодня" must not be read as "дня".
DAY_WORD_OFFSETS = [
    (2, ("послезавтра", "übermorgen", "overmorgen", "day after tomorrow")),
    (1, TOMORROW_WORDS),
    (0, ("сегодня", "heute", "today")),
]
WEEKDAY_WORDS = [
    ("понедельник", "понедельника", "понедельнику", "понедельником", "monday", "montag"),
    ("вторник", "вторника", "вторнику", "вторником", "tuesday", "dienstag"),
    ("среда", "среды", "среду", "средой", "wednesday", "mittwoch"),
    ("четверг", "четверга", "четвергу", "четвергом", "thursday", "donnerstag"),
    ("пятница", "пятницы", "пятницу", "пятницей", "friday", "freitag"),
    ("суббота", "субботы", "субботу", "субботой", "saturday", "samstag", "sonnabend"),
    ("воскресенье", "воскресенья", "воскресенье", "воскресенью", "воскресеньем", "sunday", "sonntag"),
]
WEEKEND_WORDS = ("выходные", "выходных", "выходным", "выходное", "weekend", "wochenende")
WEEKEND_FIRST_WEEKDAY = 5


def _whole_word(text: str, word: str) -> bool:
    return re.search(r"\b%s\b" % re.escape(word), text) is not None


def _start_of_day(day: datetime) -> datetime:
    return day.replace(hour=0, minute=0, second=0, microsecond=0)


# «через N дней» / «in N Tagen»: the phrase itself names the day, so the day noun here
# is a count, not the part of the day «день/дня», and a week noun counts as 7 days per unit.
NUMERAL_WORDS = {
    "один": 1, "два": 2, "три": 3, "четыре": 4, "пять": 5, "шесть": 6,
    "семь": 7, "восемь": 8, "девять": 9, "десять": 10,
    "eins": 1, "zwei": 2, "drei": 3, "vier": 4, "fünf": 5, "sechs": 6,
    "sieben": 7, "acht": 8, "neun": 9, "zehn": 10,
}
RELATIVE_PREFIXES = ("через", "in")
RELATIVE_DAY_NOUNS = ("день", "дня", "дней", "tag", "tagen")
RELATIVE_WEEK_NOUNS = ("неделя", "недели", "неделю", "недель", "woche", "wochen")
WEEK_DAYS = 7


def _numeral_value(raw: str) -> Optional[int]:
    if raw.isdigit():
        return int(raw)
    return NUMERAL_WORDS.get(raw)


RELATIVE_NUMERAL = r"(?:\d{1,2}|(?:%s))" % "|".join(NUMERAL_WORDS)
RELATIVE_PREFIX = "|".join(RELATIVE_PREFIXES)
RELATIVE_FLAGS = re.IGNORECASE | re.UNICODE
RELATIVE_DAY_RE = r"\b(?:%s)\s+(%s)\s+(%s)\b" % (RELATIVE_PREFIX, RELATIVE_NUMERAL, "|".join(RELATIVE_DAY_NOUNS))
RELATIVE_WEEK_RE = r"\b(?:%s)\s+(%s)\s+(%s)\b" % (RELATIVE_PREFIX, RELATIVE_NUMERAL, "|".join(RELATIVE_WEEK_NOUNS))


def _relative_offset_days(text: str) -> Optional[int]:
    """Days the phrase «через N дней» / «in N Tagen» adds to the base; whole words only."""
    match = re.search(RELATIVE_DAY_RE, text, RELATIVE_FLAGS)
    if match:
        return _numeral_value(match.group(1).lower())
    match = re.search(RELATIVE_WEEK_RE, text, RELATIVE_FLAGS)
    if match:
        return _numeral_value(match.group(1).lower()) * WEEK_DAYS
    return None


def _in_relative_phrase(text: str, word: str) -> bool:
    """A word that belongs to «через N дня» is the count, not the part of the day «день/дня»."""
    match = re.search(RELATIVE_DAY_RE, text, RELATIVE_FLAGS)
    return match is not None and match.group(2).lower() == word


def _asked_day(text: str, base: datetime) -> Optional[datetime]:
    """The asked day as the start of that day, or None when the message names no day."""
    for offset, words in DAY_WORD_OFFSETS:
        if any(_whole_word(text, word) for word in words):
            return _start_of_day(base + timedelta(days=offset))
    offset = _relative_offset_days(text)
    if offset is not None:
        return _start_of_day(base + timedelta(days=offset))
    for index, words in enumerate(WEEKDAY_WORDS):
        if any(_whole_word(text, word) for word in words):
            return _start_of_day(base + timedelta(days=(index - base.weekday()) % 7))
    if any(_whole_word(text, word) for word in WEEKEND_WORDS):
        return _start_of_day(base + timedelta(days=(WEEKEND_FIRST_WEEKDAY - base.weekday()) % 7))
    date = re.search(r"\b(\d{1,2})\.(\d{1,2})\b", text)
    if date:
        day, month = int(date.group(1)), int(date.group(2))
        for year in (base.year, base.year + 1):
            try:
                asked = datetime(year, month, day, tzinfo=base.tzinfo)
            except ValueError:
                break
            if asked.date() >= base.date():
                return _start_of_day(asked)
    if any(_whole_word(text, word) for word in RELATIVE_WEEK_NOUNS):
        return _start_of_day(base + timedelta(days=WEEK_DAYS))
    return None


def asked_day(message: Optional[str], now: Any = None, tz: Any = None) -> Optional[datetime]:
    """The day the person asked about, as the start of that day, or None."""
    zone = _tz(tz)
    base = to_dt(now, zone) or datetime.now(zone)
    return _asked_day(str(message or "").lower(), base)


def weekend_days(text, base, tz: Any = None) -> List[datetime]:
    """The weekend days still ahead of the base, as start-of-day datetimes, in order.

    Saturday gives both days, Sunday gives only that Sunday, a weekday gives the next
    weekend. Days already past are not named.
    """
    zone = _tz(tz)
    start = to_dt(base, zone)
    if start is None:
        return []
    low = str(text or "").lower()
    if not any(_whole_word(low, word) for word in WEEKEND_WORDS):
        return []
    base_day = _start_of_day(start)
    weekend_start = base_day - timedelta(days=base_day.weekday()) + timedelta(days=WEEKEND_FIRST_WEEKDAY)
    days = [weekend_start, weekend_start + timedelta(days=1)]
    ahead = [d for d in days if d.date() >= base_day.date()]
    if not ahead:
        next_week = timedelta(days=WEEK_DAYS)
        ahead = [weekend_start + next_week, weekend_start + next_week + timedelta(days=1)]
    return ahead


def _hour_dt(hour: Dict[str, Any], zone: ZoneInfo) -> Optional[datetime]:
    return to_dt(hour.get("time"), zone)


def _hour_value(hour: Dict[str, Any], *keys) -> Optional[float]:
    for key in keys:
        value = hour.get(key)
        if isinstance(value, (int, float)):
            return float(value)
    return None


def _window_stats(hours: List[Dict[str, Any]], forecast: Dict[str, Any], zone: ZoneInfo) -> Dict[str, Any]:
    days = [d for d in (forecast.get("days") or []) if isinstance(d, dict)]
    sunset = None
    if days:
        sunset = to_dt(days[0].get("sunset"), zone)
    rain_hour = max(hours, key=lambda h: _hour_value(h, "precipitation_probability", "rain_prob") or 0.0)
    return {
        "feels_min": min((_hour_value(h, "feels_like", "apparent_temperature") or 0.0) for h in hours),
        "feels_max": max((_hour_value(h, "feels_like", "apparent_temperature") or 0.0) for h in hours),
        "rain_prob": max((_hour_value(h, "precipitation_probability", "rain_prob") or 0.0) for h in hours),
        "rain_mm": max((_hour_value(h, "precipitation", "rain_mm") or 0.0) for h in hours),
        "wind": max((_hour_value(h, "wind_speed_10m", "wind") or 0.0) for h in hours),
        "gusts": max((_hour_value(h, "wind_gusts_10m", "gusts") or 0.0) for h in hours),
        "uv": max((_hour_value(h, "uv_index", "uv") or 0.0) for h in hours),
        "sunset": sunset,
        "hour": rain_hour,
        "rain_hour": _hour_dt(rain_hour, zone),
    }


def _empty_stats() -> Dict[str, Any]:
    return {"feels_min": 0.0, "feels_max": 0.0, "rain_prob": 0.0, "rain_mm": 0.0,
            "wind": 0.0, "gusts": 0.0, "uv": 0.0, "sunset": None, "hour": None, "rain_hour": None}


def _worst_day(entries: List[tuple]) -> tuple:
    """The day whose rules decide the advice: more rules of rain/wind/uv, tie by bigger rain chance."""
    return max(entries, key=lambda e: (sum(1 for rule in ("rain", "wind", "uv") if e[2][rule]), e[1]["rain_prob"]))


def _rules(stats: Dict[str, Any], has_hours: bool) -> Dict[str, bool]:
    if not has_hours:
        return {"rain": False, "wind": False, "uv": False, "after_sunset": False}
    return {
        "rain": stats["rain_prob"] >= RAIN_PROB_PERCENT or stats["rain_mm"] >= RAIN_MM,
        "wind": stats["gusts"] >= WIND_GUSTS_KMH,
        "uv": stats["uv"] >= UV_INDEX,
        "after_sunset": bool(stats["after_sunset"]),
    }


def _layers(wordbook: Dict[str, Any], key: str, person: str, stats: Dict[str, Any], rules: Dict[str, bool]) -> List[str]:
    items = list(wordbook["bands"][key])
    if person == "baby":
        items.append(wordbook["baby_extra"])
        if key in ("warm", "winter", COLD_BAND) or rules["rain"]:
            items.extend(wordbook["baby_items"])
    if person == "child":
        items.extend(wordbook["child_items"])
        if rules["rain"]:
            items.extend(wordbook["child_rain_items"])
    if person in ("baby", "child") and stats["feels_min"] < HAT_BELOW_C:
        items.append(wordbook["hat"])
    if rules["wind"]:
        items.append(wordbook["windproof"])
    if rules["uv"]:
        items.append(wordbook["sun_hat"])
        items.append(wordbook["shade"])
    return list(dict.fromkeys(items))


def _take_along(wordbook: Dict[str, Any], people: List[str], stats: Dict[str, Any], rules: Dict[str, bool]) -> List[str]:
    items: List[str] = []
    if rules["rain"]:
        items.append(wordbook["rain_jacket"])
        items.append(wordbook["boots"])
        if "baby" in people:
            items.append(wordbook["pram_cover"])
    if rules["wind"]:
        items.append(wordbook["no_umbrella"])
    if rules["uv"]:
        items.append(wordbook["sunscreen"])
        items.append(wordbook["sunglasses"])
    if rules["after_sunset"]:
        items.append(wordbook["reflective"])
    return items


def _number(value: Optional[float]) -> str:
    """Whole value for a human answer: no decimal degrees, no decimal percent."""
    if value is None:
        return "?"
    n = round(float(value))
    return f"{n:+d}" if n else "0"


def _whole_day_window(start_dt: datetime, end_dt: datetime) -> bool:
    """The window is the whole calendar day: from 00:00 to the end of that day."""
    if start_dt.hour != 0:
        return False
    return (end_dt.hour == 23 and end_dt.minute == 59) or end_dt == start_dt + timedelta(days=1)


def _part_word(wordbook: Dict[str, Any], start_dt: datetime) -> str:
    parts = wordbook.get("parts") or []
    for index, (_, first, last) in enumerate(PARTS_OF_DAY):
        if parts and first <= start_dt.hour < last:
            return parts[index]
    labels = wordbook["labels"]
    return labels["night_word"] if start_dt.hour < 6 or start_dt.hour >= 21 else labels["day_word"]


def _capital(line: str) -> str:
    """The first letter at the start of the line and after a period, in every language.
    The wordbook is not retranslated — the capital is applied when the line is built."""
    return re.sub(r"(^|\.\s+)([a-zа-яäöü])", lambda m: m.group(1) + m.group(2).upper(), line)


def _day_line(wordbook: Dict[str, Any], day_dt: datetime, start_dt: datetime, end_dt: datetime,
             stats: Dict[str, Any], rules: Dict[str, bool], day_row: Optional[Dict[str, Any]],
             answered_days: int, whole_day: bool) -> str:
    """The answer line of the asked day: the numbers of that day, never the numbers of now."""
    labels = wordbook["labels"]
    head = f"{wordbook['weekdays'][day_dt.weekday()]}, {day_dt.day:02d}.{day_dt.month:02d}"
    if day_row is None:
        return _capital(f"{head}: {wordbook['no_data']}, {labels['forecast_only_for'].format(n=answered_days)}")
    if whole_day:
        top = f"{labels['day_word']} {_number(day_row.get('temp_max'))} °C, " \
              f"{labels['night_word']} {_number(day_row.get('temp_min'))} °C"
    else:
        top = f"{_part_word(wordbook, start_dt)} {_number(stats['feels_max'])} °C"
    line = f"{head}: {top}"
    if stats.get("hour"):
        condition = _condition(wordbook, stats["hour"], stats["rain_mm"])
        line += f", {condition}, {_wind_word(wordbook, rules)}."
        rain_part = _rain_part(labels, rules, condition)
        chance = f"{rain_part} ({round(stats['rain_prob'])} %)"
        if rules["rain"] and stats.get("rain_hour"):
            chance += f" {labels['rain_at']} {stats['rain_hour'].strftime('%H:%M')}"
        if not whole_day:
            chance = f"{labels['until']} {end_dt.strftime('%H:%M')} {chance}"
        if rules["after_sunset"]:
            chance += f", {labels['after_sunset']}"
        line += f" {chance}."
    else:
        line += "."
    return _capital(line)


def _condition(wordbook: Dict[str, Any], hour: Dict[str, Any], rain_mm: Optional[float]) -> str:
    labels = wordbook["labels"]
    code = hour.get("weather_code")
    if isinstance(code, (int, float)):
        code = int(code)
        if code in SNOW_CODES:
            return labels["snow"]
        if code in FOG_CODES:
            return labels["fog"]
        if code in RAIN_CODES:
            return labels["rain"]
        if not rain_mm:
            return labels["dry"] if code in {0, 1} else labels["cloudy"]
    return labels["dry"] if not rain_mm else labels["rain"]


def _rain_part(labels: Dict[str, Any], rules: Dict[str, bool], condition: str) -> str:
    """Never "rain, light wind. No rain (20 %)": a few drops need no umbrella, but they are rain."""
    return labels["rain_possible" if rules.get("rain") or condition == labels["rain"] else "no_rain"]


def _wind_word(wordbook: Dict[str, Any], rules: Dict[str, bool]) -> str:
    labels = wordbook["labels"]
    return labels["wind_strong"] if rules.get("wind") else labels["wind_light"]


def _until(wordbook: Dict[str, Any], start_dt: datetime, end_dt: datetime) -> str:
    """Where the window ends. «Until 22:43», said at 22:43, needs the word tomorrow."""
    labels = wordbook["labels"]
    clock = end_dt.strftime("%H:%M")
    if clock != "00:00" and end_dt.date() == start_dt.date() + timedelta(days=1):
        return labels["until_tomorrow"].format(time=clock)
    return f"{labels['until']} {clock}"


def _weather_line(wordbook: Dict[str, Any], hour: Optional[Dict[str, Any]], start_dt: datetime, end_dt: datetime,
                  rules: Dict[str, bool], rain_chance: Optional[float], sunset: Optional[datetime] = None) -> str:
    labels = wordbook["labels"]
    if hour is None:
        return f"{labels['weather_now']}: {wordbook['no_data']}"
    mm = _hour_value(hour, "precipitation", "rain_mm")
    prob = _hour_value(hour, "precipitation_probability", "rain_prob")
    condition = _condition(wordbook, hour, mm)
    if prob is not None:
        condition = f"{condition} ({round(prob)} %)"
    parts = [
        _number(_hour_value(hour, "temperature_2m")),
        f"{labels['feels']} {_number(_hour_value(hour, 'feels_like', 'apparent_temperature'))}",
        condition,
        _wind_word(wordbook, rules),
    ]
    line = f"{labels['weather_now']}: {parts[0]} °C, " + ", ".join(parts[1:]) + "."
    if rain_chance is not None:
        rain_part = _rain_part(labels, rules, _condition(wordbook, hour, mm))
        window = f"{_until(wordbook, start_dt, end_dt)} {rain_part} ({round(rain_chance)} %)"
        if rules.get("after_sunset") and not (sunset and start_dt >= sunset):
            window += f", {labels['after_sunset']}"
        line += f" {window}."
    return line


def advise(
    forecast: Dict[str, Any],
    start: Any = None,
    end: Any = None,
    people: Optional[List[str]] = None,
    language: Optional[str] = None,
    timezone: Optional[Any] = None,
    day: Any = None,
) -> Dict[str, Any]:
    """Deterministic advice for the asked window: summary, per_person, take_along."""
    forecast = forecast or {}
    lang = str(language or "ru") if str(language or "ru") in WORDS else "ru"
    wordbook = words(lang)
    zone = _tz(timezone)
    people = [str(p) for p in (people or DEFAULT_PEOPLE)]

    window = start if isinstance(start, dict) else None
    start_dt = to_dt(window.get("start") if window else start, zone)
    end_dt = to_dt(window.get("end") if window else end, zone)
    if start_dt is None or end_dt is None:
        default = parse_window(str(forecast.get("message") or ""), datetime.now(zone), zone)
        start_dt = start_dt or default[0]
        end_dt = end_dt or default[1]

    hours = [h for h in (forecast.get("hours") or []) if isinstance(h, dict)]
    forecast_days = [d for d in (forecast.get("days") or []) if isinstance(d, dict)]
    window_hours = [h for h in hours if (h_dt := _hour_dt(h, zone)) and start_dt <= h_dt <= end_dt]

    raw_days = day if isinstance(day, (list, tuple)) else [day]
    named_days = [d for d in (to_dt(raw, zone) for raw in raw_days) if d is not None]

    if len(named_days) > 1:
        entries = []
        for day_dt in named_days:
            day_hours = [h for h in hours if (h_dt := _hour_dt(h, zone)) and _start_of_day(h_dt) == day_dt]
            day_row = next((d for d in forecast_days if str(d.get("date")) == day_dt.strftime("%Y-%m-%d")), None)
            stats = _window_stats(day_hours, forecast, zone) if day_hours else _empty_stats()
            if day_row is not None:
                day_sunset = to_dt(day_row.get("sunset"), zone)
                if day_sunset:
                    stats["sunset"] = day_sunset
            stats["after_sunset"] = bool(stats.get("sunset")) and (day_dt + timedelta(days=1)) > stats.get("sunset")
            entries.append((day_dt, stats, _rules(stats, bool(day_hours)), day_row, bool(day_hours)))
        worst = _worst_day(entries)
        labels = wordbook["labels"]
        summary = "\n".join(_day_line(wordbook, entry[0], entry[0], entry[0] + timedelta(days=1),
                                      entry[1], entry[2], entry[3], len(forecast_days), True) for entry in entries)
        key = band(worst[1]["feels_min"]) if worst[4] else ""
        per_person = {}
        for person in people:
            layers = _layers(wordbook, key, person, worst[1], worst[2]) if worst[4] else []
            name = labels["people"].get(person, person)
            per_person[person] = {"name": name, "address": labels["address"].get(person, name),
                                  "layers": layers, "note": wordbook["baby_extra"] if person == "baby" else ""}
        return {"summary": summary, "per_person": per_person,
                "take_along": _take_along(wordbook, people, worst[1], worst[2]), "current_line": None}

    asked = (named_days[0] if named_days else None) or (start_dt if _whole_day_window(start_dt, end_dt) else None)
    whole_day = asked is not None and _whole_day_window(start_dt, end_dt)
    day_row = next((d for d in forecast_days if str(d.get("date")) == (asked or start_dt).strftime("%Y-%m-%d")), None) if asked else None
    if not window_hours and hours and (asked is None or day_row is not None):
        nearest = min(hours, key=lambda h: abs((_hour_dt(h, zone) - start_dt).total_seconds()))
        window_hours = [nearest]

    stats = _window_stats(window_hours, forecast, zone) if window_hours else _empty_stats()
    if day_row is not None:
        day_sunset = to_dt(day_row.get("sunset"), zone)
        if day_sunset:
            stats["sunset"] = day_sunset
    stats["after_sunset"] = bool(stats.get("sunset")) and end_dt > stats["sunset"]
    rules = _rules(stats, bool(window_hours))
    key = band(stats["feels_min"]) if window_hours else ""

    per_person = {}
    labels = wordbook["labels"]
    for person in people:
        layers = _layers(wordbook, key, person, stats, rules) if window_hours else []
        name = labels["people"].get(person, person)
        per_person[person] = {
            "name": name,
            "address": labels["address"].get(person, name),
            "layers": layers,
            "note": wordbook["baby_extra"] if person == "baby" else "",
        }

    take_along = _take_along(wordbook, people, stats, rules)

    now_hour = forecast.get("now") if isinstance(forecast.get("now"), dict) else None
    current_line = None
    if asked is not None:
        summary = _day_line(wordbook, asked, start_dt, end_dt, stats, rules, day_row, len(forecast_days), whole_day)
        if day_row is None and now_hour is not None:
            current_line = _weather_line(wordbook, now_hour, start_dt, end_dt, rules, None)
    else:
        source = now_hour or (window_hours[0] if window_hours else None)
        summary = _weather_line(wordbook, source, start_dt, end_dt, rules,
                                stats["rain_prob"] if window_hours else None, stats.get("sunset"))

    return {"summary": summary, "per_person": per_person, "take_along": take_along, "current_line": current_line}


def format_answer(advice: Dict[str, Any], language: Optional[str] = None) -> str:
    """Short human answer: the weather now, one bullet per person, then what to take along."""
    wordbook = words(language)
    labels = wordbook["labels"]
    lines = [advice.get("summary") or ""]
    if advice.get("current_line"):
        lines.append(advice["current_line"])
    people = advice.get("per_person") or {}
    for name, info in people.items():
        items = [item for item in (info.get("layers") or []) if item]
        if items:
            address = info.get("address") or info.get("name") or name
            lines.append(f"{labels['bullet']} {address}: {', '.join(items)}.")
    take_along = advice.get("take_along") or []
    if take_along:
        lines.append(f"{labels['take'].capitalize()}: {', '.join(take_along)}.")
    return "\n".join(line for line in lines if line)
