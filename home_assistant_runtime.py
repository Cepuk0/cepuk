"""Home Assistant: read what the devices of the home say and switch them over its REST API.

The home connects it in config/cepuk.yaml (home_assistant: url, token). Until then the model does
not hear of these tools and a plan with them is turned away. Reading runs at once; whether a
switch waits for a yes is decided by trust_policy_runtime, like for every other action.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

import requests

import cepuk_settings_runtime as settings

HA_TIMEOUT = 15

NOT_CONNECTED = "Home Assistant is not connected"
NO_ANSWER = "Home Assistant does not answer"
TOKEN_REFUSED = "Home Assistant refused the token"
NO_DEVICE = "No such device in Home Assistant"
NOT_REACHABLE = "Home Assistant cannot reach the device"
NOT_ALLOWED = "Kind of device not allowed"

# Locks and alarm systems are left out on purpose: they stay with the person.
ALLOWED_DOMAINS = frozenset({
    "light", "switch", "fan", "cover", "climate", "media_player", "scene", "script", "input_boolean",
})
# What only changes light, air or sound. Anything else may move a gate or heat a room.
HARMLESS_DOMAINS = frozenset({"light", "fan", "media_player"})

_ENTITY = re.compile(r"[a-z0-9_]+\.[a-z0-9_]+")
_SERVICE = re.compile(r"[a-z0-9_]+")
# Words that would aim a switch at more than the one device the person agreed to.
_OTHER_TARGETS = ("entity_id", "device_id", "area_id", "floor_id", "label_id", "target")
_DETAILS = ("current_temperature", "temperature", "brightness", "current_position", "volume_level",
            "media_title", "hvac_action", "humidity")

# entity_id -> the name the home gave the device, as last read.
_names: Dict[str, str] = {}

_SERVICE_WORDS: Dict[str, Dict[str, Tuple[str, str]]] = {
    "ru": {"turn_on": ("включу", "включено"), "turn_off": ("выключу", "выключено"),
           "toggle": ("переключу", "переключено"), "open_cover": ("открою", "открывается"),
           "close_cover": ("закрою", "закрывается"), "stop_cover": ("остановлю", "остановлено"),
           "set_cover_position": ("подвину", "двигается"), "set_temperature": ("настрою", "настроено"),
           "set_hvac_mode": ("настрою", "настроено"), "volume_set": ("настрою", "настроено"),
           "other": ("выполню {service} для", "{service} выполнено")},
    "de": {"turn_on": ("schalte ein:", "eingeschaltet"), "turn_off": ("schalte aus:", "ausgeschaltet"),
           "toggle": ("schalte um:", "umgeschaltet"), "open_cover": ("öffne:", "öffnet sich"),
           "close_cover": ("schließe:", "schließt sich"), "stop_cover": ("halte an:", "angehalten"),
           "set_cover_position": ("bewege:", "bewegt sich"), "set_temperature": ("stelle ein:", "eingestellt"),
           "set_hvac_mode": ("stelle ein:", "eingestellt"), "volume_set": ("stelle ein:", "eingestellt"),
           "other": ("führe {service} aus für", "{service} ausgeführt")},
    "en": {"turn_on": ("turn on", "turned on"), "turn_off": ("turn off", "turned off"),
           "toggle": ("switch over", "switched over"), "open_cover": ("open", "is opening"),
           "close_cover": ("close", "is closing"), "stop_cover": ("stop", "stopped"),
           "set_cover_position": ("move", "is moving"), "set_temperature": ("set", "set"),
           "set_hvac_mode": ("set", "set"), "volume_set": ("set", "set"),
           "other": ("run {service} for", "{service} done")},
}


def _config() -> Optional[Tuple[str, str]]:
    url = str(settings.get("home_assistant.url", "") or "").rstrip("/")
    token = str(settings.get("home_assistant.token", "") or "")
    return (url, token) if url and token else None


def connected() -> bool:
    """Has this home given the address of its Home Assistant and a token?"""
    return _config() is not None


def model_rule() -> str:
    """What the model is told about these tools; "" in a home without Home Assistant."""
    if not connected():
        return ""
    return (
        "This home has Home Assistant, so you can also read and switch its devices. Two more allowed tools: "
        "home_state(domain) shows the devices of one kind with their entity_id and state, for example light, "
        "switch, cover, climate, sensor; home_action(service, entity_id, data) switches one device, for example "
        '{"tool": "home_action", "args": {"service": "turn_on", "entity_id": "light.example", "data": '
        '{"brightness_pct": 40}}}. home_state only looks, so it runs at once: answer every question about the '
        "devices, their state or a sensor with a plan of home_state, not with words. Never guess an entity_id or "
        "a state: use home_state first, then home_action "
        f"with an entity_id you have seen. Only these kinds can be switched: {', '.join(sorted(ALLOWED_DOMAINS))}.")


def _ask(path: str, body: Optional[Dict[str, Any]] = None) -> Any:
    """The JSON answer of Home Assistant; ValueError with one plain reason when there is none."""
    config = _config()
    if config is None:
        raise ValueError(NOT_CONNECTED)
    url, token = config
    headers = {"Authorization": f"Bearer {token}"}
    try:
        if body is None:
            response = requests.get(url + path, headers=headers, timeout=HA_TIMEOUT)
        else:
            response = requests.post(url + path, headers=headers, json=body, timeout=HA_TIMEOUT)
    except (requests.RequestException, ValueError) as exc:
        raise ValueError(NO_ANSWER) from exc
    if response.status_code in (401, 403):
        raise ValueError(TOKEN_REFUSED)
    if response.status_code == 404 and body is None:
        raise ValueError(NO_DEVICE)
    if response.status_code not in (200, 201):
        raise ValueError(f"Home Assistant answered with error {response.status_code}")
    try:
        return response.json()
    except ValueError as exc:
        raise ValueError(NO_ANSWER) from exc


def _line(entity: Dict[str, Any], details: bool = False) -> str:
    """One device in one line: Kitchen (light.kitchen): on"""
    entity_id = str(entity["entity_id"])
    attributes = entity.get("attributes") or {}
    name = str(attributes.get("friendly_name") or entity_id)
    _names[entity_id] = name
    said = " ".join(str(part) for part in (entity.get("state"), attributes.get("unit_of_measurement")) if part)
    if details:
        said = ", ".join([said, *(f"{key} {attributes[key]}" for key in _DETAILS if attributes.get(key) is not None)])
    return f"{name} ({entity_id}): {said}"


def tool_home_state(project: str, domain: str = "", entity_id: str = "") -> str:
    """The devices of the home, one per line: a single one, those of one kind, or all."""
    if entity_id:
        entity = _ask(f"/api/states/{entity_id}")
        if not isinstance(entity, dict) or not entity.get("entity_id"):
            raise ValueError(NO_DEVICE)
        return _line(entity, details=True)
    entities = _ask("/api/states")
    lines: List[str] = [
        _line(entity, details=bool(domain)) for entity in (entities if isinstance(entities, list) else [])
        if isinstance(entity, dict) and str(entity.get("entity_id") or "").startswith(f"{domain}." if domain else "")
        and entity.get("entity_id")]
    return "\n".join(sorted(lines, key=str.lower))


def tool_home_action(project: str, service: str, entity_id: str, data: Optional[Dict[str, Any]] = None) -> str:
    """Switch one device. Home Assistant says yes even to a device it does not know or cannot
    reach, so the device is looked at first: "done" must be true."""
    domain = entity_id.split(".")[0]
    if domain not in ALLOWED_DOMAINS:
        raise ValueError(NOT_ALLOWED)
    if ": unavailable" in tool_home_state(project, entity_id=entity_id):
        raise ValueError(NOT_REACHABLE)
    _ask(f"/api/services/{domain}/{service}", {**(data or {}), "entity_id": entity_id})
    return tool_home_state(project, entity_id=entity_id)


def validate_home_action(name: str, args: Dict[str, Any]) -> Dict[str, Any]:
    """The arguments of a home tool in their one form, or ValueError said to the model."""
    if not connected():
        raise ValueError(NOT_CONNECTED)
    entity_id = str(args.get("entity_id") or "").strip()
    if entity_id and not _ENTITY.fullmatch(entity_id):
        raise ValueError("entity_id must look like light.kitchen")
    if name == "home_state":
        domain = str(args.get("domain") or "").strip()
        if domain and not _SERVICE.fullmatch(domain):
            raise ValueError("domain must be one word like light")
        return {"entity_id": entity_id} if entity_id else {"domain": domain}

    service = str(args.get("service") or "").strip().split(".")[-1]
    if not entity_id or not _SERVICE.fullmatch(service):
        raise ValueError("home_action requires service and entity_id")
    if entity_id.split(".")[0] not in ALLOWED_DOMAINS:
        raise ValueError(NOT_ALLOWED)
    data = args.get("data") or {}
    if not isinstance(data, dict) or any(key in data for key in _OTHER_TARGETS):
        raise ValueError("home_action args.data must be an object with settings of this one device only")
    return {"service": service, "entity_id": entity_id, "data": data}


def device_name(args: Dict[str, Any]) -> str:
    """The name the home gave the device; its entity_id or kind as long as no name was read."""
    entity_id = str(args.get("entity_id") or "")
    return _names.get(entity_id, entity_id) or str(args.get("domain") or "")


def _words(args: Dict[str, Any], language: str, done: bool) -> Tuple[str, str]:
    """(the word for the service, the name of the device with its settings)"""
    words = _SERVICE_WORDS.get(language, _SERVICE_WORDS["en"])
    service, device = str(args.get("service") or ""), device_name(args)
    word = words.get(service, words["other"])[done].format(service=service)
    data = args.get("data") if isinstance(args.get("data"), dict) else {}
    settings_said = ", ".join(f"{key} {value}" for key, value in data.items())
    return word, f"{device} ({settings_said})" if settings_said else device


def will_do(args: Dict[str, Any], language: str) -> str:
    """What a switch is about to do: «включу Kitchen»."""
    word, device = _words(args, language, done=False)
    return f"{word} {device}"


def was_done(args: Dict[str, Any], language: str) -> str:
    """What a switch has done: «Kitchen: включено»."""
    word, device = _words(args, language, done=True)
    return f"{device}: {word}"
