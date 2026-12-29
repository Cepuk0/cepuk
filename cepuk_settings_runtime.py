#!/usr/bin/env python3
"""The settings of the home, read in one place.

The owner's own values (home city and coordinates, timezone, model URLs, HTTP
bind) live in ``config/cepuk.yaml`` — a file the deployer writes and git never
sees (only ``config/cepuk.example.yaml`` is committed). The code keeps only
neutral defaults: nothing here names a city, a person or a coordinate.

Priority: environment variable > ``config/cepuk.yaml`` > neutral default.
The path is computed from ``core_context.APP_ROOT`` on every call (never a
module-level copy), so an isolated app root in a test is enough — no reload.
``AGENT_CORE_CONFIG_PATH`` names the YAML directly, which is how a test keeps
its reading on a temp file — or, pointing at a path that does not exist, how a
test session stops reading the owner's own file at all.
A missing or broken YAML never raises: it reads as empty settings.
"""

from __future__ import annotations

import ctypes
import ipaddress
import os
import re
import socket
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List
from zoneinfo import ZoneInfo

import core_context

CONFIG_RELPATH = ("config", "cepuk.yaml")
# Alternative settings path (a test isolation, or a second install): when set to
# a non-empty value it names the YAML instead of ``APP_ROOT/config/cepuk.yaml``.
CONFIG_PATH_ENV = "AGENT_CORE_CONFIG_PATH"

# dotted key -> (environment variable, type). Only names the project already uses.
_ENV_MAP = {
    "home.city": ("AGENT_CORE_OWNER_PLACE", str),
    "home.lat": ("AGENT_CORE_HOME_LAT", float),
    "home.lon": ("AGENT_CORE_HOME_LON", float),
    "timezone": ("AGENT_CORE_OWNER_TZ", str),
    "models.weather": ("AGENT_CORE_WEATHER_URL", str),
    "models.llm": ("OLLAMA_URL", str),
    "models.tts": ("AGENT_CORE_TTS_URL", str),
    "models.stt": ("AGENT_CORE_STT_URL", str),
    "models.embed": ("AGENT_CORE_EMBED_URL", str),
    "home_assistant.url": ("AGENT_CORE_HA_URL", str),
    "home_assistant.token": ("AGENT_CORE_HA_TOKEN", str),
    "http.host": ("HOST", str),
    "http.port": ("PORT", int),
}
_TYPES = {key: typ for key, (_, typ) in _ENV_MAP.items()}

# Neutral defaults: nothing personal. The city stays unset on purpose — the
# weather gate asks for it instead of guessing the owner's town.
_DEFAULTS: Dict[str, Any] = {
    "agent_name": "Cepuk",
    "language": "ru",
    "timezone": "",
    "home": {"city": "", "lat": None, "lon": None},
    "http": {"host": "127.0.0.1", "port": 8000},
    "models": {},
}


def config_path():
    """The YAML path, resolved at call time.

    ``AGENT_CORE_CONFIG_PATH`` names it when set (tests isolate the owner's
    settings that way); otherwise ``core_context.APP_ROOT/config/cepuk.yaml``,
    read from ``core_context.APP_ROOT`` on every call (never a module-level copy).
    """
    override = os.environ.get(CONFIG_PATH_ENV)
    if override and override.strip():
        return Path(override.strip())
    path = core_context.APP_ROOT
    for part in CONFIG_RELPATH:
        path = path / part
    return path


def _load_yaml() -> Dict[str, Any]:
    try:
        import yaml
        raw = config_path().read_text(encoding="utf-8")
        data = yaml.safe_load(raw)
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def _dig(data: Any, dotted: str) -> Any:
    current = data
    for part in dotted.split("."):
        if not isinstance(current, dict) or part not in current:
            return None
        current = current[part]
    return current


def _cast(value: Any, typ: type):
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    try:
        if typ is float:
            return float(value)
        if typ is int:
            return int(str(value).strip())
        return str(value).strip()
    except (TypeError, ValueError):
        return None


def get(key: str, default: Any = None) -> Any:
    """One setting: env > config/cepuk.yaml > neutral default > `default`."""
    entry = _ENV_MAP.get(key)
    if entry:
        env_name, typ = entry
        raw = os.environ.get(env_name)
        value = _cast(raw, typ) if raw is not None and str(raw).strip() else None
        if value is not None:
            return value
    value = _dig(_load_yaml(), key)
    if key in _TYPES:
        value = _cast(value, _TYPES[key])
    elif isinstance(value, str):
        value = value.strip() or None
    if value is None:
        value = _dig(_DEFAULTS, key)
    return default if value is None else value


def settings() -> Dict[str, Any]:
    """The effective settings as one dict (merged env + YAML + defaults)."""
    return {
        "agent_name": agent_name(),
        "language": language(),
        "timezone": timezone_name(),
        "home": home_place(),
        "http": {"host": http_host(), "port": http_port()},
        "models": {
            name: model_url(name)
            for name in ("weather", "llm", "tts", "stt", "embed")
        },
    }


def home_place() -> Dict[str, Any]:
    """The owner's place: {name, lat, lon}; empty name and None coords when unset."""
    return {
        "name": get("home.city", ""),
        "lat": get("home.lat"),
        "lon": get("home.lon"),
    }


def timezone_name() -> str:
    return get("timezone", "") or ""


def _windows_timezone() -> str:
    """Windows calls its zones «Russian Standard Time»; its own ICU library knows the common name."""
    name, status = ctypes.create_unicode_buffer(128), ctypes.c_int(0)
    try:
        ctypes.CDLL("icu.dll").ucal_getDefaultTimeZone(name, len(name), ctypes.byref(status))
    except (OSError, AttributeError):
        return ""
    return name.value if status.value <= 0 else ""


def _linked_timezone() -> str:
    """Linux and macOS: /etc/localtime points at the file of the zone."""
    try:
        target = os.readlink("/etc/localtime")
    except OSError:
        return ""
    return re.split(r"zoneinfo[^/]*/", target)[-1]


def system_timezone() -> str:
    """The zone of this computer by its full name («Europe/Moscow»).

    The short name of the clock is only the last resort: «MSK», «CEST» and every name Windows
    uses are unknown to ZoneInfo, and the home would live by UTC, hours away from its own clock."""
    names = (lambda: os.environ.get("TZ", "").lstrip(":"),
             _windows_timezone if os.name == "nt" else _linked_timezone,
             lambda: str(datetime.now().astimezone().tzinfo))
    for read in names:
        name = read()
        try:
            if name:
                ZoneInfo(name)
                return name
        except Exception:  # noqa: BLE001 - an unknown name: ask the next one
            continue
    return "UTC"


def agent_name() -> str:
    return get("agent_name", "Cepuk") or "Cepuk"


def language() -> str:
    return get("language", "ru") or "ru"


def chosen_language() -> str:
    """The language somebody really set in the file; "" when the default speaks."""
    value = str(_dig(_load_yaml(), "language") or "").strip()
    return value if value in ("ru", "de", "en") else ""


def model_url(name: str) -> str:
    return get(f"models.{name}", "") or ""


def http_host() -> str:
    return get("http.host", "127.0.0.1") or "127.0.0.1"


def listens_at() -> str:
    """Where this program really listens: a home may start it with --host of its own, whatever the settings say."""
    said = re.search(r"(?:^|\0)--host(?:=|\0)([^\0]+)", "\0".join(sys.argv))
    return said[1] if said else http_host()


def http_names() -> List[str]:
    """The names, besides the usual ones of a home network, under which people open Cepuk."""
    names = get("http.names", [])
    if isinstance(names, str):
        names = names.replace(",", " ").split()
    return [str(name).strip().lower() for name in names] if isinstance(names, list) else []


def http_port() -> int:
    port = get("http.port", 8000)
    try:
        return int(port)
    except (TypeError, ValueError):
        return 8000


def home_address() -> str:
    """The address of this computer in the home network, or "" when it is in none. Nothing is sent for it."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as way:
            way.connect(("192.0.2.1", 9))  # an address set aside for examples: the system only picks the way out
            address = way.getsockname()[0]
    except OSError:
        return ""
    return address if ipaddress.ip_address(address).is_private and not address.startswith("127.") else ""
