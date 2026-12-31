#!/usr/bin/env python3
"""The page «Computers»: the other computers of the home as a phone sees them, each with its live screen (computer_screen_runtime.py)."""
from __future__ import annotations

import json
from html import escape
from typing import Dict

import home_page_runtime
from chat_honesty_runtime import template_language

WORDS: Dict[str, Dict[str, str]] = {
    "ru": {"map": "К карте", "not_yours": "Этот телефон ещё не подключён к этому компьютеру. Введи его код в «Устройства и связь».", "control": "Управлять", "keyboard": "Клавиатура", "text": "Напечатать на компьютере", "send": "Отправить", "bigger": "Ближе", "smaller": "Дальше", "asked": "На экране {name} появился вопрос. Там нужно нажать «Разрешить».", "refused": "Управлять не разрешили. Смотреть можно дальше.", "steers": "Нажимай прямо на картинку. Долго держать: правая кнопка мыши.", "not_done": "Нажатие не дошло.", "k_all": "Всё", "k_copy": "Копировать", "k_paste": "Вставить", "k_undo": "Отменить",
           "title": "Устройства и связь", "list": "Компьютеры", "this_one": "это устройство", "router": "Роутер", "router_word": "вход в твой дом", "server": "домашний сервер", "server_here": "ты сейчас здесь",
           "w_tunnel": "закрытый туннель", "w_home": "домашняя сеть", "w_far": "вне дома, туннель", "watching": "смотришь сейчас", "away_short": "нет связи", "seen": "был {day}", "touch": "Коснись компьютера, чтобы увидеть его экран.", "touch_app": "Коснись компьютера, чтобы открыть его экран, или этого телефона, чтобы Cepuk помог прямо здесь.", "why": "Здесь видно экран другого твоего компьютера. Смотреть может только устройство, на котором введён код с экрана этого компьютера.",
           "none": "Пока ни одного компьютера.", "add": "Добавить компьютер", "how": "На компьютере с Windows открой в браузере эту же страницу: {page}. Скачай там программу и запусти. Она покажет код, введи его сюда.",
           "code": "Код с экрана компьютера", "enter": "Подключить", "wrong": "Код не подошёл или устарел. Новый код: значок Cepuk возле часов на том компьютере.",
           "here": "на связи", "away": "выключен или спит", "watch": "Смотреть", "stop": "Закончить", "leave": "Убрать", "sure": "Убрать этот компьютер с телефона? Чтобы вернуть его, понадобится новый код.",
           "waits": "Жду картинку…", "s_away": "Компьютер не отвечает: он выключен, спит или не в сети.", "s_paused": "На компьютере показ экрана остановлен. Включить его можно там: значок Cepuk возле часов.",
           "s_locked": "Экран компьютера заблокирован: сначала нужно войти в Windows.", "s_asks": "Windows спрашивает там про права администратора. Нажать «Да» может только человек за тем компьютером.", "lost": "Нет связи с Cepuk. Пробую снова…", "big": "Двумя пальцами приближай и двигай.",
           "get": "Скачать программу для этого компьютера", "get_hint": "Windows спросит, доверяешь ли ты файлу: он пришёл с твоего Cepuk. Программа покажет код для телефона. Телефон видит экран; нажимать он и Cepuk могут только после отдельного «Разрешить» на этом компьютере. На экране всегда видно, что кто-то смотрит, и там же есть «Стоп»."},
    "de": {"map": "Zur Karte", "not_yours": "Dieses Handy ist mit diesem Computer noch nicht verbunden. Gib seinen Code in „Geräte und Verbindung“ ein.", "control": "Steuern", "keyboard": "Tastatur", "text": "Auf dem Computer tippen", "send": "Senden", "bigger": "Näher", "smaller": "Weiter weg", "asked": "Auf dem Bildschirm von {name} steht jetzt eine Frage. Dort muss jemand „Erlauben“ drücken.", "refused": "Steuern wurde nicht erlaubt. Zusehen geht weiter.", "steers": "Tippe direkt auf das Bild. Lange halten: rechte Maustaste.", "not_done": "Das ist nicht angekommen.", "k_all": "Alles", "k_copy": "Kopieren", "k_paste": "Einfügen", "k_undo": "Rückgängig",
           "title": "Geräte und Verbindung", "list": "Computer", "this_one": "dieses Gerät", "router": "Router", "router_word": "Tür zu deinem Zuhause", "server": "Server zu Hause", "server_here": "du bist gerade hier",
           "w_tunnel": "sicherer Tunnel", "w_home": "Heimnetz", "w_far": "unterwegs, Tunnel", "watching": "siehst du gerade", "away_short": "keine Verbindung", "seen": "zuletzt {day}", "touch": "Tippe auf einen Computer, um seinen Bildschirm zu sehen.", "touch_app": "Tippe auf einen Computer, um seinen Bildschirm zu öffnen, oder auf dieses Handy, damit Cepuk gleich hier hilft.", "why": "Hier siehst du den Bildschirm deines anderen Computers. Sehen darf ihn nur ein Gerät, auf dem der Code von diesem Bildschirm eingegeben wurde.",
           "none": "Noch kein Computer.", "add": "Computer hinzufügen", "how": "Öffne am Windows-Computer im Browser dieselbe Seite: {page}. Lade dort das Programm herunter und starte es. Es zeigt einen Code, gib ihn hier ein.",
           "code": "Code vom Bildschirm des Computers", "enter": "Verbinden", "wrong": "Der Code passt nicht oder ist abgelaufen. Einen neuen gibt es dort über das Cepuk-Symbol neben der Uhr.",
           "here": "verbunden", "away": "aus oder im Schlaf", "watch": "Ansehen", "stop": "Beenden", "leave": "Entfernen", "sure": "Diesen Computer vom Handy entfernen? Zum Zurückholen brauchst du einen neuen Code.",
           "waits": "Warte auf das Bild…", "s_away": "Der Computer antwortet nicht: Er ist aus, schläft oder ist nicht im Netz.", "s_paused": "Am Computer ist das Zeigen gestoppt. Einschalten geht dort über das Cepuk-Symbol neben der Uhr.",
           "s_locked": "Der Bildschirm ist gesperrt: Zuerst muss sich jemand bei Windows anmelden.", "s_asks": "Windows fragt dort nach den Rechten eines Administrators. „Ja“ kann nur ein Mensch an diesem Computer drücken.", "lost": "Keine Verbindung zu Cepuk. Ich versuche es weiter…", "big": "Mit zwei Fingern vergrößern und schieben.",
           "get": "Programm für diesen Computer herunterladen", "get_hint": "Windows fragt, ob du der Datei vertraust: Sie kommt von deinem Cepuk. Das Programm zeigt einen Code fürs Handy. Das Handy sieht den Bildschirm; drücken können es und Cepuk erst nach einem eigenen „Erlauben“ an diesem Computer. Man sieht dort immer, wenn jemand zuschaut, und daneben steht „Stopp“."},
    "en": {"map": "To the map", "not_yours": "This phone is not connected with that computer yet. Type its code into “Devices and connection”.", "control": "Control", "keyboard": "Keyboard", "text": "Type on the computer", "send": "Send", "bigger": "Closer", "smaller": "Further away", "asked": "A question has come up on the screen of {name}. Somebody has to press “Allow” there.", "refused": "Control was not allowed. You can go on looking.", "steers": "Touch the picture itself. Hold long: right mouse button.", "not_done": "That did not arrive.", "k_all": "All", "k_copy": "Copy", "k_paste": "Paste", "k_undo": "Undo",
           "title": "Devices and connection", "list": "Computers", "this_one": "this device", "router": "Router", "router_word": "door to your home", "server": "server at home", "server_here": "you are here now",
           "w_tunnel": "private tunnel", "w_home": "home network", "w_far": "away, tunnel", "watching": "you are looking", "away_short": "no connection", "seen": "last {day}", "touch": "Touch a computer to see its screen.", "touch_app": "Touch a computer to open its screen, or this phone to let Cepuk help right here.", "why": "Here you see the screen of your other computer. Only a device on which the code from that screen was typed in may see it.",
           "none": "No computer yet.", "add": "Add a computer", "how": "On the Windows computer open this same page in the browser: {page}. Download the program there and start it. It shows a code, type it in here.",
           "code": "Code from the screen of the computer", "enter": "Connect", "wrong": "This code does not fit or is too old. Get a new one there with the Cepuk icon beside the clock.",
           "here": "connected", "away": "off or asleep", "watch": "Look", "stop": "Finish", "leave": "Remove", "sure": "Remove this computer from the phone? To get it back you need a new code.",
           "waits": "Waiting for the picture…", "s_away": "The computer does not answer: it is off, asleep or not in the network.", "s_paused": "Showing the screen was stopped at the computer. It is switched on there with the Cepuk icon beside the clock.",
           "s_locked": "The screen is locked: somebody has to sign in to Windows first.", "s_asks": "Windows asks there for the rights of an administrator. Only a person at that computer can press yes.", "lost": "No connection to Cepuk. I keep trying…", "big": "Zoom and move with two fingers.",
           "get": "Download the program for this computer", "get_hint": "Windows asks whether you trust the file: it comes from your Cepuk. The program shows a code for the phone. The phone sees the screen; it and Cepuk can press there only after a separate “Allow” on this computer. One always sees there that somebody looks, with “Stop” beside it."},
}

_LOOK = """:root{color-scheme:dark}*{box-sizing:border-box}[hidden]{display:none!important}
body{margin:0;padding:20px 14px;background:#0b0b0b;color:#eee;font:17px/1.5 system-ui,sans-serif}main{max-width:62rem;margin:0 auto}
h1{font-size:1.5rem;margin:4px 0 10px}h2{font-size:1.15rem;margin:0 0 8px}p{margin:0 0 12px}.soft{color:#9aaab1;font-size:.93rem}
.card{background:#12181b;border:1px solid #244a55;border-radius:18px;padding:16px;margin:0 0 16px}.lit{border-color:#5fdcf5;box-shadow:0 0 22px #5fdcf533}
ul{list-style:none;margin:0;padding:0}li{display:flex;flex-wrap:wrap;gap:8px 12px;align-items:center;justify-content:space-between;padding:12px 0;border-top:1px solid #22343a}li:first-child{border-top:0}
.dot{display:inline-block;width:10px;height:10px;border-radius:50%;background:#47555b;margin-right:10px}.here .dot{background:#5fdcf5;box-shadow:0 0 10px #5fdcf5}
button,a.get{font:inherit;min-height:44px;padding:9px 16px;border-radius:12px;border:1px solid #3a484e;background:#1f2629;color:#eee;cursor:pointer;text-decoration:none;display:inline-block}
.main{background:#11303a!important;border-color:#5fdcf5!important;color:#d8f8ff!important}button:focus-visible,input:focus-visible,a:focus-visible{outline:3px solid #5fdcf5;outline-offset:2px}
input{font:600 1.35rem ui-monospace,monospace;letter-spacing:.1em;text-transform:uppercase;width:100%;padding:12px;margin:0 0 12px;border:1px solid #3a484e;border-radius:12px;background:#0b0f11;color:#eee}
.wrong{color:#ffb3b3}#live{position:fixed;top:0;left:0;right:0;bottom:0;z-index:60;display:flex;flex-direction:column;background:#000;overscroll-behavior:none}#live .top,#live form,#keys{padding:8px 10px;margin:0;background:#12181b}#live .top h2{margin:0;font-size:1rem;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}#live .top span{display:flex;gap:8px;flex:none}
#stage{position:relative;flex:1;min-height:0;overflow:hidden;touch-action:none;user-select:none;-webkit-user-select:none}#picture{position:absolute;left:0;top:0;transform-origin:0 0;pointer-events:none;max-width:none}#live::after{content:"";position:absolute;top:0;left:0;right:0;bottom:0;border:2px solid #5fdcf5;border-radius:20px;box-shadow:inset 0 0 18px #5fdcf566;pointer-events:none}#live{border-radius:20px;overflow:hidden}.lamp{width:9px;height:9px;border-radius:50%;background:#5fdcf5;box-shadow:0 0 10px #5fdcf5;flex:none;margin-right:9px}
#live .top{justify-content:flex-start;padding-left:18px}#live .top h2{flex:1}.bare #live .top{position:absolute;z-index:2;top:10px;left:12px;max-width:80%;padding:0 4px 0 14px;border:1px solid #5fdcf5;border-radius:22px;background:#0c1a20dd;gap:0}.bare #live .top h2{font-size:.88rem}.bare #stop{min-height:36px;min-width:40px;padding:2px 10px;border:0;background:none;color:#d8f8ff}.bare .tools{padding-bottom:12px}.bare main,.bare body>:not(#live):not(script):not(style){display:none!important}
#said{margin:0;padding:7px 12px;background:#12181b;text-align:center}
@media(orientation:landscape) and (max-height:600px){#live .tools{position:absolute;z-index:2;left:14px;bottom:12px;padding:0;background:none}#live .tools button{background:#11303add}#live .tools .main{flex:none}#live #said{position:absolute;z-index:1;left:0;right:0;bottom:64px;background:none;text-shadow:0 0 4px #000;pointer-events:none}#letters:not([hidden])~.tools{position:static}}
#ring{position:absolute;width:34px;height:34px;margin:-17px;border:3px solid #5fdcf5;border-radius:50%;pointer-events:none;opacity:0;animation:ring .5s}@keyframes ring{from{opacity:1;transform:scale(.4)}to{opacity:0;transform:scale(1.3)}}
#live form{display:flex;gap:8px}#live form input{flex:1;min-width:0;font:inherit;letter-spacing:0;text-transform:none;margin:0;padding:9px 12px}#keys{display:flex;gap:6px;overflow-x:auto;padding-top:0}#keys button{flex:none;min-width:46px;padding:9px 12px}.tools{display:flex;gap:8px;justify-content:center;padding:8px 10px;background:#12181b}.tools .main{flex:1;max-width:22rem}
#map{display:block;width:100%;max-width:26rem;margin:0 auto}#map text{fill:#eee;font:600 14px system-ui,sans-serif;text-anchor:middle}#map .word{fill:#9aaab1;font-weight:400;font-size:12.5px}#map .way{fill:#bfeefa;font-weight:400;font-size:13px;text-anchor:start}
.line{fill:none;stroke:#3f7885;stroke-width:2}.line.on{stroke:#5fdcf5}.line.off{stroke:#47555b;stroke-dasharray:3 7}.line.seen{stroke:#4a7480;stroke-dasharray:3 7}.line.busy{stroke-width:3.5}.run{fill:#fff}.halo{fill:#0c1a20;stroke:#5fdcf5;stroke-opacity:.5}
.node rect{fill:#11222a;stroke:#4a8796;stroke-width:1.5}.node path{fill:none;stroke:#d8f8ff;stroke-width:1.5;stroke-linecap:round;stroke-linejoin:round}.node.on rect,.node.me rect{stroke:#5fdcf5}.node.live rect,.node.me rect{fill:#14505f}.node.off rect{stroke:#47555b;stroke-dasharray:4 4;fill:#0e1417}.node.off path{stroke:#6f838b}
.node[role=button]{cursor:pointer}.node:focus{outline:none}.node:focus-visible rect{stroke:#fff;stroke-width:3}@media(prefers-reduced-motion:reduce){.run{display:none}}.told{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}
.top{display:flex;justify-content:space-between;align-items:center;gap:12px;margin:0 0 10px}"""

_SCRIPT = """const W = __WORDS__; const $ = (id) => document.getElementById(id);
let watched = null, turn = 0, shown = ""; const bare = new URLSearchParams(location.search).get("screen");
$("how").textContent = W.how.replace("{page}", location.origin + "/computers");
if ($("get")) $("get").href = "/computer/Cepuk-Computer.cmd?home=" + encodeURIComponent(location.origin);
const NS = "http://www.w3.org/2000/svg", ICONS = {
  phone: "M8 3h8a1.5 1.5 0 0 1 1.5 1.5v15A1.5 1.5 0 0 1 16 21H8a1.5 1.5 0 0 1-1.5-1.5v-15A1.5 1.5 0 0 1 8 3zM11 18h2",
  computer: "M5.5 5h13A1.5 1.5 0 0 1 20 6.5V16H4V6.5A1.5 1.5 0 0 1 5.5 5zM2 19h20",
  router: "M5 13h14a2 2 0 0 1 2 2v3a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-3a2 2 0 0 1 2-2zM7 16.5h.01M10.5 16.5h.01M8.5 9a5 5 0 0 1 7 0M6 6.3a8.6 8.6 0 0 1 12 0"};
function part(kind, set, text) { const one = document.createElementNS(NS, kind); for (const key in set) one.setAttribute(key, set[key]); if (text !== undefined) one.textContent = text; return one; }
let lastMap = "", all = null; const inApp = /CepukApp[/](1[.][5-9]|1[.][0-9][0-9]|[2-9])/.test(navigator.userAgent);  // an older app does not know the way back to the helper
function short(name, most) { return name.length > most ? name.slice(0, most - 1) + "…" : name; }
function draw() {
  if (!all) return;
  const state = JSON.stringify([all, watched && watched.id]); if (state === lastMap) return; lastMap = state;
  const map = $("map"), mid = 180, says = []; map.textContent = "";
  const lines = part("g", {}), nodes = part("g", {}); map.append(lines, nodes);
  const line = (x1, y1, x2, y2, look, word) => {
    lines.append(part("path", {d: `M${x1} ${y1}L${x2} ${y2}`, class: "line " + look}));
    if (look.includes("busy")) for (let n = 0; n < 3; n++) { const dot = part("circle", {r: 3.5, class: "run"}); dot.append(part("animateMotion", {dur: "1.8s", begin: -n * 0.6 + "s", repeatCount: "indefinite", path: `M${x2} ${y2}L${x1} ${y1}`})); lines.append(dot); }
    if (word) lines.append(part("text", {x: x1 + 14, y: (y1 + y2) / 2 + 5, class: "way"}, word));
  };
  const node = (x, y, icon, name, word, look, touch) => {
    const one = part("g", {class: "node " + look, transform: `translate(${x} ${y})`});
    one.append(part("rect", {x: -28, y: -28, width: 56, height: 56, rx: 16}), part("path", {d: ICONS[icon], transform: "translate(-18 -18) scale(1.5)"}),
      part("text", {y: 48, class: "name"}, short(name, 14)), part("text", {y: 65, class: "word"}, word));
    if (touch) { one.setAttribute("role", "button"); one.setAttribute("tabindex", "0"); one.setAttribute("aria-label", name + ", " + word); one.onclick = touch; one.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); touch(); } }; }
    nodes.append(one);
  };
  const busy = Boolean(watched), flow = busy ? " busy" : "", way = all.me.way; let y = 40;
  if (way !== "here") {
    node(mid, y, /Windows|Mac|Linux/.test(all.me.name) ? "computer" : "phone", all.me.name === "?" ? W.this_one : all.me.name, W.this_one, "me", inApp ? () => { location.href = "cepuk://assistant/here"; } : null); says.push(all.me.name + " (" + W.this_one + ")");
    if (way === "tunnel") { line(mid, y + 72, mid, y + 122, "on" + flow, "🔒 " + W.w_tunnel); y += 150; node(mid, y, "router", W.router, W.router_word, ""); says.push(W.w_tunnel, W.router); line(mid, y + 72, mid, y + 112, "on" + flow, W.w_home); y += 160; }
    else { line(mid, y + 72, mid, y + 122, "on" + flow, way === "home" ? W.w_home : ""); y += 170; if (way === "home") says.push(W.w_home); }
  } else y += 14;
  const c = y; nodes.append(part("circle", {cx: mid, cy: c, r: 50, class: "halo"}), part("image", {href: "/brand/icon_full_192.png", x: mid - 46, y: c - 46, width: 92, height: 92, "clip-path": "circle(46px at 46px 46px)"}));
  nodes.append(part("text", {x: mid, y: c + 72, class: "name"}, "Cepuk"), part("text", {x: mid, y: c + 89, class: "word"}, way === "here" ? W.server_here : W.server)); says.push("Cepuk, " + W.server);
  const rest = all.computers.map((one) => ({icon: "computer", name: one.name, computer: one, word: watched && watched.id === one.id ? W.watching : one.here ? (one.way === "tunnel" ? W.w_far : W.here) : W.away_short, look: one.here ? "on" : "off"}))
    .concat(all.phones.map((one) => ({icon: "phone", name: one.name, word: W.seen.replace("{day}", new Date(one.seen * 1000).toLocaleDateString(document.documentElement.lang, {day: "numeric", month: "numeric"})), look: "seen"}))).slice(0, 5);  // more would not be a picture any more; every computer stands in the list below
  const rows = rest.length ? [rest.slice(0, 3), rest.slice(3)].filter((row) => row.length) : [];
  let low = c + 100;
  rows.forEach((row, r) => { const at = c + 178 + r * 130; row.forEach((one, n) => {
    const x = r === 0 ? 360 * (n + 0.5) / row.length : [120, 240][n], live = watched && one.computer && watched.id === one.computer.id;
    if (r === 0) line(mid, c + 98, x, at - 30, one.look + (live ? " busy" : ""), ""); else lines.append(part("path", {d: `M${mid} ${c + 98}L${x} ${c + 140}L${x} ${at - 30}`, class: "line " + one.look + (live ? " busy" : "")}));  // straight from Cepuk, between the others
    node(x, at, one.icon, one.name, one.word, one.look + (live ? " live" : ""), one.computer && one.computer.here ? () => watch(one.computer) : null); says.push(one.name + ", " + one.word); }); low = at + 76; });
  map.setAttribute("viewBox", `0 0 360 ${low}`); $("told").textContent = says.join(" → ");
  $("touch").textContent = inApp ? W.touch_app : W.touch; $("touch").hidden = !inApp && !all.computers.some((one) => one.here);
}
function button(text, what, main) { const b = document.createElement("button"); b.type = "button"; b.textContent = text; if (main) b.className = "main"; b.onclick = what; return b; }
async function list() {
  try { all = await (await fetch("/computers/list")).json(); } catch (e) { return; }
  draw(); $("none").hidden = all.computers.length > 0; const rows = $("rows"); rows.textContent = "";
  for (const one of all.computers) {
    const row = document.createElement("li"), name = document.createElement("span"), dot = document.createElement("span"), soft = document.createElement("span"), both = document.createElement("span");
    row.className = one.here ? "here" : ""; dot.className = "dot"; soft.className = "soft"; soft.textContent = " " + (one.here ? W.here : W.away); name.append(dot, one.name, soft);
    both.append(button(W.watch, () => watch(one), true), " ", button(W.leave, async () => { if (confirm(W.sure)) { await fetch("/computers/" + one.id + "/leave", {method: "POST"}); list(); } }));
    row.append(name, both); rows.append(row);
  }
}
const post = (what, body) => fetch("/computers/" + what, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body || {})}).catch(() => null);
// ---- the picture over the whole screen: two fingers make it bigger and move it, one finger presses if that is allowed
const stage = $("stage"), pic = $("picture"); let zoom = 1, atX = 0, atY = 0, may = false, wide = 0, high = 0;
function fit() { return Math.min(stage.clientWidth / (wide || 1), stage.clientHeight / (high || 1)); }
function place() {
  const all = fit() * zoom, w = wide * all, h = high * all, W_ = stage.clientWidth, H_ = stage.clientHeight;
  atX = w <= W_ ? (W_ - w) / 2 : Math.min(0, Math.max(W_ - w, atX)); atY = h <= H_ ? (H_ - h) / 2 : Math.min(0, Math.max(H_ - h, atY));
  pic.style.width = w + "px"; pic.style.height = h + "px"; pic.style.transform = `translate(${atX}px,${atY}px)`;
}
function closer(to, x, y) { const was = zoom; zoom = Math.min(8, Math.max(1, to)); atX = x - (x - atX) * zoom / was; atY = y - (y - atY) * zoom / was; place(); }
function spot(x, y) { const box = pic.getBoundingClientRect(), a = (x - box.left) / box.width, b = (y - box.top) / box.height; return a >= 0 && a <= 1 && b >= 0 && b <= 1 ? {x: a, y: b} : null; }
let line_ = Promise.resolve();  // one after the other, in the order of the fingers
function act(deed) { const one = watched; if (!one || !may) return; line_ = line_.then(() => watched === one ? post(one.id + "/act", deed) : null).then((got) => { if (got && got.status === 403) $("said").textContent = W.not_done; }); }
function press(kind, x, y) { const at = spot(x, y); if (!at || !may) return; act({kind, ...at}); const ring = $("ring"), box = stage.getBoundingClientRect(); ring.style.left = x - box.left + "px"; ring.style.top = y - box.top + "px"; ring.hidden = false; ring.style.animation = "none"; void ring.offsetWidth; ring.style.animation = ""; }
const fingers = new Map(); let start = null, two = null, once = 0, hold = 0, rest = 0;
stage.onpointerdown = (e) => {
  if (e.button === 2) return; e.preventDefault(); stage.setPointerCapture(e.pointerId); fingers.set(e.pointerId, {x: e.clientX, y: e.clientY}); clearTimeout(hold);
  if (fingers.size === 2) { if (start && start.drags) act({kind: "up", ...(spot(start.nowX, start.nowY) || start.at)}); start = null; const [a, b] = [...fingers.values()]; two = {far: Math.hypot(a.x - b.x, a.y - b.y), x: (a.x + b.x) / 2, y: (a.y + b.y) / 2}; return; }
  if (fingers.size > 2) return;
  start = {x: e.clientX, y: e.clientY, nowX: e.clientX, nowY: e.clientY, moved: false, held: false, drags: false, at: spot(e.clientX, e.clientY)}; rest = 0; const mine = start;
  hold = setTimeout(() => { if (start === mine && !mine.moved && may) { mine.held = true; if (navigator.vibrate) navigator.vibrate(30); } }, 480);
};
stage.onpointermove = (e) => {
  const was = fingers.get(e.pointerId); if (!was) return; fingers.set(e.pointerId, {x: e.clientX, y: e.clientY});
  if (two && fingers.size === 2) {
    const [a, b] = [...fingers.values()], far = Math.hypot(a.x - b.x, a.y - b.y), x = (a.x + b.x) / 2, y = (a.y + b.y) / 2, box = stage.getBoundingClientRect();
    atX += x - two.x; atY += y - two.y; closer(zoom * far / (two.far || 1), x - box.left, y - box.top); two = {far, x, y}; return;
  }
  if (!start) return;
  if (!start.moved && Math.hypot(e.clientX - start.x, e.clientY - start.y) < 9) return;
  if (!start.moved) { start.moved = true; clearTimeout(hold); if (start.held && start.at) { start.drags = true; act({kind: "down", ...start.at}); } }
  start.nowX = e.clientX; start.nowY = e.clientY;
  if (start.drags) { const at = spot(e.clientX, e.clientY); if (at && Date.now() - rest > 90) { rest = Date.now(); act({kind: "move", ...at}); } }
  else if (zoom > 1) { atX += e.clientX - was.x; atY += e.clientY - was.y; place(); }
  else if (may && start.at) { const turn = Math.trunc((e.clientY - start.y) / 36); if (turn !== (start.turned || 0)) { act({kind: "wheel", ...start.at, turn: turn - (start.turned || 0)}); start.turned = turn; } }
};
function lifted(e) {
  if (!fingers.delete(e.pointerId)) return; clearTimeout(hold); if (fingers.size) { start = null; return; } two = null;
  const one = start; start = null; if (!one) return;
  if (one.drags) { act({kind: "up", ...(spot(e.clientX, e.clientY) || one.at)}); return; }
  if (one.moved || e.type === "pointercancel") return;
  if (one.held) { press("right", one.x, one.y); return; }
  const box = stage.getBoundingClientRect();
  if (once) { clearTimeout(once); once = 0; if (may) press("double", one.x, one.y); else closer(zoom > 1 ? 1 : 3, one.x - box.left, one.y - box.top); }
  else once = setTimeout(() => { once = 0; press("click", one.x, one.y); }, 260);
}
stage.onpointerup = lifted; stage.onpointercancel = lifted; stage.oncontextmenu = (e) => { e.preventDefault(); if (e.pointerType === "mouse") press("right", e.clientX, e.clientY); };
stage.addEventListener("wheel", (e) => { e.preventDefault(); const box = stage.getBoundingClientRect(); if (e.ctrlKey || !may) closer(zoom * (e.deltaY < 0 ? 1.2 : 1 / 1.2), e.clientX - box.left, e.clientY - box.top); else { const at = spot(e.clientX, e.clientY); if (at) act({kind: "wheel", ...at, turn: e.deltaY < 0 ? 1 : -1}); } }, {passive: false});
new ResizeObserver(() => { if (watched) place(); }).observe(stage);
$("bigger").onclick = () => closer(zoom * 1.6, stage.clientWidth / 2, stage.clientHeight / 2); $("smaller").onclick = () => closer(zoom / 1.6, stage.clientWidth / 2, stage.clientHeight / 2);
let asked = 0;
function allowed(now) { if (now && !may) { asked = 0; $("said").textContent = W.steers; } may = now; $("control").hidden = now; $("control").disabled = asked > 0; for (const id of ["letters", "keys"]) if (!now) $(id).hidden = true; $("type").hidden = !now; $("type").setAttribute("aria-expanded", String(!$("letters").hidden)); }
$("control").onclick = async () => { if (!watched) return; const got = await post(watched.id + "/control"); if (got && got.ok) { asked = Date.now(); allowed(false); $("said").textContent = W.asked.replace("{name}", watched ? watched.name : ""); } };
$("type").onclick = () => { const on = $("letters").hidden; $("letters").hidden = $("keys").hidden = !on; allowed(may); place(); if (on) $("text").focus(); };
$("letters").onsubmit = (e) => { e.preventDefault(); const text = $("text").value; if (text) act({kind: "text", text}); else act({kind: "key", key: "enter"}); $("text").value = ""; };
for (const [key, sign] of [["enter", "⏎"], ["back", "⌫"], ["tab", "Tab"], ["escape", "Esc"], ["left", "←"], ["up", "↑"], ["down", "↓"], ["right", "→"], ["page_up", "⇞"], ["page_down", "⇟"], ["delete", "Del"], ["win", "Win"], ["all", W.k_all], ["copy", W.k_copy], ["paste", W.k_paste], ["undo", W.k_undo]]) { const b = button(sign, () => act({kind: "key", key})); b.setAttribute("aria-label", W["k_" + key] || key.replace("_", " ")); b.onpointerdown = (e) => e.preventDefault(); $("keys").append(b); }
async function watch(one) {
  watched = one; const mine = ++turn; draw(); zoom = 1; asked = 0; may = false; allowed(Boolean(one.control)); $("name").textContent = one.name; $("live").hidden = false; document.documentElement.style.overflow = "hidden"; pic.hidden = true; $("said").textContent = W.waits; if (!bare) $("stop").focus({preventScroll: true});
  let number = "";
  while (watched === one && mine === turn) {
    if (document.hidden) { await new Promise((go) => setTimeout(go, 500)); continue; }  // a page in the background does not look
    try {
      const got = await fetch("/computers/" + one.id + "/look", {method: "POST"});
      if (mine !== turn) return;
      if (got.status === 403) { stop(true); if (bare) only(); else list(); return; }
      const state = got.headers.get("X-Cepuk-State"), now = got.headers.get("X-Cepuk-Number"), answer = got.headers.get("X-Cepuk-Answer");
      if (asked && (answer === "no" || Date.now() - asked > 60000)) { asked = 0; $("said").textContent = W.refused; }
      allowed(got.headers.get("X-Cepuk-Control") === "1");
      if (got.status === 200 && now !== number) {
        const next = URL.createObjectURL(await got.blob()); if (mine !== turn) { URL.revokeObjectURL(next); return; }
        const old = shown; shown = next; number = now; pic.onload = () => { if (old) URL.revokeObjectURL(old); if (wide !== pic.naturalWidth || high !== pic.naturalHeight || pic.hidden) { wide = pic.naturalWidth; high = pic.naturalHeight; pic.hidden = false; if (!asked) $("said").textContent = may ? W.steers : W.big; } place(); }; pic.src = next;
      } else if (got.status === 204) { pic.hidden = true; $("said").textContent = W["s_" + state] || (asked ? $("said").textContent : W.waits); }
    } catch (e) { $("said").textContent = W.lost; pic.hidden = true; }
    await new Promise((go) => setTimeout(go, may ? 250 : 600));
  }
}
function stop(quiet) { if (bare && quiet !== true) { location.href = "cepuk://near"; return; } const one = watched; watched = null; turn++; draw(); $("live").hidden = true; document.documentElement.style.overflow = ""; pic.removeAttribute("src"); pic.hidden = true; if (shown) URL.revokeObjectURL(shown); shown = ""; fingers.clear(); start = two = null; $("text").value = ""; if (one) fetch("/computers/" + one.id + "/stop", {method: "POST", keepalive: true}).catch(() => {}); }
$("stop").onclick = () => stop(); addEventListener("pagehide", () => { if (watched) stop(true); }); addEventListener("keydown", (e) => { if (e.key === "Escape" && watched) stop(); });
window.cepukMap = () => { if (watched) stop(true); scrollTo(0, 0); list(); };  // two quick touches on the round sign of the app
$("pair").onsubmit = async (e) => { e.preventDefault(); $("wrong").hidden = true;
  const got = await fetch("/computers/pair", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({code: $("code").value})}).catch(() => null);
  if (got && got.ok) { $("code").value = ""; list(); } else { $("wrong").textContent = got ? W.wrong : W.lost; $("wrong").hidden = false; } };
let calm = 0, said = "";  // what is known by now makes room for the picture
if (bare) setInterval(() => { const text = $("said").textContent; if (text !== said) { said = text; calm = 0; } $("said").hidden = ++calm > 5 && [W.steers, W.big].includes(text); }, 1000);
async function only() {  // the net of the phone app shows one screen and nothing else
  await list(); const one = all && all.computers.find((c) => c.id === bare);
  if (one) { if (!watched) watch(one); } else { $("live").hidden = false; $("said").textContent = all ? W.not_yours : W.lost; setTimeout(only, 3000); }
}
if (bare) { document.documentElement.classList.add("bare"); $("stop").setAttribute("aria-label", $("stop").textContent); $("stop").textContent = "✕"; only(); } else { list(); setInterval(() => { if (!document.hidden) list(); }, 5000); }"""


def page(language: str, on_windows: bool) -> str:
    language = template_language(language)
    w = {name: escape(text) for name, text in WORDS[language].items()}
    get = (f'<section class="card lit"><h2>{w["get"]}</h2><p class="soft">{w["get_hint"]}</p><p><a class="get main" id="get" href="#">{w["get"]}</a></p></section>') if on_windows else ""
    words = json.dumps(WORDS[language], ensure_ascii=False).replace("<", "\\u003c")
    html = (f'<!doctype html><html lang="{language}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>{w["title"]}</title><style>{_LOOK}</style></head><body>\n'
            f'<main><h1>{w["title"]}</h1><section class="card"><svg id="map" viewBox="0 0 360 200" aria-describedby="told"></svg><p class="told" id="told"></p><p class="soft" id="touch" style="text-align:center;margin:8px 0 0" hidden>{w["touch"]}</p></section>'
            f'<section class="card"><h2>{w["list"]}</h2><p class="soft">{w["why"]}</p><p class="soft" id="none">{w["none"]}</p><ul id="rows"></ul></section>{get}'
            f'<section class="card"><h2>{w["add"]}</h2><p class="soft" id="how"></p><form id="pair"><label for="code" class="soft">{w["code"]}</label>'
            f'<input id="code" autocomplete="off" autocapitalize="characters" spellcheck="false" maxlength="12" required><p class="wrong" id="wrong" role="alert" hidden></p>'
            f'<button class="main">{w["enter"]}</button></form></section></main>'
            f'<section id="live" role="dialog" aria-modal="true" aria-labelledby="name" hidden><div class="top"><span class="lamp"></span><h2 id="name"></h2><span><button type="button" id="stop">{w["map"]}</button></span></div>'
            f'<div id="stage"><img id="picture" alt="" hidden><div id="ring" hidden></div></div><p class="soft" id="said" role="status"></p>'
            f'<form id="letters" autocomplete="off" hidden><input id="text" maxlength="500" autocapitalize="off" autocorrect="off" spellcheck="false" aria-label="{w["text"]}" placeholder="{w["text"]}"><button class="main">{w["send"]}</button></form><div id="keys" hidden></div>'
            f'<div class="tools"><button type="button" id="smaller" aria-label="{w["smaller"]}">−</button><button type="button" id="bigger" aria-label="{w["bigger"]}">+</button>'
            f'<button type="button" class="main" id="control">{w["control"]}</button><button type="button" class="main" id="type" hidden>{w["keyboard"]}</button></div></section>'
            f'<script>{_SCRIPT.replace("__WORDS__", words)}</script></body></html>')
    return home_page_runtime.insert_page_header(html, language)
