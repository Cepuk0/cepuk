#!/usr/bin/env python3
"""
The /home card grid page (the home center v1 for the tablet in the hall and the phone).

The page shows the eight blocks `home_cards_runtime` builds: one `article.card` per block,
each card shows only its own block, and the honest phrase of a source that does not answer
stays inside that card only. The page is self-contained — nothing is downloaded, CSS and
script are inside the page — dark as the chat, cards rounded, the grid fills the whole screen,
the base size is 18 px and nothing is below 16 px. The page answers at once with the skeleton of
every card and fills each card by its own GET /v1/home/card/<key>, and refreshes itself every
60 s; the time it shows is Berlin. The clothing line of a person is
short and opens on tap (a details block). No model is asked here and no episode is written here.

The wording of the failure phrase is not made here: it comes from the payload, which the owners
(`chat_honesty_runtime`, `clothing_runtime`, `mission_runtime`, `robot_chat_runtime`) already
built. This module only puts each phrase into its own card.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Dict, Optional
from zoneinfo import ZoneInfo

import brand_identity_runtime
import cepuk_settings_runtime
import chat_honesty_runtime as honesty
import home_cards_runtime
import plugin_runtime
import weather_runtime

REFRESH_SECONDS = 60000
# How far the page pushes its flyers apart, ms: card i takes off at i * CARD_STAGGER_MS.
# The test of the meaning ("the drops leave one by one") reads this constant instead of
# writing a second magic number that the page and the test would each have to remember.
CARD_STAGGER_MS = 80

# The language this home center answers in when the visit names none and nothing is stored: the
# language of the household, the default the other owners of the home keep (shopping_list_runtime,
# robot_chat_runtime, action_format_runtime). A header or a stored preference still wins.
HOUSEHOLD_LANGUAGE = "ru"

# Words of the page itself: the title, the button, the link words. The placeholder labels come
# from home_cards_runtime.PLACEHOLDER_LABELS, so they are not repeated here.
PAGE_WORDS: Dict[str, Dict[str, Any]] = {
    "ru": {"title": "Обзор", "button": "Обновить", "more": "подробнее", "show_all": "Показать все",
           "hours": "часы сегодня", "home": "Обзор", "shown_of": "показаны {shown} из {total}",
           "hour_line": "{time} {t} °C",
           "cards": {"weather": "Погода", "shopping": "Список покупок", "robot": "Робот", "lab": "Лаборатория"},
           "state": "состояние", "battery": "заряд", "room": "комната", "problems": "проблемы базы",
           "places": "места", "lab_link": "статус лаборатории", "empty": "пусто",
              "queued": "очередь", "answer": "ждёт ответа", "back": "назад", "cap": "ждём ответ",
              "fallback": "источник не ответил"},
    "de": {"title": "Übersicht", "button": "Aktualisieren", "more": "Details", "show_all": "Alle zeigen",
           "hours": "Stunden heute", "home": "Übersicht", "shown_of": "gezeigt {shown} von {total}",
           "hour_line": "{time} {t} °C",
           "cards": {"weather": "Wetter", "shopping": "Einkaufsliste", "robot": "Roboter", "lab": "Labor"},
           "state": "Zustand", "battery": "Akku", "room": "Raum", "problems": "Probleme der Basis",
           "places": "Orte", "lab_link": "Labor-Status", "empty": "leer",
              "queued": "Warteschlange", "answer": "Antwort nötig", "back": "zurück", "cap": "Antwort kommt",
              "fallback": "die Quelle hat nicht geantwortet"},
    "en": {"title": "Overview", "button": "Refresh", "more": "details", "show_all": "Show all",
          "hours": "hours of today", "home": "Overview", "shown_of": "shown {shown} of {total}",
          "hour_line": "{time} {t} °C",
           "cards": {"weather": "Weather", "shopping": "Shopping list", "robot": "Robot", "lab": "Lab"},
           "state": "state", "battery": "battery", "room": "room", "problems": "dock problems",
            "places": "places", "lab_link": "lab status", "empty": "empty",
                "queued": "queue", "answer": "answer needed", "back": "back", "cap": "waiting for the source",
                "fallback": "the source did not answer"},
}

# The two plain words of the lab card are owned by the lab card's module; the page and its scripts
# read the same words from its wordbook, so nobody repeats them here.
for _lab_lang in ("ru", "de", "en"):
    PAGE_WORDS[_lab_lang].update(home_cards_runtime.LAB_WORDS[_lab_lang])
del _lab_lang

# The colour each card type is read in: dark card, bright accent, and every one of them reads
# on the dark card with the WCAG ratio (the test computes it from these values).
ACCENT_COLORS: Dict[str, str] = {
    "weather": "#ffc94d",
    "shopping": "#7ce2b0",
    "robot": "#8fd0ff",
    "lab": "#ff9f6b",
    "notes": "#e88fd8",
    "chat": "#dcdcdc",
    "sell": "#e0b3ff",
}

# The bar at the bottom of every page: the sections of Cepuk, the present one lit. A page of a single
# card belongs to the overview. Without a lab there is no section for it.
NAV_WORDS: Dict[str, Dict[str, str]] = {
    "ru": {"bar": "Разделы", "chat": "Чат", "overview": "Обзор", "lab": "Лаборатория", "me": "Cepuk"},
    "de": {"bar": "Bereiche", "chat": "Chat", "overview": "Übersicht", "lab": "Labor", "me": "Cepuk"},
    "en": {"bar": "Sections", "chat": "Chat", "overview": "Overview", "lab": "Lab", "me": "Cepuk"},
}
NAV_LINKS = {"chat": "/", "overview": "/home", "lab": "/status", "me": "/mind"}
NAV_ICONS = {
    "chat": '<path d="M4 5h16v11H10l-5 4v-4H4z"/>',
    "overview": '<rect x="4" y="4" width="7" height="7" rx="1.5"/><rect x="13" y="4" width="7" height="7" rx="1.5"/>'
                '<rect x="4" y="13" width="7" height="7" rx="1.5"/><rect x="13" y="13" width="7" height="7" rx="1.5"/>',
    "lab": '<path d="M9 3h6M10 3v6l-5 9a2 2 0 0 0 2 3h10a2 2 0 0 0 2-3l-5-9V3M7.5 15h9"/>',
    "me": '<path d="M17.5 7.5A7 7 0 1 0 17.5 16.5"/><path d="M19 9.5c1.3 1.8 1.8 2.6 1.8 3.5a1.8 1.8 0 0 1-3.6 0c0-.9.5-1.7 1.8-3.5z"/>',
}
NAV_HEIGHT = 58
NAV_CSS = """
.sections { display: flex; justify-content: center; box-sizing: border-box; height: %(high)dpx; padding: 5px 8px; padding: 5px max(8px, calc(50%% - 320px));
  background: #0d1316; border-top: 1px solid #1f2b31; font-family: system-ui, sans-serif; }
.sections a { flex: 1 1 0; min-width: 0; display: flex; flex-direction: column; align-items: center;
  justify-content: center; gap: 3px; border-radius: 12px; color: #93a5ac; font-size: 16px; line-height: 1.1; text-decoration: none; }
.sections svg { width: 22px; height: 22px; fill: none; stroke: currentColor; stroke-width: 1.7; stroke-linecap: round; stroke-linejoin: round; }
.sections a[aria-current] { color: #d8f8ff; background: #11303a; box-shadow: inset 0 0 0 1px #5fdcf5, 0 0 12px rgba(95, 220, 245, .3); }
/* four names side by side do not fit a phone in the size of the text; the picture above helps */
@media (max-width: 560px) { .sections a { font-size: 13px; } }
.sections a:focus-visible { outline: 2px solid #5fdcf5; outline-offset: -2px; }
""" % {"high": NAV_HEIGHT}
# A page that scrolls as a whole keeps the bar at the bottom of the window.
NAV_FIXED_CSS = NAV_CSS + """
.sections { position: fixed; left: 0; right: 0; bottom: 0; z-index: 40; }
body { padding-bottom: %dpx !important; }
""" % (NAV_HEIGHT + 14)

DEVICES_CSS = """
a.devices { display: flex; align-items: center; gap: 10px; min-height: 48px; margin: 0 14px 14px; padding: 10px 16px; border: 1px solid #5fdcf5; border-radius: 14px; background: #11303a; color: #d8f8ff; text-decoration: none; font-weight: 600; }
a.devices:focus-visible { outline: 3px solid #5fdcf5; outline-offset: 2px; }
"""

BACK_ICON = ('<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true">'
             '<path d="M14.5 5 8 12l6.5 7" fill="none" stroke="currentColor" stroke-width="2" '
             'stroke-linecap="round" stroke-linejoin="round"/></svg>')

# The live brand lamp of the header: byte for byte the markup the shared web/brand/drop.js
# module answers from lampHTML(), kept here as the server-rendered shape of the same lamp so
# the page shows the lamp before any script runs. The four blobs melt under the shared #goo
# filter and move on the shared module's lamp timings; the styles come from the module too.
LAMP_HTML = ('<span class="lamp-wrap"><span class="brand-lamp logo"><span class="lava">'
             '<span class="blob b1"></span><span class="blob b2"></span>'
             '<span class="blob b3"></span><span class="blob b4"></span></span></span></span>')

# The shared melt lives once per page as an SVG filter the module's CSS points #goo at.
GOO_SVG = ('<svg class="brand-goo" aria-hidden="true" focusable="false">'
           '<filter id="goo">'
           '<feGaussianBlur in="SourceGraphic" stdDeviation="2.6" result="blur"/>'
           '<feColorMatrix in="blur" mode="matrix" '
           'values="1 0 0 0 0  0 1 0 0 0  0 0 1 0 0  0 0 0 18 -8"/>'
           '</filter></svg>')

# The shared splash film tag: the home page embeds it in its body, the other pages of the
# center get it through with_splash() so all of them load the same module file.
SPLASH_SCRIPT = brand_identity_runtime.with_current_scripts('<script src="/brand/splash.js"></script>')


def _home_zone() -> ZoneInfo:
    return ZoneInfo(weather_runtime.timezone())


def with_splash(html: str) -> str:
    """Let the shared splash module into a page another module built: the same tag the home
    page and the chat carry. It goes after the closing </html> rather than before </body> so
    pages assembled from fixed templates (the status page template on /speed) keep every piece
    of their template byte for byte; the browser pulls a script there into the page and runs it."""
    return html.rstrip() + "\n" + SPLASH_SCRIPT

# The dress of every page that only reads something out (notes, speed, what Cepuk decided): the
# same dark ground, letters and rounded blocks as the home page, on the phone and on the wide screen.
DOCUMENT_CSS = """
* { box-sizing: border-box; }
body { font-family: system-ui, sans-serif; font-size: 18px; line-height: 1.45; margin: 0 auto;
  max-width: 820px; padding: 14px; background: #0b0b0b; color: #eee; overflow-wrap: anywhere; }
h1 { font-size: 24px; margin: 14px 0; }
h2 { font-size: 20px; margin: 0 0 8px; }
p { margin: 4px 0; }
a { color: #8fd0ff; }
section { background: #141414; border: 1px solid #2a2a2a; border-radius: 14px; padding: 14px; margin: 0 0 12px; }
ul { list-style: none; margin: 0; padding: 0; }
li { padding: 8px 0; border-top: 1px solid #222; }
li:first-child { border-top: 0; }
table { width: 100%; border-collapse: collapse; }
th { text-align: left; font-weight: 400; color: #9a9a9a; }
th, td { padding: 6px 8px 6px 0; vertical-align: top; }
textarea { width: 100%; font: inherit; padding: 10px; border-radius: 14px; border: 1px solid #2a2a2a;
  background: #1f1f1f; color: #eee; }
button { font: inherit; padding: 10px 16px; margin-top: 8px; border-radius: 14px;
  border: 1px solid #2a2a2a; background: #1f1f1f; color: #eee; cursor: pointer; }
.time, .why, .leans, .extra { font-size: 16px; color: #9a9a9a; }
header.page { margin: 0 0 6px; }
"""


def document_page(title: str, body: str, lang: str, script: str = "", here: str = "overview") -> str:
    """One whole page of that dress: the way back or the section it is, its name and its blocks."""
    return with_splash(PAGE_TEMPLATE.format(
        lang=lang, head=brand_identity_runtime.head(title), css=HOME_HEADER_CSS + DOCUMENT_CSS + NAV_FIXED_CSS,
        body=(page_header_html(lang) if here == "overview" else "")
        + f"<h1>{esc(title)}</h1>{body}{nav_html(lang, here)}", script=script))


PAGE_TEMPLATE = "<!DOCTYPE html>\n<html lang=\"{lang}\">\n<head>\n" \
                "<meta charset=\"utf-8\">\n<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n" \
                "{head}\n<style>{css}</style>\n</head>\n<body>\n{body}\n<script>{script}</script>\n" \
                "</body>\n</html>"

# No fixed width: the grid takes the whole screen, from the phone in any orientation to the 12" tablet.
# The cards touch each other without a gap, and one card is capped in height: what does not fit is
# read inside the card, not by growing the card past its cap.
PAGE_CSS = """
* { box-sizing: border-box; }
html, body { min-height: 100vh; margin: 0; }
body { font-family: system-ui, sans-serif; font-size: 18px; background: #0b0b0b; color: #eee; }
h1 { font-size: 22px; margin: 14px 14px 6px; }
header.page { margin: 14px 14px 6px; }
header.page .home-link, .home-link { font-size: 18px; color: #eee; text-decoration: none; }
header.page .home-link svg { vertical-align: middle; }
select.lang-switch { font-size: 18px; padding: 8px 10px; margin: 0 14px 12px; border-radius: 14px;
  border: 1px solid #2a2a2a; background: #1f1f1f; color: #eee; }
.stamp { font-size: 18px; margin: 0 14px 10px; color: #9a9a9a; }
button { font-size: 18px; padding: 10px 14px; margin: 0 14px 12px; border-radius: 14px;
  border: 1px solid #2a2a2a; background: #1f1f1f; color: #eee; cursor: pointer; }
.top { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 10px; padding: 12px 14px 4px; }
.top h1 { margin: 0 auto 0 0; }
.top .home-link { font-size: 22px; }
.top .home-link svg { display: none; }
.top button, .top select.lang-switch { margin: 0; font-size: 16px; padding: 8px 10px; }
.splash-overlay, .lava, body.drops article.card .drop-box { top: 0; right: 0; bottom: 0; left: 0; }
.brand-lamp .lava { top: 4px; right: 4px; bottom: 4px; left: 4px; }
.top.second { padding: 0 14px 12px; }
.top .stamp { font-size: 16px; margin: 0 auto 0 0; }
main.grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 220px), 1fr));
  gap: 0; padding: 0 14px 14px; }
article.card { position: relative; background: #141414; border: 1px solid #2a2a2a; border-radius: 14px; padding: 14px;
  overflow-wrap: anywhere; max-height: 240px; overflow: auto; }
article.card h2 { font-size: 20px; margin: 0 0 8px; }
article.card h2 a { color: inherit; text-decoration: none; }
article.card p { font-size: 18px; margin: 4px 0; }
article.card ul { font-size: 18px; margin: 4px 0; padding-left: 18px; }
article.card li { font-size: 18px; margin: 4px 0; }
article.card a { font-size: 18px; color: inherit; }
article.card details { font-size: 18px; margin: 4px 0; }
article.card summary { font-size: 18px; cursor: pointer; }
article.card details, article.card summary { position: relative; z-index: 1; }
article.card .error { font-size: 18px; color: #ffb3b3; }
article.card .ask { font-size: 18px; color: #cfcfcf; }
article.card .waiting { font-size: 18px; color: #9a9a9a; }
/* A card that has landed — its block home and its drop come to rest — has nothing left to wait
   for: the waiting line goes away, the same way .data stays invisible above until this moment.
   A source that does not answer settles at once (see settle/giveUp), so its honest line never
   stands together with the waiting one. */
article.card.landed .waiting { display: none; }
/* The colour of a card is a 4 px cap along its top edge — the card text keeps the colour of the
   page, so what a person reads stays readable and the accent only marks which card it is. The cap
   is pulled into the card's padding so it spans the whole top edge under the rounded corners. */
article.card .cap { display: block; height: 4px; margin: -14px -14px 10px; border-radius: 14px 14px 0 0; }
/* The heading of the card is its link: one heading per card. The heading itself, not the whole
   card, is the click surface — a click that lands on the card body must stay on the page. */
""" + "\n".join(
    f"article.card.card-{key} .cap {{ background: {colour}; }}" for key, colour in ACCENT_COLORS.items()
) + """
/* The lamp's own geometry, blobs, melt and timings come from the shared web/brand/drop.js
   module; this page only places the lamp in the heading and keeps the SVG out of the flow. */
.brand-goo { position: absolute; width: 0; height: 0; overflow: hidden; }
.brand-lamp { display: inline-block; margin-right: 10px; vertical-align: middle; }
@media (prefers-reduced-motion: reduce) {
  body .blob { animation: none; }
  body .drop-box { animation: none; }
  body .lava.pop { animation-duration: .18s; }
  body .spray { animation-duration: .18s; }
}
"""

# The house rules of the CSS above, read from it: a page that cannot reach the style block of this
# module still shows the house the same way, from the same source.
HOME_HEADER_CSS = "\n".join(line for line in PAGE_CSS.splitlines() if "header.page" in line)

# The lines of one block, in the language of the page: this one renderer is what the home page and
# the strip of the chat page both use, so the words of a block are read from the wordbook of this
# module in one place only, and the phrase of a failed source stays inside its own block.
CARD_DATA_JS = """
function esc(value) {
  return String(value === null || value === undefined ? "" : value).replace(/[&<>"]/g, function (c) {
    return {"&": "&amp;", "<": "&lt;", ">": "&gt;", "\\"": "&quot;"}[c];
  });
}
function list(items) {
  return "<ul>" + (items || []).map(function (item) { return "<li>" + esc(item) + "</li>"; }).join("") + "</ul>";
}
function showAll(key, block) {
  if (!block.more) return "";
  var total = key === "shopping" ? block.total : key === "chat" ? block.count : null;
  var shown = key === "shopping" ? (block.items || []).length
            : key === "chat" ? (block.lines || []).length : (block.notes || []).length;
  var body = (total && shown < total)
    ? "<p>" + esc(WORDS.shown_of.replace("{shown}", shown).replace("{total}", total)) + "</p>" : "";
  var rest = (block.rest || []).filter(function (line) { return line; });
  if (rest.length) {
    body += '<template class="show-all-rest"><ul>'
      + rest.map(function (line) { return "<li>" + esc(line) + "</li>"; }).join("")
      + "</ul></template>";
  }
  return '<details class="show-all"><summary>' + esc(WORDS.show_all) + "</summary>"
    + body + '<p><a href="' + esc(block.link) + '">' + esc(block.label) + "</a></p></details>";
}
/* Opening a card's «Показать все» hands its own rest lines to the list: the template waits
   inside the details, and one clone moves the list in under the summary, above the page link.
   The clone rides the click itself, not only the later toggle event, so the list is in the
   card the moment the click ends; toggle still covers a details opened without a click. */
function openRest(details) {
  var tpl = details.querySelector("template.show-all-rest");
  if (!tpl || details.querySelector("ul.show-all-rest")) return;
  var nodes = tpl.content.cloneNode(true);
  var lists = nodes.querySelectorAll("ul");
  for (var i = 0; i < lists.length; i++) lists[i].className = "show-all-rest";
  var link = details.querySelector("p a");
  details.insertBefore(nodes, link ? link.parentNode : null);
}
document.addEventListener("click", function (event) {
  var summary = event.target && event.target.closest
    ? event.target.closest("details.show-all > summary") : null;
  if (summary) openRest(summary.parentNode);
}, true);
document.addEventListener("toggle", function (event) {
  var details = event.target;
  if (details && details.classList && details.classList.contains("show-all") && details.open) openRest(details);
}, true);
function dataFor(key, block) {
  if (!block.ok) return '<p class="' + (block.ask ? "ask" : "error") + '">' + esc(block.error) + "</p>";
  if (key === "weather") {
    var out = "<p>" + esc(block.now) + "</p><p>" + esc(block.today) + "</p><p>" + esc(block.tomorrow) + "</p>";
    (block.people || []).forEach(function (person) {
      out += "<p>" + esc(person.name) + ": " + esc(person.short) + "</p>"
        + "<details><summary>" + esc(WORDS.more) + "</summary>" + esc(person.full) + "</details>";
    });
    return out;
  }
  if (key === "shopping") {
    var items = (block.items || []).map(function (entry) {
      return esc(entry.item) + (entry.added_by ? " (" + esc(entry.added_by) + ")" : "");
    });
    return (items.length ? list(items) : "<p>" + esc(WORDS.empty) + "</p>") + showAll(key, block);
  }
  if (key === "robot") {
    var parts = [WORDS.state + ": " + esc(block.state), WORDS.battery + ": " + esc(block.battery) + "%"];
    if (block.room) parts.push(WORDS.room + ": " + esc(block.room));
    if (block.problems && block.problems.length) parts.push(WORDS.problems + ": " + esc(block.problems.join(", ")));
    return "<p>" + parts.join(" — ") + "</p>" + (block.line ? "<p>" + esc(block.line) + "</p>" : "");
  }
  if (key === "lab") {
    // The card's own lines already say in plain words what is being done and how many wait.
    var labLines = (block.lines || []).filter(function (line) { return line; });
    return (labLines.length ? list(labLines) : "") + showAll(key, block);
  }
  if (key === "notes") {
    var notes = (block.notes || []).filter(function (note) { return note.title; });
    return (notes.length ? list(notes.map(function (note) { return esc(note.title); }))
                        : "<p>" + esc(WORDS.empty) + "</p>") + showAll(key, block);
  }
  if (key === "chat") {
    var lines = (block.lines || []).filter(function (line) { return line; });
    return (lines.length ? list(lines.map(function (line) { return esc(line); })) : "<p>" + esc(WORDS.empty) + "</p>") + showAll(key, block);
  }
  if (key === "sell" && block.line) return "<p>" + esc(block.line) + "</p>";
  return "";
}
"""

# The page rebuilds each card from the JSON answer of GET /home/api; the phrase of a failed
# source is taken from that block, so a failure of one source still stays in its own card.
REFRESH_SCRIPT = """
var LANG = {lang};
var WORDS = {words};
var TZ = {tz};
var API = "/home/api";
function berlin(value) {{
  try {{
    return new Intl.DateTimeFormat(LANG, {{timeZone: TZ, hour: "2-digit", minute: "2-digit"}})
      .format(new Date(value));
  }} catch (e) {{ return ""; }}
}}
function paint(blocks) {{
  document.querySelectorAll("article.card").forEach(function (card) {{
    var key = card.getAttribute("data-card");
    var block = blocks[key];
    if (!block) return;
    card.querySelector(".data").innerHTML = dataFor(key, block);
    var anchor = card.querySelector('a[data-link="' + key + '"]');
    if (anchor && block.link) anchor.href = block.link;
    if (block.accent) card.setAttribute("data-accent", block.accent);
  }});
}}
async function refresh() {{
  var response = await fetch(API);
  var answer = await response.json();
  var blocks = answer.cards || answer;
  document.getElementById("stamp").textContent = berlin(answer.generatedAt || blocks.generatedAt);
  paint(blocks);
}}
refresh();
setInterval(refresh, {seconds});
"""

# The page answers at once with this skeleton: every card is there with its name, but the data of
# a card arrives only when the card's own GET /v1/home/card/<key> has come home. One silent source
# can therefore never hold up the painting of the other cards. Each card holds an empty .drop-box
# that stays hidden until the flight of its OWN drop lands (the shared module sheds .hidden at
# onfinish), so the page never shows the box and a flyer of the same flight together; once the
# block comes home too, web/brand/drop.js pops the box and the data of the card fades in.
# One markup for both places the card box is born (the server skeleton and the JS fallback), so
# they can never drift apart.
DROP_BOX_HTML = ('<div class="drop-box hidden"><div class="lava">'
                 '<span class="blob b1"></span><span class="blob b2"></span>'
                 '<span class="blob b3"></span></div></div>')
SKELETON_SCRIPT = """
var LANG = {lang};
var WORDS = {words};
var TZ = {tz};
{data}
var DROP_BOX_INNER = {drop_box_inner};
function berlin(value) {{
  try {{
    return new Intl.DateTimeFormat(LANG, {{timeZone: TZ, hour: "2-digit", minute: "2-digit"}})
      .format(new Date(value));
  }} catch (e) {{ return ""; }}
}}
function paint(key, block) {{
  var card = document.querySelector('article.card[data-card="' + key + '"]');
  if (!card || !block) return;
  card.querySelector(".data").innerHTML = dataFor(key, block);
  var anchor = card.querySelector('a[data-link="' + key + '"]');
  if (anchor && block.link) anchor.href = block.link;
  if (block.accent) card.setAttribute("data-accent", block.accent);
}}
var pending = 0;
function finishCard(card) {{
  if (!card) return;
  if (!card.dataset.done) {{
    if (card.dataset.flying || !card.dataset.settled) return;   // needs both: the drop landed, the block home
    card.dataset.done = "1";
    card.classList.add("landed");
  }}
  // The box bursts once the flight of its own card is over — on a landing, or later for a card
  // that already settled without waiting: a source that does not answer has nothing to bring.
  if (!card.dataset.popped && !card.dataset.flying && card.dataset.settled) {{
    card.dataset.popped = "1";
    if (window.cepukDrop) {{
      var box = card.querySelector(".drop-box");
      if (box) window.cepukDrop.pop(box);
    }}
  }}
}}
// A source that did not answer settles the card at once: its honest line is already in the data
// and the card lands, so the waiting phrase never stands beside it. The droplet is not forced
// out of the air — the box bursts when its own flight comes home, which cancels it (drop.js: an
// answer means the waiting is over). Without a flight the burst happens right away.
function settleWithoutDrop(card) {{
  if (!card || card.dataset.done) return;
  card.dataset.settled = "1";
  card.dataset.done = "1";
  card.classList.add("landed");
  if (!card.dataset.flying) finishCard(card);
}}
function settle(key, block) {{
  var card = document.querySelector('article.card[data-card="' + key + '"]');
  paint(key, block);
  if (card) {{
    if (block && block.ok === false) {{
      settleWithoutDrop(card);
    }} else {{
      card.dataset.settled = "1";
      finishCard(card);
    }}
  }}
  pending = Math.max(0, pending - 1);
  if (pending === 0 && window.cepukDrop) window.cepukDrop.loading(false);
}}
function giveUp(key) {{
  pending = Math.max(0, pending - 1);
  if (pending === 0 && window.cepukDrop) window.cepukDrop.loading(false);
  var card = document.querySelector('article.card[data-card="' + key + '"]');
  if (!card || card.dataset.done) return;
  card.querySelector(".data").innerHTML = '<p class="error">' + esc(WORDS.fallback) + "</p>";
  settleWithoutDrop(card);
}}
async function load(key) {{
  try {{
    var response = await fetch("/v1/home/card/" + key + "?lang=" + LANG);
    var block = await response.json();
    if (block && block.generatedAt) {{
      document.getElementById("stamp").textContent = berlin(block.generatedAt);
    }}
    settle(key, block);
  }} catch (e) {{ /* the source gave no answer: one honest line in the card, then the drop lands */ giveUp(key); }}
}}
function refresh(withSend) {{
  var cards = Array.prototype.slice.call(document.querySelectorAll("article.card"));
  pending = cards.length;
  if (window.cepukDrop) {{
    if (withSend) window.cepukDrop.play("send", 0.8);
    window.cepukDrop.loading(true);
  }}
  cards.forEach(function (card, i) {{
    var key = card.getAttribute("data-card");
    card.dataset.done = "";
    delete card.dataset.settled;
    delete card.dataset.popped;
    card.classList.remove("landed");   // waiting again until the new block and its drop come home
    if (window.cepukDrop) {{
      var box = card.querySelector(".drop-box");
      if (!box) {{
        card.insertAdjacentHTML("beforeend", DROP_BOX_INNER);
        box = card.querySelector(".drop-box");
      }}
      card.dataset.flying = "1";
      window.cepukDrop.flyTo(box, i * {CARD_STAGGER_MS}, function () {{
        card.dataset.flying = "";
        finishCard(card);
      }});
    }}
    load(key);
  }});
}}
document.body.classList.add("drops");
refresh(false);
setInterval(function () {{ refresh(false); }}, {seconds});
"""


def esc(value: Any) -> str:
    """HTML-escape what a source reports, so the page shows the words as they are."""
    text = "" if value is None else str(value)
    return (text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def page_language(project: Optional[str] = None, accept_language: Optional[str] = None,
                  requested: Optional[str] = None, cookie: Optional[str] = None) -> str:
    """The language the page answers in: what the person picked on the switch of this visit, else
    the language he picked on his device and the page remembered in a cookie, else the language he
    decided for the project, else the header of the visit, else the language of the household.
    The browser header is the weakest word: the person's own choice wins over it."""
    picked = str(requested or "").strip().lower()
    if picked in SWITCH_CODES:
        return honesty.template_language(picked)
    kept = str(cookie or "").split("-")[0].strip().lower()
    if kept in SWITCH_CODES:
        return honesty.template_language(kept)
    return honesty.template_language(home_cards_runtime.preferred_language(project, accept_language)
                                     or cepuk_settings_runtime.chosen_language() or HOUSEHOLD_LANGUAGE)


# The cookie a person's language choice is kept in: every page of the center reads it back, so
# the choice made once stands until the person makes another one.
LANGUAGE_COOKIE = "cepuk_lang"


def language_cookie_js(value_js: str) -> str:
    """The JS that keeps a language choice on the device for a year, on every page of the site."""
    return ("document.cookie = 'cepuk_lang=' + " + value_js +
            " + ';path=/;max-age=31536000;samesite=Lax';")


# The name each language calls itself by: the switch shows these names, not the words of one
# language, so a page answers in one language and the names of the other languages stay their own.
LANGUAGE_NAMES = {"ru": "Русский", "de": "Deutsch", "en": "English"}
SWITCH_CODES = ("ru", "de", "en")
# The cards whose content can grow past the preview line: their own page or the show-all line.
SHOW_ALL_KEYS = ("shopping", "lab", "notes", "chat")


def language_switch_html(lang: str) -> str:
    """The switch of the language of this page: the option the page answers in is the marked one,
    and picking another option keeps that choice on the device (the cookie every page of the
    center reads back) and asks the same page in that language."""
    code = honesty.template_language(lang)
    options = "".join(
        f'<option value="{name}"{" selected" if name == code else ""}>{esc(LANGUAGE_NAMES[name])}</option>'
        for name in SWITCH_CODES
    )
    keep = language_cookie_js("this.value").replace("'", "&#39;")
    return (f'<select class="lang-switch" onchange="{keep}window.location.href=\'?lang=\' + this.value">'
            f"{options}</select>")


def nav_html(lang: str, here: str) -> str:
    """The bar of the sections with ``here`` as the present one."""
    words = NAV_WORDS[honesty.template_language(lang)]
    links = "".join(
        f'<a href="{NAV_LINKS[key]}"{" aria-current=\'page\'" if key == here else ""}>'
        f'<svg viewBox="0 0 24 24" aria-hidden="true">{NAV_ICONS[key]}</svg>{esc(words[key])}</a>'
        for key in NAV_LINKS if key != "lab" or "lab" in home_cards_runtime.visible_card_keys())
    return f'<nav class="sections" aria-label="{esc(words["bar"])}">{links}</nav>'


def home_link_html(lang: str) -> str:
    """The way back from the page of one card to the overview."""
    code = honesty.template_language(lang)
    words = PAGE_WORDS[code]
    return f'<a class="home-link" href="/home">{BACK_ICON}{esc(words["home"])}</a>'


DEVICES_WORDS = {"ru": "Устройства и связь", "de": "Geräte und Verbindung", "en": "Devices and connection"}


def devices_link_html(lang: str) -> str:
    """The way to the map of the devices (computer_page_runtime.py)."""
    return (f'<a class="devices" href="/computers"><svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><path d="M12 9.5v-3M9.8 13.2 6.5 16M14.2 13.2l3.3 2.8M12 12h.01M12 4h.01M5 18h.01M19 18h.01" '
            f'fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round"/></svg>{esc(DEVICES_WORDS[honesty.template_language(lang)])}</a>')


def page_header_html(lang: str) -> str:
    """The top of a page that is not the home page itself: the house link of its own language, the
    same link the home page uses, so every page of the center goes home the same way."""
    return f'<header class="page">{home_link_html(lang)}</header>'


def insert_page_header(html: str, lang: str, here: str = "overview") -> str:
    """Put the bar of the sections and, on the page of one card, the way back to the overview into a page
    another module built: the rules go into the style block of that page, the marks at the start of the
    body content, after the indentation the template of that page keeps. The template of the page stays as it is:
    its own lines are not broken, so a test that reads the page as the template plus the content
    still reads the same template."""
    header = (page_header_html(lang) if here == "overview" else "") + nav_html(lang, here)
    if "</style>" in html:
        html = html.replace("</style>", "\n" + HOME_HEADER_CSS + NAV_FIXED_CSS + "</style>", 1)
    start = html.find("<body>\n")
    if start < 0:
        return html.replace("<body>", "<body>" + header, 1)
    end = start + len("<body>\n")
    while html[end:end + 1] in (" ", "\t"):
        end += 1
    return html[:end] + header + html[end:]


# The five cards the chat page shows as a strip above its own input, in the order the master named
# them. The name of a card and the page it opens come from home_cards_runtime, and the words of its
# data are the wordbook of this module: nothing here is a word made up for the strip.
STRIP_KEYS = ("weather", "shopping", "robot", "lab", "notes")


def _strip_keys() -> list:
    """The strip chips that answer: a plugin card shows only while its plugin is attached."""
    return [key for key in STRIP_KEYS if plugin_runtime.card_enabled(key)]


def card_strip_html(lang: str) -> str:
    """The strip of cards above the chat: one chip per card with `data-strip` in one compact row,
    its own target from the link table of home_cards_runtime and the name of the card from the
    labels there. The row holds no back control: the chip that is open closes again when it is tapped again, and the
    data opens as a sheet above the chat, so nothing had to be folded away."""
    code = honesty.template_language(lang)
    labels = home_cards_runtime.PLACEHOLDER_LABELS[code]
    entries = "".join(
        f'<button type="button" class="strip-card" data-strip="{key}" '
        f'data-href="{esc(home_cards_runtime.CARD_LINKS[key])}">{esc(labels[key])}</button>'
        for key in _strip_keys()
    )
    return (f'<nav class="card-strip" id="card-strip">{entries}</nav>'
            '<section class="strip-data" id="strip-data" data-strip-data hidden>'
            '<h2 id="strip-title"></h2><div id="strip-body"></div></section>')


# The plain JS of the strip: the chip a person taps shows its own block in a sheet that floats
# above the chat, just over the input line — the feed of the chat and its input never move, and
# tapping the open chip again closes the sheet again. The message area of the chat is never
# written into, so the chat keeps what it had.
CARD_STRIP_JS = """
var STRIP_API = "/home/api";
var STRIP_BLOCKS = {};
var STRIP_OPEN = "";
function stripPlacePanel(panel) {
  var area = document.querySelector(".input-area");
  var bottom = (area ? area.getBoundingClientRect().height : 0) + 10;
  panel.style.bottom = bottom + "px";
}
function stripShow(key) {
  var panel = document.getElementById("strip-data");
  var block = STRIP_BLOCKS[key];
  if (!panel || !block) return;
  if (STRIP_OPEN === key) { stripClose(); return; }
  document.getElementById("strip-title").textContent = block.label || STRIP_LABELS[key] || key;
  document.getElementById("strip-body").innerHTML = dataFor(key, block);
  stripPlacePanel(panel);
  panel.hidden = false;
  STRIP_OPEN = key;
  stripRefresh();
  document.querySelectorAll("[data-strip]").forEach(function (entry) {
    entry.classList.toggle("active", entry.getAttribute("data-strip") === key);
  });
}
function stripClose() {
  var panel = document.getElementById("strip-data");
  if (panel) panel.hidden = true;
  STRIP_OPEN = "";
  document.querySelectorAll("[data-strip]").forEach(function (entry) { entry.classList.remove("active"); });
}
async function stripFetch() {
  var response = await fetch(STRIP_API);
  var answer = await response.json();
  STRIP_BLOCKS = answer.cards || answer;
}
async function stripRefresh() {
  // An open sheet shows what is true now, not what was true when the page was opened.
  if (!STRIP_OPEN) return;
  try { await stripFetch(); } catch (error) { return; }
  var block = STRIP_BLOCKS[STRIP_OPEN];
  if (block) document.getElementById("strip-body").innerHTML = dataFor(STRIP_OPEN, block);
}
async function stripLoad() {
  await stripFetch();
  STRIP_KEYS.forEach(function (key) {
    var entry = document.querySelector('[data-strip="' + key + '"]');
    var block = STRIP_BLOCKS[key];
    if (!entry || !block) return;
    if (block.link) entry.setAttribute("data-href", block.link);
    entry.addEventListener("click", function (event) {
      event.preventDefault();
      stripShow(key);
    });
  });
}
stripLoad();
"""


def card_strip_script(lang: str) -> str:
    """The script of the strip: the words of the block are the wordbook of this module, the names of
    the cards are the labels home_cards_runtime has for them, and the data comes from GET /home/api,
    the same answer the home page reads."""
    code = honesty.template_language(lang)
    keys = _strip_keys()
    labels = {key: home_cards_runtime.PLACEHOLDER_LABELS[code][key] for key in keys}
    return (CARD_DATA_JS + "\n"
            + "var LANG = " + json.dumps(code) + ";\n"
            + "var WORDS = " + json.dumps(PAGE_WORDS[code], ensure_ascii=False) + ";\n"
            + "var STRIP_KEYS = " + json.dumps(keys) + ";\n"
            + "var STRIP_LABELS = " + json.dumps(labels, ensure_ascii=False) + ";\n"
            + CARD_STRIP_JS)


def render_home_page(payload: Any) -> str:
    """The whole page: one card per block, each card carrying only its own block."""
    blocks = payload.get("cards") if isinstance(payload, dict) and isinstance(payload.get("cards"), dict) else payload
    blocks = blocks if isinstance(blocks, dict) else {}
    language = str((payload or {}).get("language") or blocks.get("language") or "") or page_language()
    lang = honesty.template_language(language)
    words = PAGE_WORDS[lang]
    # The shared splash film is the first thing in the body, like in the chat: the module decides
    # by the stored setting whether it plays, and it is the page's only script file besides its own.
    cards_html = "".join(_card(key, blocks.get(key) or {}, words, lang) for key in home_cards_runtime.visible_card_keys())
    shown = _shown_time(blocks.get("generatedAt"))
    body = (
        f"{SPLASH_SCRIPT}"
        f'<div class="top"><h1>{home_link_html(lang)}</h1>'
        f"{language_switch_html(lang)}"
        '</div><div class="top second">'
        f'<p class="stamp"><span id="stamp">{esc(shown)}</span> &middot; {esc(weather_runtime.timezone())}</p>'
        f'<button type="button" onclick="refresh()">{esc(words["button"])}</button></div>'
        f'{devices_link_html(lang)}'
        f'<main class="grid">{cards_html}</main>'
        f'{nav_html(lang, "overview")}'
    )
    script = CARD_DATA_JS + "\n" + REFRESH_SCRIPT.format(
        tz=json.dumps(weather_runtime.timezone()),
        lang=json.dumps(lang),
        words=json.dumps(words, ensure_ascii=False),
        seconds=REFRESH_SECONDS,
    )
    # The tab title of the page is the brand title of the page word this module already owns.
    return PAGE_TEMPLATE.format(lang=lang, head=brand_identity_runtime.head(words["title"]),
                                css=PAGE_CSS + DEVICES_CSS + NAV_FIXED_CSS, body=body, script=script)


def render_home_skeleton(payload: Any) -> str:
    """The page as it answers at once: the frame and one empty card per block. No source is read
    here — every card fills itself from its own GET /v1/home/card/<key>."""
    payload = payload if isinstance(payload, dict) else {}
    language = str(payload.get("language") or "") or page_language()
    lang = honesty.template_language(language)
    words = PAGE_WORDS[lang]
    # The shared splash film is the first thing in the body, like in the chat: the module decides
    # by the stored setting whether it plays, and it is the page's only script file besides its own.
    drop_script = brand_identity_runtime.with_current_scripts('<script src="/brand/drop.js"></script>')
    cards_html = "".join(_skeleton_card(key, lang) for key in home_cards_runtime.visible_card_keys())
    body = (
        f"{SPLASH_SCRIPT}{drop_script}{GOO_SVG}"
        f'<div class="top"><h1>{LAMP_HTML}{home_link_html(lang)}</h1>'
        f"{language_switch_html(lang)}"
        '</div><div class="top second">'
        f'<p class="stamp"><span id="stamp"></span> &middot; {esc(weather_runtime.timezone())}</p>'
        f'<button type="button" onclick="refresh(true)">{esc(words["button"])}</button></div>'
        f'{devices_link_html(lang)}'
        f'<main class="grid">{cards_html}</main>'
        f'{nav_html(lang, "overview")}'
    )
    script = SKELETON_SCRIPT.format(
        tz=json.dumps(weather_runtime.timezone()),
        lang=json.dumps(lang),
        words=json.dumps(words, ensure_ascii=False),
        seconds=REFRESH_SECONDS,
        CARD_STAGGER_MS=CARD_STAGGER_MS,
        data=CARD_DATA_JS,
        drop_box_inner=json.dumps(DROP_BOX_HTML),
    )
    # The tab title of the page is the brand title of the page word this module already owns.
    return PAGE_TEMPLATE.format(lang=lang, head=brand_identity_runtime.head(words["title"]),
                                css=PAGE_CSS + DEVICES_CSS + NAV_FIXED_CSS, body=body, script=script)


def _skeleton_card(key: str, lang: str) -> str:
    """One empty card of the skeleton: the 4 px cap in the card's accent, one heading whose text
    is the link to the card's page, the line that says the source is still answering, the empty
    `div.data` for the script of the page to fill, and the card's `.drop-box` holding the `.lava`
    the box needs — born `hidden` so the shared module reveals it only when this card's own drop
    lands (and pops it once the block comes home too)."""
    words = PAGE_WORDS[lang]
    title = words["cards"].get(key) or home_cards_runtime.PLACEHOLDER_LABELS[lang].get(key) or key
    link = home_cards_runtime.CARD_LINKS.get(key) or ""
    return (
        f'<article class="card card-{key}" data-card="{key}" data-accent="{key}">'
        f'<span class="cap"></span>'
        f'<h2><a href="{esc(link)}" data-link="{key}">{esc(title)}</a></h2>'
        f'<p class="waiting">{esc(words["cap"])}</p>'
        f'<div class="data"></div>'
        f'{DROP_BOX_HTML}'
        f"</article>"
    )


def _card(key: str, block: Dict[str, Any], words: Dict[str, Any], lang: str) -> str:
    """One `article.card` with `data-card`: only its own block. One heading per card, and the
    heading is the link: it opens the page the block names (its link table when the block names
    none), so a card never opens the page of the card before it."""
    title = words["cards"].get(key) or home_cards_runtime.PLACEHOLDER_LABELS[lang].get(key) or key
    link = block.get("link") or home_cards_runtime.CARD_LINKS.get(key) or ""
    accent = esc(block.get("accent") or key)
    return (
        f'<article class="card card-{accent}" data-card="{key}" data-accent="{accent}">'
        f'<span class="cap"></span>'
        f'<h2><a href="{esc(link)}" data-link="{key}">{esc(title)}</a></h2>'
        f'<div class="data">{_card_data(key, block, words)}</div>'
        f"</article>"
    )


def _card_data(key: str, block: Dict[str, Any], words: Dict[str, Any]) -> str:
    """The lines of this block only. A block that does not answer shows its own phrase."""
    if not block.get("ok"):
        return f'<p class="{"ask" if block.get("ask") else "error"}">{esc(block.get("error"))}</p>'

    if key == "weather":
        out = f"<p>{esc(block.get('now'))}</p><p>{esc(block.get('today'))}</p><p>{esc(block.get('tomorrow'))}</p>"
        for person in block.get("people") or []:
            out += (
                f"<p>{esc(person.get('name'))}: {esc(person.get('short'))}</p>"
                f"<details><summary>{esc(words['more'])}</summary>{esc(person.get('full'))}</details>"
            )
        return out

    if key == "shopping":
        entries = [
            esc(entry.get("item")) + (f" ({esc(entry.get('added_by'))})" if entry.get("added_by") else "")
            for entry in (block.get("items") or [])
            if str(entry.get("item") or "")
        ]
        if not entries:
            return f"<p>{esc(words['empty'])}</p>" + _show_all(key, block, words)
        return "<ul>" + "".join(f"<li>{entry}</li>" for entry in entries) + "</ul>" + _show_all(key, block, words)

    if key == "robot":
        parts = [
            f"{words['state']}: {esc(block.get('state'))}",
            f"{words['battery']}: {esc(block.get('battery'))}%",
        ]
        if block.get("room"):
            parts.append(f"{words['room']}: {esc(block.get('room'))}")
        if block.get("problems"):
            parts.append(f"{words['problems']}: {esc(', '.join(block.get('problems')))}")
        out = "<p>" + " — ".join(parts) + "</p>"
        if block.get("line"):
            out += f"<p>{esc(block.get('line'))}</p>"
        return out

    if key == "lab":
        # The card's own lines already say in plain words what is being done and how many wait;
        # a wall of counters beside them would say the same twice.
        lines = [esc(line) for line in (block.get("lines") or []) if str(line or "")]
        return ("<ul>" + "".join(f"<li>{line}</li>" for line in lines) + "</ul>" if lines else "") + _show_all(key, block, words)

    if key == "notes":
        notes = [esc(note.get("title")) for note in (block.get("notes") or []) if str(note.get("title") or "")]
        return ((("<ul>" + "".join(f"<li>{note}</li>" for note in notes) + "</ul>") if notes else f"<p>{esc(words['empty'])}</p>")
                + _show_all(key, block, words))

    if key == "chat":
        lines = [esc(line) for line in (block.get("lines") or []) if str(line or "")]
        return ((("<ul>" + "".join(f"<li>{line}</li>" for line in lines) + "</ul>") if lines else f"<p>{esc(words['empty'])}</p>")
                + _show_all(key, block, words))

    if key == "sell" and block.get("line"):
        return f"<p>{esc(block.get('line'))}</p>"

    return ""


def _show_all(key: str, block: Dict[str, Any], words: Dict[str, Any]) -> str:
    """What a card that has more of its own block than the preview shows when it is opened: the
    numbers the source itself gives, the rest of the block's own lines as a list, and the page
    where that block lives — as the last line. The rest waits in a template, so a closed card
    shows only its preview; the page script moves the list out when the person opens the card."""
    if key not in SHOW_ALL_KEYS or not block.get("more"):
        return ""
    total, shown = _show_all_counts(key, block)
    body = f"<p>{esc(words['shown_of'].format(shown=shown, total=total))}</p>" if total else ""
    rest = [str(line) for line in (block.get("rest") or []) if str(line or "")]
    if rest:
        body += ('<template class="show-all-rest"><ul>'
                 + "".join(f"<li>{esc(line)}</li>" for line in rest) + "</ul></template>")
    body += f'<p><a href="{esc(block.get("link"))}">{esc(block.get("label"))}</a></p>'
    return f'<details class="show-all"><summary>{esc(words["show_all"])}</summary>{body}</details>'


def _show_all_counts(key: str, block: Dict[str, Any]):
    """The numbers the block itself gives: what is shown here and what the source has in all."""
    total = block.get("total") if key == "shopping" else block.get("count") if key == "chat" else None
    shown = len(block.get("items") or []) if key == "shopping" else \
        len(block.get("lines") or []) if key == "chat" else len(block.get("notes") or [])
    return (total, shown) if total and shown < total else (None, shown)


WEATHER_CSS = "body > h2, body > p, body > ul { margin-left: 14px; margin-right: 14px; }\n"


def render_weather_page(payload: Any) -> str:
    """The simple weather page: the now the source reports, the hours of today, tomorrow, and the
    advice each person of the family has. Every word here is a word the weather and clothing owners
    already have; this module only puts the words of its own block in their own place. Nothing is
    asked from a model, nothing is written, and the page answers only GET."""
    payload = payload if isinstance(payload, dict) else {}
    lang = honesty.template_language(str(payload.get("language") or "") or page_language())
    words = PAGE_WORDS[lang]
    block = payload.get("weather") if isinstance(payload.get("weather"), dict) else {}
    label = home_cards_runtime.PLACEHOLDER_LABELS[lang]["weather"]
    parts = [f'<header class="page">{home_link_html(lang)}</header>', language_switch_html(lang),
             f"<h2>{esc(label)}</h2>"]
    if not block.get("ok"):
        parts.append(f'<p class="{"ask" if block.get("ask") else "error"}">{esc(block.get("error"))}</p>')
    else:
        parts.append(f"<p>{esc(block.get('now'))}</p>")
        hours = _hours_of_today(payload)
        if hours:
            parts.append(f'<p class="hours-title">{esc(words["hours"])}</p><ul>'
                         + "".join(f"<li>{esc(line)}</li>" for line in hours) + "</ul>")
        parts.append(f"<p>{esc(block.get('tomorrow'))}</p>")
        for person in block.get("people") or []:
            parts.append(f"<p>{esc(person.get('full'))}</p>")
    return PAGE_TEMPLATE.format(lang=lang, head=brand_identity_runtime.head(label), css=PAGE_CSS + WEATHER_CSS + NAV_FIXED_CSS,
                                body="".join(parts) + nav_html(lang, "overview"), script="")


def _day_of(value: Any):
    """The day a value names, read in the time of the page. None when it names no day."""
    try:
        moment = datetime.fromisoformat(str(value or ""))
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=_home_zone())
    return moment.astimezone(_home_zone()).date()


def _hours_of_today(payload: Dict[str, Any]):
    """The hours the source gives for the day the page was read on. An hour of another day is not
    shown, and no hour is invented when the source gives none."""
    day = _day_of(payload.get("generatedAt"))
    if day is None:
        return []
    words = PAGE_WORDS[honesty.template_language(str(payload.get("language") or ""))]
    out = []
    for entry in payload.get("hours") or []:
        if not isinstance(entry, dict) or entry.get("temperature_2m") is None:
            continue
        if _day_of(entry.get("time")) != day:
            continue
        out.append(words["hour_line"].format(time=_shown_time(entry.get("time")), t=str(entry.get("temperature_2m"))))
    return out


def _shown_time(value: Any) -> str:
    """The time the page shows, in Berlin: the time the blocks were read at."""
    if isinstance(value, datetime):
        moment = value
    else:
        try:
            moment = datetime.fromisoformat(str(value or ""))
        except ValueError:
            moment = datetime.now(_home_zone())
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=_home_zone())
    return moment.astimezone(_home_zone()).strftime("%H:%M")
