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
from foundation_runtime import ABOUT_CEPUK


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
        'they name a file or folder, also on the desktop or in downloads. action: create | read | change | move | delete (also into the trash) | list. name: the file'),
    "computer": (
        'do something on this computer: switch it off, open a program or website, volume, lock. No slots. '
        '"öffne den Browser", "выключи компьютер в 23:00"'),
    "memory": (
        'what Cepuk knows about the person and the family. action: remember (they ask to keep something in mind) | '
        'ask (they ask about something told before) | correct | forget | forget_all | forget_except. text: the whole '
        'fact as a sentence, empty for ask'),
    "weather": f'the weather now or on some day. {_PLACE}',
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
    "thinking_loop": (
        'what fills the disk, big folders or files; '
        'work for the workshop or sandbox. task'),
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
    "thinking_loop": {"task": str},
    "reflection": {"intent": ("stop", "deeper", "list"), "topic": str},
}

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
    ("wirf a.zip vom Desktop weg", [("files", {"action": "delete", "name": "Desktop/a.zip"})]),
    ("warum ist der Himmel blau?", [("conversation", {})]),
    ("schreib mir einen Brief an die Nachbarn", [("conversation", {})]),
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
        + "\n\nAnswer with JSON only. Samples:\n"
        + "\n".join(f'"{said}" {_sample(chosen)}' for said, chosen in _SAMPLES)
        + "\n\nWrite the word for action exactly as in the list and never leave it out. All other slots take the "
        "person's own words, in their language, never translated and never from the samples.\n\n")


def _sample(chosen: List[Tuple[str, Dict[str, Any]]]) -> str:
    return json.dumps({"decisions": [{"skill": name, "slots": slots} for name, slots in chosen]},
                      ensure_ascii=False, separators=(",", ":"))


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
        one_of.append(_object({"skill": _slot_form((name,)),
                               "slots": _object({slot: _slot_form(kind) for slot, kind in slots.items()})}))
    return _object({"decisions": {"type": "array", "minItems": 1, "maxItems": 4, "items": {"anyOf": one_of}}})


def understanding_message(text: str, context: str, file_came_along: bool) -> str:
    """What is said about this one message, after the rules."""
    parts = []
    if str(context or "").strip():
        parts.append(f"Said before, already answered, only to understand the new message:\n{context}")
    if file_came_along:
        parts.append("A file came with the message, its name is in square brackets. It has been read already: a "
                     "question about it is conversation.")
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

Only if the person names a file or a folder, or asks to save a text as a file, answer with a plan:
{"mode": "plan", "reply": "what will happen", "needs_approval": true, "actions": [{"tool": "write_file", "args": {"path": "ideas.txt", "content": "the whole text"}}]}
The program asks the person for a yes and does it. Tools: list_dir(path), read_file(path), write_file(path, content), delete_file(path), mkdir(path), delete_dir(path), move_file(src, dst), copy_file(src, dst). Paths are relative to your folder; delete_file also takes a file of the person, "Downloads/a.zip" or "Desktop/a.zip", and the program puts it into the trash: never move_file for that. list_dir and read_file only look and run at once.
"""

COMPUTER = (
    "The same way you control this computer, only when the person asks for it. computer_state(about) looks: the volume, "
    'or with about "programs" the installed programs. computer_action(action): open_program (program), open_website '
    '(url), open_folder (folder: home, desktop, documents, downloads, pictures, music, videos), volume (percent), mute, unmute, lock, shut_down, restart, sleep (minutes, or at a clock '
    'time), cancel. Example: {"tool": "computer_action", "args": {"action": "shut_down", "at": "23:00"}}')

LEFT_TO_THE_PROGRAM = (
    "If the person asks right now for one of your skills other than files, this computer or talking, in any words, "
    'answer {"mode": "skill", "reply": ""}: the program then does it.')


def talk_start() -> str:
    """What stands first in every conversation, the same for every message."""
    import computer_control_runtime

    return PROTOCOL + "\n\n" + (COMPUTER if computer_control_runtime.allowed()
                               else computer_control_runtime.model_rule()) + "\n\n"


def model_line() -> str:
    import infra.tool_runtime

    return f"Your model: {infra.tool_runtime.resolve_chat_model()}, on the processor of this computer, without a graphics card."


def time_line(clock: str, weekday: str) -> str:
    return f"Now it is {', '.join(part for part in (weekday, clock) if part)}. This is right; do not work it out yourself."
