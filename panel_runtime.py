#!/usr/bin/env python3
"""
The wall panel: one calm page for the old kitchen tablet, and the small JSON it refreshes from.

The page is drawn here server-side and carries its own CSS and ES5 script: no video, no canvas,
no animation, no external address, nothing a 2014 browser stumbles over. The page itself reads
no source — the script asks GET /panel/api, once at first paint and then on a slow interval.
Every block of that answer is the work of `home_cards_runtime.card` with the fields a person
reads from two metres: the panel names its own maxima (items, lines, notes, people) and clips
every long text, so one huge shopping list never grows the answer past its budget. The theme
follows the Berlin hour of the page; both palettes always ride along in the CSS. The model is
not asked here and no episode is written here.

The wall is not limited to the blocks it reads itself: a plugin joins it with a card of its own
when it ships a `routes_panel.py` next to its `plugin.py`, and the action row of such a card
posts to the paths the plugin's own endpoints answer at — assembled here from the card's key, so
the panel core neither names a plugin nor imports one, and a plugin that is not attached leaves
no card and no row behind.
"""

from __future__ import annotations

import html
import inspect
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional

import chat_honesty_runtime as honesty
import home_cards_runtime
import plugin_runtime

BERLIN = home_cards_runtime.BERLIN

# The blocks the panel reads by itself, in the order the person reads them top to bottom.
CORE_PANEL_KEYS = ("weather", "shopping", "lab", "notes")

# A plugin card answers its own action: `routes_panel.py` beside its `plugin.py` is the plugin's
# say-so for the wall, and the two paths of the action are the card's key between `/panel/` and
# the suffix. A key that is not a plain name gets no row — the panel puts no odd text into a path.
PANEL_ACTION_SUFFIXES = ("preview", "confirm")
KEY_NAME = re.compile(r"[A-Za-z0-9_-]{1,40}\Z")
KEY_NOT_IN_ID = re.compile(r"[^A-Za-z0-9_-]")
PLUGIN_WALL_MODULE = "routes_panel.py"

# What the panel shows of each block: what is more stays on the card's own page of /home.
SHOP_ITEMS = 5
NOTES_MAX = 3
PEOPLE_MAX = 4
LAB_LINES = 1

# The longest a text of a field may grow on the panel: the maxima above together with these
# lengths keep every answer of /panel/api inside ANSWER_BUDGET even when a source is huge.
ANSWER_BUDGET = 10240
FIELD_LIMITS = {
    "item": 160, "name": 40, "short": 120, "title": 90, "text": 240,
    "line": 160, "weather": 60, "state": 60, "room": 60, "error": 160,
    "ask": 240,
}

# The day hours the panel shows its light palette in; the rest of the day it keeps dark.
DAY_HOURS = range(7, 21)


def _clip(value: Any, limit: int) -> str:
    """The text as far as the panel shows it; what was cut says so with the ellipsis."""
    text = " ".join(str(value or "").split())
    if len(text) <= limit:
        return text
    return text[:limit].rstrip() + "…"


def _now_of(now: Any) -> datetime:
    """The moment the panel is painted at, in Berlin: the hour decides the theme, and the same
    moment is the time every card of this paint was read at."""
    if isinstance(now, datetime):
        return now if now.tzinfo else now.replace(tzinfo=BERLIN)
    return home_cards_runtime.now()


def body_class(dt: datetime) -> str:
    """The theme class of the page: the light palette for the Berlin daylight hours, else dark."""
    hour = dt.astimezone(BERLIN).hour
    return "panel-day" if hour in DAY_HOURS else "panel-night"


def _slim_weather(block: Dict[str, Any]) -> Dict[str, Any]:
    people = [
        {"name": _clip(p.get("name"), FIELD_LIMITS["name"]),
         "short": _clip(p.get("short"), FIELD_LIMITS["short"])}
        for p in (block.get("people") or [])[:PEOPLE_MAX] if isinstance(p, dict)
    ]
    return {
        "ok": bool(block.get("ok")),
        "error": _clip(block.get("error"), FIELD_LIMITS["ask" if block.get("ask") else "error"]),
        "ask": bool(block.get("ask")),
        "now": _clip(block.get("now"), FIELD_LIMITS["weather"]),
        "today": _clip(block.get("today"), FIELD_LIMITS["weather"]),
        "tomorrow": _clip(block.get("tomorrow"), FIELD_LIMITS["weather"]),
        "people": people,
    }


def _slim_shopping(block: Dict[str, Any]) -> Dict[str, Any]:
    try:
        total = int(block.get("total") or 0)
    except (TypeError, ValueError):
        total = 0
    return {
        "ok": bool(block.get("ok")),
        "error": _clip(block.get("error"), FIELD_LIMITS["error"]),
        "items": [_clip(entry.get("item"), FIELD_LIMITS["item"])
                  for entry in (block.get("items") or [])[:SHOP_ITEMS] if isinstance(entry, dict)],
        "total": total,
    }


def _slim_lab(block: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "ok": bool(block.get("ok")),
        "error": _clip(block.get("error"), FIELD_LIMITS["error"]),
        "lines": [_clip(line, FIELD_LIMITS["line"]) for line in (block.get("lines") or [])[:LAB_LINES]],
    }


def _slim_notes(block: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "ok": bool(block.get("ok")),
        "error": _clip(block.get("error"), FIELD_LIMITS["error"]),
        "notes": [
            {"title": _clip(note.get("title"), FIELD_LIMITS["title"]),
             "text": _clip(note.get("text"), FIELD_LIMITS["text"])}
            for note in (block.get("notes") or [])[:NOTES_MAX] if isinstance(note, dict)
        ],
    }


_SLIMMERS = {
    "weather": _slim_weather,
    "shopping": _slim_shopping,
    "lab": _slim_lab,
    "notes": _slim_notes,
}

# A card the panel has no slimming of its own for: the fields the owner reported stay, each text
# cut to the wall's measure; the page paints them as plain rows and asks the owner for nothing more.
PLUGIN_SKIP_FIELDS = ("ok", "error", "label", "accent", "link", "key", "generatedAt")
PLUGIN_LIST_MAX = 3


def _slim_plugin_block(block: Dict[str, Any]) -> Dict[str, Any]:
    out: Dict[str, Any] = {"ok": bool(block.get("ok")),
                           "error": _clip(block.get("error"), FIELD_LIMITS["error"])}
    for field, value in block.items():
        if field in PLUGIN_SKIP_FIELDS:
            continue
        if value is None:
            out[field] = None
        elif isinstance(value, bool) or isinstance(value, (int, float)):
            out[field] = value
        elif isinstance(value, str):
            out[field] = _clip(value, FIELD_LIMITS.get(field, FIELD_LIMITS["text"]))
        elif isinstance(value, (list, tuple)):
            texts = [_clip(entry, FIELD_LIMITS.get(field, FIELD_LIMITS["text"]))
                     for entry in value if isinstance(entry, str)]
            if len(texts) == len(list(value)):
                out[field] = texts[:PLUGIN_LIST_MAX]
    return out


def _plugin_directory(entry: Dict[str, Any]) -> Optional[Path]:
    """The directory of the plugin that handed in this card, or None when the handler does not
    come from a file that looks like a plugin. The panel looks into that one directory only."""
    handler = (entry or {}).get("handler")
    try:
        source = Path(inspect.getfile(handler))
    except (TypeError, OSError):
        return None
    directory = source.parent
    return directory if (directory / "plugin.py").is_file() else None


def plugin_panel_cards() -> Dict[str, Dict[str, str]]:
    """The cards the plugins bring to the wall, with the two paths their own endpoints answer at:
    `{key: {"preview": ..., "confirm": ...}}`, in the order the plugin runtime lists the cards.
    A plugin that ships no wall module is not here: its card may still live on /home, the wall
    simply shows no action row of it — and a plugin that is not attached has no card at all."""
    cards: Dict[str, Dict[str, str]] = {}
    for key, entry in plugin_runtime.home_cards().items():
        name = str(key)
        if name in CORE_PANEL_KEYS or not KEY_NAME.match(name):
            continue
        if not plugin_runtime.card_enabled(name):
            continue
        directory = _plugin_directory(entry)
        if directory is None or not (directory / PLUGIN_WALL_MODULE).is_file():
            continue
        cards[name] = {"preview": "/panel/%s/%s" % (name, PANEL_ACTION_SUFFIXES[0]),
                       "confirm": "/panel/%s/%s" % (name, PANEL_ACTION_SUFFIXES[1])}
    return cards


def panel_keys() -> tuple:
    """The cards of the wall, in the order the person reads them: the core's own blocks first,
    then the card of every plugin that ships the wall module of its own."""
    core = tuple(key for key in CORE_PANEL_KEYS if plugin_runtime.card_enabled(key))
    return core + tuple(plugin_panel_cards())


def shopping_block(project: Optional[str], language: Optional[str] = None,
                   now: Any = None) -> Dict[str, Any]:
    """The shopping block as the panel shows it, read now — the answer a finger gets back
    after adding or ticking off an item, so the list on the wall updates without a reload."""
    lang = honesty.template_language(language)
    block = home_cards_runtime.card("shopping", project=project, language=lang, now=_now_of(now))
    return _slim_shopping(block or {})


def panel_blocks(project: Optional[str], language: Optional[str], now: Any = None) -> Dict[str, Any]:
    """The blocks of the panel, each reduced to what a person reads from two metres, all read at
    the same moment. The blocks come from `home_cards_runtime.card`, the core's own ones and the
    cards the plugins handed in alike: the panel reads no source of its own and repeats no card
    logic, it only names its maxima for its own blocks, clips every long text and lets an unknown
    card show the fields its owner reported — so even a list of a hundred long items fits the
    tablet, and a card the panel has never heard of cannot grow the answer."""
    lang = honesty.template_language(language)
    dt = _now_of(now)
    blocks: Dict[str, Any] = {}
    for key in panel_keys():
        block = home_cards_runtime.card(key, project=project, language=lang, now=dt) or {}
        slimmer = _SLIMMERS.get(key)
        blocks[key] = slimmer(block) if slimmer else _slim_plugin_block(block)
    return blocks


# The droplet sign of the brand, drawn once in the page: a static inline SVG with the same
# three colors the shared web/brand drop uses. It carries no filter, no script and nothing
# that moves — the tablet only paints it once.
DROP_SVG = (
    '<svg class="cepuk-drop" viewBox="0 0 48 48" width="64" height="64" '
    'aria-hidden="true" focusable="false">'
    '<defs><radialGradient id="cepuk-drop-fill" cx="38%" cy="30%" r="75%">'
    '<stop offset="0" stop-color="#e9fbff"/><stop offset="0.45" stop-color="#6fd8f0"/>'
    '<stop offset="1" stop-color="#1d7f9e"/></radialGradient></defs>'
    '<path d="M24 3C24 3 8 21 8 31a16 16 0 0 0 32 0C40 21 24 3 24 3Z" '
    'fill="url(#cepuk-drop-fill)"/></svg>'
)

# Both palettes ride along in the page always; the class of the body picks which one paints.
# The same class picks the sign too: the header carries both approved wordmark files of
# web/brand (the brand route serves them) and the palette hides the one that would not read on
# its background, so exactly one wordmark paints without a single line of script.
PAGE_CSS = """
* { box-sizing: border-box; margin: 0; padding: 0; }
html { font-size: 22px; }
.panel-day {
  --bg: #eef3f6; --card: #ffffff; --text: #14232c; --muted: #4f6b79;
  --accent: #0e6a87; --edge: #cddde5; --bad: #a4372f; --on-accent: #ffffff;
}
.panel-night {
  --bg: #0b1117; --card: #15222d; --text: #e6f2f8; --muted: #8fb0bf;
  --accent: #6fd8f0; --edge: #22384a; --bad: #f2a098; --on-accent: #06222c;
}
body {
  min-height: 100vh; background: var(--bg); color: var(--text);
  font-family: 'Segoe UI', Roboto, 'Helvetica Neue', sans-serif;
  padding: 22px 28px; -webkit-tap-highlight-color: transparent;
}
header { display: flex; align-items: center; margin-bottom: 24px; }
.cepuk-drop { width: 64px; height: 64px; margin-right: 16px; flex: 0 0 auto; }
.brand-wordmark { flex: 0 0 auto; height: 44px; width: auto; }
.brand-wordmark[src$="wordmark_dark.svg"] { display: none; }  /* poster version with a black box: not for the header */
#panel-clock { margin-left: auto; text-align: right; }
#panel-time { display: block; font-size: 3.4rem; line-height: 1; font-variant-numeric: tabular-nums; }
#panel-date { display: block; margin-top: 4px; font-size: 1.15rem; color: var(--muted); }
@media (max-width: 640px) {
  .cepuk-drop { width: 36px; height: 36px; margin-right: 12px; }
  .brand-wordmark { height: 30px; flex: 0 1 auto; min-width: 0; }
  body { padding: 16px; }
  #panel-time { font-size: 2.1rem; }
  #panel-date { font-size: 0.85rem; }
}
.cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 16px; }
.card {
  background: var(--card); border: 1px solid var(--edge); border-radius: 16px;
  padding: 16px 20px; min-height: 130px;
}
.card h2 {
  font-size: 1.15rem; color: var(--accent); margin-bottom: 10px;
  text-transform: uppercase; letter-spacing: 0.05em;
}
.card h3 { font-size: 0.95rem; color: var(--muted); margin: 0.6em 0 0.2em; }
.card li { list-style: none; margin: 0.25em 0; }
.card p { margin: 0.25em 0; }
.big { font-size: 2rem; }
.muted, .row { color: var(--muted); }
.bad { color: var(--bad); }
.wait { color: var(--muted); }
.n-title { font-weight: 600; }
.actions { display: flex; flex-wrap: wrap; gap: 14px; margin: 24px 0; align-items: stretch; }
.action-card { display: flex; flex: 1 1 360px; gap: 14px; align-items: stretch; }
.actions input {
  flex: 1 1 220px; min-width: 0; min-height: 68px; font-size: 1.4rem; padding: 8px 18px;
  border-radius: 16px; border: 1px solid var(--edge); background: var(--card); color: var(--text);
}
.actions button, #panel-ask button {
  min-height: 76px; min-width: 140px; font-size: 1.5rem; border-radius: 16px;
  border: 1px solid var(--edge); background: var(--card); color: var(--text);
}
#panel-talk { flex: 2 1 240px; background: var(--accent); font-weight: 700; color: var(--on-accent); }
.shop-item { cursor: pointer; padding: 0.25em 0.35em; border-radius: 8px; }
#panel-ask {
  display: none; position: fixed; top: 0; left: 0; right: 0; bottom: 0; z-index: 10;
  background: rgba(5, 12, 18, 0.85); padding: 12vh 8vw; text-align: center;
}
#panel-ask p { font-size: 2.2rem; line-height: 1.35; margin-bottom: 8vh; color: #e6f2f8; }
#panel-yes { background: var(--accent); color: var(--on-accent); font-weight: 700; margin-right: 26px; }
#panel-no { background: #15222d; color: #e6f2f8; }
@media (max-width: 640px) {
  .cards { grid-template-columns: 1fr; }
  .action-card { flex-basis: 100%; }
  .actions button { min-width: 0; padding: 0 18px; }
}
"""

# The names the page itself says (the card titles come from the home wordbook already):
# the words of the clock line, of the list count and of the clothing heading. The `fields` words
# are the general labels of the card fields a person reads — a card the wall has no painter of its
# own for (a plugin's) gets its fields said with these, exactly as the home center says them, so
# the wall names no plugin and repeats no field name in the script. `no_notes` is what an empty
# note list says, in words, instead of a dash nobody can read.
PANEL_WORDS = {
    "ru": {"days": ["воскресенье", "понедельник", "вторник", "среда", "четверг", "пятница",
                    "суббота"],
           "months": ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа",
                      "сентября", "октября", "ноября", "декабря"],
           "total": "всего", "wear": "что надеть",
           "add": "добавить", "clean": "убрать комнату", "talk": "Говорить",
           "room_hint": "кухня", "item_hint": "мука",
           "bought": "нажми на пункт — куплено", "yes": "да", "no": "нет",
           "listening": "слушаю…", "no_mic": "микрофон недоступен", "again": "не вышло, попробуй ещё",
           "fields": {"state": "состояние", "battery": "заряд", "room": "комната"},
           "no_notes": "заметок нет"},
    "de": {"days": ["Sonntag", "Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag",
                    "Samstag"],
           "months": ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August",
                      "September", "Oktober", "November", "Dezember"],
           "total": "gesamt", "wear": "was anziehen",
           "add": "hinzufügen", "clean": "Zimmer saugen", "talk": "Sprechen",
           "room_hint": "Küche", "item_hint": "Mehl",
           "bought": "tippen = gekauft", "yes": "ja", "no": "nein",
           "listening": "ich höre…", "no_mic": "Mikrofon nicht verfügbar", "again": "fehlerhaft, erneut",
           "fields": {"state": "Zustand", "battery": "Akku", "room": "Raum"},
           "no_notes": "keine Notizen"},
    "en": {"days": ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"],
           "months": ["January", "February", "March", "April", "May", "June", "July", "August",
                      "September", "October", "November", "December"],
           "total": "total", "wear": "what to wear",
           "add": "add", "clean": "clean the room", "talk": "Talk",
           "room_hint": "kitchen", "item_hint": "flour",
           "bought": "tap an item — bought", "yes": "yes", "no": "no",
           "listening": "listening…", "no_mic": "microphone unavailable", "again": "did not work, try again",
           "fields": {"state": "state", "battery": "battery", "room": "room"},
           "no_notes": "no notes"},
}


def _js_text(value: Any) -> str:
    """A value as a JS string literal: JSON quotes it, so nothing a card key or a path carries
    can end the string the script is written with."""
    return json.dumps(str(value), ensure_ascii=True)


def _key_id(key: str) -> str:
    """The key as it may stand in an element id."""
    return KEY_NOT_IN_ID.sub("-", str(key))


def _plugin_yes_lines(actions: Dict[str, Dict[str, str]]) -> str:
    """What the «да» button runs, one line per plugin card that offered an action. The path of
    that card's own confirm endpoint stands inside this handler — nowhere else — so a press of
    «да» sends exactly one trip to the plugin that asked, and «нет» never reaches these lines."""
    lines = []
    for key in sorted(actions):
        paths = actions[key]
        lines.append(
            "  if (ASK_KEY === %s) { postJSON(%s, {room: ASK_ROOM, yes: true}, function (data) {\n"
            "    if (data && data.summary) { sayIn(box(%s), data.summary, !data.ok); }\n"
            "    loadCards();\n"
            "  }); }\n"
            % (_js_text(key), _js_text(paths["confirm"]), _js_text(key)))
    return "".join(lines)


def _plugin_ask_lines(actions: Dict[str, Dict[str, str]]) -> str:
    """The click handler of every plugin card's own ask button: the card's key and the path of
    its own preview endpoint, both read from what the plugin runtime lists."""
    lines = []
    for key in sorted(actions):
        paths = actions[key]
        lines.append(
            "document.getElementById('panel-ask-%s').addEventListener('click', function () {\n"
            "  askAction(%s, %s, %s);\n});\n"
            % (_key_id(key), _js_text(key), _js_text(paths["preview"]), _js_text("panel-room-" + _key_id(key))))
    return "".join(lines)


def _page_script(words: Dict[str, Any], actions: Dict[str, Dict[str, str]]) -> str:
    """The whole script of the page: ES5 only, one XHR for all cards, a clock of its own built
    from the `generatedAt` of the answer and a slow refresh. The words arrive as data, so the
    script text stays the same in every language; the lines of the plugin actions arrive as data
    too, written from the card keys the plugin runtime lists."""
    return ("""
var W = __WORDS__;
var REF_MS = 0;
var REF_LOCAL = 0;
function two(n) {
  return (n < 10 ? '0' : '') + n;
}
function box(key) {
  return document.getElementById('box-' + String(key).replace(/[^A-Za-z0-9_-]/g, '-'));
}
function el(tag, cls, text) {
  var n = document.createElement(tag);
  if (cls) { n.className = cls; }
  if (text !== null && text !== undefined) { n.textContent = String(text); }
  return n;
}
function reset(node) {
  while (node.firstChild) { node.removeChild(node.firstChild); }
  return node;
}
function showError(node, block) {
  reset(node).appendChild(el('p', 'bad', block.error || ''));
}
function fillWeather(block) {
  var node = box('weather');
  if (!node) { return; }
  if (block.ask) { reset(node); node.appendChild(el('p', null, block.error)); return; }
  if (!block.ok) { showError(node, block); return; }
  reset(node);
  node.appendChild(el('p', 'big', block.now));
  node.appendChild(el('p', 'muted', block.today + ' · ' + block.tomorrow));
  var people = block.people || [];
  if (people.length) {
    node.appendChild(el('h3', null, W.wear));
    var list = el('ul', null, null);
    for (var i = 0; i < people.length; i++) {
      list.appendChild(el('li', null, people[i].name + ': ' + people[i].short));
    }
    node.appendChild(list);
  }
}
function fillShopping(block) {
  var node = box('shopping');
  if (!node) { return; }
  if (!block.ok) { showError(node, block); return; }
  reset(node);
  var items = block.items || [];
  var list = el('ul', null, null);
  for (var i = 0; i < items.length; i++) {
    (function (name) {
      var li = el('li', 'shop-item', name);
      li.addEventListener('click', function () { markDone(name); });
      list.appendChild(li);
    })(items[i]);
  }
  node.appendChild(list);
  node.appendChild(el('p', 'muted', W.total + ': ' + block.total));
  node.appendChild(el('p', 'muted', W.bought));
}
function batteryText(value) {
  var text = String(value);
  return /^\\d+(\\.\\d+)?$/.test(text) ? text + '%' : text;
}
function fieldText(name, value) {
  return name === 'battery' ? batteryText(value) : String(value);
}
function fieldLine(block) {
  var words = W.fields || {};
  var parts = [];
  for (var name in words) {
    if (!words.hasOwnProperty(name) || !block.hasOwnProperty(name)) { continue; }
    var value = block[name];
    if (value === null || value === undefined || value === '') { continue; }
    parts.push(words[name] + ': ' + fieldText(name, value));
  }
  return parts.length ? parts.join(' \u2014 ') : '';
}
function fillBlock(key, block) {
  var node = box(key);
  if (!node) { return; }
  if (!block.ok) { showError(node, block); return; }
  reset(node);
  var words = W.fields || {};
  var line = fieldLine(block);
  if (line) { node.appendChild(el('p', null, line)); }
  var skip = { ok: 1, error: 1, label: 1, accent: 1, link: 1, generatedAt: 1 };
  for (var named in words) {
    if (words.hasOwnProperty(named)) { skip[named] = 1; }
  }
  for (var field in block) {
    if (!block.hasOwnProperty(field) || skip[field]) { continue; }
    var value = block[field];
    if (value === null || value === undefined) { continue; }
    if (typeof value === 'object') {
      for (var i = 0; i < value.length; i++) { node.appendChild(el('p', 'row', value[i])); }
    } else if (value !== '') {
      node.appendChild(el('p', 'row', value));
    }
  }
}
function fillLab(block) {
  var node = box('lab');
  if (!node) { return; }
  if (!block.ok) { showError(node, block); return; }
  reset(node);
  var lines = block.lines || [];
  if (lines.length) { node.appendChild(el('p', null, lines[0])); }
  else { node.appendChild(el('p', 'muted', '—')); }
}
function fillNotes(block) {
  var node = box('notes');
  if (!node) { return; }
  if (!block.ok) { showError(node, block); return; }
  reset(node);
  var notes = block.notes || [];
  if (!notes.length) { node.appendChild(el('p', 'muted', W.no_notes)); }
  for (var i = 0; i < notes.length; i++) {
    node.appendChild(el('p', 'n-title', notes[i].title));
    node.appendChild(el('p', 'muted', notes[i].text));
  }
}
var FILL = { weather: fillWeather, shopping: fillShopping, lab: fillLab, notes: fillNotes };
function clockNow() {
  var d = new Date();
  if (REF_MS) { d = new Date(REF_MS + (d.getTime() - REF_LOCAL)); }
  return d;
}
function tickClock() {
  var d = clockNow();
  var time = document.getElementById('panel-time');
  var date = document.getElementById('panel-date');
  if (time) { time.textContent = two(d.getHours()) + ':' + two(d.getMinutes()); }
  if (date) { date.textContent = W.days[d.getDay()] + ', ' + d.getDate() + ' ' + W.months[d.getMonth()]; }
}
tickClock();
setInterval(tickClock, 1000);
function onDataText(text) {
  var data = JSON.parse(text);
  if (data.generatedAt) {
    var parsed = Date.parse(data.generatedAt);
    if (!isNaN(parsed)) { REF_MS = parsed; REF_LOCAL = new Date().getTime(); }
  }
  var cards = data.cards || {};
  for (var key in cards) {
    if (!cards.hasOwnProperty(key)) { continue; }
    if (FILL[key]) { FILL[key](cards[key]); }
    else { fillBlock(key, cards[key]); }
  }
  tickClock();
}
function loadCards() {
  var x = new XMLHttpRequest();
  x.open('GET', '/panel/api', true);
  x.onreadystatechange = function () {
    if (x.readyState === 4 && x.status === 200) { onDataText(x.responseText); }
  };
  x.send(null);
}
loadCards();
setInterval(loadCards, 45000);
function postJSON(url, data, onDone) {
  var x = new XMLHttpRequest();
  x.open('POST', url, true);
  x.setRequestHeader('Content-Type', 'application/json');
  x.onreadystatechange = function () {
    if (x.readyState === 4) {
      var body = null;
      try { body = JSON.parse(x.responseText); } catch (e) { body = null; }
      onDone(x.status === 200 && body ? body : null);
    }
  };
  x.send(JSON.stringify(data));
}
function sayIn(node, text, bad) {
  if (!node) { return; }
  reset(node);
  node.appendChild(el('p', bad ? 'bad' : 'muted', text));
}
function markDone(name) {
  postJSON('/panel/shopping/done', {item: name}, function (data) {
    if (data && data.ok && data.card) { fillShopping(data.card); }
  });
}
var ASK_KEY = '';
var ASK_ROOM = '';
function askAction(key, url, inputId) {
  var input = document.getElementById(inputId);
  var room = ((input && input.value) || '').replace(/^\\s+|\\s+$/g, '');
  if (!room) { return; }
  postJSON(url, {room: room}, function (data) {
    if (!data) { sayIn(box(key), W.again, true); return; }
    ASK_KEY = key;
    ASK_ROOM = room;
    if (data.needs_confirm) {
      var text = document.getElementById('panel-ask-text');
      if (text) { text.textContent = (data.summary || '') + '. ' + (data.question || ''); }
      var ask = document.getElementById('panel-ask');
      if (ask) { ask.style.display = 'block'; }
    } else {
      sayIn(box(key), data.question || data.summary || '');
    }
  });
}
function hideAsk() {
  var ask = document.getElementById('panel-ask');
  if (ask) { ask.style.display = 'none'; }
}
document.getElementById('panel-yes').addEventListener('click', function () {
  hideAsk();
__YES_LINES__});
document.getElementById('panel-no').addEventListener('click', function () {
  hideAsk();
});
__ASK_LINES__document.getElementById('panel-add').addEventListener('click', function () {
  var input = document.getElementById('panel-item');
  var item = ((input && input.value) || '').replace(/^\\s+|\\s+$/g, '');
  if (!item) { return; }
  postJSON('/panel/shopping/add', {item: item}, function (data) {
    if (!data) { return; }
    if (data.ok) { input.value = ''; fillShopping(data.card); }
    else { sayIn(box('shopping'), data.error || W.again, true); }
  });
});
function playAnswer(text) {
  if (!text) { return; }
  var x = new XMLHttpRequest();
  x.open('POST', '/v1/tts', true);
  x.setRequestHeader('Content-Type', 'application/json');
  x.responseType = 'blob';
  x.onreadystatechange = function () {
    if (x.readyState === 4 && x.status === 200 && x.response) {
      var url = (window.URL || window.webkitURL).createObjectURL(x.response);
      new Audio(url).play();
    }
  };
  x.send(JSON.stringify({text: text}));
}
function askCepuk(transcript) {
  postJSON('/v1/chat_auto', {message: transcript, project: W.project}, function (data) {
    playAnswer(data && data.reply ? data.reply : '');
  });
}
function sendClip(blob) {
  var form = new FormData();
  form.append('file', blob, 'panel-voice.webm');
  form.append('project', W.project);
  form.append('path', 'panel/voice.webm');
  var x = new XMLHttpRequest();
  x.open('POST', '/v1/upload', true);
  x.onreadystatechange = function () {
    if (x.readyState === 4) {
      var body = null;
      try { body = JSON.parse(x.responseText); } catch (e) { body = null; }
      if (x.status === 200 && body && body.transcript) { askCepuk(body.transcript); }
    }
  };
  x.send(form);
}
function recordTalk() {
  var talk = document.getElementById('panel-talk');
  if (!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia && window.MediaRecorder)) {
    if (talk) { talk.textContent = W.no_mic; }
    return;
  }
  navigator.mediaDevices.getUserMedia({audio: true}).then(function (stream) {
    var parts = [];
    var rec = new MediaRecorder(stream);
    rec.ondataavailable = function (ev) { if (ev.size) { parts.push(ev.data); } };
    rec.onstop = function () {
      var tracks = stream.getTracks();
      for (var i = 0; i < tracks.length; i++) { tracks[i].stop(); }
      sendClip(new Blob(parts, {type: 'audio/webm'}));
      if (talk) { talk.textContent = W.talk; }
    };
    if (talk) { talk.textContent = W.listening; }
    rec.start();
    setTimeout(function () { rec.stop(); }, 8000);
  });
}
document.getElementById('panel-talk').addEventListener('click', function () {
  recordTalk();
});
""".replace("__WORDS__", json.dumps(words, ensure_ascii=False))
        .replace("__YES_LINES__", _plugin_yes_lines(actions))
        .replace("__ASK_LINES__", _plugin_ask_lines(actions)))


def _action_cards(actions: Dict[str, Dict[str, str]], words: Dict[str, Any]) -> str:
    """One row per plugin card that offered an action: the field for the place and the button
    that asks, both carrying the paths of this card's own endpoints in `data-*` — assembled from
    the card's key, so the page shows where its answer goes and the core names no plugin."""
    parts = []
    for key in sorted(actions):
        paths = actions[key]
        key_id = _key_id(key)
        parts.append(
            '<span class="action-card" data-key="%s" data-preview="%s" data-confirm="%s">\n'
            '<input id="panel-room-%s" type="text" autocomplete="off" placeholder="%s">\n'
            '<button id="panel-ask-%s" type="button">%s</button>\n'
            '</span>\n'
            % (html.escape(key, quote=True),
               html.escape(paths["preview"], quote=True),
               html.escape(paths["confirm"], quote=True),
               html.escape(key_id, quote=True),
               html.escape(words["room_hint"], quote=True),
               html.escape(key_id, quote=True),
               html.escape(words["clean"], quote=True)))
    return "".join(parts)


def render_panel_page(language: Optional[str], now: Any = None,
                      project: Optional[str] = None) -> str:
    """The whole panel: HTML, CSS and the ES5 script in one answer, with no link pointing
    outside. The server paints only the shell — the titles of the cards it will show, the finger
    row and the clock — and reads no source here, so the answer is instant; the script then
    fills the boxes from GET /panel/api and acts through the POST endpoints the card owners
    register, the plugins' own among them."""
    lang = honesty.template_language(language)
    dt = _now_of(now)
    book = home_cards_runtime.PLACEHOLDER_LABELS[lang]
    words = dict(PANEL_WORDS[lang])
    words["project"] = str(project or "")
    actions = plugin_panel_cards()
    titles = "".join(
        '<section class="card"><h2>%s</h2>'
        '<div id="box-%s"><p class="wait">…</p></div></section>\n'
        % (html.escape(book.get(key) or key, quote=False), _key_id(key))
        for key in panel_keys()
    )
    actions_html = (
        '<div class="actions">\n'
        '<button id="panel-talk">%s</button>\n'
        '<input id="panel-item" type="text" autocomplete="off" placeholder="%s">\n'
        '<button id="panel-add">%s</button>\n'
        '%s'
        '</div>\n'
    ) % (html.escape(words["talk"], quote=True),
         html.escape(words["item_hint"], quote=True),
         html.escape(words["add"], quote=True),
         _action_cards(actions, words))
    ask = (
        '<div id="panel-ask">\n<p id="panel-ask-text"></p>\n'
        '<button id="panel-yes">%s</button><button id="panel-no">%s</button>\n'
        '</div>\n'
    ) % (html.escape(words["yes"], quote=True), html.escape(words["no"], quote=True))
    return (
        '<!doctype html>\n<html lang="%s">\n<head>\n'
        '<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">\n'
        '<title>Cepuk</title>\n<style>%s</style>\n</head>\n'
        '<body class="%s">\n'
        '<header>%s'
        '<img class="brand-wordmark" alt="Cepuk" src="/brand/wordmark_clear.svg">'
        '<div id="panel-clock"><span id="panel-time">--:--</span>'
        '<span id="panel-date">&nbsp;</span></div></header>\n'
        '<main class="cards">\n%s</main>\n%s%s'
        '<script>%s</script>\n</body>\n</html>\n'
    ) % (lang, PAGE_CSS, body_class(dt), DROP_SVG, titles, actions_html, ask,
         _page_script(words, actions))
