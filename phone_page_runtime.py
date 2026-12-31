#!/usr/bin/env python3
"""The two pages of the phones: the one on the screen of the computer, with the code and the list of the devices, and the
one a phone sees that has no key yet; and what Cepuk says about it in the chat."""
from __future__ import annotations

import datetime
import os
import sys
from html import escape
from typing import Any, Dict, Optional

import consent_runtime
import phone_access_runtime as phones
import phone_app_runtime
import qr_code_runtime
from chat_honesty_runtime import template_language

WORDS: Dict[str, Dict[str, str]] = {
    "ru": {
        "title": "Cepuk на телефоне", "scan": "Наведи камеру телефона на этот код и открой ссылку. Телефон должен быть в том же Wi-Fi.",
        "typed": "Без камеры: открой на телефоне {address} и введи код", "short": "Код действует 10 минут и только для одного устройства.", "again": "Новый код",
        "devices": "Устройства, которым открыто", "none": "Пока ни одного.", "seen": "был здесь {day}", "control": "может управлять этим компьютером", "forget": "Убрать",
        "close": "Закрыть доступ с телефонов", "open": "Открыть доступ с телефонов", "shut": "Сейчас Cepuk отвечает только на этом компьютере. Если открыть доступ, "
        "телефоны и планшеты твоей домашней сети смогут зайти, но каждый только один раз по коду с этого экрана.",
        "nothing": "Телефон ничего не показывает? Проверь, что он в том же Wi-Fi, а не в гостевом.",
        "windows": "Windows пускает телефон к Cepuk только с разрешения. Открой «Безопасность Windows», «Брандмауэр и защита сети», «Разрешить работу с приложением через брандмауэр» и отметь у Python «Частная». Если Python там нет, добавь его: {python}",
        "no_network": "Этот компьютер сейчас не в домашней сети. Подключи его к Wi-Fi или кабелю и попробуй снова.",
        "busy": "Не получилось открыть доступ: порт {port} занят другой программой.",
        "all": "В настройках уже открыто для всей домашней сети, без кода. Открой на телефоне {address}. Нужно не из дома? Спроси: «как пользоваться тобой вне дома?»",
        "away": "Эту страницу показывает только сам компьютер, на котором работает Cepuk.",
        "hello": "Это Cepuk", "ask": "Это устройство здесь ещё не знают. На компьютере спроси у Cepuk «как открыть тебя на телефоне?» и введи код, который он покажет.",
        "enter": "Войти", "wrong": "Этот код не подошёл или уже устарел. Возьми на компьютере новый.",
        "offer": "Могу открыть доступ с телефона сам, в настройках ничего менять не нужно. Зайти смогут только устройства твоей домашней сети, и каждое сначала должно "
                 "показать код с экрана этого компьютера. Управлять компьютером с телефона я не дам, пока ты не разрешишь это отдельно. Нужно не из дома? Спроси: «как пользоваться тобой вне дома?»\n\nОткрыть? да/нет",
        "opened": "Готово. Открой на этом компьютере {page}: там код, на который нужно навести камеру телефона. Телефон должен быть в том же Wi-Fi. "
                  "После этого на телефоне будет этот же разговор.",
        "already": "Доступ с телефонов уже открыт. Код для нового устройства, список устройств и кнопка «Закрыть доступ» на этом компьютере здесь: {page} Нужно не из дома? Спроси: «как пользоваться тобой вне дома?»",
        "not_now": "Хорошо, оставляю как есть: отвечаю только на этом компьютере.",
        "from_phone": "Ты уже пишешь с телефона. Чтобы добавить ещё одно устройство, спроси меня об этом на компьютере: код показывает только его экран.",
        "closed": "Закрыл. Теперь я отвечаю только на этом компьютере. Знакомые устройства я помню, при следующем открытии код им не понадобится.",
        "list": "Доступ с телефонов открыт. Устройства: {names}. Убрать устройство или добавить новое можно на этом компьютере: {page}",
        "list_none": "Доступ с телефонов открыт, но ни одного устройства ещё нет. Код лежит здесь, на этом компьютере: {page}",
        "apps": "Приложение Cepuk на телефонах", "helper": "помощник разрешён", "apps_about": "Без галочки помощник на этом телефоне не работает и его кругляшок пропадает. Чат и обзор остаются. Когда разрешишь снова, нажми там в чате круглую кнопку.",
        "list_shut": "Доступ с телефонов закрыт, я отвечаю только на этом компьютере.",
        "outside": "Вне дома ко мне ведёт туннель WireGuard: телефон попадает в твою домашнюю сеть, а в интернет я сам не открыт.\n\n1. Создай в роутере подключение WireGuard для этого телефона, для каждого телефона своё. На FRITZ!Box с FRITZ!OS 7.50 или новее: «Internet», «Freigaben», «VPN (WireGuard)», «Verbindung hinzufügen», упрощённая настройка. Роутер покажет QR-код.\n2. В приложении Cepuk на Android: настройки, «Доступ», «Приложение на этом телефоне», «Когда ты не дома», и наведи камеру на этот код. Через туннель пойдёт только Cepuk. На iPhone то же делает приложение WireGuard.\n3. Выключи Wi-Fi и открой меня: так видно, что всё работает.\n\nКод роутера это ключ от дома: никому его не показывай и мне в чат не присылай. Порт ко мне в роутере открывать нельзя.\n\nДругой роутер? Скажи его название и провайдера, я поищу инструкцию. Если провайдер не даёт дому своего адреса (DS-Lite, CGNAT), прямой туннель может не заработать, тогда поищем другой путь."},
    "de": {
        "title": "Cepuk auf dem Handy", "scan": "Halte die Kamera des Handys auf diesen Code und öffne den Link. Das Handy muss im selben WLAN sein.",
        "typed": "Ohne Kamera: Öffne auf dem Handy {address} und gib den Code ein", "short": "Der Code gilt 10 Minuten und nur für ein Gerät.", "again": "Neuer Code",
        "devices": "Geräte, die hereindürfen", "none": "Noch keines.", "seen": "zuletzt da am {day}", "control": "darf diesen Computer steuern", "forget": "Entfernen",
        "close": "Zugang für Handys schließen", "open": "Zugang für Handys öffnen", "shut": "Gerade antwortet Cepuk nur auf diesem Computer. Wenn du den Zugang öffnest, "
        "können Handys und Tablets aus deinem Heimnetz herein, jedes aber nur einmalig mit dem Code von diesem Bildschirm.",
        "nothing": "Das Handy zeigt nichts? Schau, ob es im selben WLAN ist und nicht im Gastnetz.",
        "windows": "Windows lässt das Handy nur mit Erlaubnis zu Cepuk: Öffne „Windows-Sicherheit“, „Firewall- & Netzwerkschutz“, „Zugriff von App durch Firewall zulassen“ und setze bei Python den Haken bei „Privat“. Steht Python nicht da, füge es hinzu: {python}",
        "no_network": "Dieser Computer ist gerade in keinem Heimnetz. Verbinde ihn mit WLAN oder Kabel und versuch es noch einmal.",
        "busy": "Der Zugang ließ sich nicht öffnen: Den Port {port} benutzt ein anderes Programm.",
        "all": "In den Einstellungen ist schon für das ganze Heimnetz geöffnet, ohne Code. Öffne auf dem Handy {address}. Auch von unterwegs? Frag mich: „Wie nutze ich dich außer Haus?“",
        "away": "Diese Seite zeigt nur der Computer selbst, auf dem Cepuk läuft.",
        "hello": "Hier ist Cepuk", "ask": "Dieses Gerät ist hier noch nicht bekannt. Frag Cepuk am Computer „Wie öffne ich dich auf dem Handy?“ und gib den Code ein, den er zeigt.",
        "enter": "Hereinlassen", "wrong": "Dieser Code passt nicht oder ist abgelaufen. Hol dir am Computer einen neuen.",
        "offer": "Ich kann den Zugang fürs Handy selbst öffnen, an den Einstellungen musst du nichts ändern. Herein kommen nur Geräte aus deinem Heimnetz, und jedes muss zuerst "
                 "den Code vom Bildschirm dieses Computers zeigen. Den Computer steuern lasse ich vom Handy aus nicht, bis du das extra erlaubst. Auch von unterwegs? Frag mich: „Wie nutze ich dich außer Haus?“\n\nÖffnen? ja/nein",
        "opened": "Fertig. Öffne auf diesem Computer {page}: Dort steht der Code, auf den du die Kamera des Handys hältst. Das Handy muss im selben WLAN sein. "
                  "Danach hast du auf dem Handy dieses Gespräch.",
        "already": "Der Zugang für Handys ist schon offen. Den Code für ein neues Gerät, die Liste der Geräte und den Knopf zum Schließen findest du auf diesem Computer: {page} Auch von unterwegs? Frag mich: „Wie nutze ich dich außer Haus?“",
        "not_now": "Gut, es bleibt, wie es ist: Ich antworte nur auf diesem Computer.",
        "from_phone": "Du schreibst mir schon vom Handy. Für ein weiteres Gerät frag mich am Computer: Den Code zeigt nur sein Bildschirm.",
        "closed": "Geschlossen. Ich antworte jetzt nur noch auf diesem Computer. Bekannte Geräte merke ich mir, beim nächsten Öffnen brauchen sie keinen Code.",
        "list": "Der Zugang für Handys ist offen. Geräte: {names}. Entfernen oder hinzufügen kannst du sie auf diesem Computer: {page}",
        "list_none": "Der Zugang für Handys ist offen, aber noch ist kein Gerät dabei. Den Code findest du auf diesem Computer: {page}",
        "apps": "Die Cepuk-App auf Handys", "helper": "Helfer erlaubt", "apps_about": "Ohne Haken arbeitet der Helfer auf diesem Handy nicht und sein runder Knopf verschwindet. Chat und Übersicht bleiben. Erlaubst du ihn wieder, tippe dort im Chat auf den runden Knopf.",
        "list_shut": "Der Zugang für Handys ist geschlossen, ich antworte nur auf diesem Computer.",
        "outside": "Von unterwegs führt ein WireGuard-Tunnel zu mir: Das Handy kommt in dein Heimnetz, und ich selbst bin nicht im Internet offen.\n\n1. Lege im Router eine WireGuard-Verbindung für dieses Handy an, für jedes Handy eine eigene. Bei der FRITZ!Box ab FRITZ!OS 7.50: „Internet“, „Freigaben“, „VPN (WireGuard)“, „Verbindung hinzufügen“, vereinfachte Einrichtung. Der Router zeigt einen QR-Code.\n2. In der Cepuk-App auf Android: Einstellungen, „Zugriff“, „App auf diesem Telefon“, „Von unterwegs“, und die Kamera auf diesen Code halten. Durch den Tunnel geht dann nur Cepuk. Auf dem iPhone macht das die App WireGuard.\n3. Schalte das WLAN aus und öffne mich: So siehst du, ob es geht.\n\nDer Code des Routers ist der Schlüssel zu deinem Zuhause: Zeig ihn niemandem und schick ihn auch mir nicht in den Chat. Einen Port zu mir darfst du im Router nicht öffnen.\n\nEin anderer Router? Nenn mir das Modell und den Anbieter, dann suche ich die Anleitung. Gibt der Anbieter dem Haus keine eigene Adresse (DS-Lite, CGNAT), geht der direkte Tunnel vielleicht nicht, dann suchen wir einen anderen Weg."},
    "en": {
        "title": "Cepuk on the phone", "scan": "Point the camera of the phone at this code and open the link. The phone has to be in the same Wi-Fi.",
        "typed": "Without a camera: open {address} on the phone and type in the code", "short": "The code works for 10 minutes and for one device only.", "again": "New code",
        "devices": "Devices that may come in", "none": "None yet.", "seen": "last here on {day}", "control": "may control this computer", "forget": "Remove",
        "close": "Close the way in for phones", "open": "Let phones in", "shut": "Right now Cepuk answers on this computer only. If you let phones in, phones and tablets of "
        "your home network can come, but each of them only once with the code from this screen.",
        "nothing": "The phone shows nothing? See that it is in the same Wi-Fi and not in the guest network.",
        "windows": "Windows lets the phone reach Cepuk only with permission: open “Windows Security”, “Firewall & network protection”, “Allow an app through firewall” and tick “Private” for Python. If Python is not there, add it: {python}",
        "no_network": "This computer is in no home network right now. Connect it to Wi-Fi or by cable and try again.",
        "busy": "Phones could not be let in: another program uses the port {port}.",
        "all": "The settings let the whole home network in already, without a code. Open {address} on the phone. From outside your home too? Ask me: “How do I use you when I am away?”",
        "away": "Only the computer that Cepuk runs on shows this page.",
        "hello": "This is Cepuk", "ask": "This device is not known here yet. On the computer ask Cepuk “How do I open you on my phone?” and type in the code it shows.",
        "enter": "Let me in", "wrong": "This code does not fit or is too old. Get a new one at the computer.",
        "offer": "I can let the phone in myself, you need not change any settings. Only devices of your home network can come in, and each has to show the code from the "
                 "screen of this computer first. I will not let a phone control the computer until you allow that separately. From outside your home too? Ask me: “How do I use you when I am away?”\n\nLet phones in? yes/no",
        "opened": "Done. Open {page} on this computer: there is the code to point the camera of the phone at. The phone has to be in the same Wi-Fi. "
                  "After that you have this same talk on the phone.",
        "already": "Phones may come in already. The code for a new device, the list of devices and the button to close it are on this computer: {page} From outside your home too? Ask me: “How do I use you when I am away?”",
        "not_now": "All right, it stays as it is: I answer on this computer only.",
        "from_phone": "You are writing from a phone already. To add another device, ask me at the computer: only its screen shows the code.",
        "closed": "Closed. I answer on this computer only now. I remember the devices I know, next time they need no code.",
        "list": "Phones may come in. Devices: {names}. You can remove or add them on this computer: {page}",
        "list_none": "Phones may come in, but there is no device yet. The code is on this computer: {page}",
        "apps": "The Cepuk app on phones", "helper": "helper allowed", "apps_about": "Without the tick the helper does not work on that phone and its round button is gone. Chat and overview stay. When you allow it again, touch the round button in the chat there.",
        "list_shut": "Phones may not come in, I answer on this computer only.",
        "outside": "From outside a WireGuard tunnel leads to me: the phone gets into your home network, and I myself am not open to the internet.\n\n1. Make a WireGuard connection for this phone in the router, one of its own for each phone. On a FRITZ!Box with FRITZ!OS 7.50 or newer: “Internet”, “Permit Access”, “VPN (WireGuard)”, “Add Connection”, simplified setup. The router shows a QR code.\n2. In the Cepuk app on Android: settings, “Access”, “App on this phone”, “From outside your home”, and point the camera at that code. Only Cepuk goes through the tunnel then. On an iPhone the app WireGuard does this.\n3. Switch Wi-Fi off and open me: that shows whether it works.\n\nThe code of the router is the key to your home: show it to nobody and do not send it to me in the chat either. Never open a port to me in the router.\n\nAnother router? Tell me the model and the provider, and I will look for the instructions. If the provider gives the home no address of its own (DS-Lite, CGNAT), the direct tunnel may not work, then we look for another way."},
}

_LOOK = """:root{color-scheme:light dark;--back:#f6f7f9;--card:#fff;--text:#16181d;--soft:#5b6270;--line:#d9dde4;--main:#0b63ce}
@media(prefers-color-scheme:dark){:root{--back:#0f1115;--card:#191c22;--text:#eceef2;--soft:#a3abb8;--line:#2f3540;--main:#7ab8ff}}
*{box-sizing:border-box}body{margin:0;padding:24px 16px;background:var(--back);color:var(--text);font:17px/1.5 system-ui,sans-serif}
main{max-width:34rem;margin:0 auto;background:var(--card);border:1px solid var(--line);border-radius:14px;padding:24px}
h1{font-size:1.5rem;margin:0 0 12px}h2{font-size:1.1rem;margin:28px 0 8px}p{margin:0 0 12px}.soft{color:var(--soft);font-size:.92rem}
svg{display:block;width:min(100%,17rem);margin:16px auto;border-radius:8px}.code{font:600 1.7rem/1.3 ui-monospace,monospace;letter-spacing:.12em;text-align:center;margin:4px 0 12px;overflow-wrap:anywhere}
button{font:inherit;padding:10px 16px;border-radius:9px;border:1px solid var(--line);background:transparent;color:var(--text);cursor:pointer}
a.button{display:block;text-align:center;text-decoration:none;padding:12px 16px;border-radius:9px;font-weight:600}a{color:var(--main)}
button.main,a.button.main{background:var(--main);border-color:var(--main);color:var(--card);font-weight:600}input[type=text]{font:600 1.4rem ui-monospace,monospace;letter-spacing:.1em;
width:100%;padding:12px;margin:0 0 12px;border:1px solid var(--line);border-radius:9px;background:var(--back);color:var(--text);text-transform:uppercase}
button:focus-visible,input:focus-visible{outline:3px solid var(--main);outline-offset:2px}ul{list-style:none;margin:0;padding:0}
li{border-top:1px solid var(--line);padding:12px 0;display:flex;flex-wrap:wrap;gap:8px 16px;align-items:center;justify-content:space-between}form{display:inline}.wrong{color:#c0392b;font-weight:600}.hint{border:2px solid var(--main);border-radius:9px;padding:12px}
@media(prefers-color-scheme:dark){.wrong{color:#ff8a7a}}"""


# The page notices by itself that a phone came in. When none has even knocked for a while, the hint steps forward.
_WATCHING = """<script>let looks = 0; const looking = setInterval(async () => { try {
const now = await (await fetch(location.pathname + "/seen")).json();
if (now.devices > %d) { clearInterval(looking); location.replace(location.pathname); }
document.getElementById("nothing").className = !now.came && ++looks > 9 ? "hint" : "soft"; } catch (error) {} }, 3000);</script>"""


def _on_windows(words: Dict[str, str]) -> str:
    # In an environment of its own it is the Python behind it that listens, and that one the firewall knows.
    return " " + words["windows"].format(python=getattr(sys, "_base_executable", "") or sys.executable) if os.name == "nt" else ""


def _said(language: Optional[str]) -> Dict[str, str]:
    return WORDS[template_language(language)]


def whole(language: str, title: str, body: str) -> str:
    return (f'<!doctype html><html lang="{language}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
            f"<title>{escape(title)}</title><style>{_LOOK}</style></head><body><main>{body}</main></body></html>")


def _button(words: Dict[str, str], action: str, name: str, device: str = "", main: bool = False) -> str:
    more = f'<input type="hidden" name="device" value="{escape(device)}">' if device else ""
    return (f'<form method="post" action="{phones.PATH}/do"><input type="hidden" name="action" value="{action}">{more}'
            f'<button{" class=main" if main else ""}>{escape(words[name])}</button></form>')


def _parted(code: str) -> str:
    return f"{code[:4]}-{code[4:]}"


def for_a_phone(accepts: str, wrong: bool = False, agent: str = "", home: str = "") -> str:
    """What a device without a key sees. The code of the picture stands behind # in the address: no server hears it, the page itself sends it."""
    language = next((one[:2].lower() for one in accepts.replace(" ", "").split(",") if one[:2].lower() in WORDS), "en")
    words = WORDS[language]
    trouble = f'<p class="wrong" role="alert">{escape(words["wrong"])}</p>' if wrong else ""
    app, with_app = phone_app_runtime.WORDS[language], phone_app_runtime.is_android(agent) and phone_app_runtime.there() and "CepukApp/" not in agent
    # An Android phone chooses first: the code works once, so it is not used up before the person said for what.
    choice = (f'<section id="with-app" hidden><h1>{escape(app["title"])}</h1>{phone_app_runtime.steps(language, phone_app_runtime.link(home))}<p class="soft">{escape(app["late"])}</p>'
              f'<p><button type="button" id="in-browser">{escape(app["browser"])}</button></p></section>') if with_app else ""
    return whole(language, words["title"], (
        f'{choice}<section id="by-code"><h1>{escape(words["hello"])}</h1><p>{escape(words["ask"])}</p>{trouble}<form method="post" action="{phones.PATH}/join">'
        f'<input type="text" name="code" aria-label="Code" autocomplete="off" autocapitalize="characters" spellcheck="false" maxlength="12" required>'
        f'<button class="main">{escape(words["enter"])}</button></form></section>'
        "<script>const code = location.hash.slice(1), form = document.querySelector('form'), app = document.getElementById('with-app');"
        "if (code) { history.replaceState(null, '', location.pathname); form.code.value = code;"
        "if (app && /^[A-Za-z0-9-]{4,12}$/.test(code)) { const join = document.getElementById('join-app');"
        "join.href = join.getAttribute('href').replace('&code=#', '&code=' + code + '#'); app.hidden = false; document.getElementById('by-code').hidden = true;"
        "document.getElementById('in-browser').onclick = () => form.submit(); } else form.submit(); }</script>"))


def nothing_here(language: str) -> str:
    words = _said(language)
    return whole(language, words["title"], f'<h1>{escape(words["title"])}</h1><p>{escape(words["away"])}</p>')


def for_the_computer(language: str, trouble: str = "") -> str:
    """The page on the screen of the computer. Every time it is opened it shows a new code."""
    words, port = _said(language), phones.settings.http_port()
    head = f'<h1>{escape(words["title"])}</h1>'
    if phones.open_to_all():
        picture = qr_code_runtime.svg(_everybodys() + phone_app_runtime.PATH) if phones.settings.home_address() and phone_app_runtime.there() else ""
        return whole(language, words["title"], head + f"<p>{escape(words['all'].format(address=_everybodys()))}</p>{picture}" + _apps(words, language))
    where = phones.address()
    if trouble or phones.wanted() and not where:
        head += f'<p class="wrong" role="alert">{escape(words[trouble or "no_network"].format(port=port))}</p>'
    if not where:
        return whole(language, words["title"], head + f"<p>{escape(words['shut'])}</p>" + _button(words, "open", "open", main=True))
    code = phones.new_code()
    rows = "".join(
        f'<li><span>{escape(str(one.get("name")))} <span class="soft">{escape(words["seen"].format(day=_day(one.get("seen"), language)))}</span></span>'
        f'<span><form method="post" action="{phones.PATH}/do"><input type="hidden" name="action" value="{"hold" if one.get("computer") else "control"}">'
        f'<input type="hidden" name="device" value="{escape(str(one.get("id")))}"><label class="soft"><input type="checkbox" onchange="this.form.submit()"{" checked" if one.get("computer") else ""}> '
        f'{escape(words["control"])}</label></form> {_button(words, "forget", "forget", str(one.get("id")))}</span></li>' for one in phones.devices())
    return whole(language, words["title"], (
        f'{head}<p>{escape(words["scan"])}</p>{qr_code_runtime.svg(f"{where}{phones.PATH}#{code}")}<p>{escape(words["typed"].format(address=where.removeprefix("http://")))}</p>'
        f'<p class="code">{_parted(code)}</p><p class="soft">{escape(words["short"])}</p>{_button(words, "code", "again")}'
        f'<p class="soft" id="nothing" role="status" style="margin-top:16px">{escape(words["nothing"] + _on_windows(words))}</p>'
        f'<h2>{escape(words["devices"])}</h2>' + (f"<ul>{rows}</ul>" if rows else f'<p class="soft">{escape(words["none"])}</p>') + _apps(words, language)
        + f'<p style="margin-top:20px">{_button(words, "close", "close")}</p>' + _WATCHING % len(phones.devices())))


def _apps(words: Dict[str, str], language: str) -> str:
    """The phones with the app, each with the switch of its helper."""
    rows = "".join(
        f'<li><span>{escape(str(one.get("name")))} <span class="soft">{escape(words["seen"].format(day=_day(one.get("seen"), language)))}</span></span>'
        f'<span><form method="post" action="{phones.PATH}/do"><input type="hidden" name="action" value="{"helper_off" if one.get("helper", True) else "helper_on"}">'
        f'<input type="hidden" name="device" value="{escape(one["id"])}"><label class="soft"><input type="checkbox" onchange="this.form.submit()"{" checked" if one.get("helper", True) else ""}> '
        f'{escape(words["helper"])}</label></form> {_button(words, "app_forget", "forget", one["id"])}</span></li>' for one in phone_app_runtime.phones())
    return f'<h2>{escape(words["apps"])}</h2><ul>{rows}</ul><p class="soft">{escape(words["apps_about"])}</p>' if rows else ""


def _day(seen: Any, language: str) -> str:
    day = datetime.date.fromtimestamp(float(seen or 0))
    return f"{day:%Y-%m-%d}" if language == "en" else f"{day:%d.%m.%Y}"


def _everybodys() -> str:
    return f"http://{phones.settings.home_address() or '…'}:{phones.settings.http_port()}"


# ------------------------------------------------------------------ in the chat

def _page() -> str:
    return f"http://localhost:{phones.settings.http_port()}{phones.PATH}"


def handle_phone(slots: Any, message: str = "", project: str = "", user_id: str = "", session_id: str = "", cpath: str = "", language: Optional[str] = None) -> str:
    """The skill ``reach_cepuk``: how one talks to Cepuk on a phone or tablet. Opening it asks for a yes first."""
    words, action = _said(language), str((slots or {}).get("action") or "").strip().lower()
    if action == "outside":  # the same for every home, and nothing is changed by it
        return words["outside"]
    if phones.open_to_all():
        return words["all"].format(address=_everybodys())
    if phones.asking() is not None:
        return words["from_phone"]
    if action == "close":
        phones.close_door()
        return words["closed"]
    if action == "list":
        names = ", ".join(str(one.get("name")) for one in phones.devices())
        return words["list" if names else "list_none"].format(names=names, page=_page()) if phones.wanted() else words["list_shut"]
    return words["already"].format(page=_page()) if phones.address() else words["offer"]


def is_offer(said: str) -> bool:
    """Whether this answer of Cepuk ended with the question whether phones may come in."""
    last = str(said or "").strip().rsplit("\n", 1)[-1]
    return any(last == words["offer"].rsplit("\n", 1)[-1] for words in WORDS.values())


def answer_offer(message: str, last_answer: str, language: Optional[str]) -> Optional[str]:
    """A plain yes or no to that question; None for everything else."""
    said = consent_runtime.classify_consent(message)
    if said == "other" or not is_offer(last_answer):
        return None
    words = _said(language)
    if said == "no":
        return words["not_now"]
    if phones.asking() is not None:
        return words["from_phone"]
    trouble = phones.open_door()
    return words[trouble].format(port=phones.settings.http_port()) if trouble else words["opened"].format(page=_page())
