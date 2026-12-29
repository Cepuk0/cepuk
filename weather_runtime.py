#!/usr/bin/env python3
"""The weather: the forecast from Open-Meteo, the place of the home, and advice on clothing.

Canonical owner for the weather forecast read (Open-Meteo) and for the chat tool
`weather_outfit`: the forecast of a time window plus the deterministic clothing
advice from `clothing_runtime`. No model call is involved — the answer is built
from the numbers of the forecast.

Cache: one entry per (lat, lon, hours) key under the files mount, TTL 1800 s.
Every failure is returned as {"ok": False, "error": ...}, never raised.
"""

from __future__ import annotations

import datetime as dt
import json
import re
import time
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, Optional, Tuple
from zoneinfo import ZoneInfo

import requests

import cepuk_settings_runtime
import clothing_runtime as cl
import family_runtime
import main_time_runtime
import tts_runtime
from execution_observability_runtime import emit_execution_event
from infra.tools import _get_root
from tool_validation_weather_runtime import validate_weather_action

DEFAULT_URL = "https://api.open-meteo.com/v1/forecast"
PLACES_URL = "https://geocoding-api.open-meteo.com/v1/search"
# Neutral defaults only: the owner's coordinates live in config/cepuk.yaml.
DEFAULT_LAT: Optional[float] = None
DEFAULT_LON: Optional[float] = None

CITY_NOT_SET = "weather city not set"

CACHE_TTL_SECONDS = 1800
CACHE_DIR = "weather"
CACHE_FILE = "cache.json"
PLACE_FILE = "place.json"
BIG_TOWN = 100_000  # people: such a town is surely the one that was meant
SMALL_TOWN = 1_000  # a guess about the ending of a name must lead at least to such a town
RU_NAME_ENDINGS = ("а", "я", "ь", "й", "ы", "и", "о")
HOME = "home"  # what the model writes for the home itself
HOME_WORDS = (HOME, "дом", "дома", "zuhause", "zu hause", "at home")
MAX_PLACES = 3
FOLLOWUP_FILE = "followup_answers.json"
FOLLOWUP_MAX_CHARS = 80
FOLLOWUP_MAX_AGE_SECONDS = 300
REQUEST_TIMEOUT = 15
FIRST_TRY_TIMEOUT = 5  # an answer normally takes far under a second; a lost one is asked for again
BUSY_STATUSES = (502, 503, 504)  # the weather service is overloaded for a moment
BUSY_PAUSES = (0.7, 1.5)  # seconds before each new try
MAX_HOURS = 48

HOURLY_FIELDS = (
    "time",
    "temperature_2m",
    "apparent_temperature",
    "precipitation_probability",
    "precipitation",
    "wind_speed_10m",
    "wind_gusts_10m",
    "uv_index",
    "weather_code",
)
DAILY_FIELDS = (
    "time",
    "temperature_2m_max",
    "temperature_2m_min",
    "sunrise",
    "sunset",
)
DAY_ALIASES = {"temperature_2m_max": "temp_max", "temperature_2m_min": "temp_min"}

# Whole words that name the forecast or the clothes for it, and the shape of asking. Only a short
# message with both is answered here at once; what merely mentions the weather is for the model.
_WEATHER_WORDS = re.compile(
    r"\b(?:погод(?:а|е|у|ы|ой|ка|ку)|прогноз\w*|(?:на|о)деть(?:ся)?|одевать(?:ся)?|надевать"
    r"|wetter\w*|anziehen|weather|forecast|wear)\b")
# Rain and snow alone say little («does rain harm the table?»): they need a day or a "will it".
_RAIN_WORDS = re.compile(
    r"\b(?:дожд[ьяе]\w*|снег|мороз|regen|regnet|regnen|schneit|schneien|rain|raining|snow|snowing)\b")
_SOON_WORDS = re.compile(
    r"\b(?:будет|сейчас|сегодня|завтра|послезавтра|wird|es|heute|morgen|will it|is it|today|tonight"
    r"|tomorrow)\b")
_ASKING_WORDS = re.compile(
    r"\b(?:как\w*|что|чего|будет|сколько|скажи\w*|расскажи\w*|покажи\w*|дай\w*|узнай\w*"
    r"|wie|was|wird|gibt|kommt|sag|zeig|brauch\w*"
    r"|what|what's|whats|how|how's|will|is|tell|show|give|should)\b")
# The other words of a plain question about the weather at home. A question with any word that is
# not here («in Madrid», «у бабушки») may be about another place, so the model reads it first.
_PLAIN_WORDS = frozenset("""
а и или ли же ну там тут то это на в во с со по к ко до от для о об у за из не нет да мне нам меня нас мы я ты вы ребенку
детям пожалуйста привет cepuk улице улицу двор дворе дома днем ночью ночь утро вечер день дня дней неделю неделе неделя
следующую следующей следующие этой эту ближайшие ближайшее время час часа часов скоро потом теперь надо нужно ли зонт
зонтик куртка куртку шапка шапку тепло холодно жарко ветер солнце градусов температура дождь снег мороз идет пойдет
про дням днях взять брать собой вещи может можно можешь прогулка прогулку прогулке гулять садик школу
der die das den dem ein eine einen und oder denn mal bitte ich wir du ihr mir uns man soll sollen sollte muss kann
ist sind werden heute jetzt gerade draußen im am an auf für mit zu um bei nach bis von es so noch hallo tag tage tagen
nacht nachts mittag früh spät woche wochen nächste nächsten nächster diese dieser kommenden uhr stunden bald später jacke
schirm regenschirm mütze warm kalt heiß windig wind sonne sonnig grad temperatur regen schnee kinder kind haben hat an
welches welche welchen über mitnehmen spaziergang rausgehen kita schule zieh ziehe ziehen
the a an of for to in on at do does i we my me us it be going go get today now right outside like please hi hello next
this week day days night tonight later soon hour hours need take bring umbrella coat jacket hat warm cold hot windy sunny
sun temperature degrees kids child are and or there any
about with walk school can you
""".split())
_QUESTION_MAX_WORDS = 16
_QUESTION_BARE_WORDS = 3

# A complaint is about what the agent itself said or sent, not about the forecast. The
# weather word in such a message is the topic of the complaint, so it must not decide.
# The classes are word classes, not the sentences of a test.
COMPLAINT_SELF_WORDS = (
    "ты", "вы", "тебя", "тебе", "вас", "вам",
    "du", "dich", "dir", "dein", "deine", "deinen", "ihr", "ihre", "sie",
    "you", "your",
)
# Only what the agent already said or sent: past forms and the habitual 2nd person,
# not an imperative request («скажи погоду») which stays a real question.
COMPLAINT_SAID_STEMS = (
    "сказал", "сказала", "сказали", "сказан", "говорил", "говорила", "говоришь",
    "ответил", "ответила", "ответили", "отвечаешь",
    "прислал", "прислала", "присыла", "присылал", "написал", "написала", "пишешь",
    "сообщил", "сообщала", "обещал", "обещала", "напомнил", "назвал", "назвала",
    "путаешь", "пута",
    "gesagt", "geantwortet", "geschickt", "geschrieben", "antwortete",
    "said", "told", "send", "sent", "wrote",
)
COMPLAINT_BAD_STEMS = (
    "ерунд", "чушь", "бред", "неправильн", "неправда", "не то", "не тот", "не верн",
    "ошибк", "глупост", "дурь", "несообразн",
    "falsch", "wrong", "nonsense", "unsinn", "quatsch", "mistake",
)
COMPLAINT_REASON_WORDS = (
    "почему", "зачем", "why", "warum", "wieso",
)
COMPLAINT_AGAIN_WORDS = (
    "опять", "снова", "в который раз", "again", "wieder",
)
COMPLAINT_ANSWER_ITSELF = (
    "что за", "то что ты", "то, что ты", "про это", "об этом", "за что",
    "was für", "deine antwort", "this answer", "what is this",
)


# No city was configured: the gate asks the owner for it instead of inventing a town.
_CITY_ASK = {
    "ru": "Я ещё не знаю, где твой дом. Скажи мне город, например «мы живём в Лейпциге», — "
          "и я сразу расскажу погоду и что надеть.",
    "de": "Ich weiß noch nicht, wo ihr wohnt. Sag mir den Ort, zum Beispiel „Wir wohnen in "
          "Leipzig“, dann erzähle ich gleich vom Wetter und was ihr anziehen könnt.",
    "en": "I do not know where your home is yet. Tell me the town, for example “we live in "
          "Leipzig”, and I will tell you the weather and what to wear.",
}
_PLACE_SAVED = {
    "ru": "Запомнил, твой дом: {place}. Если это не тот город, назови его вместе со страной.",
    "de": "Gemerkt, ihr wohnt hier: {place}. Falls das der falsche Ort ist, nenn ihn mir mit dem Land.",
    "en": "I will remember your home: {place}. If this is the wrong town, name it with its country.",
}
_PLACE_KNOWN = {
    "ru": "Твой дом: {place}. Если это уже не так, назови мне новый город.",
    "de": "Ihr wohnt hier: {place}. Falls das nicht mehr stimmt, nenn mir den neuen Ort.",
    "en": "Your home: {place}. If that is no longer right, tell me the new town.",
}
_PLACE_UNKNOWN = {
    "ru": "Город «{place}» я не нашёл. Напиши его ещё раз, можно вместе со страной.",
    "de": "Den Ort „{place}“ habe ich nicht gefunden. Schreib ihn bitte noch einmal, gern mit dem Land.",
    "en": "I could not find the town “{place}”. Please write it again, with its country if you like.",
}
_PLACE_NO_ANSWER = {
    "ru": "Сейчас не получилось проверить город: нет связи со службой погоды. Попробуй чуть позже.",
    "de": "Ich konnte den Ort gerade nicht prüfen, der Wetterdienst antwortet nicht. Versuch es bitte später.",
    "en": "I could not check the town just now, the weather service does not answer. Please try again later.",
}
_WEATHER_WORD = {"ru": "какая сейчас погода?", "de": "Wie ist das Wetter jetzt?",
                 "en": "what is the weather now?"}


def timezone() -> str:
    """The timezone the forecast is spoken in: the owner's setting, else the system zone."""
    tz = cepuk_settings_runtime.timezone_name()
    if tz:
        try:
            ZoneInfo(tz)
            return tz
        except Exception:
            pass
    return cepuk_settings_runtime.system_timezone()


def _config_url() -> str:
    return (cepuk_settings_runtime.model_url("weather") or DEFAULT_URL).strip()


def home_place(project: str = "agent_core") -> Dict[str, Any]:
    """The place the forecast is taken for: the town said in the chat, else the settings;
    unset when neither names one."""
    try:
        said = json.loads(place_path(project).read_text(encoding="utf-8"))
        return {"lat": float(said["lat"]), "lon": float(said["lon"]), "name": str(said["name"])}
    except (OSError, ValueError, KeyError, TypeError):
        pass
    place = cepuk_settings_runtime.home_place()
    return {"lat": place.get("lat"), "lon": place.get("lon"), "name": place.get("name") or ""}


def place_path(project: str = "agent_core") -> Path:
    return _get_root(project, "files") / CACHE_DIR / PLACE_FILE


def said_home(project: str = "agent_core") -> str:
    """The home as the person named it in the chat, in full; empty when it was never said."""
    try:
        said = json.loads(place_path(project).read_text(encoding="utf-8"))
        return str(said.get("full") or said["name"])
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return ""


def forget_home(project: str = "agent_core") -> bool:
    """Forget the home named in the chat; a place written into the settings stays."""
    try:
        place_path(project).unlink()
    except OSError:
        return False
    return True


def city_ask(language: Optional[str]) -> str:
    """The question for the town, in the language of the page or of the answer."""
    return _CITY_ASK.get(str(language or "")) or _CITY_ASK["en"]


def is_city_ask(text: Any) -> bool:
    """Whether this answer of Cepuk was the question for the town."""
    return any(ask in str(text or "") for ask in _CITY_ASK.values())


def find_place(name: str, language: str = "en") -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """The town a person named: (place, error).

    A small model may hand the name over as it was said («в Вене»). The list of places then knows
    a village of just that spelling or a far country that begins with it, so a Russian name is
    looked up without its ending too, and the place where most people live is taken."""
    town, comma, rest = str(name or "").partition(",")
    town = " ".join(town.split())
    if len(town) < 2:
        return None, None
    rows, error = _search_places(town, language)
    if error:
        return None, error
    if re.search(r"[а-яё]", town.lower()):
        language = "ru"
    said = _same_letters(town)
    # The list also answers with other spellings and codes of a place («Rom» is Romania too):
    # they count only when nothing bears the name itself.
    found = [row for row in rows if _bears_the_name(said, row)] or [
        row for row in rows if not _same_letters(row["name"]).startswith(said)]
    if not any(_people(row) >= BIG_TOWN for row in found) and re.search(r"[а-яё]$", town.lower()):
        for cut in (1, 2):
            stem = town[:-cut]
            if len(stem) < 3:
                break
            rows, error = _search_places(stem, language)
            if error:
                return None, error
            names = {_same_letters(stem) + ending for ending in ("", *RU_NAME_ENDINGS)}
            found += [row for row in rows if _people(row) >= SMALL_TOWN and (
                _same_letters(row["name"]) in names or _bears_the_name(_same_letters(stem), row))]
    wanted = _same_letters(rest.strip())
    if wanted:
        found = [row for row in found if any(
            wanted == _same_letters(row.get(key)) for key in ("country", "country_code", "admin1"))] or found
    if not found:
        return None, None
    best = max(found, key=_people)
    parts = [str(best.get(key) or "") for key in ("name", "admin1", "country")]
    return {"name": str(best["name"]), "lat": float(best["latitude"]), "lon": float(best["longitude"]),
            "timezone": str(best.get("timezone") or ""),
            "town": str(best.get("feature_code") or "").startswith("PPL") and _people(best) >= SMALL_TOWN,
            "short": ", ".join(dict.fromkeys(part for part in (parts[0], parts[2]) if part)),
            "full": ", ".join(dict.fromkeys(part for part in parts if part))}, None


def _same_letters(text: Any) -> str:
    return " ".join(str(text or "").lower().replace("ё", "е").split())


def _people(row: Dict[str, Any]) -> int:
    return int(row.get("population") or 0)


def _bears_the_name(said: str, row: Dict[str, Any]) -> bool:
    """«Frankfurt» is Frankfurt am Main, while «Вене» is not Venezuela."""
    name = _same_letters(row["name"])
    return name.startswith(said) and not name[len(said):len(said) + 1].isalpha()


def _search_places(town: str, language: str) -> Tuple[list, Optional[str]]:
    """The places the public list knows under this name: (rows, error)."""
    payload, error = _get(PLACES_URL, {"name": town, "count": 10, "language": language, "format": "json"})
    if error:
        return [], error
    return [row for row in (payload.get("results") or [])
            if isinstance(row, dict) and row.get("name")
            and row.get("latitude") is not None and row.get("longitude") is not None], None


def handle_home_city(slots: Any, project: str, language: str = "ru") -> str:
    """The skill ``home_city``: remember the town of the home and answer with its weather."""
    lang = language if language in _PLACE_SAVED else "en"
    city = " ".join(str((slots or {}).get("city") or "").split())
    if not city:
        known = home_place(project)["name"]
        return _PLACE_KNOWN[lang].format(place=known) if known else city_ask(lang)
    place, error = find_place(city, lang)
    if error:
        return _PLACE_NO_ANSWER[lang]
    if place is None:
        return _PLACE_UNKNOWN[lang].format(place=city)
    path = place_path(project)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(place, ensure_ascii=False), encoding="utf-8")
    weather = json.loads(tool_weather_outfit(project, _WEATHER_WORD[lang], language=lang))
    return "\n".join(filter(None, (_PLACE_SAVED[lang].format(place=place["full"]),
                                   str(weather.get("reply") or "").strip())))


def cache_path(project: str = "agent_core") -> Path:
    return _get_root(project, "files") / CACHE_DIR / CACHE_FILE


def cache_key(lat: float, lon: float, hours: int = 24) -> str:
    return f"{lat:g},{lon:g},{int(hours)}"


def load_cache(project: str, key: str, now_ts: Optional[float] = None) -> Optional[Dict[str, Any]]:
    path = cache_path(project)
    if not path.is_file():
        return None
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(saved, dict) or saved.get("key") != key:
        return None
    try:
        ts = float(saved.get("ts") or 0.0)
    except (TypeError, ValueError):
        return None
    if (now_ts if now_ts is not None else time.time()) - ts > CACHE_TTL_SECONDS:
        return None
    data = saved.get("data")
    if not isinstance(data, dict):
        return None
    return {"key": key, "ts": ts, "data": data}


def save_cache(project: str, key: str, data: Dict[str, Any], now_ts: Optional[float] = None) -> Dict[str, Any]:
    path = cache_path(project)
    path.parent.mkdir(parents=True, exist_ok=True)
    saved = {"key": key, "ts": now_ts if now_ts is not None else time.time(), "data": data}
    path.write_text(json.dumps(saved, ensure_ascii=False), encoding="utf-8")
    return saved


def _short(text: Any) -> str:
    text = re.sub(r"(?:https?://\S+|(?:with url:|url=)\S+)", "", str(text or ""))
    return " ".join(text.split())[:200]


def _get(url: str, params: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    try:
        try:
            response = requests.get(url, params=params, timeout=FIRST_TRY_TIMEOUT)
        except (requests.exceptions.Timeout, requests.exceptions.ConnectionError):
            response = requests.get(url, params=params, timeout=REQUEST_TIMEOUT - FIRST_TRY_TIMEOUT)
        for pause in BUSY_PAUSES:
            if response.status_code not in BUSY_STATUSES:
                break
            time.sleep(pause)
            response = requests.get(url, params=params, timeout=REQUEST_TIMEOUT)
    except Exception as exc:
        return None, f"weather server unavailable: {exc}"
    if response.status_code != 200:
        return None, f"weather http {response.status_code}: {_short(response.text)}"
    try:
        payload = response.json()
    except Exception as exc:
        return None, f"weather bad answer: {exc}"
    if not isinstance(payload, dict):
        return None, "weather answer is not an object"
    return payload, None


def _column(source: Dict[str, Any], field: str, index: int) -> Any:
    values = source.get(field)
    if not isinstance(values, list) or index >= len(values):
        return None
    return values[index]


def _nearest_hour(hours: list, current: datetime, zone: ZoneInfo) -> Dict[str, Any]:
    """The forecast hour nearest to `current` (the day of the forecast starts at 00:00)."""
    best: Optional[Dict[str, Any]] = None
    best_diff = None
    for hour in hours:
        hour_dt = cl.to_dt(hour.get("time"), zone)
        if hour_dt is None:
            continue
        diff = abs((hour_dt - current).total_seconds())
        if best is None or diff < best_diff:
            best, best_diff = hour, diff
    return best or (hours[0] if hours else {})


def _window_pair(window: Any, zone: ZoneInfo) -> Optional[tuple]:
    """The asked window as (start, end) datetimes, or None when no window was asked for."""
    if isinstance(window, dict):
        start, end = window.get("start"), window.get("end")
    elif isinstance(window, (tuple, list)) and len(window) == 2:
        start, end = window
    else:
        return None
    start_dt, end_dt = cl.to_dt(start, zone), cl.to_dt(end, zone)
    if start_dt is None or end_dt is None:
        return None
    return start_dt, end_dt


def _parse(payload: Dict[str, Any], place: Dict[str, Any], hours_wanted: int,
          current: Optional[datetime] = None, window: Any = None,
          clock: Optional[str] = None) -> Dict[str, Any]:
    hourly = payload.get("hourly") or {}
    daily = payload.get("daily") or {}
    times = hourly.get("time") or []
    if not isinstance(times, list) or not times:
        raise ValueError("weather answer has no hourly time")

    hours: list[Dict[str, Any]] = []
    for index, stamp in enumerate(times):
        hour = {"time": stamp}
        for field in HOURLY_FIELDS[1:]:
            hour[field] = _column(hourly, field, index)
        hour["feels_like"] = hour.get("apparent_temperature")
        hours.append(hour)

    day_times = daily.get("time") or []
    days: list[Dict[str, Any]] = []
    for index, stamp in enumerate(day_times if isinstance(day_times, list) else []):
        day: Dict[str, Any] = {"date": stamp}
        for field in DAILY_FIELDS[1:]:
            value = _column(daily, field, index)
            day[field] = value
            if field in DAY_ALIASES:
                day[DAY_ALIASES[field]] = value
        days.append(day)

    zone = ZoneInfo(clock or timezone())
    now = _nearest_hour(hours, current or datetime.now(zone), zone)

    window_pair = _window_pair(window, zone)
    picked = [index for index in range(len(hours)) if index < hours_wanted]
    if window_pair:
        for index, hour in enumerate(hours):
            hour_dt = cl.to_dt(hour.get("time"), zone)
            if hour_dt is not None and window_pair[0] <= hour_dt <= window_pair[1] and index not in picked:
                picked.append(index)
    picked_hours = [hours[index] for index in sorted(picked)]

    return {
        "place": dict(place),
        "timezone": str(payload.get("timezone") or clock or timezone()),
        "hours": picked_hours,
        "days": days,
        "now": now,
        "requested_hours": hours_wanted,
    }


def forecast(
    lat: Optional[float] = None,
    lon: Optional[float] = None,
    hours: int = 24,
    project: str = "agent_core",
    window: Any = None,
    town: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Forecast for a place: parsed hourly/daily values, cached per key for 1800 s.

    `town` is a found place other than the home, and its hours are told by its own clock."""
    clock = (town or {}).get("timezone") or timezone()
    out: Dict[str, Any] = {
        "ok": False,
        "cached": False,
        "error": None,
        "place": {},
        "timezone": clock,
        "now": {},
        "hours": [],
        "days": [],
    }

    try:
        place = town or home_place(project)
        place = {
            "lat": place["lat"] if lat is None else float(lat),
            "lon": place["lon"] if lon is None else float(lon),
            "name": place["name"],
        }
        wanted = int(hours)
        if wanted < 1 or wanted > MAX_HOURS:
            raise ValueError(f"weather hours must be between 1 and {MAX_HOURS}")
        out["place"] = place

        if place["lat"] is None or place["lon"] is None:
            # No coordinates in the settings: answer nothing invented and no HTTP.
            out["error"] = CITY_NOT_SET
            return out

        zone = ZoneInfo(clock)
        window_pair = _window_pair(window, zone)
        baseline = min(7, max(1, (wanted + 23) // 24))
        days_wanted = baseline
        if window_pair:
            day_offset = max(0, (window_pair[0].date() - datetime.now(zone).date()).days)
            days_wanted = min(7, max(baseline, day_offset + 1))

        key = cache_key(place["lat"], place["lon"], wanted)
        if days_wanted > baseline:
            key = f"{key},{days_wanted}"
        saved = load_cache(project, key)
        if saved is not None:
            out.update(saved["data"])
            out["cached"] = True
            out["ok"] = True
            out["now"] = _nearest_hour(out.get("hours") or [], datetime.now(zone), zone)
            return out

        params = {
            "latitude": place["lat"],
            "longitude": place["lon"],
            "hourly": ",".join(HOURLY_FIELDS[1:]),  # "time" comes back anyway; asking for it is an error (HTTP 400)
            "daily": ",".join(DAILY_FIELDS[1:]),
            "timezone": clock,
            "forecast_days": days_wanted,
        }
        payload, error = _get(_config_url(), params)
        if error:
            out["error"] = error
            return out

        parsed = _parse(payload, place, wanted, window=window_pair, clock=clock)
        save_cache(project, key, parsed)
        out.update(parsed)
        out["ok"] = True
    except ValueError as exc:
        out["error"] = f"weather args error: {exc}"
    except Exception as exc:
        out["error"] = f"weather error: {exc}"

    return out


def _journal_failure(project: str, started: float, error: Any, result_chars: int,
                     error_type: Optional[str] = None) -> None:
    """The technical truth of a failed weather tool call goes to the server journal, not to the person."""
    emit_execution_event(
        mode="chat_tool",
        project=project,
        tool_name="weather_outfit",
        status="error",
        duration_ms=int((time.perf_counter() - started) * 1000),
        result_chars=int(result_chars or 0),
        error_type=error_type,
        error_message=error,
    )


def tool_weather_outfit(
    project: str,
    message: str,
    language: Optional[str] = None,
    lat: Optional[float] = None,
    lon: Optional[float] = None,
    people: Optional[list] = None,
    start: Optional[str] = None,
    end: Optional[str] = None,
    hours: int = 24,
    mount: str = "files",
    now: Optional[datetime] = None,
    day: Any = None,
    place: Optional[str] = None,
) -> str:
    """Chat tool: forecast of the asked window + deterministic clothing advice.

    `place` is the town the person named; without it the forecast is for the home."""
    started = time.perf_counter()
    try:
        _, args = validate_weather_action("weather_outfit", {
            "message": message,
            "lat": lat,
            "lon": lon,
            "people": people,
            "hours": hours,
            "start": start,
            "end": end,
            "language": language,
            "mount": mount,
            "project": project,
            "place": place,
        })
    except ValueError as exc:
        payload = json.dumps({"ok": False, "error": str(exc), "reply": str(exc)}, ensure_ascii=False)
        _journal_failure(project, started, str(exc), len(payload), error_type=type(exc).__name__)
        return payload

    lang = args.get("language") or tts_runtime.guess_language(args["message"])
    town = None
    if args.get("place"):
        town, error = find_place(args["place"], lang)
        if town is None:
            # The weather at home would be a wrong answer about another town.
            words = _PLACE_NO_ANSWER if error else _PLACE_UNKNOWN
            reply = (words.get(lang) or words["en"]).format(place=args["place"])
            error = error or "weather place not found"
            payload = json.dumps({"ok": False, "error": error, "language": lang, "reply": reply},
                                 ensure_ascii=False)
            _journal_failure(project, started, error, len(payload))
            return payload

    zone = ZoneInfo((town or {}).get("timezone") or timezone())
    now = now or datetime.now(zone)
    if town and now.tzinfo:
        now = now.astimezone(zone)
    window = cl.parse_window(args["message"], now, zone)
    start_dt = cl.to_dt(args.get("start"), zone) or window[0]
    end_dt = cl.to_dt(args.get("end"), zone) or window[1]

    weekend = cl.weekend_days(args["message"], now, zone)
    if day is None and weekend and args.get("start") is None and args.get("end") is None:
        start_dt, end_dt = weekend[0], weekend[-1] + timedelta(days=1)
        day = weekend
    else:
        day = day or cl.asked_day(args["message"], now, zone)

    result = forecast(args.get("lat"), args.get("lon"), args.get("hours"), project, window=(start_dt, end_dt),
                      town=town)
    if result.get("ok"):
        people = args.get("people") or family_runtime.home_kinds(project, now.date())
        advice = cl.advise(result, start_dt, end_dt, people, lang, timezone=zone, day=day)
        reply = cl.format_answer(advice, lang)
    elif result.get("error") == CITY_NOT_SET:
        # The owner has not set a city yet: ask for it. No forecast is invented.
        advice = None
        reply = city_ask(lang)
    else:
        # No forecast: the answer is still built here, from the season rules, not from the model.
        # The person gets the plain words owned by chat_honesty_runtime; the technical error of
        # this read goes to the journal below. The tool names its own source: it is the weather.
        current = now
        advice = cl.season_advice(current, lang)
        reply = cl.failure_answer(result.get("error"), current, lang, source="weather")

    if town:
        reply = f"{town['short']}:\n{reply}"
    out = {
        "ok": result.get("ok"),
        "error": result.get("error"),
        "cached": result.get("cached"),
        "language": lang,
        "place": result.get("place"),
        "town": town["full"] if town else "",
        "window": {"start": start_dt.isoformat(), "end": end_dt.isoformat(), "requested_hours": args.get("hours")},
        "advice": advice,
        "forecast": result,
        "reply": reply,
    }
    payload = json.dumps(out, ensure_ascii=False)
    if not out.get("ok"):
        _journal_failure(project, started, out.get("error"), len(payload))
    return payload


def is_weather_question(msg: Any) -> bool:
    """A short plain question about the forecast or the clothes for it, clear without the model."""
    s = str(msg or "").strip().lower()
    words = s.split()
    if len(words) > _QUESTION_MAX_WORDS:
        return False
    if not _WEATHER_WORDS.search(s) and not (_RAIN_WORDS.search(s) and _SOON_WORDS.search(s)):
        return False
    return len(words) <= _QUESTION_BARE_WORDS or s.endswith("?") or bool(_ASKING_WORDS.search(s))


def is_plain_question(msg: Any) -> bool:
    """Whether the rules know every word of the question, so that it surely names no other place."""
    import context_runtime

    s = context_runtime.ATTACHMENT_MARKER_RE.sub(" ", str(msg or "")).lower()
    for rule in (_WEATHER_WORDS, _RAIN_WORDS, _SOON_WORDS, _ASKING_WORDS):
        s = rule.sub(" ", s)
    return all(_same_letters(word) in _known_words() for word in re.findall(r"[^\W\d_]+", s))


@lru_cache(maxsize=1)
def _known_words() -> frozenset:
    days = [word for _, words in cl.DAY_WORD_OFFSETS for word in words]
    days += [word for words in cl.WEEKDAY_WORDS for word in words]
    days += [word for words, _, _ in cl.PARTS_OF_DAY for word in words]
    days += [*cl.WEEKEND_WORDS, *cl.NUMERAL_WORDS, *cl.RELATIVE_PREFIXES, *cl.RELATIVE_DAY_NOUNS,
             *cl.RELATIVE_WEEK_NOUNS]
    return frozenset(_same_letters(part) for word in (*_PLAIN_WORDS, *days) for part in word.split())


def nothing_to_ask(decision: Dict[str, Any]) -> bool:
    """«Weather or clothes?» is no question: one answer tells both and says which town it means.

    A town the model has read is therefore enough to answer, however unsure it was."""
    return decision.get("skill") in ("weather", "clothing") and asked_places([decision]) != [""]


def asked_places(decisions: Any) -> list:
    """The places the model read in the message: [""] when it named none, HOME for the home."""
    places = []
    for decision in decisions or []:
        slots = decision.get("slots")
        said = slots.get("place") if isinstance(slots, dict) else None
        for name in said if isinstance(said, list) else [said]:
            name = " ".join(str(name or "").split())
            name = HOME if name.lower() in HOME_WORDS else name
            if name and name not in places:
                places.append(name)
    return places[:MAX_PLACES] or [""]


def _towns_apart(places: list, language: str) -> list:
    """«Paris, London» are two towns in one string, «Graz, Österreich» is one with its country."""
    apart = []
    for name in places:
        parts = list(dict.fromkeys(part.strip() for part in name.split(",") if part.strip()))
        apart += parts if len(parts) > 1 and _are_towns(name, parts, language) else [name]
    return list(dict.fromkeys(apart))[:MAX_PLACES]


def _are_towns(name: str, parts: list, language: str) -> bool:
    whole = find_place(name, language)[0]
    if whole and _same_letters(parts[-1]) in map(_same_letters, whole["full"].split(", ")[1:]):
        return False
    return all((find_place(part, language)[0] or {}).get("town") for part in parts)


def _places_by_the_model(message: str) -> Optional[list]:
    """What the model reads in one part of a longer message; None when it did not read it."""
    import skills_registry_runtime

    try:
        read = skills_registry_runtime.understand(message, "", language=tts_runtime.guess_language(message))
    except Exception:  # noqa: BLE001  without the model the answer says whose weather it is
        return None
    mine = [d for d in read.get("decisions") or [] if d.get("skill") in ("weather", "clothing")]
    return asked_places(mine) if mine else None


def _has_sign(text: str, group: Tuple[str, ...], whole_word: bool = False) -> bool:
    """A word class hit: whole words must stand alone, stems match from the word start."""
    for entry in group:
        if whole_word:
            if cl._whole_word(text, entry):
                return True
        elif re.search(r"\b" + re.escape(entry), text):
            return True
    return False


def is_answer_complaint(msg: Any) -> bool:
    """
    True when the message is about what the agent itself said or sent, or about its own
    answer («что ты мне присылаешь», «почему ты так ответил», «что за ерунда», «опять не то»).
    Such a message names the weather only as the topic of the complaint, so the weather
    word must not decide it. Word classes, not the sentences of a test.
    """
    s = str(msg or "").strip().lower()
    if not s:
        return False
    self_ref = _has_sign(s, COMPLAINT_SELF_WORDS, whole_word=True)
    said = _has_sign(s, COMPLAINT_SAID_STEMS)
    bad = _has_sign(s, COMPLAINT_BAD_STEMS)
    reason = _has_sign(s, COMPLAINT_REASON_WORDS, whole_word=True)
    again = _has_sign(s, COMPLAINT_AGAIN_WORDS)
    about_itself = _has_sign(s, COMPLAINT_ANSWER_ITSELF)
    if not (self_ref or said or bad or reason or again or about_itself):
        return False
    # the message talks about the agent's own words, or judges them, or asks why they
    # were that way: this is a complaint, not a request for the forecast
    if said and self_ref:
        return True
    if bad and (self_ref or said or again):
        return True
    if reason and (self_ref or said):
        return True
    if again and (bad or said or about_itself):
        return True
    if about_itself and (self_ref or said or bad):
        return True
    return False


def is_weather_request(msg: Any) -> bool:
    """A message that asks for the forecast or for the clothing advice.

    A complaint about the answer the agent already gave is not a request, even when it
    names the weather: the weather word there is the topic of the complaint.
    """
    return is_weather_question(msg) and not is_answer_complaint(msg)


def followup_records_path(project: str = "agent_core") -> Path:
    return _get_root(project, "files") / CACHE_DIR / FOLLOWUP_FILE


def _followup_key(project: str, session_id: str, user_id: str, cpath: str) -> str:
    return f"{project}|{cpath}|{session_id}|{user_id}"


def load_followup_records(project: str) -> Dict[str, Any]:
    path = followup_records_path(project)
    if not path.is_file():
        return {}
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return saved if isinstance(saved, dict) else {}


def note_weather_answer(project: str, session_id: str, user_id: str, cpath: str,
                       ts: Optional[float] = None, town: str = "",
                       when: Optional[Dict[str, Any]] = None) -> int:
    """Remember that this chat got a weather answer, so a bare follow-up can be gated, the town it
    was about: «а послезавтра?» asks about the same one, and the time: so does «а в Гамбурге?»."""
    saved = load_followup_records(project)
    stamp = int(ts if ts is not None else time.time())
    saved[_followup_key(project, session_id, user_id, cpath)] = {"ts": stamp, "town": town,
                                                                  "when": when or {}}
    path = followup_records_path(project)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(saved, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass
    return stamp


def _last_answer(project: str, session_id: str, user_id: str,
                 cpath: str) -> Tuple[Optional[int], str, Dict[str, Any]]:
    """When this chat last got a weather answer, about which town ("" is the home) and about which
    time ({} is the moment of the question)."""
    saved = load_followup_records(project).get(_followup_key(project, session_id, user_id, cpath))
    if isinstance(saved, dict):
        return int(saved.get("ts") or 0), str(saved.get("town") or ""), dict(saved.get("when") or {})
    return (None if saved is None else int(saved)), "", {}


def _asked_time(message: Any, now: datetime, before: Dict[str, Any]) -> Dict[str, Any]:
    """The time a question is about; what a follow-up leaves out is still what was asked ``before``.
    {} is the moment of the question. Kept without a zone: «tomorrow evening» is that evening in
    every town."""
    low, zone = str(message or "").lower(), now.tzinfo
    if not cl.names_a_time(low, now, zone):
        return before
    start, end = cl.parse_window(low, now, zone)
    asked = cl.asked_day(low, now, zone)
    days = cl.weekend_days(low, now, zone) or ([asked] if asked else [])
    if len(days) > 1:
        start, end = days[0], days[-1] + timedelta(days=1)
    elif not days:
        if (start, end) == (now, now + timedelta(hours=3)):
            return {}
        told = [cl.to_dt(d, zone) for d in before.get("day") or []]
        later = len(told) == 1 and told[0] > now
        if later:
            start, end = cl.parse_window(low, told[0], zone)
        if later or _names_part_of_day(low):
            # The tool needs the day too, else it answers with the numbers of now.
            days = [cl._start_of_day(start)]
    return {"start": _wall_clock(start), "end": _wall_clock(end), "day": [_wall_clock(d) for d in days]}


def _wall_clock(moment: datetime) -> str:
    return moment.replace(tzinfo=None).isoformat()


def weather_was_just_told(project: str, session_id: str, user_id: str, cpath: str,
                          now_ts: Optional[float] = None) -> bool:
    ts, _, _ = _last_answer(project, session_id, user_id, cpath)
    now_sec = int(now_ts if now_ts is not None else time.time())
    return ts is not None and 0 <= now_sec - ts <= FOLLOWUP_MAX_AGE_SECONDS


def _names_part_of_day(text: str) -> bool:
    return any(cl._whole_word(text, word) for entry in cl.PARTS_OF_DAY for word in entry[0])


def is_weather_followup(msg: Any, project: str, session_id: str, user_id: str, cpath: str,
                        now_ts: Optional[float] = None, max_age_seconds: int = FOLLOWUP_MAX_AGE_SECONDS) -> bool:
    """
    A short message that names no weather, but names a day or a part of the day, and
    this same chat already got a weather answer within max_age_seconds. The day rule is
    clothing_runtime.asked_day, with the same clock the gates use. A complaint about the
    answer the agent already gave is not a follow-up either, even if it names a day.
    """
    text = str(msg or "").strip().lower()
    if not text or len(text) > FOLLOWUP_MAX_CHARS or is_weather_request(text) or is_answer_complaint(text):
        return False
    now_sec = int(now_ts if now_ts is not None else time.time())
    tz = timezone()
    if cl.asked_day(text, dt.datetime.fromtimestamp(now_sec, ZoneInfo(tz)), tz) is None \
            and not _names_part_of_day(text):
        return False
    ts, _, _ = _last_answer(project, session_id, user_id, cpath)
    return ts is not None and 0 <= now_sec - ts <= int(max_age_seconds)


def handle_natural_weather_question(
    *,
    raw_msg: str,
    project: str,
    user_id: str,
    session_id: str,
    cpath: str,
    now_time_context,
    chat_response,
    add_episode,
    update_session_summary_if_needed,
    understood: bool = False,
    places: Optional[list] = None,
    ask_the_model: bool = False,
):
    """
    Answer a weather / what-to-wear question without the model.

    `understood` says the model has already read the message as such a question, in words the
    rules below do not know, and `places` are the towns it read there (`asked_places`).
    `ask_the_model`: nobody has read this message yet, so the model is asked about its places
    when the rules do not know all its words.

    A complaint about the answer this chat already got is not a request: `is_weather_request`
    says False for it, so the gate does not take it and the general model answers as a
    conversation.

    Same shape as main_time_runtime.handle_natural_time_question: it runs before the
    normal user episode write, writes the assistant answer and returns the chat response.
    Returns None for other questions, so the normal chat path is used.
    The reply does not wait for the model: the session-summary update is handed to the
    queue of main_time_runtime and runs later, off this path.
    """
    # The asked day must be resolved from the time context of the request, the same
    # way the time gate uses it; the tool must not invent a clock of its own.
    now = None
    now_ts = None
    if callable(now_time_context):
        context = now_time_context()
        if isinstance(context, dict) and context.get("ts_unix"):
            now_ts = int(context["ts_unix"])
            now = dt.datetime.fromtimestamp(now_ts, ZoneInfo(timezone()))

    weather_ask_by_rules = is_weather_request(raw_msg)
    weather_ask = understood or weather_ask_by_rules
    # A bare follow-up («а послезавтра?», «а вечером?», «und morgen?») is answered here
    # only when this same chat already got a weather answer inside the window.
    # A day alone does not make one: «поздравь бабушку с днём рождения» and «write that we will be
    # loud on Saturday» name a day too, so a word the rules do not know leaves the message to the model.
    follow_up = (understood or (not weather_ask and is_plain_question(raw_msg))) and is_weather_followup(
        raw_msg, project, session_id, user_id, cpath, now_ts=now_ts)
    if not (weather_ask or follow_up):
        return None
    if places is None and ask_the_model and not is_plain_question(raw_msg):
        places = _places_by_the_model(raw_msg)
    # Nobody could say whether another town is meant: the answer then names the home it is about.
    unsure = places is None and not is_plain_question(raw_msg)
    # «А в Гамбурге?» names no time and is still a follow-up: it means the time asked before.
    if understood and not weather_ask_by_rules and len(str(raw_msg)) <= FOLLOWUP_MAX_CHARS:
        follow_up = follow_up or weather_was_just_told(project, session_id, user_id, cpath, now_ts=now_ts)
    clock = now or datetime.now(ZoneInfo(timezone()))
    when: Dict[str, Any] = {}
    last_time: Dict[str, Any] = {}
    if follow_up:
        _, last_town, last_time = _last_answer(project, session_id, user_id, cpath)
        if (places or [""]) == [""]:
            places = [last_town]
        if cl.asked_day(raw_msg, clock, clock.tzinfo) is None:  # else the tool reads the day itself
            when = _asked_time(raw_msg, clock, last_time)

    # The tool answers even when the forecast failed (season advice), so the chat
    # path never falls through to the model for a weather question.
    replies, town = [], ""
    for place in _towns_apart(places or [""], tts_runtime.guess_language(raw_msg)):
        asked = dict(when)
        if place and place != HOME:
            asked["place"] = place
        try:
            out = json.loads(tool_weather_outfit(project, raw_msg, now=now, **asked))
        except Exception:
            out = {}
        said = str(out.get("reply") or "").strip()
        if said:
            replies.append(said)
        town = str(out.get("town") or "")
        if town:
            clock = clock.astimezone(ZoneInfo(out["forecast"]["timezone"]))
    if not replies:
        return None
    reply = "\n\n".join(replies)
    home = home_place(project)["name"]
    if unsure and home and not town:
        reply = f"{home}:\n{reply}"

    # Remember the answered chat: the next short follow-up here is gated, in the
    # normal path it stays with the model.
    note_weather_answer(project, session_id, user_id, cpath,
                        now_ts if now_ts is not None else time.time(), town=town,
                        when=_asked_time(raw_msg, clock, last_time))

    add_episode(project, "assistant", reply, session_id, user_id, cpath)
    # The answer is already formed here, so the session-summary work is only remembered:
    # it runs later on the worker of main_time_runtime, never on this reply path.
    main_time_runtime.defer_session_summary_update(
        update_session_summary_if_needed, project, session_id, user_id, cpath)

    return chat_response(
        reply=reply,
        mode="chat",
        needs_approval=False,
        actions=[],
        tool_calls=[],
        memory_writes={"notes_written": []},
        context_path=cpath,
        debug=None,
    )
