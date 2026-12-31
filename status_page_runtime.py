#!/usr/bin/env python3
"""The data and the page of the lab status.

status_groups(doc) puts every mission into one of the reading groups, needs_input
first. cached_mission_status calls the lab-mission command through mission_runtime
at most once per CACHE_TTL_SECONDS no matter how many tabs ask, so page refreshes
do not hammer the command. Errors stay honest dicts exactly like mission_runtime:
no exceptions, no Traceback.
"""

from __future__ import annotations

import html as html_lib
import json
import time
from datetime import datetime
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

import brand_identity_runtime
import mission_runtime
import weather_runtime

GROUP_ORDER = ("needs_input", "running", "queued", "failed", "done")
GROUP_LABELS = {
    "ru": {"needs_input": "Ждёт вашего ответа", "running": "Сейчас выполняется", "queued": "В очереди",
           "failed": "Нужен разбор", "done": "Сделано"},
    "de": {"needs_input": "Wartet auf eure Antwort", "running": "Läuft gerade", "queued": "In der Warteschlange",
           "failed": "Braucht Hilfe", "done": "Erledigt"},
    "en": {"needs_input": "Waits for your answer", "running": "Running now", "queued": "In the queue",
           "failed": "Needs a look", "done": "Done"},
}
# The other words of the page; "page" is what it calls itself and what the browser tab shows.
PAGE_WORDS = {
    "ru": {"page": "Состояние лаборатории", "refresh": "Обновить", "log": "Журнал", "full": "полный текст",
           "last": "последних", "failure": mission_runtime.STATUS_FAILURE_PREFIX,
           "no_lab": "У этого дома нет лаборатории, поэтому показывать здесь нечего."},
    "de": {"page": "Stand des Labors", "refresh": "Aktualisieren", "log": "Protokoll", "full": "ganzer Text",
           "last": "zuletzt", "failure": "Den Stand konnte ich nicht abrufen",
           "no_lab": "An dieses Zuhause ist kein Labor angeschlossen, deshalb gibt es hier nichts zu zeigen."},
    "en": {"page": "State of the lab", "refresh": "Refresh", "log": "Log", "full": "full text",
           "last": "latest", "failure": "I could not get the status",
           "no_lab": "There is no lab connected to this home, so there is nothing to show here."},
}
GROUP_OF_STATUS = {
    "needs_input": "needs_input",
    "running": "running",
    "new": "queued",
    "planning": "queued",
    "queued": "queued",
    "hold": "queued",
    "failed": "failed",
    "plan_failed": "failed",
    "needs_mentor": "failed",
    "done": "done",
}

CACHE_TTL_SECONDS = 10
_CACHE: Dict[str, Any] = {"at": None, "payload": None}


def reset_status_cache() -> None:
    """Forget the cached command answer; the next call reaches the command."""
    _CACHE["at"] = None
    _CACHE["payload"] = None


def status_groups(doc: Dict[str, Any]) -> Dict[str, List[Dict[str, Any]]]:
    """Group -> missions, in GROUP_ORDER; each group keeps the mission objects as they are."""
    missions = list((doc or {}).get("missions") or [])
    groups: Dict[str, List[Dict[str, Any]]] = {g: [] for g in GROUP_ORDER}
    for mission in missions:
        if not isinstance(mission, dict):
            continue
        group = GROUP_OF_STATUS.get(str(mission.get("status")))
        if group:
            groups[group].append(mission)
    return groups


def cached_mission_status(now: Optional[float] = None) -> Dict[str, Any]:
    """mission_runtime.mission_status() served from cache for CACHE_TTL_SECONDS for all tabs."""
    if now is None:
        now = time.time()
    cached = _CACHE["payload"]
    if cached is not None and _CACHE["at"] is not None and now - _CACHE["at"] <= CACHE_TTL_SECONDS:
        return cached
    doc = mission_runtime.mission_status()
    _CACHE["at"] = now
    _CACHE["payload"] = doc
    return doc


SHORT_LEN = 150
DONE_SHOWN = 10

PAGE_TEMPLATE = """<!DOCTYPE html>
<html lang="%s">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<!--brand head-->
<style>%s</style>
</head>
<body>
%s
<script>%s</script>
</body>
</html>"""

# All font sizes in px, none below 16 px, the base is 18 px: readable on the 12" tablet and the phone.
PAGE_CSS = """
* { box-sizing: border-box; }
body { font-family: system-ui, sans-serif; font-size: 18px; line-height: 1.4; margin: 0 auto; padding: 14px; max-width: 820px;
  background: #0b0b0b; color: #eee; overflow-wrap: anywhere; }
h1 { font-size: 22px; margin: 0 0 10px; }
h2 { font-size: 20px; margin: 0 0 8px; }
section { font-size: 18px; margin: 12px 0; padding: 14px; background: #141414; border: 1px solid #2a2a2a; border-radius: 14px; }
.mission { font-size: 18px; padding: 10px 0; border-top: 1px solid #222; }
.time { font-size: 16px; color: #9a9a9a; }
.error { color: #ffb3b3; }
button { font-size: 18px; padding: 10px 16px; border-radius: 14px; border: 1px solid #2a2a2a; background: #1f1f1f; color: #eee; cursor: pointer; }
details { font-size: 16px; }
a { font-size: 16px; color: #8fd0ff; }
summary { font-size: 16px; color: #9a9a9a; cursor: pointer; }
"""

# The page refreshes itself every 30 s from GET /status/api; the button and the time stay.
REFRESH_SCRIPT = """
var LABELS = %s;
var ORDER = %s;
var WORDS = %s;
function homeTime(value) {
  try {
    return new Intl.DateTimeFormat("ru", {timeZone: "%s", hour: "2-digit", minute: "2-digit"}).format(new Date(value));
  } catch (e) { return ""; }
}
function esc(value) {
  return String(value == null ? "" : value).replace(/[&<>"]/g, function (c) {
    return {"&": "&amp;", "<": "&lt;", ">": "&gt;", "\\"" : "&quot;"}[c];
  });
}
async function refresh() {
  var r = await fetch("/status/api");
  var j = await r.json();
  var out = document.getElementById("out");
  var parts = [];
  if (!j.ok) parts.push('<p class="error">' + esc(WORDS.failure) + " " + esc(j.error) + "</p>");
  ORDER.forEach(function (g) {
    var list = (j.groups && j.groups[g]) || [];
    if (g === "done") list = list.slice(-10);
    var items = list.map(function (m) {
      var full = String(m.text || "");
      return '<div class="mission"><b>' + esc(m.id) + "</b> — " + esc(m.status_ru) + " — "
        + '<span class="time">' + esc(homeTime(m.updatedAt || m.createdAt)) + "</span> "
        + '<span class="short">' + esc(full.slice(0, 150)) + "</span>"
        + '<details data-full="' + esc(full) + '"><summary>' + esc(WORDS.full) + "</summary>" + esc(full) + "</details></div>";
    }).join("");
    var head = '<h2>' + esc(LABELS[g]) + "</h2>";
    if (g === "running" && j.lab && j.lab.last_log) {
      head += '<p class="time">' + esc(WORDS.log) + ": " + esc(j.lab.last_log) + "</p>";
    }
    parts.push('<section data-group="' + g + '">' + head + items + "</section>");
  });
  out.innerHTML = parts.join("");
}
refresh();
setInterval(refresh, 30000);
"""


def _esc(value: Any) -> str:
    return html_lib.escape(str(value or ""), quote=True)


def _home_time(value: Any) -> str:
    zone = ZoneInfo(weather_runtime.timezone())
    try:
        dt = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return ""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=zone)
    return dt.astimezone(zone).strftime("%H:%M")


def _mission_html(mission: Dict[str, Any], words: Dict[str, str]) -> str:
    mission = mission or {}
    text = str(mission.get("text") or "")
    time_value = mission.get("updatedAt") or mission.get("createdAt")
    return (
        '<div class="mission" data-berlin="' + _esc(time_value) + '">'
        + "<b>" + _esc(mission.get("id")) + "</b> — "
        + _esc(mission.get("status_ru") or mission.get("status")) + " — "
        + '<span class="time">' + _esc(_home_time(time_value)) + "</span> "
        + '<span class="short">' + _esc(text[:SHORT_LEN]) + "</span>"
        + '<details data-full="' + _esc(text) + '"><summary>' + _esc(words["full"]) + "</summary>"
        + _esc(text) + "</details></div>"
    )


def _page(body: str, script: str, language: str) -> str:
    page = PAGE_TEMPLATE % (language, PAGE_CSS, body, script)
    # The tab title and the brand links come from the brand identity owner, not from this page.
    return page.replace(
        brand_identity_runtime.HEAD_PLACEHOLDER,
        brand_identity_runtime.head(PAGE_WORDS[language]["page"]),
    )


def render_status_page(payload: Dict[str, Any], language: str = "ru") -> str:
    """One complete self-contained HTML page for the owner's tablet and phone.

    Groups top-down in GROUP_ORDER with the group label in each data-group section;
    needs_input is first, the running section shows the lab journal line, the done
    section is collapsed to the last DONE_SHOWN missions. Each mission shows id,
    status_ru, the time of the home, the first SHORT_LEN characters in span.short
    and the full text only inside a details block. The page refreshes itself every
    30 s from GET /status/api and has a refresh button. A failed command shows
    the honest plain sentence from mission_runtime, never a traceback. A home without a
    lab gets one sentence that says so.
    """
    words = PAGE_WORDS[language]
    if not mission_runtime.lab_is_connected():
        return _page("<h1>" + _esc(words["page"]) + "</h1><p>" + _esc(words["no_lab"]) + "</p>", "", language)
    payload = payload or {}
    lab = payload.get("lab") or {}
    groups = payload.get("groups") or {}
    out: List[str] = []
    if not payload.get("ok"):
        out.append('<p class="error">' + _esc(mission_runtime.plain_failure_reply(
            words["failure"], payload.get("error"), language)) + "</p>")
    for group in GROUP_ORDER:
        missions = list(groups.get(group) or [])
        if group == "done":
            missions = missions[-DONE_SHOWN:]
            inner = '<details><summary>' + _esc(len(missions)) + " " + _esc(words["last"]) + "</summary>" + "".join(
                _mission_html(m, words) for m in missions) + "</details>"
        else:
            inner = "".join(_mission_html(m, words) for m in missions)
        head = "<h2>" + _esc(GROUP_LABELS[language][group]) + "</h2>"
        if group == "running" and lab.get("last_log"):
            head += '<p class="time">' + _esc(words["log"]) + ": " + _esc(lab.get("last_log")) + "</p>"
        out.append('<section data-group="' + group + '">' + head + inner + "</section>")
    body = (
        "<h1>" + _esc(words["page"]) + "</h1>"
        + '<button type="button" onclick="refresh()">' + _esc(words["refresh"]) + "</button>"
        + '<div id="out">' + "".join(out) + "</div>"
    )
    script = REFRESH_SCRIPT % (json.dumps(GROUP_LABELS[language], ensure_ascii=False), json.dumps(GROUP_ORDER),
                               json.dumps(words, ensure_ascii=False), weather_runtime.timezone())
    return _page(body, script, language)
