#!/usr/bin/env python3
"""Checks the arguments of the weather tool before it runs."""

from typing import Any, Dict, Optional, Tuple

WEATHER_TOOLS = {"weather_outfit"}

ALLOWED_ARGS = {
    "message",
    "lat",
    "lon",
    "people",
    "hours",
    "start",
    "end",
    "language",
    "mount",
    "project",
    "place",
}

ALLOWED_PEOPLE = {"adult", "child", "baby"}

DEFAULT_HOURS = 24
MIN_HOURS = 1
MAX_HOURS = 48


def validate_weather_action(
    name: str,
    args: Dict[str, Any],
) -> Optional[Tuple[str, Dict[str, Any]]]:
    if name not in WEATHER_TOOLS:
        return None

    out = dict(args or {})

    def _clean(key: str) -> str:
        return str(out.get(key) or "").strip()

    def _number(key: str, low: float, high: float) -> Optional[float]:
        value = out.get(key)
        if value is None:
            return None
        try:
            number = float(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"weather_outfit args.{key} must be a number") from exc
        if number < low or number > high:
            raise ValueError(f"weather_outfit args.{key} must be between {low} and {high}")
        return number

    message = _clean("message")
    if not message:
        raise ValueError("weather_outfit requires args.message")
    out["message"] = message

    lat = _number("lat", -90.0, 90.0)
    lon = _number("lon", -180.0, 180.0)
    if lat is not None:
        out["lat"] = lat
    if lon is not None:
        out["lon"] = lon

    people = out.get("people")
    if people is None:
        out["people"] = None  # the people of the home, known to the tool
    elif not isinstance(people, list) or not people:
        raise ValueError("weather_outfit args.people must be a non-empty list")
    else:
        normalized = [str(p).strip() for p in people]
        if any(p not in ALLOWED_PEOPLE for p in normalized):
            raise ValueError("weather_outfit args.people must be adult, child or baby")
        out["people"] = normalized

    hours = out.get("hours")
    if hours is None:
        out["hours"] = DEFAULT_HOURS
    else:
        try:
            value = int(hours)
        except (TypeError, ValueError) as exc:
            raise ValueError("weather_outfit args.hours must be an integer") from exc
        if value < MIN_HOURS or value > MAX_HOURS:
            raise ValueError(f"weather_outfit args.hours must be between {MIN_HOURS} and {MAX_HOURS}")
        out["hours"] = value

    for key in ("start", "end"):
        if out.get(key) is not None:
            out[key] = _clean(key)

    out["place"] = _clean("place")

    if out.get("language") is not None:
        out["language"] = _clean("language")

    unknown = sorted(k for k in out if k not in ALLOWED_ARGS)
    if unknown:
        raise ValueError("weather_outfit does not accept args: " + ", ".join(unknown))

    return name, out
