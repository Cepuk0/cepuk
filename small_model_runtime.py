#!/usr/bin/env python3
"""Short instructions for a computer without a graphics card.

There the model reads some ten to twenty-five words of its instructions a second, so the full text
costs minutes before the first word of an answer. In this mode the model gets the same tasks in a
quarter of the words: one line for every skill, and the rules of an answer without the finer points
a small model does not follow anyway. The meaning is still read by the model and by nothing else.

The texts are English on purpose: English takes about half the tokens of Russian, and a small model
follows it best. What stays the same for every message stands first, so that it is read only once
(prompt_start_runtime).
"""
from __future__ import annotations

import json
import unicodedata
from typing import Any, Dict, List, Tuple

import model_profile_runtime
import program_book_runtime
import window_look_runtime
import phone_help_runtime
from foundation_runtime import ABOUT_CEPUK
from table_tool_runtime import MODEL_RULE


# What Cepuk does after an answer (keeping facts, a summary) takes a processor minutes, and a
# question asked meanwhile would wait for it: it begins only after so many seconds of silence.
SILENCE_SECONDS = 60.0

# How much of the earlier talk goes along, against the full text.
TALK_SHARE = 0.35


def active() -> bool:
    """Whether Cepuk runs on the processor alone; every other computer keeps the full texts."""
    return model_profile_runtime.active_profile().get("family") == "cpu"


_PLACE = 'place: a town named in the message, in its basic form ("in Rom" is "Rom"), else empty'

# One line for every skill of the core: what it is for, its slots, and how people say it.
SKILLS: Dict[str, str] = {
    "notes": (
        'keep notes. action: write | show | edit | append | delete | remind (told at a certain time). title: which '
        'note, only for edit, append, delete (empty: all notes). items: list of what to write. '
        '"покажи мои заметки" is show'),
    "shopping": (
        'the shopping list. action: add | remove | show | clear. items: list of goods, only for add and remove. '
        '"setz Milch auf die Liste" is add; "was steht auf der Einkaufsliste?", "напиши, что в списке покупок" and '
        '"write down what is on the list" are show'),
    "files": (
        'they name a file or folder, also on the desktop or in downloads, or want a table, an Excel file, or that Cepuk writes a program, a script or an app. action: create | read | change | move | delete (also into the trash) | list. name: the file'),
    "computer": (
        'do something on this computer: switch it off, open a program or website, volume, lock. No slots. '
        '"öffne den Browser", "выключи компьютер в 23:00"'),
    "screen": (
        'they ask about the window or program they have open right now: what stands there, what it means, what to press '
        'or write there. No slots. "что тут написано?", "wo muss ich klicken?", "what does this error mean?"'),
    "memory": (
        'what Cepuk knows about the person and the family. action: remember (they ask to keep something in mind) | '
        'ask (they ask about something told before) | correct | forget | forget_all | forget_except. text: the whole '
        'fact as a sentence, empty for ask'),
    "weather": f'the weather now or on some day: rain, snow, cold, whether to take an umbrella. {_PLACE}',
    "home_city": (
        'they say or ask in which town they live. city: its name, empty if they ask. "мы живём в Лейпциге", '
        '"wo wohne ich?"'),
    "clothing": f'what to wear for the weather. {_PLACE}. "что надеть завтра?"',
    "lab_status": 'what the lab is working on. full_list: true only if they ask for the whole list',
    "lab_mission": 'a new order for the lab, or a yes or no to its plan. text',
    "mesh_card": (
        'an experience card for other Cepuks: make one, or answer whether to send it. answer: yes | no | change | '
        'show, else empty. reason: why not'),
    "mesh_report": 'Mesh, the exchange of cards with other Cepuks. action: on | off | explain, else empty',
    "conversation": (
        'everything else: a greeting, a question about the world, news, explaining, translating, inventing or '
        'writing a text, changing it afterwards, how much disk space or memory is free. '
        'No slots. "напиши тост", "make it shorter"'),
    "install": 'how to install Cepuk itself on another computer; never about a file. No slots',
    "voice_library": 'their stored voice messages. action: status | delete_mine. who: another person, if named',
    "core_update": (
        'the version of Cepuk. action: check (they ask) | install (they tell Cepuk to update, or say yes to the '
        'offered update) | rollback | auto_on | auto_off. "gibt es eine neue Version von dir?" is check; '
        '"aktualisiere dich", "обновись" are install'),
    "reach_cepuk": (
        'to reach Cepuk or its page from a phone or tablet, or while away. action: open (they want that, ask how) | '
        'list (which devices can) | close (none shall any more) | outside (travelling, at work, by VPN). "wie öffne ich das am Handy?" is open'),
    "phone": (
        'do something now on the phone they write from: open an app or a page, change a setting, look what is there, fill in a '
        'form. task: the whole wish in their words. "mach die Schrift größer", "открой ютуб"'),
    "program_book": (
        'manuals of programs, read by Cepuk from the internet; never for opening, installing or writing a program, '
        'never for a fact about the person. action: learn (Cepuk shall read a manual or learn a program that is there) | '
        'list (which manuals it has read, how far it is) | forget | answer (how something is done in a program whose manual '
        'it has read). program: its name. address: only if named. question: the whole question'),
    "thinking_loop": (
        'what fills the disk, big folders or files; '
        'work they want done in the sandbox by that word; never to write a script or a program. task'),
    "reflection": 'what Cepuk thinks about by itself. intent: stop | deeper | list. topic',
}

# The slots of these skills as the model has to fill them in: words to choose one from (a tuple),
# a list, yes or no, or free text. Told only in words, the small model chose the right skill and
# left out the action in every second message: nothing was kept, and the answer said it was.
SLOTS: Dict[str, Dict[str, Any]] = {
    "notes": {"action": ("write", "show", "edit", "append", "delete", "remind"), "title": str, "items": list},
    "shopping": {"action": ("add", "remove", "show", "clear"), "items": list},
    "files": {"action": ("create", "read", "change", "move", "delete", "list"), "name": str},
    "memory": {"action": ("remember", "ask", "correct", "forget", "forget_all", "forget_except"), "text": str},
    "weather": {"place": str},
    "home_city": {"city": str},
    "clothing": {"place": str},
    "lab_status": {"full_list": bool},
    "lab_mission": {"text": str},
    "mesh_card": {"answer": ("yes", "no", "change", "show", ""), "reason": str},
    "mesh_report": {"action": ("on", "off", "explain", "")},
    "voice_library": {"action": ("status", "delete_mine"), "who": str},
    "core_update": {"action": ("check", "install", "rollback", "auto_on", "auto_off")},
    "reach_cepuk": {"action": ("open", "list", "close", "outside")},
    "phone": {"task": str},
    "program_book": {"action": ("answer", "learn", "list", "forget"), "program": str, "address": str, "question": str},
    "thinking_loop": {"task": str},
    "reflection": {"intent": ("stop", "deeper", "list"), "topic": str},
}

# What a skill may do when the person only asks. The small model took «can I return books on Monday?»
# for something to remember and kept it: a question never writes, adds or deletes anything.
_LOOKS_ONLY: Dict[str, tuple] = {
    "notes": ("show",), "shopping": ("show",), "files": ("read", "list"), "memory": ("ask",), "mesh_card": ("show", ""),
    "mesh_report": ("explain", ""), "voice_library": ("status",), "core_update": ("check",), "reflection": ("list",),
    "program_book": ("answer", "list"), "reach_cepuk": ("open", "list", "outside"),
}
_KEPT = ("notes", "shopping", "files", "memory")  # what they look into was written or told here
_DEEDS = ("computer", "lab_mission", "phone")  # these have no words for looking only
_WANTS = ("to know what was kept here", "to know something else", "a deed")

# Whole answers to learn from; a small model follows a sample better than a rule.
_SAMPLES = (
    ("merk dir: montags ist Chor", [("memory", {"action": "remember", "text": "montags ist Chor"})]),
    ("wann kommt Oma?", [("memory", {"action": "ask", "text": ""})]),
    ("notiere: Zahnarzt anrufen", [("notes", {"action": "write", "title": "", "items": ["Zahnarzt anrufen"]})]),
    ("что в списке покупок? и добавь туда сыр и рис", [
        ("shopping", {"action": "show", "items": []}), ("shopping", {"action": "add", "items": ["сыр", "рис"]})]),
    ("put rice on the list, and what should I wear?", [
        ("shopping", {"action": "add", "items": ["rice"]}), ("clothing", {"place": ""})]),
    ("wie wird das Wetter in Rom?", [("weather", {"place": "Rom"})]),
    ("что забило диск?", [("thinking_loop", {"task": "что забило диск?"})]),
    ("mach eine Tabelle: Tee 3, Brot 2, unten die Summe", [("files", {"action": "create", "name": ""})]),
    ("wirf a.zip vom Desktop weg", [("files", {"action": "delete", "name": "Desktop/a.zip"})]),
    ("warum ist der Himmel blau?", [("conversation", {})]),
    ("how long do I boil potatoes?", [("conversation", {})]),
    ("schreib mir einen Brief an die Nachbarn", [("conversation", {})]),
    ("starte Excel", [("computer", {})]),
    ("ein Programm, das Euro in Dollar umrechnet", [("conversation", {})]),
    ("изучи программу GIMP", [("program_book", {"action": "learn", "program": "GIMP", "address": "", "question": ""})]),
)

# Only while a window is open: told in words alone, «translate this» stayed a talk about nothing.
_SAMPLES_AT_A_WINDOW = (
    ("translate this", [("screen", {})]),
    ("was soll ich da eintragen?", [("screen", {})]),
    ("super, danke", [("conversation", {})]),
    ("wie hoch ist der Eiffelturm?", [("conversation", {})]),
)

# Only for a message from the app of a phone.
_SAMPLES_ON_A_PHONE = (
    ("öffne YouTube", [("phone", {"task": "öffne YouTube"})]),
    ("включи тёмную тему", [("phone", {"task": "включи тёмную тему"})]),
    ("text Tom that I am late", [("phone", {"task": "text Tom that I am late"})]),
    ("wie geht es dir?", [("conversation", {})]),
)

# Only when the manual of a program was read; the program in the last one is one of those.
_SAMPLES_WITH_BOOKS = (
    ("what manuals do you know by now?", {"action": "list", "program": "", "address": "", "question": ""}),
    ("ты уже дочитал?", {"action": "list", "program": "", "address": "", "question": ""}),
)


def files_to_delete(decisions: List[Dict[str, Any]], message: str) -> List[Dict[str, Any]]:
    """The plan for «throw a.zip away», when the message is nothing but that and names every file.

    The small model understands such a message, but asked for the plan as well it makes one up or
    says that the folder is empty. The name is all the program needs to look and to ask."""
    if not active() or not decisions:
        return []
    said, names = unicodedata.normalize("NFC", message).casefold(), []
    for decision in decisions:
        slots = decision.get("slots") if isinstance(decision.get("slots"), dict) else {}
        path = str(slots.get("name") or "").strip().replace("\\", "/")
        name = unicodedata.normalize("NFC", path.rsplit("/", 1)[-1]).casefold()
        if (decision.get("skill") != "files" or slots.get("action") != "delete" or decision.get("need_clarify")
                or "." not in name.strip(".") or name not in said):
            return []
        names.append(path)
    return [{"name": "delete_file", "args": {"path": path, "mount": "files"}} for path in dict.fromkeys(names)]


_PLUGIN_CHARS = 160


def _skill_line(name: str, rec: Dict[str, Any]) -> str:
    """The line of a skill; one that a plugin added is described by its own first words."""
    line = SKILLS.get(name)
    if line is None:
        about = " ".join(str(rec.get("description") or name).split())
        if len(about) > _PLUGIN_CHARS:
            about = about[:_PLUGIN_CHARS].rsplit(" ", 1)[0] + "…"
        line = "; ".join(part for part in (
            about, "slots: " + ", ".join(rec.get("slots") or []) if rec.get("slots") else "",
            " | ".join(f'"{example}"' for example in (rec.get("examples") or [])[:2])) if part)
    return f"- {name}: {line}."


def understanding_rules(skills: Dict[str, Dict[str, Any]]) -> str:
    """The short text about choosing a skill; the same for every message."""
    return (
        "A person writes to Cepuk, the assistant of their home. Choose from this list what they want now. Several "
        "wishes in one message are several decisions.\n\n"
        + "\n".join(_skill_line(name, rec) for name, rec in skills.items())
        + "\n\nFor every wish say first what they want: \"to know what was kept here\" when they ask what stands in their "
        "notes, list or files or what they told before, \"to know something else\" for every other question, \"a deed\" when "
        "you are to do, write or remember something, also when they ask for it politely "
        "(\"kannst du Milch auf die Liste setzen?\")."
        + "\n\nAnswer with JSON only. Samples:\n"
        + "\n".join(f'"{said}" {_sample(chosen)}' for said, chosen in _SAMPLES)
        + "\n\nWrite the word for action exactly as in the list and never leave it out. All other slots take the "
        "person's own words, in their language, never translated and never from the samples.\n\n")


def _wants(name: str, slots: Dict[str, Any]) -> str:
    """What a person wants who is served by this skill in this way."""
    looks = _LOOKS_ONLY.get(name)
    if (slots.get("action", slots.get("intent")) not in looks) if looks else name in _DEEDS:
        return _WANTS[2]
    return _WANTS[0 if name in _KEPT else 1]


def _sample(chosen: List[Tuple[str, Dict[str, Any]]]) -> str:
    return json.dumps({"decisions": [{"wants": _wants(name, slots), "skill": name, "slots": slots}
                                     for name, slots in chosen]}, ensure_ascii=False, separators=(",", ":"))


def _slot_form(kind: Any) -> Dict[str, Any]:
    if isinstance(kind, tuple):
        return {"type": "string", "enum": list(kind)}
    if kind is list:
        return {"type": "array", "items": {"type": "string"}}
    return {"type": "boolean" if kind is bool else "string"}


def _object(fields: Dict[str, Any]) -> Dict[str, Any]:
    return {"type": "object", "properties": fields, "required": list(fields)}


def answer_form(skills: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """The form (JSON schema) Ollama holds the choice of a skill to. The model still chooses alone;
    it only cannot leave out a slot or write a word for the action that nobody knows."""
    one_of = []
    for name, rec in skills.items():
        slots = SLOTS.get(name, {}) if name in SKILLS else dict.fromkeys(rec.get("slots") or [], str)
        for wants in (_WANTS[0 if name in _KEPT else 1], _WANTS[2]):
            allowed = dict(slots)
            if wants != _WANTS[2] and name in _LOOKS_ONLY:
                key = "action" if "action" in slots else "answer" if "answer" in slots else "intent"
                allowed[key] = _LOOKS_ONLY[name]
            one_of.append(_object({"wants": _slot_form((wants,)), "skill": _slot_form((name,)),
                                   "slots": _object({slot: _slot_form(kind) for slot, kind in allowed.items()})}))
    return _object({"decisions": {"type": "array", "minItems": 1, "maxItems": 4, "items": {"anyOf": one_of}}})


# Measured on 29.12.2026: a lost phone or somebody's number went to the skill as well. Asked once more, right after its
# answer, the model tells them apart; that comes only with this rare skill, and what it has read before stays read.
_ABOUT_A_PHONE = {
    "open": 'they want to use you, Cepuk, or this page on a phone or tablet, or add a new one, and say nothing of being away',
    "close": 'phones shall not reach you any more, "no more phones", "wieder zumachen"',
    "outside": 'they are away and want to reach you, Cepuk: "unterwegs", "не из дома", travelling, at work, by VPN',
    "list": "which phones or tablets can reach you now",
    "device": "a phone or tablet itself: it is lost, broken, empty, or how something else is done on it",
    "person": "whose phone it is, or somebody's number"}


def about_a_phone_form() -> Dict[str, Any]:
    return _object({"about": _slot_form(tuple(_ABOUT_A_PHONE))})


def about_a_phone(prompt: str, message: str) -> List[Dict[str, str]]:
    """The one question more, before an answer about the way in for phones."""
    kinds = "; ".join(f"{name} = {what}" for name, what in _ABOUT_A_PHONE.items())
    return [{"role": "user", "content": prompt}, {"role": "assistant", "content": '{"decisions": [{"skill": "reach_cepuk"}]}'},
            {"role": "user", "content": f"Look again at the message: {message}\nWhat is it about? {kinds}. Answer with JSON: {{\"about\": \"...\"}}"}]


def understanding_message(text: str, context: str, file_came_along: bool) -> str:
    """What is said about this one message, after the rules."""
    parts = []
    if str(context or "").strip():
        parts.append(f"Said before, already answered, only to understand the new message:\n{context}")
    if file_came_along:
        parts.append("A file came with the message, its name is in square brackets. It has been read already: a "
                     "question about it is conversation.")
    if window_look_runtime.lent():
        parts.append(f"The person writes this over a window they have open, its name is «{window_look_runtime.title()}». "
                     "What they ask about it or want done with what stands in it, translating too, is screen. Thanks, a "
                     "greeting and all that has nothing to do with it are not. Samples:\n"
                     + "\n".join(f'"{said}" {_sample(chosen)}' for said, chosen in _SAMPLES_AT_A_WINDOW))
    if phone_help_runtime.lent():
        parts.append("The person writes this in the Cepuk app on their phone. What they want opened, switched, looked at or filled in there, and a message or a call to somebody, "
                     "is phone, not computer. A question, a greeting, the shopping list, notes and the weather are as always. Samples:\n"
                     + "\n".join(f'"{said}" {_sample(chosen)}' for said, chosen in _SAMPLES_ON_A_PHONE))
        if phone_help_runtime.computer_open():
            parts.append(f"On that phone the screen of their computer «{phone_help_runtime.computer_open()}» is open now. What they want opened, done, written or looked at on that computer is phone too.")
    books = program_book_runtime.names()
    if books:
        parts.append(f"The manuals Cepuk has read: {', '.join(books)}. How something is done in one of these programs is "
                     "program_book, action answer. The same about any other program is conversation. Samples:\n"
                     + "\n".join(f'"{said}" {_sample([("program_book", slots)])}' for said, slots in (
                         *_SAMPLES_WITH_BOOKS,
                         (f"how do I print in {books[0]}?", {"action": "answer", "program": books[0], "address": "",
                                                            "question": f"how do I print in {books[0]}?"}))))
    parts.append(f"The message: {text}")
    return "\n\n".join(parts)


# How to answer; the place of the protocol, the policy and the honesty rules of the full text.
PROTOCOL = ABOUT_CEPUK.strip() + """

Answer with one JSON object and nothing else:
{"mode": "chat", "reply": "what you say to the person"}

Rules:
- Be short, friendly and useful: one to three sentences, more only if the person asks for a longer text.
- If the person wants a letter, a greeting, a poem or another text, write the whole text in the reply.
- Say only what you know or what stands below. If you do not know something, say so. Never invent facts about the family, the weather or a list, and never say that you read, saved, changed or deleted something.
- What stands below as Owner Profile, Memory Topics, Recent Hours or Deep Recall is your real memory of this person: answer from it, and say where you know it from ("you told me on November 3").
- Never show names of tools, commands or error texts.
- Notes, the shopping list, the weather and what is remembered are kept by the program, not by you.

Only if the person names a file or folder, asks to save a text, or wants a table, Excel, a program or an app, answer with a plan:
{"mode": "plan", "reply": "what will happen", "needs_approval": true, "actions": [{"tool": "write_file", "args": {"path": "ideas.txt", "content": "the whole text"}}]}
A table or an Excel file, for example "mach eine Tabelle: Tee 3, Brot 2, unten die Summe":
{"mode": "plan", "reply": "", "needs_approval": true, "actions": [{"tool": "make_table", "args": {"path": "Einkauf.xlsx", "rows": [["Was", "Euro"], ["Tee", 3], ["Brot", 2], ["Summe", "=SUM(B2:B3)"]]}}]}
The program asks the person for a yes and does it. Tools: list_dir(path), read_file(path), write_file(path, content), delete_file(path), mkdir(path), delete_dir(path), move_file(src, dst), copy_file(src, dst). Paths are relative to your folder; delete_file also takes a file of the person, "Downloads/a.zip" or "Desktop/a.zip", and the program puts it into the trash: never move_file for that. list_dir and read_file only look and run at once.
""" + MODEL_RULE + """
"""

COMPUTER = (
    "The same way you control this computer, only when the person asks for it. computer_state(about) looks: the volume, "
    'or with about "programs" the installed programs. computer_action(action): open_program (program), open_website '
    '(url), open_folder (folder: home, desktop, documents, downloads, pictures, music, videos), volume (percent), mute, unmute, lock, shut_down, restart, sleep (minutes, or at a clock '
    'time), cancel. Example: {"tool": "computer_action", "args": {"action": "shut_down", "at": "23:00"}}')

LEFT_TO_THE_PROGRAM = (
    "If the person asks right now for one of your skills other than files, this computer or talking, in any words, "
    'answer {"mode": "skill", "reply": ""}: the program then does it.')


def _workshop() -> str:
    import workshop_tool_runtime

    rule = workshop_tool_runtime.model_rule()
    return ("A plan for the workshop:\n"
            '{"mode": "plan", "reply": "", "needs_approval": true, "actions": [{"tool": "workshop", "args": {"task": "the whole wish", "files": ["a.csv"], "makes": ["b.xlsx"]}}]}\n'
            f"{rule}\n\n") if rule else ""


def talk_start() -> str:
    """What stands first in every conversation, the same for every message."""
    import computer_control_runtime

    return PROTOCOL + "\n\n" + (COMPUTER if computer_control_runtime.allowed()
                               else computer_control_runtime.model_rule()) + "\n\n" + _workshop() + window_look_runtime.model_rule() + "\n\n"


def model_line() -> str:
    import infra.tool_runtime

    return f"Your model: {infra.tool_runtime.resolve_chat_model()}, on the processor of this computer, without a graphics card."


def time_line(clock: str, weekday: str) -> str:
    return f"Now it is {', '.join(part for part in (weekday, clock) if part)}. This is right; do not work it out yourself."
