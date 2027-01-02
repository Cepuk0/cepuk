"""The skills registry as data + one model-based understanding of a message.

The owner wants the agent to understand meaning, not keywords. So this module keeps
what the agent can do as plain data — each skill with a human description, the slots
it needs, live phrases of the owner and the name of its existing executor function —
and asks the model to map a message onto skills and slots — once, or a second time with
the hint that a question about its OWN function is a skill question, never chat. When the
model is not sure, the answer is one short human re-ask, not a wrong command. The same
data builds the «what can you do» chat hint, so the agent can never claim a skill it does
not have or hide one it does.
"""
import functools
import json
import importlib
import re
import time
from typing import Any, Callable, Dict, Iterable, List, Optional

import main_parsing_runtime
import program_book_runtime
import small_model_runtime
import speed_journal_runtime
import window_look_runtime
import phone_help_runtime

# Understanding must fit the fast answer budget: one model call, its seconds
# visible in the /speed journal through model_call_started/model_call_done.
UNDERSTAND_BUDGET_SECONDS = 3.0
# Below this the model is honestly unsure: re-ask the owner one short question.
CONFIDENCE_MIN = 0.6

# One short human question when the model is unsure but named no question itself.
CLARIFY_FALLBACK_QUESTION = {
    "ru": "Уточните, пожалуйста, что именно вы имеете в виду?",
    "de": "Was genau ist gemeint?",
    "en": "What exactly do you mean?",
}
# The language the question is written in, as the prompt names it.
_QUESTION_LANGUAGE = {"ru": "по-русски", "de": "по-немецки", "en": "по-английски"}

# The hint the model reads before the message: the owner's «Что у нас по Mesh?» is a
# question about the agent's OWN function, so it belongs to the skill running it. A hint
# only — the model still chooses, and the retry below only asks it one more time.
STATE_OF_OWN_SKILL_HINT = (
    "Вопрос о состоянии, включённости или результате одной из твоих собственных функций —"
    " это то умение реестра, которое её ведёт, а не conversation."
)

# A weak model latches onto the few-shot examples and answers the SAME canned thing for any
# message, echoing their words («ящики») instead of reading the person. This rule keeps slots
# filled only with the words actually in it.
NO_EXAMPLE_COPY_RULE = (
    "Слот action заполни ОДНИМ словом из перечисленных в описании умения по смыслу просьбы, а не"
    " словом из сообщения (просьба «запиши» → action «записать», «вычисти» → «удалить»)."
    " Слоты title и items заполняй ТОЛЬКО словами из строки «Сообщение»: примеры фраз нужны лишь"
    " чтобы понять формат — никогда не переноси в ответ слова из примеров (например «ящики»,"
    " если их нет в сообщении)."
)

# The skills the core owns. The robot-family skills belong to a plugin and reach the
# registry through sync_plugin_skills, so nothing here names a cleaning module.
PLACE_SLOT = (
    "Слот place — город, область или страна, о погоде которых спрашивают: только само название, "
    "в начальной форме (не «в Мадриде», а «Мадрид»), после запятой страна, если она названа; "
    "несколько мест — списком. «home», если прямо спрашивают про дом. Пусто, если места в сообщении нет."
)

_CORE_SKILLS: Dict[str, Dict[str, Any]] = {
    "notes": {
        "description": (
            "Вести заметки, когда человек об этом просит (просто рассказ или вопрос — не заметка)."
            " Слот action выбери ОДНИМ словом по смыслу просьбы (ставь его сам,"
            " даже если человек выразился иначе): «записать» — если просят записать/сохранить"
            " то, что человек сам продиктовал (пиши «записать», даже если в сообщении «запиши»);"
            " «напомнить» — если человек ждёт, что ты сам дашь знать в какое-то время или день:"
            " напомнить, разбудить, предупредить (items — о чём и когда);"
            " «показать» — показать/список/прочитать; «найти» — найти; «изменить» — изменить/"
            " поправить/переписать уже записанную заметку (title — о какой заметке речь, items —"
            " новый текст, если человек его назвал, иначе пусто); «дополнить» — дописать ещё"
            " что-то в уже записанную заметку (title — о какой, items — что дописать);"
            " «удалить» — удалить/очистить/вычистить/стереть/убрать заметки"
            " (при «удалить» items пустые, в title — какую именно заметку, а если просят удалить все —"
            " title пустой). title и items — только из слов человека."
            " Просьба о файле с именем или о папке и просьба сделать таблицу — это files, а не заметка."
            " Просьба придумать и написать текст за человека — это conversation, а не заметка."
        ),
        "hint_label": "заметки",
        "hint_labels": {"de": "Notizen", "en": "notes"},
        "slots": ["action", "title", "items"],
        "examples": [
            "удали все мои заметки",
            "вычисти мои заметки",
            "покажи мои заметки",
            "измени заметку про ящики",
            "допиши в заметку про дачу: взять лопату",
            "ändere die Notiz zum Zahnarzt: Termin ist jetzt am Montag",
            "запиши заметку что нужно купить молоко",
            "notiere: Fahrrad in die Werkstatt",
            "напомни полить цветы",
            "lösch die Notiz über den Zahnarzt",
            "zeig mir meine Notizen",
            "write down: call the plumber",
            "delete the note about the plumber",
        ],
        "executor": "notes_runtime.handle_notes_request",
    },
    "shopping": {
        "description": (
            "Вести список покупок: добавить товары, убрать лишнее, показать, "
            "что осталось купить, очистить список — очистка только с подтверждением."
        ),
        "hint_label": "список покупок",
        "hint_labels": {"de": "Einkaufsliste", "en": "shopping list"},
        "slots": ["action", "items"],
        "examples": [
            "добавь в список покупок молоко и хлеб",
            "что осталось купить?",
            "вычеркни хлеб из покупок",
            "setz Milch auf die Einkaufsliste",
            "was müssen wir noch kaufen?",
            "add eggs to the shopping list",
        ],
        "executor": "shopping_list_runtime.handle_shopping_request",
    },
    "files": {
        "description": (
            "Обычные файлы в папке Cepuk: создать файл и записать в него текст, сделать таблицу или файл Excel с "
            "формулами и диаграммой, прочитать, "
            "показать, какие файлы есть, переименовать, переместить или удалить файл или папку. "
            "Сюда относится любая просьба, где человек называет файл или папку: «запиши в файл "
            "…» — это файл, а не заметка. Не про файлы в мастерской или песочнице и не про файлы самого "
            "компьютера: загрузки, рабочий стол, домашняя папка (thinking_loop)."
        ),
        "hint_label": "файлы",
        "hint_labels": {"de": "Dateien", "en": "files"},
        "names": ["файл", "файла", "файле", "файлу", "файлом", "файлов", "папка", "папку", "папке",
                  "папки", "datei", "dateien", "ordner", "file", "files", "folder", "folders"],
        "slots": ["action", "name"],
        "examples": [
            "запиши в файл отчёт.txt три строки о поездке",
            "какие у тебя есть файлы?",
            "удали файл старое.md",
            "schreib das in die Datei liste.txt",
            "welche Dateien hast du?",
            "сделай из этого экселевский файл с диаграммой",
            "create a file called ideas.md with a short plan",
            "what is in the file ideas.md?",
        ],
        "executor": "chat_llm_runtime.handle_llm_chat_phase",
    },
    "computer": {
        "description": (
            "Управлять самим компьютером, на котором работает Cepuk: выключить, перезагрузить или усыпить "
            "его сейчас или к названному времени и отменить это, открыть программу, сайт или папку, "
            "изменить громкость, заблокировать экран. Просьба выключить компьютер позже — это computer, "
            "а не заметка. Не про другие устройства. Вопрос, что это за компьютер и сколько в нём "
            "свободного места или памяти, — это thinking_loop."
        ),
        "hint_label": "управление компьютером",
        "hint_labels": {"de": "den Computer steuern", "en": "controlling the computer"},
        "offered_when": "computer_control_runtime.allowed",
        "slots": [],
        "examples": [
            "выключи компьютер в одиннадцать вечера",
            "открой браузер",
            "fahr den Rechner in einer Stunde herunter",
            "mach die Musik am Computer leiser",
            "restart the computer",
        ],
        "executor": "chat_llm_runtime.handle_llm_chat_phase",
    },
    "screen": {
        "description": (
            "Посмотреть на окно программы, в которой человек сейчас работает, и помочь по тому, что в нём видно: "
            "что там написано и что это значит, какая это ошибка, куда нажать, что куда вписать, как ответить на "
            "открытое письмо или сообщение. Человек пишет поверх этого окна, поэтому «тут», «здесь», «это», «эта "
            "кнопка», а также вопрос, который без окна непонятен, — почти всегда про него. Не про то, о чём "
            "говорили раньше, и не про вопрос, которому окно не нужно."
        ),
        "hint_label": "посмотреть на открытое окно и подсказать",
        "hint_labels": {"de": "auf das offene Fenster schauen und helfen", "en": "looking at the open window and helping there"},
        "needs": "window_look_runtime.lent",
        "slots": [],
        "examples": [
            "что тут написано?",
            "куда здесь нажать, чтобы сохранить как PDF?",
            "was bedeutet diese Fehlermeldung?",
            "wie ändere ich hier die Schriftgröße?",
            "what should I answer to this email?",
        ],
        "executor": "window_look_runtime.look",
    },
    "memory": {
        "description": (
            "Память Cepuk о человеке: запомнить то, что человек прямо просит запомнить о себе, "
            "семье или доме; забыть что-то названное; забыть всё; забыть всё, кроме названного; "
            "исправить запомненное; ответить на вопрос о том, что человек рассказывал раньше. "
            "Слот action — ровно одно из слов ask, remember, correct, forget, forget_all, "
            "forget_except. "
            "ask — человек задаёт вопрос: что Cepuk о нём помнит, что он любит, где что лежит, как "
            "кого зовут; вопрос ничего не записывает и ничего не стирает, даже если речь о том, "
            "что запомнили только что. remember — сейчас просит запомнить новое. correct — "
            "говорит, что запомненное неверно или изменилось, и называет, как правильно. Слот "
            "text — сам факт целым предложением на языке человека (remember; при correct — как "
            "теперь правильно), что забыть (forget) "
            "или что оставить (forget_except), при ask пусто. Не про рассказ о забывчивости («я "
            "вечно забываю ключи»), не «не забудь купить…» и не «напомни», не благодарность и не "
            "прощание (conversation), не заметки (notes) и не приём для мастерской (thinking_loop)."
        ),
        "hint_label": "запомнить или забыть",
        "hint_labels": {"de": "etwas merken oder vergessen", "en": "remembering or forgetting something"},
        "names": ["запомни", "запомните", "запомнить", "запоминай", "память", "памяти",
                  "remember", "memory", "merke", "merk", "gedächtnis"],
        "slots": ["action", "text"],
        "examples": [
            "запомни, что у меня аллергия на орехи",
            "забудь мой прежний адрес",
            "сотри всё обо мне",
            "merk dir, dass wir montags Chor haben",
            "vergiss alles außer meinem Geburtstag",
            "remember that my sister is a nurse",
            "forget my previous address",
        ],
        "executor": "memory_request_runtime.handle_memory_request",
    },
    "weather": {
        "description": (
            "Рассказать погоду: сейчас, завтра или на выбранные дни; честно сказать, "
            "каких дней нет в прогнозе, а не выдумать их. " + PLACE_SLOT
        ),
        "hint_label": "погода",
        "hint_labels": {"de": "Wetter", "en": "weather"},
        "slots": ["date_range", "place"],
        "examples": [
            "какая погода завтра?",
            "что с погодой на следующей неделе?",
            "wie wird das Wetter morgen?",
            "will it rain on Sunday?",
            "wie warm ist es gerade in Lissabon?",
        ],
        "executor": "weather_runtime.handle_natural_weather_question",
    },
    "home_city": {
        "description": (
            "Запомнить, в каком городе дом семьи: человек сам говорит, где они живут, просит "
            "сменить город для погоды или отвечает названием города на вопрос Cepuk о нём. "
            "Слот city — название города в начальной форме, после запятой страна, если она "
            "названа. Не про поездку и не про погоду в чужом городе."
        ),
        "hint_label": "запомнить ваш город для погоды",
        "hint_labels": {"de": "euren Ort für das Wetter merken", "en": "remembering your town for the weather"},
        "slots": ["city"],
        "examples": [
            "мы живём в Лейпциге",
            "wir wohnen in Graz, Österreich",
            "our home town is Leeds",
            "мы переехали в Дрезден",
            "we moved to Dresden",
        ],
        "executor": "weather_runtime.handle_home_city",
    },
    "clothing": {
        "description": (
            "Посоветовать по погоде, что надеть на день или поездку: общий совет, "
            "по каждому человеку отдельно и что взять с собой. " + PLACE_SLOT
        ),
        "hint_label": "что надеть по погоде",
        "hint_labels": {"de": "was man bei dem Wetter anzieht", "en": "what to wear for the weather"},
        "slots": ["date_range", "people", "place"],
        "examples": [
            "что надеть в субботу?",
            "мы едем в гости в воскресенье, одень нас",
            "was soll ich morgen anziehen, brauche ich eine Jacke?",
            "do I need a coat today?",
        ],
        "executor": "clothing_runtime.advise",
    },
    "lab_status": {
        "description": (
            "Рассказать человеческим языком, чем занята лаборатория: что делается "
            "сейчас, сколько поручений в очереди, что готово сегодня. Полный список "
            "поручений — только когда человек явно попросил список."
        ),
        "hint_label": "чем занята лаборатория",
        "hint_labels": {"de": "woran das Labor arbeitet", "en": "what the lab is busy with"},
        "needs": "mission_runtime.lab_is_connected",
        "slots": ["question", "full_list"],
        "examples": [
            "что разрабатываешь?",
            "как продвигается работа?",
            "покажи полный список поручений",
        ],
        "executor": "lab_status_runtime.read_current_work_items",
    },
    "lab_mission": {
        "description": (
            "Поручение лаборатории: принять новую задачу от хозяина, ответить на "
            "уточнение плана, подтвердить или отклонить подготовленный план."
        ),
        "hint_label": "поручения лаборатории",
        "hint_labels": {"de": "Aufträge ans Labor", "en": "orders for the lab"},
        "needs": "mission_runtime.lab_is_connected",
        "slots": ["text"],
        "examples": [
            "поручение: добавь в план починку сайта",
            "да, утверждай план",
        ],
        "executor": "mission_runtime.handle_mission_message",
    },
    "mesh_card": {
        "description": (
            "Карточка опыта для своих: оформить в карточку то, что хозяин сам рассказал "
            "о проверенной победе; предложить карточку из прошлых живых случаев; и "
            "ответить на вопрос агента «Отправить? да/нет» про уже предложенную карточку "
            "опыта. Слот answer — ровно yes (человек без оговорок велит отправить), no (не "
            "отправлять), change (просит что-то поправить в предложенной карточке, даже если "
            "начал с «да») или show (спрашивает, что в ней); если он рассказывает новый "
            "случай — пусто. Слот reason — почему нет. Это не поручение лаборатории, не "
            "заметка и не список покупок."
        ),
        "hint_label": "карточки опыта для своих",
        "hint_labels": {"de": "Erfahrungskarten für befreundete Cepuks", "en": "experience cards for friendly Cepuks"},
        "slots": ["answer", "reason"],
        "examples": [
            "сделай карточку опыта: ситуация — файл с точкой в имени не писался; "
            "верно — имя файла чистят перед записью; проверка: попроси создать "
            "«отчёт.финал.md» — файл появляется",
            "оформи карточку опыта из моих слов",
            "предложи карточку опыта из прошлых живых случаев",
            "да, отправь карточку",
            "нет, эту карточку не отправляй",
            "mach daraus eine Erfahrungskarte",
            "make an experience card out of this",
        ],
        "executor": "mesh_chat_runtime.handle_mesh_card_decision",
    },
    "mesh_report": {
        "description": (
            "Mesh (меш) — обмен карточками опыта со своими и вообще всё о Mesh: что с Mesh, "
            "включён ли он, что выбрал хозяин, сколько карточек пришло от своих и что "
            "лежит в карантине; как часто этот обмен работает (раз в час) и как часто "
            "агент сам ничего чаще не запускает; и решение человека участвовать или нет. "
            "Слот action — ровно on (человек велит включить обмен или хочет участвовать), off "
            "(велит выключить или не хочет участвовать), explain (спрашивает, что такое Mesh или "
            "зачем он нужен); если он спрашивает о другом или раздумывает — пусто. Это не про оформление новой карточки и не про её отправку."
        ),
        "hint_label": "Mesh — обмен карточками со своими",
        "hint_labels": {"de": "Mesh — Austausch von Karten mit befreundeten Cepuks", "en": "Mesh — exchanging cards with friendly Cepuks"},
        "slots": ["action"],
        "examples": [
            "что у нас по Mesh?",
            "Mesh сейчас включён?",
            "как там меш?",
            "объясни, что такое Mesh",
            "что пришло от своих?",
            "что в карантине?",
            "включи обмен карточками со своими",
            "выключи обмен карточками со своими",
            "как часто ты обмениваешься карточками со своими?",
            "schalte den Austausch mit den anderen Cepuks aus",
            "turn Mesh on",
        ],
        "executor": "mesh_chat_runtime.handle_mesh_report",
    },
    "conversation": {
        "description": (
            "Обычный разговор: поздороваться, поболтать, ответить на вопрос по-человечески, "
            "когда это не команда и не вопрос про конкретное умение. Сюда же — когда человек "
            "просто рассказывает новость или советуется и ничего не велит сделать. И сюда же — "
            "работа со словами прямо в ответе: придумать и написать за человека текст (стих, письмо, "
            "тост), перевести, объяснить, а потом переделать только что написанное, как он просит."
        ),
        "hint_label": "обычный разговор",
        "hint_labels": {"de": "ein ganz normales Gespräch", "en": "ordinary conversation"},
        "slots": [],
        "examples": [
            "привет, как дела?",
            "расскажи, чем занят?",
            "напиши тост на юбилей",
            "schreib mir einen Brief an den Vermieter",
            "make it shorter",
        ],
        "executor": "chat_llm_runtime.handle_llm_chat_phase",
    },
    "install": {
        "description": (
            "Рассказать, как поставить Cepuk на другой компьютер (себе, брату, подруге): что "
            "для этого нужно и что запустить. Не про обновление этого Cepuk (core_update)."
        ),
        "hint_label": "как поставить Cepuk на другой компьютер",
        "hint_labels": {"de": "wie man Cepuk auf einem anderen Computer installiert",
                        "en": "how to install Cepuk on another computer"},
        "slots": [],
        "examples": [
            "как поставить Cepuk брату на компьютер?",
            "wie installiere ich Cepuk auf dem Laptop meiner Schwester?",
            "how can a friend install Cepuk?",
        ],
        "executor": "install_requirements_runtime.how_to_install",
    },
    "voice_library": {
        "description": (
            "Голосовая библиотека семьи: сказать, сколько голосовых записей хранится у каждого "
            "человека и какое окно хранения (последние N записей с речью на человека); по просьбе "
            "удалить голосовые записи спрашивающего («удали мои голосовые записи», «удали все мои "
            "голосовые»), хозяин может попросить удалить записи другого человека. Слот action: "
            "delete_mine, когда просят удалить, status — когда спрашивают, сколько хранится. "
            "Слот who — имя другого человека; пусто, когда человек говорит о своих. "
            "Речь только про голосовые записи во входящих, не про заметки, не про покупки, "
            "не про время."
        ),
        "hint_label": "сказать, сколько голосовых сообщений хранится, и стереть их по просьбе",
        "hint_labels": {"de": "gespeicherte Sprachnachrichten zählen oder löschen",
                        "en": "saying how many voice messages are stored and deleting them on request"},
        "slots": ["action", "who"],
        "examples": [
            "удали мои голосовые записи",
            "удали все мои голосовые",
            "сколько моих голосовых записей хранится",
            "удали голосовые записи сына",
            "lösche meine Sprachaufnahmen",
            "delete my voice recordings",
        ],
        "executor": "voice_retention_runtime.handle_voice_library_request",
    },
    "core_update": {
        "description": (
            "Версия и обновление самого Cepuk. Слот action: check — спрашивают, какая версия "
            "стоит и есть ли новее; install — просят обновиться сейчас (или соглашаются на "
            "предложенное обновление); rollback — просят вернуть прежнюю версию; auto_on — "
            "разрешают ставить обновления самому, без вопроса; auto_off — запрещают это. "
            "Не про установку Cepuk на другой компьютер, не про обновление других программ."
        ),
        "hint_label": "обновление ядра Cepuk",
        "hint_labels": {"de": "Aktualisierung von Cepuk", "en": "updating Cepuk"},
        "slots": ["action"],
        "examples": [
            "есть обновление ядра?",
            "проверь, вышел ли новый Cepuk",
            "нужно ли обновляться?",
            "обновись до последней версии",
            "верни прошлую версию себя",
            "могут ставиться сами, я разрешаю",
            "gibt es eine neue Version von Cepuk?",
            "update yourself",
        ],
        "executor": "update_runtime.handle_core_update",
    },
    "reach_cepuk": {
        "description": (
            "Открыть самого Cepuk, этот разговор или сделанную им страницу на телефоне или планшете: как туда зайти, "
            "показать код для нового телефона. Слот action: open — хотят открыть на телефоне или планшете или спрашивают, "
            "как это сделать; list — спрашивают, у каких устройств есть доступ; close — просят закрыть доступ с "
            "телефонов; outside — хотят пользоваться Cepuk вне дома, в дороге, на работе, не из домашней сети, или спрашивают "
            "про туннель или VPN к нему. Не про настройку самого телефона и не про звонки."
        ),
        "hint_label": "открыть Cepuk на телефоне",
        "hint_labels": {"de": "Cepuk auf dem Handy öffnen", "en": "opening Cepuk on a phone"},
        "slots": ["action"],
        "examples": [
            "как открыть тебя на телефоне?",
            "как мне это открыть на планшете?",
            "wie öffne ich das auf dem Handy?",
            "neues Handy hinzufügen",
            "can I use you from my phone?",
            "какие телефоны к тебе подключены?",
            "закрой доступ с телефонов",
            "хочу пользоваться тобой не из дома",
            "wie erreiche ich dich von unterwegs?",
        ],
        "executor": "phone_page_runtime.handle_phone",
    },
    "phone": {
        "description": (
            "Сделать что-то на телефоне, с которого человек сейчас пишет: открыть там приложение или сайт, изменить "
            "настройку, посмотреть, что на экране или в приложении, заполнить форму, помочь зарегистрироваться. Слот "
            "task — всё поручение целиком, одним понятным текстом на языке человека, вместе с нужным из разговора "
            "(имя, адрес, что именно он хотел). Сюда же — узнать что-то о самом этом телефоне: место, батарея, версия. "
            "Слот kind: work — дело, которое надо сделать или посмотреть сейчас; past — спрашивают, что там было сделано раньше и "
            "получилось ли («что ты сделал?», «ты изменил?»); how — спрашивают, как человеку сделать это самому; off — просят самого Cepuk закончить разговор с ним, замолчать, больше не слушать, выключить его микрофон или красную кнопку; away — просят Cepuk убрать с экрана его самого, его кружок или значок. Устройство не названо — "
            "значит, этот телефон, а не компьютер. Не про другие устройства."
        ),
        "hint_label": "сделать что-то на телефоне",
        "hint_labels": {"de": "etwas auf dem Handy erledigen", "en": "doing something on the phone"},
        "needs": "phone_help_runtime.lent",
        "slots": ["kind", "task"],
        "examples": [
            "сделай шрифт покрупнее",
            "открой ютуб и найди там рецепт борща",
            "напиши Марине, что я буду в семь",
            "schalte das WLAN aus",
            "melde mich auf dieser Seite an",
            "what does this app say?",
        ],
        "executor": "phone_help_runtime.begin",
    },
    "program_book": {
        "description": (
            "Инструкции к программам, которые Cepuk читает в интернете целиком, хранит и по которым отвечает. Слот "
            "action: learn — просят прочитать инструкцию (руководство, справку) к программе или изучить программу; "
            "list — спрашивают, какие инструкции прочитаны или далеко ли дошло чтение; forget — просят забыть "
            "инструкцию; answer — спрашивают, как что-то сделать в программе, инструкция к которой уже прочитана. "
            "program — название программы; address — адрес инструкции, только если его назвали; question — при "
            "answer весь вопрос целым предложением, понятным без разговора. Инструкцию могут и прислать файлом: "
            "просят изучить по ней программу — тоже learn, а вопрос о присланном файле — нет. Не про вопросы о самом "
            "Cepuk."
        ),
        "hint_label": "инструкции к программам",
        "hint_labels": {"de": "Anleitungen von Programmen", "en": "manuals of programs"},
        "slots": ["action", "program", "address", "question"],
        "examples": [
            "прочитай инструкцию к QGIS",
            "изучи программу Blender целиком",
            "какие руководства ты прочитал?",
            "lies das Handbuch von GIMP",
            "vergiss die Anleitung von Inkscape",
            "read the manual of LibreOffice",
        ],
        "executor": "program_book_chat_runtime.handle_program_book",
    },
    "thinking_loop": {
        "description": (
            "Посмотреть, что с этим компьютером (место на диске, память, видеокарта) и какие папки и "
            "файлы занимают на нём больше всего места, убрать в корзину файл с самого компьютера "
            "(загрузки, рабочий стол, домашняя папка), попробовать команду, если человек просит именно "
            "песочницу, прочитать или создать файл в самой мастерской. Агент смотрит инструментами, "
            "шаг за шагом, а изменение файла предлагает только карточкой «Да/Нет». Это НЕ работа с "
            "данными и файлами человека: посчитать или сравнить по файлу, сделать таблицу, программу, "
            "приложение или страницу — это conversation; там же ответят, где лежит сделанный файл и что "
            "в нём. Это НЕ заметка (notes — сохранить или напомнить слова человека), НЕ список покупок "
            "(shopping), НЕ погода и не пустой разговор. «добавь в мастерской файл note.txt» и «запомни "
            "приём: проверяй арифметику в песочнице» — это этот цикл, а не notes и не shopping."
        ),
        "hint_label": "самому шаг за шагом разобраться с задачей",
        "hint_labels": {"de": "eine Aufgabe selbst Schritt für Schritt lösen", "en": "working a task out step by step"},
        "slots": ["task"],
        "examples": [
            "разберись и посчитай в песочнице 17 плюс 45",
            "wie viel Platz ist noch auf der Festplatte?",
            "чем забит мой диск?",
            "what is filling my disk?",
            "удали из загрузок старый установщик",
            "разберись: есть ли в мастерской файл readme и что в нём",
            "добавь в мастерскую файл note.txt",
            "создай в мастерской файл с заметкой",
            "проверь арифметику в песочнице и запомни приём",
        ],
        "executor": "thinking_loop_runtime.run_thinking_loop",
    },
    "reflection": {
        "description": (
            "Команды человека про то, что агент сам обдумывает между разговорами (его"
            " мысли и выводы). Три дела: «не думай об этом» — перестать"
            " обдумывать тему (intent «stop»); «подумай поглубже» — обдумать это"
            " глубже (intent «deeper»); «о чём ты думал?» — рассказать, над чем он думал"
            " и к чему пришёл (intent «list»). Слот intent — stop / deeper / list; slot"
            " topic — тема, о которой говорят (например «список»), если названа. Это про"
            " собственные размышления агента, а НЕ про погоду (weather), НЕ про «разберись"
            " и посчитай в песочнице» (thinking_loop — работа с инструментами), НЕ про"
            " заметки, покупки и не про пустой разговор."
        ),
        "hint_label": "о чём ты думал и перестать обдумывать",
        "hint_labels": {"de": "worüber ich nachgedacht habe", "en": "what I have been thinking about"},
        "slots": ["intent", "topic"],
        "examples": [
            "не думай об этом",
            "подумай поглубже",
            "о чём ты думал?",
            "хватит об этом думать",
            "перестань об этом думать",
            "обдумай это глубже",
            "что ты надумал про список?",
            "worüber hast du nachgedacht?",
            "stop thinking about that",
        ],
        "executor": "reflection_runtime.handle_reflection_request",
    },
}

# The registry the whole agent reads: the core skills plus whatever the plugins gave
# through sync_plugin_skills. The object itself never changes, so readers may hold it.
SKILLS: Dict[str, Dict[str, Any]] = dict(_CORE_SKILLS)


def sync_plugin_skills(skills: Dict[str, Dict[str, Any]]) -> None:
    """Put the skills the plugins contribute into the registry: the core entries are the
    base, the plugin entries ride on top, and an empty dict leaves the core alone. Called
    by the plugin runtime on every change of the attached plugins."""
    merged = dict(_CORE_SKILLS)
    for name, entry in (skills or {}).items():
        rec = dict(entry or {})
        rec.setdefault("description", str(name))
        if not isinstance(rec.get("slots"), list):
            rec["slots"] = []
        if not isinstance(rec.get("examples"), list):
            rec["examples"] = []
        merged[str(name)] = rec
    SKILLS.clear()
    SKILLS.update(merged)


def skill_executor(name: str) -> Optional[Callable[..., Any]]:
    """The real callable behind a skill entry — registration proven by resolution.

    The `executor` field is a dotted name of an EXISTING function, e.g.
    ``"notes_runtime.handle_notes_request"`` or
    ``"cleaning.place_zone_chat_runtime.handle_natural_place_zone_question"``.
    The longest importable module prefix is imported and the rest walked with
    getattr; unknown skills or broken names give None, never an exception.
    """
    rec = SKILLS.get(str(name or ""))
    return _resolve(str(rec.get("executor") or "")) if rec else None


def _resolve(dotted: str) -> Optional[Callable[..., Any]]:
    parts = dotted.split(".")
    for i in range(len(parts) - 1, 0, -1):
        try:
            obj = importlib.import_module(".".join(parts[:i]))
        except Exception:
            continue
        try:
            for attr in parts[i:]:
                obj = getattr(obj, attr)
        except AttributeError:
            return None
        return obj if callable(obj) else None
    return None


def _holds(path: Optional[str]) -> bool:
    """What the check an entry names says now; an entry without one has nothing against it."""
    check = _resolve(str(path)) if path else None
    return not path or bool(check is not None and check())


def available_skills() -> Dict[str, Dict[str, Any]]:
    """The skills this home really has now. An entry may name in ``needs`` a check of what it
    stands on (the lab stands on its command): while the check says no, the skill is neither
    offered to the person nor to the model.

    ``offered_when`` is milder: the person is not told about the skill, but the model still
    recognises a request for it, or «open the browser» in a home without computer control would
    be taken for something else instead of being answered honestly."""
    return {name: rec for name, rec in SKILLS.items() if _holds(rec.get("needs"))}


def _default_llm_call() -> Callable[..., str]:
    """The model used when the caller gave none: looked up at CALL time from
    infra.tool_runtime, so a test (or a different model config) can replace it."""
    import infra.tool_runtime

    if small_model_runtime.active():
        return functools.partial(infra.tool_runtime.ollama_chat,
                                 form=small_model_runtime.answer_form(available_skills()))
    # To choose from a list needs no long thought: measured on a 125B model, 1 s instead of 5 and the same choices.
    return functools.partial(infra.tool_runtime.ollama_chat, think=False)


# How a message names a registry skill by name: a WHOLE word (length >= 4) of that skill's
# hint label or of one of its example phrases, compared case-insensitively. This only
# decides whether the model gets ONE more chance to choose; it never picks a skill itself.
_WORD_RE = re.compile(r"[0-9a-z\u0400-\u04ff]+")


def _naming_words(text: str) -> set:
    """The whole words of a text that could name a skill (lower case, length >= 4)."""
    return {w for w in _WORD_RE.findall(str(text or "").lower()) if len(w) >= 4}


def _named_registry_skills(text: str, only: Optional[Iterable[str]] = None) -> List[str]:
    """The registry skills (conversation excluded) a message names by whole word.

    ``only`` narrows the names considered (e.g. the skills one route can actually
    run); None means every skill the registry holds."""
    words = _naming_words(text)
    if not words:
        return []
    named: List[str] = []
    for name, rec in available_skills().items():
        if name == "conversation" or (only is not None and name not in only):
            continue
        phrases = [str(rec.get("hint_label") or "")]
        phrases += [str(example) for example in (rec.get("examples") or [])]
        if words & _naming_words(" ".join(phrases)):
            named.append(name)
    return named


def _identity_words(name: str, rec: Dict[str, Any]) -> set:
    """The words a skill is NAMED by: its own name, its human hint label and the ``names``
    the entry lists itself.

    Deliberately not the examples: those are full sentences of the owner, and one common
    noun shared with them («файл» in a card example) is not a person naming that skill.
    """
    return _naming_words(str(name).replace("_", " ") + " " + str(rec.get("hint_label") or "")
                         + " " + " ".join(rec.get("names") or []))


def names_a_skill(text: str, names: Optional[Iterable[str]] = None) -> bool:
    """True when the message names one of these skills by a WHOLE word of its name or
    hint label, whatever the word's length.

    The route uses this beside its prefix guard: a short name like «Mesh» (4 letters)
    can never reach a guard that reads only words of five letters and more, and the
    words to look for belong to the registry, not to the route."""
    words = _naming_words(text)
    if not words:
        return False
    considered = set(names) if names is not None else set(SKILLS)
    for name, rec in available_skills().items():
        if name == "conversation" or name not in considered:
            continue
        if words & _identity_words(name, rec):
            return True
    return False


def _retry_hint(named: List[str]) -> str:
    """The hint the second, honest re-ask carries; conversation stays allowed."""
    labels = ", ".join(f"{name} ({SKILLS[name].get('hint_label') or ''})" for name in named)
    return (
        f"Ты выбрала только conversation, но сообщение называет умение из реестра:"
        f" {labels}. Если человек спрашивает о состоянии, включённости, результате или"
        " настройке этой своей функции — выбери это умение, а не conversation;"
        " если это правда просто разговор, так и оставь conversation."
    )


_CYRILLIC = re.compile(r"[а-яё]", re.I)


def _in_other_letters(said: str, message: str) -> bool:
    """True for words in letters the message does not have, or in Latin words it does not have."""
    if not _CYRILLIC.search(message):
        return bool(_CYRILLIC.search(said) and re.search(r"[a-z]", message, re.I))
    return any(word not in message.casefold() for word in re.findall(r"[a-zäöüß]{3,}", said.casefold()))


def _translated(decisions: List[Dict[str, Any]], message: str) -> bool:
    """True when the model put words of another language where the person's words belong."""
    return any(_in_other_letters(str(d["slots"].get(key) or ""), message)
               for d in decisions if d["skill"] in ("notes", "shopping") for key in ("title", "items"))


def _goods_as_said(decisions: List[Dict[str, Any]], message: str) -> None:
    """Puts goods the model translated back into the words of the message, where the list finds them."""
    import shopping_list_runtime

    for d in decisions:
        if d["skill"] == "shopping" and _translated([d], message):
            goods = shopping_list_runtime.goods_in(message, str(d["slots"].get("action") or ""))
            heard = d["slots"].get("items")
            if isinstance(heard, list) and len(goods) >= len(heard):
                d["slots"]["items"] = goods[:len(heard)]


_TRANSLATED_HINT = ("Ты перевела слова человека на другой язык. Ответь ещё раз: title и items — точно теми словами"
                    " и на том языке, как в сообщении.")


# A question about a photo the person sent was taken for a wish to see the screen of the TV box.
_FILE_CAME_ALONG = (
    "К сообщению приложен файл, в квадратных скобках его имя. Его уже прочитали, и отвечающая модель видит,"
    " что в нём. «Эта картинка», «этот файл», «здесь» — это он, а не экран или файл где-то ещё: вопрос о нём"
    " — conversation. Другое умение — только если просят что-то сделать.")


def understanding_rules() -> str:
    """What every such prompt begins with, whatever the message: the registry in human words."""
    if small_model_runtime.active():
        return small_model_runtime.understanding_rules(available_skills())
    lines = [
        "Хозяин пишет агенту сообщение. Выбери по реестру одно умение или несколько"
        " (если в сообщении несколько просьб) и заполни слоты словами хозяина.",
        "",
        "Реестр умений:",
    ]
    for name, rec in available_skills().items():
        needed = ", ".join(rec.get("slots") or [])
        lines.append(
            f"- {name}: {rec.get('description') or name}"
            f" Нужные данные: {needed or 'нет, slots пустой'}."
            f" Примеры фраз хозяина: {' | '.join(rec.get('examples') or [])}."
        )
    lines.append("")
    lines.append(STATE_OF_OWN_SKILL_HINT)
    lines.append("")
    lines.append(NO_EXAMPLE_COPY_RULE)
    lines.append("")
    return "\n".join(lines) + "\n"


def _asked_again(text: str, context: str) -> bool:
    """Whether the person has said just this before, in the last turns of the talk (one per line, «who: words»).
    The very last line has had no answer yet: there it is this message itself, when it was written down already."""
    def plain(words: str) -> str:
        return " ".join(re.findall(r"\w+", words.casefold()))

    said = plain(text)
    return bool(said) and any(plain(line.partition(":")[2]) == said for line in str(context or "").splitlines()[:-1])


def _understand_prompt(text: str, context: str, language: str = "ru") -> str:
    """One prompt: the whole registry in human words + the rules + the context + the message.

    What never changes comes first: the model server then reuses the part it has read, and
    the message itself stands last, where a small model still keeps it in mind."""
    import attachments_runtime
    import context_runtime

    if window_look_runtime.lent() and _asked_again(text, context):
        context = ""  # the answer did not help, and read once more it leads the model away from the window
    file_came_along = any(attachments_runtime._get_file_type(path) != "audio"
                          for path in context_runtime._attachment_paths(text))
    if small_model_runtime.active():
        return understanding_rules() + small_model_runtime.understanding_message(text, context, file_came_along)
    lines = []
    lines.append(
        'Ответь СТРОГО одним JSON без пояснений: {"decisions":[{"skill":"<имя из реестра>",'
        '"slots":{...},"confidence":<0..1>,"need_clarify":<true|false>,'
        f'"question":"<один короткий вопрос {_QUESTION_LANGUAGE.get(language, "по-английски")},'
        ' если неуверена>"}]}. '
        "Каждый слот, кроме action, заполняй словами ИЗ СООБЩЕНИЯ на его языке, без перевода, "
        "а не из примеров. Для notes slot action "
        "— ровно одно слово из: записать | показать | найти | изменить | удалить; "
        "при «удалить» items — пустой список, а title — какую заметку удалить (пусто, только если все). "
        "Если что-то из сообщения не поняла — need_clarify=true и human-вопрос; "
        "умения вне реестра не выдумывай; если ничего не подходит — decisions=[]."
    )
    lines.append("")
    if str(context or "").strip():
        lines.append("Сказано раньше (на это уже ответили, заново ничего не делай; нужно только, чтобы"
                     f" понять новое сообщение):\n{context}")
        lines.append("")
    if file_came_along:
        lines.append(_FILE_CAME_ALONG)
        lines.append("")
    if window_look_runtime.lent():
        lines.append(f"Человек пишет поверх открытого окна, оно называется «{window_look_runtime.title()}». Вопрос о нём и "
                     "всё, что надо сделать с написанным в нём («переведи это», «что им ответить?»), — это screen, даже если "
                     "об этом окне уже говорили; приветствие, спасибо и всё, что с окном не связано, — нет.")
        lines.append("")
    if phone_help_runtime.computer_open():
        lines.append(f"Человек видит сейчас на телефоне экран СВОЕГО КОМПЬЮТЕРА «{phone_help_runtime.computer_open()}» и просит Cepuk работать на нём. Всё, что надо там открыть, закрыть, найти, "
                     "написать, посмотреть или посчитать в программе, — skill phone, kind work, всё поручение в task. Это не computer, не thinking_loop (они о сервере Cepuk) и не away. Примеры:\n"
                     + "\n".join(f"«{said}» → " + json.dumps({"skill": "phone", "slots": {"kind": "work", "task": said}}, ensure_ascii=False)
                                 for said in ("закрой окно", "сколько свободно на диске?", "посчитай на калькуляторе 12 на 15", "schreib das in die Datei"))
                     + "\nПриветствие, спасибо, погода, заметка, пример на счёт без калькулятора и общий вопрос — как всегда, не phone.")
        lines.append("")
    elif phone_help_runtime.lent():
        lines.append("Человек пишет из приложения Cepuk на своём телефоне. «Открой», «включи», «найди в приложении», «поставь», "
                     "«зарегистрируй меня», «посмотри, что там» без другого названного устройства — это дело на этом телефоне: phone. "
                     "«Напиши Марине, что я опоздаю», «позвони в аптеку», «отправь ему фото» — тоже phone: сообщение и звонок человеку Cepuk делает там сам, "
                     "даже если раньше в разговоре сказано, что он этого не умеет. "
                     "Вопрос, рассказ, приветствие, спасибо, список покупок, заметка, погода — как всегда, не phone.")
        lines.append("")
    books = program_book_runtime.names()
    if books:
        lines.append(f"Прочитаны инструкции к программам: {', '.join(books)}. Вопрос, как что-то сделать в одной из них, — "
                     "это program_book, action answer.")
        lines.append("")
    lines.append(f"Сообщение: {text}")
    return understanding_rules() + "\n".join(lines)


def _normalize_decision(entry: Any, language: str = "ru") -> Optional[Dict[str, Any]]:
    """One decision to the five contract fields; the registry says which skills exist."""
    if not isinstance(entry, dict):
        return None
    skill = str(entry.get("skill") or "").strip()
    if skill not in available_skills():
        return None
    raw_slots = entry.get("slots")
    slots = dict(raw_slots) if isinstance(raw_slots, dict) else {}
    if "items" in slots:
        slots["items"] = main_parsing_runtime.listed(slots["items"], by_comma=skill == "shopping")
    try:
        confidence = float(entry.get("confidence"))
    except (TypeError, ValueError):
        confidence = 0.0
    need_clarify = bool(entry.get("need_clarify"))
    question = str(entry.get("question") or "").strip()
    if small_model_runtime.active() and "confidence" not in entry:
        # The short text asks for no such number: every word a processor writes takes time.
        confidence, need_clarify = 1.0, need_clarify or bool(question)
    if confidence < CONFIDENCE_MIN:
        need_clarify = True
    if need_clarify and not question.endswith("?"):
        question = f"{question.rstrip('? ').strip()}?" if question else (
            CLARIFY_FALLBACK_QUESTION.get(language) or CLARIFY_FALLBACK_QUESTION["en"])
    return {
        "skill": skill,
        "slots": slots,
        "confidence": confidence,
        "need_clarify": need_clarify,
        "question": question if need_clarify else "",
    }


def _decisions_of(raw: Any, language: str = "ru") -> List[Dict[str, Any]]:
    """The valid registry decisions inside one model answer; anything else gives none."""
    parsed = main_parsing_runtime.parse_model_json(raw)
    decisions: List[Dict[str, Any]] = []
    if parsed is None:
        return decisions
    entries = parsed.get("decisions")
    if not isinstance(entries, list):
        return decisions
    for entry in entries:
        decision = _normalize_decision(entry, language)
        if decision is not None:
            decisions.append(decision)
    return decisions


def _about_the_file(decisions: List[Dict[str, Any]], message: str) -> None:
    """To read the file that came with the message is no deed: it has been read, and the answer speaks of it."""
    import context_runtime

    came = {path.rsplit("/", 1)[-1] for path in context_runtime._attachment_paths(message)}
    for d in decisions:
        if d["skill"] == "files" and d["slots"].get("action") == "read" \
                and str(d["slots"].get("name") or "").rsplit("/", 1)[-1] in came:
            d.update(skill="conversation", slots={})


LONGEST_NAME = 6  # words; no program is called by more


def _a_wish_is_no_name(decisions: List[Dict[str, Any]]) -> None:
    """«A program that tells me how much paint I need» is no manual to read: a whole sentence is the name of nothing."""
    for d in decisions:
        if d["skill"] == "program_book" and len(str(d["slots"].get("program") or "").split()) > LONGEST_NAME:
            d.update(skill="conversation", slots={})


def _only_the_way_to_cepuk(decisions: List[Dict[str, Any]], message: str, context: str, language: str) -> int:
    """A small model takes a lost phone for the way in to Cepuk: asked once more it knows better. Returns the calls made."""
    chosen = [d for d in decisions if d["skill"] == "reach_cepuk"]
    if not chosen:
        return 0
    import infra.tool_runtime

    try:
        raw = infra.tool_runtime.ollama_chat(small_model_runtime.about_a_phone(_understand_prompt(message, context, language), message),
                                             form=small_model_runtime.about_a_phone_form(), temperature=0.0)
        about = json.loads(raw).get("about")
    except (OSError, RuntimeError, ValueError, AttributeError):  # without an answer the first choice stands: it only tells or asks
        return 1
    for d in chosen:
        if about == "device":
            d.update(skill="conversation", slots={})
        elif about == "person":
            d.update(skill="memory", slots={"action": "ask", "text": ""})
        elif about:
            d["slots"]["action"] = about
    return 1


def understand(
    text: str,
    context: str = "",
    llm_call: Optional[Callable[..., str]] = None,
    budget_seconds: float = UNDERSTAND_BUDGET_SECONDS,
    language: str = "ru",
) -> Dict[str, Any]:
    """The model maps a message onto registry skills and slots; it gets one re-ask.

    Returns ``{"decisions": [{"skill", "slots", "confidence", "need_clarify",
    "question"}], "seconds": <own wall time>, "model_calls": <n>}``. Bad JSON or a
    failing model gives empty decisions — understanding must never crash an answer.
    Every model call is journaled so /speed sees its seconds. ``budget_seconds`` is
    the reply-path budget the caller uses to fall back to the old gates. ``language``
    is the one a question back to the person is asked in.

    The second chance is honest, not a keyword gate: it happens only when the first
    answer named no non-``conversation`` skill AND the message names some registry skill
    by whole word, and then the model is simply asked one more time with that spelled
    out. Its SECOND answer is what comes back; a ``conversation`` twice stays
    ``conversation`` — the model keeps the last word.
    """
    started = time.perf_counter()
    call = llm_call if llm_call is not None else _default_llm_call()
    message = str(text or "")
    model_calls = 0

    def ask(context_text: str) -> List[Dict[str, Any]]:
        nonlocal model_calls
        prompt, rules = _understand_prompt(message, context_text, language), understanding_rules()
        messages = [{"role": "user", "content": prompt}]
        if not small_model_runtime.active() and prompt.startswith(rules):
            # The rules are the same for every message: as a message of their own the server keeps them read.
            messages = [{"role": "system", "content": rules}, {"role": "user", "content": prompt[len(rules):]}]
        model_calls += 1
        try:
            speed_journal_runtime.model_call_started()
            call_started = time.perf_counter()
            try:
                raw = call(messages)
            finally:
                speed_journal_runtime.model_call_done(time.perf_counter() - call_started)
        except Exception:
            return []
        return _decisions_of(raw, language)

    decisions = ask(context)
    if not any(str(d.get("skill")) != "conversation" for d in decisions):
        # On a processor a second look takes as long as the answer itself.
        named = [] if small_model_runtime.active() else _named_registry_skills(message)
        if named:
            hint = _retry_hint(named)
            decisions = ask(f"{hint} {context}" if str(context or "").strip() else hint)
    _goods_as_said(decisions, message)
    _about_the_file(decisions, message)
    _a_wish_is_no_name(decisions)
    if small_model_runtime.active():
        model_calls += _only_the_way_to_cepuk(decisions, message, context, language)
    if _translated(decisions, message):
        again = ask(f"{_TRANSLATED_HINT} {context}".strip())
        if again and not _translated(again, message):
            decisions = again
        else:
            # What is kept for the person is kept in the person's own words, whole if need be.
            for d in decisions:
                if d["skill"] == "notes" and _translated([d], message):
                    d["slots"].update(title="", items=[message.strip()])
    return {
        "decisions": decisions,
        "seconds": time.perf_counter() - started,
        "model_calls": model_calls,
    }


_HINT_INTRO = {"ru": "Я умею: ", "de": "Ich kann: ", "en": "I can do: "}


def skill_labels(language: str = "ru", names=None) -> str:
    """The skills of this home in human words, one after another; `names` limits which."""
    labels = [str((rec.get("hint_labels") or {}).get(language) or rec.get("hint_label") or "").strip()
              for name, rec in available_skills().items() if names is None or name in names]
    return ", ".join(label for label in labels if label)


def skill_hint(language: str = "ru") -> str:
    """The «what can I do» line, built from the registry on every call — add an
    entry and the agent says it; remove it and the claim disappears with it."""
    offered = [name for name, rec in available_skills().items() if _holds(rec.get("offered_when"))]
    return _HINT_INTRO.get(language, _HINT_INTRO["en"]) + skill_labels(language, offered) + "."


# The plugins add their own skills here; importing the runtime attaches the project's
# plugins once, so the registry is complete before the first message is understood.
import plugin_runtime  # noqa: E402,F401  must run after every definition above
