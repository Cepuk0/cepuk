#!/usr/bin/env python3
"""The road of one chat message: what was meant, which part of Cepuk answers, and what the person
gets back.
"""

import contextlib
import io
import logging
import time
from typing import NamedTuple, Optional

from fastapi import APIRouter

from api_models import ChatAutoRequest, ChatAutoResponse
import speed_journal_runtime
from chat_conversation_router_runtime import route_message, is_meta_question, meta_reasoning
from shopping_list_runtime import detect_language
from chat_multi_request_runtime import asks_the_time, execute_multi_request
from chat_phase_runtime import run_chat_phase_chain
from chat_response_runtime import chat_response
from chat_route_runtime import parse_chat_command_context, prepare_chat_request_context
import consent_runtime
import plugin_runtime
import program_book_chat_runtime
import program_book_runtime
import semantic_writeback_runtime
from foundation_runtime import now_time_context
from main_time_runtime import (
    defer_session_summary_update,
    handle_natural_time_question,
)
import computer_control_runtime
import context_runtime
import memory_request_runtime
import mission_runtime
import notes_runtime
import shopping_list_runtime
import small_model_runtime
import mesh_chat_runtime
import window_look_runtime
import phone_help_runtime
from weather_runtime import handle_natural_weather_question
from memory_runtime import add_episode, summary_update_needed, update_session_summary_if_needed
from plan_answer_runtime import answer_plan

log = logging.getLogger(__name__)

router = APIRouter()


# The skills this chunk hands to the model's understanding of the message. The other
# skills keep their own deterministic gate here until their own chunk moves them.
UNDERSTANDING_SKILLS = ("notes", "shopping", "lab_status", "mesh_card", "mesh_report", "install",
                        "files", "computer", "memory", "voice_library", "core_update", "home_city", "weather",
                        "clothing", "thinking_loop", "reflection", "screen", "program_book", "reach_cepuk", "phone")
UNDERSTAND_CONTEXT_TURNS = 6
UNDERSTAND_CONTEXT_CHARS = 400
# Only a model CRASH blacks understanding out, and only for a short pause: a model that is
# slow but working (5-45 s on the owner's box) is asked about every message and never
# blacklisted, so a slow/empty answer cannot make the next «Что у нас по Mesh?» miss it.
UNDERSTAND_UNAVAILABLE_SECONDS = 30.0
# A single model exception gets exactly one retry in the same request after this short pause.
UNDERSTAND_RETRY_PAUSE_SECONDS = 1.0
_UNDERSTAND_UNTIL: list = [0.0]


class PartlyDone(NamedTuple):
    """The rest of the message is for the model, and no word gate below may read it any more.
    `said`: what the program answered to the part it did itself. `work`: what is to be done with
    "files", the "computer" or both ("files and computer"); words alone are no answer to that."""
    said: str = ""
    work: str = ""


FOR_THE_MODEL = PartlyDone()

# The registry words of the skills that are understood by the model and of the skills the plugins
# gave, as short prefixes. A message that names none of them (a joke request, «почини файл», a
# complaint about an answer) has nothing for these skills to understand, so it must not cost a
# second model call: the route already ends at the model once for it. The prefixes come from the
# registry examples themselves, so the registry and this guard cannot drift apart.
def _understanding_skills() -> tuple:
    """Names understood here: this chunk's skills plus whatever a plugin contributed.

    A private plugin adds a skill through ``plugin_runtime`` and its entry lands in the
    registry; the core must run it without naming the plugin, so the set of skills the model
    may choose and the set this route dispatches are taken from the registry itself.
    """
    import skills_registry_runtime

    absent = {name for name, lent in (("screen", window_look_runtime.lent()), ("phone", phone_help_runtime.lent())) if not lent}
    names = [name for name in UNDERSTANDING_SKILLS if name not in absent]
    for name in sorted(plugin_runtime.plugin_skills()):
        if name not in names and name in skills_registry_runtime.SKILLS:
            names.append(name)
    return tuple(names)


def _own_skills() -> str:
    """What the model may leave to the program with mode "skill", in words. Files and the computer
    are its own work and thinking is a part of any talk, so none of them is named here."""
    import skills_registry_runtime

    names = set(_understanding_skills()) - {"files", "computer", "thinking_loop", "reflection", "install"}
    return skills_registry_runtime.skill_labels("en", names)


def _moved_skill_prefixes() -> frozenset:
    skills = _understanding_skills()
    cached = getattr(_moved_skill_prefixes, "_cache", None)
    if cached is not None and cached[0] == skills:
        return cached[1]
    import re

    import skills_registry_runtime

    words = set()
    for skill in skills:
        for phrase in (skills_registry_runtime.SKILLS.get(skill) or {}).get("examples") or []:
            words.update(w for w in re.findall(r"[^\W\d_]{5,}", str(phrase).lower()) if w[:5])
    cached = (skills, frozenset(w[:5] for w in words))
    _moved_skill_prefixes._cache = cached
    return cached[1]


def _mentions_a_moved_skill(text) -> bool:
    import re

    import context_runtime
    import skills_registry_runtime

    stripped = context_runtime.ATTACHMENT_MARKER_RE.sub(" ", str(text or "")).strip()
    if not stripped:
        return False
    if {w[:5] for w in re.findall(r"[^\W\d_]{5,}", stripped.lower())} & _moved_skill_prefixes():
        return True
    # A short name of a skill — «Mesh» is four letters — can never reach the prefixes
    # above, and «Что у нас по Mesh?» stayed with the rules that only retell it. The
    # whole words of each skill's own label and examples answer this from the registry,
    # limited to the skills this route can actually run.
    return skills_registry_runtime.names_a_skill(stripped, _understanding_skills())


# Roots of words that mean "let the agent work it out itself": the workshop, the sandbox,
# "разберись", "посчитай". A task with any of them is the thinking loop's to read, even when
# the command parser reads «добавь … файл» as a memory request. Like the moved-skill guard,
# this only decides whether the model gets a chance; it never chooses the skill or the answer.
_THINKING_TASK_ROOTS = ("разбе", "песоч", "мастер", "посчи", "сравн", "арифм")


def _mentions_a_thinking_task(text) -> bool:
    lowered = str(text or "").lower()
    return any(root in lowered for root in _THINKING_TASK_ROOTS)


def _understanding_context(project, session_id, user_id, cpath) -> str:
    """The last turns of this conversation, the few words the model needs to read
    «и ещё это» — never the whole history and never a second recall.

    Only what was said, one turn per line: anything glued to the last answer is read by a
    small model as a part of it. How much Cepuk may do on its own does not change what the
    person means; the trust policy decides about that afterwards."""
    try:
        import memory_runtime

        text = memory_runtime.build_summary_update_text(
            project, session_id, user_id, cpath, last_n=UNDERSTAND_CONTEXT_TURNS)
    except Exception:
        text = ""
    turns = [" ".join(line.split()) for line in str(text or "").splitlines()]
    return "\n".join(line for line in turns if line)[-UNDERSTAND_CONTEXT_CHARS:].strip()


def _town_is_unknown(project) -> bool:
    import weather_runtime

    try:
        return weather_runtime.home_place(project)["lat"] is None
    except Exception:  # noqa: BLE001  an unreadable place is no reason to ask the model more
        return False


def _last_answer(project, session_id) -> str:
    """The last thing Cepuk said in this chat; empty when there is none or it cannot be read."""
    from infra.db import db_conn

    try:
        conn = db_conn(project)
        try:
            row = conn.execute("SELECT content FROM episodes WHERE session_id=? AND role='assistant' "
                               "ORDER BY ts DESC, id DESC LIMIT 1", (session_id or "",)).fetchone()
        finally:
            conn.close()
    except Exception:  # noqa: BLE001  without the last answer the message goes its usual way
        return ""
    return str(row["content"] or "") if row else ""


def _town_is_awaited(project, session_id) -> bool:
    """True when the last thing Cepuk said in this chat was the question for the town."""
    import weather_runtime

    return _town_is_unknown(project) and weather_runtime.is_city_ask(_last_answer(project, session_id))


def _update_is_offered(project, session_id) -> bool:
    """True when the last thing Cepuk said in this chat was that he can update himself."""
    import update_runtime

    return update_runtime.is_offer(_last_answer(project, session_id))


def _offered_update_answer(message, project, user_id, session_id, cpath, language) -> Optional[str]:
    """A plain yes or no to the offered update, done at once; None for everything else.

    The command parser reads the same «да» as a yes to a plan of actions. No plan waits, so the
    model would answer «I am updating now» and nothing would happen."""
    import update_runtime

    said = consent_runtime.classify_consent(message)
    if said == "other" or not _update_is_offered(project, session_id):
        return None
    if said == "no":
        return update_runtime.text("not_now", language, current=update_runtime.core_version())
    return update_runtime.handle_core_update({"action": "install"}, message, project, user_id,
                                             session_id, cpath, language)


def _offered_manual_answer(message, project, user_id, session_id, cpath, language) -> Optional[str]:
    """A plain yes or no to the offer to read the manual of a program; None for everything else."""
    said = consent_runtime.classify_consent(message)
    program = program_book_chat_runtime.offered_in(_last_answer(project, session_id)) if said != "other" else ""
    return program_book_chat_runtime.answer_offer(said == "yes", program, project, user_id, language) if program else None


def _offered_phone_answer(message, project, user_id, session_id, cpath, language) -> Optional[str]:
    """A plain yes or no to the question whether phones may come in; None for everything else."""
    import phone_page_runtime

    return phone_page_runtime.answer_offer(message, _last_answer(project, session_id), language)


def _rules_own_the_message(text, language, project, user_id, session_id, cpath, command_ctx) -> bool:
    """True when the deterministic layer already settles this message.

    Not a wall of keywords for the moved skills: each skill is named through its OWN
    readiness check, and only what those rules answer surely and fast stays there. A
    wording the rules cannot settle — «занаешь, мне надо чтобы не забыть: сдать ящики» —
    is the model's to understand. Guards that answer the message further down the same
    route (an empty voice transcript, a request about the past, a weather follow-up read
    from the last answer, a complaint about an answer) keep it here too: the understanding
    step must not add a model call the route did not make before. If a readiness check
    itself breaks, the message stays with the old path: the understanding step must never
    make an answer worse.
    """
    import skills_registry_runtime

    t = str(text or "").strip()
    if not t or t.startswith("/"):
        return True
    # Cepuk has just asked whether to forget something: a plain yes or no answers that. Anything
    # else («нет, только про машину») is for the model to read again.
    if memory_request_runtime.waiting_question(project, session_id, user_id, cpath):
        return consent_runtime.classify_consent(t) != "other"
    # A bare «да/нет» about a card that waits in proposed/ is the owner's answer about the
    # CARD. The command parser reads the very same word as a plan-approval command («да» ->
    # cmd=exec, «нет» -> cmd=cancel), so this gate must come before the command guard below
    # — otherwise the mission path answers «No pending plan to execute» and the card waits
    # forever. Only the model decides what the word meant: it routes the message to the
    # mesh_card executor.
    if mesh_chat_runtime.waiting_for_answer(project) and len(t.split()) <= 6:
        return False
    # Cepuk has just asked for the town of the home: a bare «Лейпциг» is the answer to it.
    if _town_is_awaited(project, session_id):
        return False
    # Cepuk has just offered to update himself: «ja, mach das» is about that.
    if len(t.split()) <= 6 and _update_is_offered(project, session_id):
        return False
    # Or to read the manual of a program: «ja, lies mal» is about that.
    if len(t.split()) <= 6 and program_book_chat_runtime.offered_in(_last_answer(project, session_id)):
        return False
    # A thinking-loop task reaches the model even when the command parser reads «добавь …
    # файл» or «запомни приём … в песочнице» as a memory request: the loop must get its
    # chance before the notes gate rewrites the task into a word salad of the gate.
    if _mentions_a_thinking_task(t):
        return False
    # «Запиши в файл …» and «запомни …» read like a note; which of them it is, is for the
    # model to say.
    if skills_registry_runtime.names_a_skill(t, ("files", "memory")):
        return False
    # From the app of a phone most messages are wishes for that phone: asked first, the answering model takes ten
    # times as long to leave them to the program.
    if phone_help_runtime.lent() and consent_runtime.classify_consent(t) == "other":
        from chat_phase_runtime import only_greets
        return only_greets(t)
    if (command_ctx or {}).get("cmd"):
        return True
    try:
        if (notes_runtime._pending_rows(project, user_id, session_id)
                or shopping_list_runtime._pending_clear_row(project, user_id, session_id)):
            # «Wetter in Leipzig?» goes on to something else and leaves that question unanswered.
            import weather_runtime

            return not weather_runtime.is_weather_request(t) or weather_runtime.is_plain_question(t)
    except Exception:
        return True
    try:
        import weather_runtime

        # Notes are no longer decided by the gate before understanding: the gate knows the
        # note word but rewrites the person's clause into a word salad («ящики пустые под
        # воды»). Only what its clause splitter demonstrably separates stays there — a
        # message whose notes it really splits apart, each of its own words; any other
        # note wording is the model's to read and formulate, the gate stays its fallback.
        if len(notes_runtime.note_requests(t)) >= 2:
            return True
        current = [e["item"] for e in shopping_list_runtime.list_items(project)]
        # confidence alone is not enough: the rules call «что разрабатываешь?» confident
        # but decide nothing there, and such a message belongs to the model, not to the list
        if shopping_list_runtime.rules_confident(t, language, current_items=current):
            intent = shopping_list_runtime.resolve_shopping_intent(
                t, language, llm_call=lambda *a, **kw: None, current_items=current)
            action = intent.get("action")
            # An «add» the rules couldn't fill with a single good is not the list's to
            # answer: «запиши, пожалуйста: …» is a note, «добавь» alone is the model's to
            # read — both belong to understanding. A filled add, or a clear/show/remove, stays here.
            if intent.get("items") or action not in (None, "", "none", "add"):
                return True
        if asks_the_time(t, language):
            return True
        if weather_runtime.is_weather_request(t):
            # «Wetter in Madrid?» is not about the home: an unknown word is the model's to read
            return weather_runtime.is_plain_question(t)
        # The plugin gate owns its commands before any model call — «отправь робота в кухню»
        # must never wait for understanding. A word like «отправь» alone is not the robot's:
        # that is what is_trip_phrase now demands, a trip about the robot's own domain.
        if plugin_runtime.knows_message(t, language):
            return True
        # The words of a dictated card come from the mesh_card examples in the registry:
        # these rules would read «память не пишет файл с точкой в имени» as a lab job and
        # answer a bare «да» with «No pending plan to execute», so a message the plugins
        # did not claim and that carries card words goes to understanding instead.
        if mesh_chat_runtime.mentions_card(t):
            return False
        if mission_runtime.lab_is_connected() and mission_runtime.mission_intent_gate(t):
            return True
        if weather_runtime.is_weather_followup(t, project, session_id, user_id, cpath, now_ts=_now_followup_ts()):
            return weather_runtime.is_plain_question(t)
        if weather_runtime.is_answer_complaint(t):
            return True
        # «А в Мадриде?» right after the weather names neither the weather nor a day
        if t.endswith("?") and len(t.split()) <= 5 and weather_runtime.weather_was_just_told(
                project, session_id, user_id, cpath, now_ts=_now_followup_ts()):
            return False
        # «Und jetzt?» may be about the window it came with; no word of it can tell.
        if window_look_runtime.lent():
            return False
        # A program whose manual was read is meant by its name alone.
        if program_book_runtime.named_in(t):
            return False
        # A message that names none of the moved skills has nothing for them to
        # understand: the route ends at the model once for it, exactly as before.
        if not _mentions_a_moved_skill(t) and not plugin_runtime.may_mean_a_plugin(t):
            # Until the home has its town, the home page asks for it in no particular chat: a
            # short statement may be the answer, in words no example foresaw. A greeting and
            # a question are not, and a first «привет» must not wait for a second model call.
            return not (_town_is_unknown(project) and 3 <= len(t.split()) <= 8 and "?" not in t)
    except Exception:
        return True
    return False


# The action word the model names in the notes slot, mapped to what to actually do. The model
# answers in the language it was asked, so synonyms are matched by root, and delete is checked
# before the rest so «вычисти/очисти» never falls through to the writer.
_NOTES_ACTION_ROOTS = (
    ("delete", ("удал", "удаля", "очист", "вычист", "чист", "стира", "стер", "убер", "убрат",
                "delete", "remove", "clear", "erase", "loesch")),
    ("append", ("дополн", "допис", "append", "ergänz", "ergaenz")),
    ("edit", ("измен", "измени", "edit", "прав", "исправ", "перепиш", "change")),
    ("show", ("показ", "покаж", "покажи", "show", "list", "список", "zeige", "найт", "найди")),
    ("write", ("запис", "напиш", "add", "write", "добав", "созда", "schreib")),
    ("remind", ("напомн", "напомин", "remind", "erinner")),
)


def _notes_action(raw) -> str:
    a = str(raw or "").strip().lower()
    if not a:
        return ""
    for name, roots in _NOTES_ACTION_ROOTS:
        if any(root in a for root in roots):
            return name
    return a


_NOTE_REPLIES = {
    "edit": {"ru": "Что именно изменить в заметке{named}? Скажите новый текст.",
             "de": "Was genau soll in der Notiz{named} anders sein? Bitte den neuen Text sagen.",
             "en": "What exactly should change in the note{named}? Please tell me the new text."},
    "which": {"ru": "Удалить или изменить заметку{named}?",
              "de": "Die Notiz{named} löschen oder ändern?",
              "en": "Delete the note{named} or change it?"},
    "saved": {"ru": "Записал: {done}", "de": "Notiert: {done}", "en": "Noted: {done}"},
    "no_alarm": {"ru": "Записал в заметки: {done}. Но сам дать знать в нужное время я пока не умею — "
                       "для этого лучше поставить напоминание в телефоне.",
                 "de": "Als Notiz gespeichert: {done}. Von selbst melden kann ich mich zur richtigen Zeit "
                       "aber noch nicht — dafür bitte eine Erinnerung im Handy stellen.",
                 "en": "Saved as a note: {done}. But I cannot speak up by myself at the right time yet — "
                       "please set a reminder on your phone for that."},
}


def _note_reply(key, language, **values) -> str:
    return _NOTE_REPLIES[key].get(language, _NOTE_REPLIES[key]["en"]).format(**values)


def _understood_notes(slots, decision_text, project, user_id, session_id, cpath,
                      language="ru", others=()) -> dict:
    """Do what the person actually asked of their notes: write, show, change, or delete — the
    delete is a pending card, never a silent write, and an unclear request asks instead of guessing.
    `others`: the goods the same message put on the list, which are no part of the note."""
    slots = slots if isinstance(slots, dict) else {}
    action = _notes_action(slots.get("action"))
    title = str(slots.get("title") or "").strip()
    items = [str(i).strip() for i in (slots.get("items") or []) if str(i).strip()]
    lang = language or "ru"

    if action == "delete":
        got = notes_runtime.request_delete(project, user_id, session_id, cpath, decision_text,
                                           title or " ".join(items), language=lang)
        return {"reply": got["reply"], "pending": bool(got.get("pending")),
                "action_set_id": got.get("action_set_id")}

    if action == "show":
        named_note = bool(title) and notes_runtime.get_note(project, title) is not None
        if not (named_note or notes_runtime.names_notes(decision_text, lang)):
            # «What is my cat called?» is no question about the notes when no note answers it
            return {"reply": "", "pending": False, "action_set_id": None, "for_the_model": True}
        out = notes_runtime._show_reply(project, lang, title if named_note else "")
        return {"reply": str(out.get("reply") or ""), "pending": False, "action_set_id": None}

    if action in ("edit", "append") and title and items:
        return {"reply": notes_runtime.change_note(project, title, "; ".join(items), lang,
                                                   add=action == "append"),
                "pending": False, "action_set_id": None}

    if action in ("edit", "append"):
        named = f" «{title}»" if title else ""
        return {"reply": _note_reply("edit", lang, named=named),
                "pending": False, "action_set_id": None}

    if action not in ("write", "remind"):
        # The model named notes but could not name the action; if the person's own words ask to
        # delete or change, ask which — do not write those words down as a new note.
        tokens = set(notes_runtime._tokens(decision_text))
        if tokens & notes_runtime.DELETE_NOTE_WORDS or tokens & notes_runtime.EDIT_NOTE_WORDS:
            named = f" «{title}»" if title else ""
            return {"reply": _note_reply("which", lang, named=named),
                    "pending": False, "action_set_id": None}

    # Store what the model heard, in the words of the person: one note per item.
    if not items and title:
        items = [title]
    elif len(items) == 1 and (set(notes_runtime.note_words(title)) - notes_runtime.NOTE_GATE_WORDS
                              - set(notes_runtime.note_words(items[0]))):
        # «завтра в 9» and «позвонить врачу» heard apart are still one note
        items = [f"{title}: {items[0]}"]
    if len(items) == 1 and small_model_runtime.active() and (
            action == "remind" or not notes_runtime.said_so(items[0], decision_text)):
        # a small model made «an den Arzt» into «Ernennung zum Arzt», and of «tomorrow at 8 to the doctor»
        # it kept the doctor alone: then the person's own words are the note
        items = [notes_runtime.without_the_rest(decision_text, list(others))]
    stored = [notes_runtime.add_note(project, user_id, item, decision_text) for item in items]
    if not stored:
        return {"reply": "", "pending": False, "action_set_id": None}
    done = "; ".join(str(n.get("title") or "") for n in stored)
    return {"reply": _note_reply("no_alarm" if action == "remind" else "saved", lang, done=done),
            "pending": False, "action_set_id": None}


def _understood_shopping(slots, decision_text, project, user_id, session_id, cpath,
                         language="ru") -> str:
    """The existing list code stays the writer; the model only names the goods it heard."""
    raw_action = str(slots.get("action") or "").strip().lower()
    # The model answers in the language it was asked in, so «add» can arrive as «добавить»:
    # map the synonyms before acting, or the goods the model heard are lost.
    if raw_action in ("add", "добавить", "добавь", "добавил", "положить", "положи", "купить", "куплю"):
        action = "add"
    elif raw_action in ("remove", "delete", "убрать", "убери", "удали", "удалить", "вычеркнуть"):
        action = "remove"
    elif raw_action in ("show", "show_list", "list", "показать", "список", "что в списке"):
        action = "show"
    else:
        action = raw_action
    items = [str(i).strip() for i in (slots.get("items") or []) if str(i).strip()]
    # The list's own code is the writer and answers in the words of the person
    # («купить сгущёнку и горчицу» → «сгущёнку», not the model's «сгущёнка»), so use it first.
    # The model has already read the message, so its reading stands in for a second question.
    resp = shopping_list_runtime.handle_shopping_request(
        decision_text, project, user_id, session_id, cpath,
        llm_call=lambda _prompt: {"action": "list" if action == "show" else action, "items": items})
    reply = ""
    if resp is not None:
        reply = str((resp.get("reply") if isinstance(resp, dict) else getattr(resp, "reply", "")) or "")
    # Only when those rules could not name a single good — they answer a bare «ещё? /
    # Что добавить?» to a wording that hid the goods («не забудь купить ещё кефир, творог
    # и мёд») — write exactly what the model heard, so the goods the person listed are not lost.
    if items and (not reply or reply.rstrip().endswith("?")):
        # Those rules also left an open question behind: the next message of this chat
        # would be read as its answer («сделай заметку…» taken as goods for the list). Our
        # write answers that question, so it is closed here and stops poisoning what follows.
        pending_id = resp.get("action_set_id") if isinstance(resp, dict) else getattr(resp, "action_set_id", None)
        if action == "add":
            changed = shopping_list_runtime.add_items(project, items, user_id)
        elif action == "remove":
            changed = shopping_list_runtime.remove_items(project, items, user_id)
        else:
            changed = []
        if changed and pending_id:
            import action_runtime
            action_runtime.update_action_set_status(
                project, int(pending_id), "canceled", needs_approval=0)
        return shopping_list_runtime.format_reply(
            {"action": action, "items": changed}, project, user_id, language) if changed else reply
    if reply:
        return reply
    if action == "show":
        return shopping_list_runtime.format_reply({"action": "list"}, project, user_id, language)
    return ""


def _understood_lab_status(slots, project, user_id, language) -> str:
    return str(mission_runtime.handle_lab_status_request(
        project, user_id, lang=language, full=bool(slots.get("full_list"))) or "")


def _understood_plugin_skill(skill, slots, decision_text, project, user_id, session_id,
                             cpath, language) -> str:
    """A skill a plugin contributed answers through the executor the registry names for it.

    The core never imports the plugin module and never decides what the message meant: the
    model named this skill and its slots, the registry says which callable stands behind the
    name, and the plugin answers in human words on its own. A plugin that answers nothing
    (None) leaves the reply empty, and the route answers as it did before the plugin came.
    So does an executor that is a gate and takes no slots: the gates below ask it in its own way.
    """
    import inspect

    import skills_registry_runtime

    executor = skills_registry_runtime.skill_executor(skill)
    if executor is None or "slots" not in inspect.signature(executor).parameters:
        return ""
    reply = executor(slots=slots, text=decision_text, project=project, user_id=user_id,
                     session_id=session_id, cpath=cpath, language=language,
                     chat_response=chat_response, add_episode=add_episode)
    return str(reply).strip() if reply else ""


# The loop has no background run, so an unfinished one never promises to report later.
_LOOP_UNFINISHED = {
    "ru": "Я пробовал, но до ответа не дошёл. Попробуйте спросить проще или по частям.",
    "de": "Ich habe es versucht, bin aber zu keinem Ergebnis gekommen. Bitte einfacher oder in Teilen fragen.",
    "en": "I tried but did not get to an answer. Please ask it more simply or in parts.",
}


def _thinking_loop_answer(decision_text, project, user_id, session_id, cpath, stored_msg, first="", language="",
                          first_args=None) -> dict:
    """The no-reflex task the model routed to thinking_loop: think it out with the tools.

    The model drives the loop through the live ``make_ollama_call_model`` (a test may
    replace that factory on the module, exactly as it replaces the transport); progress
    goes beside the answer, an unfinished budget is said honestly, and an offered change goes
    the road of every plan: stored, asked about, done after the yes. The lesson the loop learned is recorded by the loop itself.
    ``first``: the tool whose result it starts with, when the message already says that it is needed.
    """
    import thinking_loop_runtime as tlr  # noqa: WPS433

    call_model = tlr.make_ollama_call_model(project, user_id)
    tools = tlr.default_tools(project, user_id)

    def _record_live_lesson(proj, uid, detection, quote="", **_kw):
        import correction_lesson_runtime as cl  # noqa: WPS433

        det = dict(detection or {})
        det.setdefault("weight", "живое наблюдение цикла")
        return cl.record_lesson(proj, uid, det, quote=quote, evidence="живое наблюдение цикла")

    with contextlib.redirect_stdout(io.StringIO()):
        result = tlr.run_thinking_loop(
            decision_text, project=project, user_id=user_id, tools=tools, call_model=call_model,
            record_lesson_fn=_record_live_lesson,
            language=language or context_runtime.conversation_language(project, stored_msg, user_id, session_id, cpath),
            before=tlr.talk_before(project, session_id, user_id, cpath, decision_text), first=first, first_args=first_args)
    result = result if isinstance(result, dict) else {}
    progress = [str(line).strip() for line in (result.get("progress") or []) if str(line).strip()]
    answer = str(result.get("answer") or "").strip()
    finished = bool(result.get("finished"))
    steps = result.get("steps") or []
    changes = tlr.proposed_changes(steps)
    memory_writes = {
        "source": "thinking_loop",
        "progress": progress,
        "finished": finished,
        "steps": len(steps),
        "model_understood": True,
        "real_write_attempted": True,
        "human_confirmation_required": False,
    }
    if changes:
        _keep_question(project, stored_msg, session_id, user_id, cpath)
        # Words that leave a file out would hide what the yes is for.
        named = all(change["args"]["path"] in answer for change in changes)
        response, _episode = answer_plan(
            project=project, user_id=user_id, session_id=session_id, cpath=cpath, raw_msg=stored_msg,
            reply=answer if named else "", actions=changes, source="thinking_loop",
            left=tlr.left_for_later(steps))
        memory_writes["human_confirmation_required"] = response.needs_approval
        response.memory_writes = memory_writes
        return response
    if finished and answer:
        reply = "\n\n".join(part for part in (
            answer, program_book_chat_runtime.where_it_stands(steps, language or detect_language(decision_text))) if part)
    elif not first:
        return FOR_THE_MODEL  # it knows more of the talk and has other means
    else:
        reply = _LOOP_UNFINISHED.get(language or detect_language(decision_text), _LOOP_UNFINISHED["ru"])
    _keep_question(project, stored_msg, session_id, user_id, cpath)
    add_episode(project, "assistant", reply, session_id, user_id, cpath)
    if summary_update_needed(project, session_id, user_id, cpath):
        defer_session_summary_update(update_session_summary_if_needed, project, session_id, user_id, cpath)
    return chat_response(
        reply=reply,
        mode="chat",
        needs_approval=False,
        actions=[],
        tool_calls=[],
        memory_writes=memory_writes,
        context_path=cpath,
    )


def _reflection_answer(mine, decision_text, project, user_id, session_id, cpath, language,
                       stored_msg) -> dict:
    """The model routed a command about the agent's own thinking to the reflection skill.

    ``reflection_runtime.handle_reflection_request`` acts on the model's chosen intent
    (stop / list); nothing here re-reads the words of the message."""
    import reflection_runtime as rr  # noqa: WPS433

    slots = {}
    for decision in mine:
        if str(decision.get("skill")) == "reflection":
            dslots = decision.get("slots")
            if isinstance(dslots, dict):
                slots = dslots
            break
    with contextlib.redirect_stdout(io.StringIO()):
        reply = str(rr.handle_reflection_request(
            slots, decision_text, project, user_id, session_id, cpath, language) or "").strip()
    _keep_question(project, stored_msg, session_id, user_id, cpath)
    add_episode(project, "assistant", reply, session_id, user_id, cpath)
    if summary_update_needed(project, session_id, user_id, cpath):
        defer_session_summary_update(update_session_summary_if_needed, project, session_id, user_id, cpath)
    return chat_response(
        reply=reply,
        mode="chat",
        needs_approval=False,
        actions=[],
        tool_calls=[],
        memory_writes={
            "source": "reflection",
            "model_understood": True,
            "real_write_attempted": True,
            "human_confirmation_required": False,
        },
        context_path=cpath,
    )


def _keep_thinking_now(mine) -> bool:
    """«подумай поглубже» asks for a deeper answer NOW, not for a promise of one: the message
    goes on to the conversation, where the model sees what was discussed."""
    slots = next((d.get("slots") for d in mine if str(d.get("skill")) == "reflection"), None)
    return isinstance(slots, dict) and str(slots.get("intent") or "").strip().lower() == "deeper"


def _last_episode_id(project) -> int:
    from infra.db import db_conn

    try:
        conn = db_conn(project)
        try:
            row = conn.execute("SELECT MAX(id) AS m FROM episodes").fetchone()
        finally:
            conn.close()
        return int(row["m"] or 0) if row else 0
    except Exception:  # noqa: BLE001
        return -1


def _remember_gate_turn(project, session_id, user_id, cpath, stored_msg, resp, since_id) -> None:
    """Whatever answered, the turn is a part of the conversation.

    A gate (the list, the notes, several requests at once) forms its reply without the
    model. When such a reply is not in the memory, the model does not know what it has just
    said to the person and cannot take it back or explain it. Here the missing side of the
    turn is written down; what a path has written itself is left alone. A card that waits for
    a yes or no is not a part of the talk: the pending action keeps it."""
    reply = str(getattr(resp, "reply", "") or "").strip()
    if since_id < 0 or not reply or getattr(resp, "needs_approval", False):
        return
    from infra.db import db_conn
    from foundation_runtime import _sid

    try:
        conn = db_conn(project)
        try:
            rows = conn.execute("SELECT role FROM episodes WHERE id>? AND session_id=?",
                                (since_id, _sid(session_id))).fetchall()
        finally:
            conn.close()
        said = {str(r["role"]) for r in rows}
        if "assistant" in said:
            return
        if "user" not in said:
            add_episode(project, "user", stored_msg, session_id, user_id, cpath)
        add_episode(project, "assistant", reply, session_id, user_id, cpath)
    except Exception:  # noqa: BLE001  the memory of a turn never breaks its answer
        log.warning("the gate turn was not remembered", exc_info=True)


def _keep_question(project, stored_msg, session_id, user_id, cpath) -> None:
    """The person's message goes into the talk; None means it is written there already."""
    if stored_msg is not None:
        add_episode(project, "user", stored_msg, session_id, user_id, cpath)


def _with_the_question(stored_msg):
    """An add_episode for a gate that writes down only its answer: the question goes first,
    or the talk would keep an answer to nothing."""
    def add(project, role, content, session_id, user_id, cpath):
        _keep_question(project, stored_msg, session_id, user_id, cpath)
        return add_episode(project, role, content, session_id, user_id, cpath)
    return add


def understanding_answer(decision_text, project, user_id, session_id, cpath, language,
                         command_ctx, stored_msg, left_to_us=False) -> dict:
    """One model call that decides which skill answers a wording the rules cannot settle.

    `left_to_us`: the answering model has read the message and left it to the program, so the
    rules, which had let it pass, are not asked again.

    Returns PartlyDone when the model itself must answer the message or the rest of it, and None to
    leave the message to the old path: an unavailable model, a message
    the deterministic layer settles, a decision naming a skill this chunk has not moved
    (the multi-request path answers those part by part), or no skill at all.
    """
    import skills_registry_runtime

    if time.monotonic() < _UNDERSTAND_UNTIL[0]:
        return None
    if not left_to_us and _rules_own_the_message(decision_text, language, project, user_id, session_id,
                                                 cpath, command_ctx):
        return None
    context_text = _understanding_context(project, session_id, user_id, cpath)
    try:
        result = skills_registry_runtime.understand(decision_text, context_text, language=language)
    except Exception:
        # A crash (never a slow or empty answer) gets exactly one retry after a short pause,
        # inside this same request; the model is not blacked out for merely answering slowly.
        time.sleep(UNDERSTAND_RETRY_PAUSE_SECONDS)
        try:
            result = skills_registry_runtime.understand(decision_text, context_text, language=language)
        except Exception:
            # The only place understanding is switched off, and its reason goes to the journal.
            log.warning("understanding blacked out after an exception in the model; "
                        "pausing it for %.0f s", UNDERSTAND_UNAVAILABLE_SECONDS)
            _UNDERSTAND_UNTIL[0] = time.monotonic() + UNDERSTAND_UNAVAILABLE_SECONDS
            return None
    decisions = [d for d in (result.get("decisions") or []) if isinstance(d, dict)]
    understood = _understanding_skills()
    mine = [d for d in decisions if str(d.get("skill")) in understood]
    others = [d for d in decisions
              if str(d.get("skill")) not in understood
              and str(d.get("skill")) != "conversation" and not d.get("need_clarify")]
    # A slow answer, empty/broken JSON or a decision naming only a skill this chunk has not
    # moved is not a model failure: the message simply falls through to the gates below and
    # understanding stays switched on for the next message. Only two crashes open a window.
    if not mine:
        return None
    if others:
        return None
    to_delete = small_model_runtime.files_to_delete(decisions, decision_text)
    if to_delete:
        _keep_question(project, stored_msg, session_id, user_id, cpath)
        return answer_plan(
            project=project, user_id=user_id, session_id=session_id, cpath=cpath, raw_msg=decision_text,
            reply="", actions=to_delete, source="understanding")[0]
    named = {str(d.get("skill")) for d in mine}
    if "phone" in named:
        named -= {"computer", "files", "thinking_loop", "weather", "clothing"}  # «open the browser» and «open the weather» are meant on that phone
        mine = [d for d in mine if str(d.get("skill")) in named]
    work = " and ".join(name for name in ("files", "computer") if name in named and (
        name == "files" or computer_control_runtime.allowed()))
    ours = named - {"files", "computer"}
    if "screen" in ours:
        ours = named = {"screen"}  # «open» or «save» is meant in that window: the person is told how
    if ours != named and (not ours or ours & {"thinking_loop", "reflection"}):
        # Switched off, the computer is still for the model: it says so, there is nothing it could do.
        return PartlyDone(work=work)
    # «Put tea on the list and tell me a joke»: the program does its part, the model answers the rest.
    a_rest = "phone" not in ours and (ours != named or any(str(d.get("skill")) == "conversation" for d in decisions))
    mine = [d for d in mine if str(d.get("skill")) in ours]
    # The model read a task it cannot answer with a ready reflex and routed it to the
    # thinking loop: the loop does it with tools and answers here, source thinking_loop.
    if ours & {"thinking_loop", "screen"}:
        return _thinking_loop_answer(decision_text, project, user_id, session_id, cpath, stored_msg,
                                     first="look_at_window" if "screen" in ours else "", language=language)
    if ours == {"program_book"}:
        slots = next(d for d in mine if str(d.get("skill")) == "program_book").get("slots")
        question = program_book_chat_runtime.look_up_first(slots, decision_text, language)
        if question:
            return _thinking_loop_answer(decision_text, project, user_id, session_id, cpath, stored_msg,
                                         first="read_the_manual", first_args=question, language=language)
        to_read = program_book_chat_runtime.reading_asked_for(
            slots, f"{context_text}\n{decision_text}", project, user_id, language, message=decision_text)
        if to_read:
            _keep_question(project, stored_msg, session_id, user_id, cpath)
            return answer_plan(
                project=project, user_id=user_id, session_id=session_id, cpath=cpath, raw_msg=decision_text,
                reply="", actions=to_read, source="understanding")[0]
    # The model read a command about its OWN thinking («не думай об этом», «подумай поглубже»,
    # «о чём ты думал?»): reflection_runtime answers it; the code never matched a keyword here.
    if any(str(d.get("skill")) == "reflection" for d in mine):
        if _keep_thinking_now(mine):
            return None
        return _reflection_answer(mine, decision_text, project, user_id, session_id, cpath,
                                  language, stored_msg)

    import weather_runtime

    asked = {str(d.get("skill")) for d in mine
             if not d.get("need_clarify") or weather_runtime.nothing_to_ask(d)}
    if asked & {"weather", "clothing"}:
        if asked - {"weather", "clothing"}:
            # Several requests at once are answered part by part below.
            return PartlyDone(work=work) if work else None
        told = handle_natural_weather_question(
            raw_msg=decision_text, project=project, user_id=user_id, session_id=session_id,
            cpath=cpath, now_time_context=now_time_context, chat_response=chat_response,
            add_episode=(lambda *a, **k: None) if a_rest else _with_the_question(stored_msg),
            update_session_summary_if_needed=update_session_summary_if_needed, understood=True,
            places=weather_runtime.asked_places(
                [d for d in mine if str(d.get("skill")) in ("weather", "clothing")]))
        if not a_rest:
            return told
        if told is None:
            return PartlyDone(work=work)
        return PartlyDone(str(told.reply or ""), work)

    replies, skills = [], []
    pending_notes = None
    pending_memory = None
    phone_task = phone_talk = ""
    remembered, for_the_model = [], False
    for decision in mine:
        skill = str(decision.get("skill"))
        slots = decision.get("slots") if isinstance(decision.get("slots"), dict) else {}
        if decision.get("need_clarify") and not mesh_chat_runtime.hedge_is_resolved(
                skill, slots, decision_text, project):
            a_rest = False  # first the person answers this question
            replies.append(str(decision.get("question") or "").strip())
            skills.append(skill)
            continue
        if skill == "notes":
            nres = _understood_notes(slots, decision_text, project, user_id, session_id, cpath, language,
                                     others=[str(good) for d in mine if str(d.get("skill")) == "shopping"
                                             for good in ((d.get("slots") or {}).get("items") or [])])
            reply = str(nres.get("reply") or "")
            if nres.get("pending"):
                pending_notes = nres
            for_the_model = for_the_model or bool(nres.get("for_the_model"))
        elif skill == "memory":
            asked = memory_request_runtime.handle_memory_request(
                str(slots.get("action") or ""), slots.get("text"), decision_text, project, user_id,
                cpath, language, earlier=context_text)
            reply = asked["reply"]
            for_the_model = for_the_model or not reply
            pending_memory = asked["forget"] or pending_memory
            if slots.get("action") in ("remember", "correct"):
                remembered.append(str(slots.get("text") or ""))
        elif skill == "shopping":
            reply = _understood_shopping(slots, decision_text, project, user_id, session_id, cpath,
                                         language)
        elif skill == "mesh_card":
            reply = mesh_chat_runtime.handle_mesh_card_decision(
                slots, decision_text, project, user_id, session_id, cpath, language)
            for_the_model = for_the_model or not reply
        elif skill == "mesh_report":
            reply = mesh_chat_runtime.handle_mesh_report(
                slots, decision_text, project, user_id, session_id, cpath, language)
        elif skill == "install":
            import install_requirements_runtime

            reply = install_requirements_runtime.how_to_install(language)
        elif skill == "voice_library":
            import voice_retention_runtime

            reply = voice_retention_runtime.handle_voice_library_request(
                slots, decision_text, project, user_id, session_id, cpath, language)
        elif skill == "core_update":
            import update_runtime

            reply = update_runtime.handle_core_update(
                slots, decision_text, project, user_id, session_id, cpath, language)
        elif skill == "program_book":
            reply = program_book_chat_runtime.handle_program_book(
                slots, decision_text, project, user_id, session_id, cpath, language)
            for_the_model = for_the_model or not reply
        elif skill == "reach_cepuk":
            import phone_page_runtime

            reply = phone_page_runtime.handle_phone(slots, decision_text, project, user_id, session_id, cpath, language)
        elif skill == "phone":
            reply, phone_task, phone_talk = phone_help_runtime.begin(slots, decision_text, language)
            for_the_model = for_the_model or not reply
        elif skill == "home_city":
            import weather_runtime

            reply = weather_runtime.handle_home_city(slots, project, language)
        elif skill in plugin_runtime.plugin_skills():
            reply = _understood_plugin_skill(skill, slots, decision_text, project, user_id,
                                             session_id, cpath, language)
        else:
            reply = _understood_lab_status(slots, project, user_id, language)
        if reply:
            replies.append(reply)
            skills.append(skill)
    if not replies:
        if work:
            return PartlyDone(work=work)
        return FOR_THE_MODEL if for_the_model or ours != named else None
    if a_rest and pending_notes is None and pending_memory is None and "mesh_card" not in skills:
        for fact in remembered:
            semantic_writeback_runtime.defer_owner_facts(project, user_id, cpath, fact)
        return PartlyDone("\n".join(replies), work)

    _keep_question(project, stored_msg, session_id, user_id, cpath)
    question_id = (pending_notes or {}).get("action_set_id")
    if "mesh_card" in skills or pending_notes is not None or pending_memory is not None:
        # The next turn is usually a bare «да»: for the model to read it as an answer about
        # the card, the question «Отправить? да/нет» must be in the recall too.
        add_episode(project, "assistant", "\n".join(replies), session_id, user_id, cpath)
    if pending_memory is not None:
        question_id = memory_request_runtime.open_question(
            project, session_id, user_id, cpath, decision_text, "\n".join(replies), pending_memory)
    if summary_update_needed(project, session_id, user_id, cpath):
        defer_session_summary_update(update_session_summary_if_needed, project, session_id, user_id, cpath)
    # «We live in Graz, by the way my name is …»: a skill took its part, the rest of what the
    # person said about themselves is still worth remembering.
    # A message about the memory itself is not such a rest: what was to be kept is kept, and
    # what is to be forgotten must not be written down again.
    if "memory" not in skills:
        semantic_writeback_runtime.defer_semantic_writeback(
            project, user_id, cpath, stored_msg or decision_text, "\n".join(replies))
    for fact in remembered:
        semantic_writeback_runtime.defer_owner_facts(project, user_id, cpath, fact)
    return chat_response(
        reply="\n".join(replies),
        mode="chat",
        needs_approval=bool(question_id),
        action_set_id=question_id,
        actions=[],
        tool_calls=[],
        memory_writes={
            "source": "understanding",
            "skills": skills,
            "model_understood": True,
            "real_write_attempted": True,
            "human_confirmation_required": bool(question_id),
            **({"phone_task": phone_task} if phone_task else {}),
            **({"phone_talk": phone_talk} if phone_talk else {}),
        },
        context_path=cpath,
    )


def _answer_before(project, session_id) -> str:
    """What the assistant said right before the person's message that was just stored.

    Empty when the message opens the session: there is nothing yet to correct."""
    from infra.db import db_conn

    conn = db_conn(project)
    try:
        rows = conn.execute(
            "SELECT role, content FROM episodes WHERE session_id=? "
            "ORDER BY ts DESC, id DESC LIMIT 2", (session_id or "",)).fetchall()
    finally:
        conn.close()
    if len(rows) < 2 or rows[1]["role"] != "assistant":
        return ""
    return str(rows[1]["content"] or "")


@contextlib.contextmanager
def _learning_from_corrections(message, project, user_id, session_id):
    """While the answer to `message` forms, keep what the assistant had said before it.

    Once the answer is there, the owner's message is left to the background pass, which reads
    it for a correction: the person never waits for that."""
    try:
        before = _answer_before(project, session_id) if mission_runtime.is_owner(project, user_id) else ""
    except Exception:  # noqa: BLE001  learning is never a reason to lose the answer
        before = ""
    yield
    if before:
        semantic_writeback_runtime.defer_correction_watch(
            project, user_id, session_id, str(message or ""), before)


def model_conversation(raw_msg, project, user_id, session_id, cpath, app_obj, semantic_writeback, req_debug,
                       ui_language=None, asked_to_act="", done_already=""):
    """The non-command path of the conversation router: a message that is not a
    command run and not a question about the past is talked through by the model."""
    from chat_llm_runtime import handle_llm_chat_phase

    add_episode(project, "user", raw_msg, session_id, user_id, cpath)
    with _learning_from_corrections(raw_msg, project, user_id, session_id):
        return handle_llm_chat_phase(
            raw_msg=raw_msg,
            project=project,
            user_id=user_id,
            session_id=session_id,
            cpath=cpath,
            req_debug=req_debug,
            debug_obj=None,
            app=app_obj,
            semantic_writeback=semantic_writeback,
            defer_memory_writes=True,
            ui_language=ui_language,
            asked_to_act=asked_to_act,
            done_already=done_already,
        )


def meta_answer(decision_text, project, user_id, session_id, cpath, language, stored_msg) -> dict:
    """A question about a file path is thought through, never run: name the file and the next step,
    with no action and nothing to approve, so the mission/tool path is never reached."""
    reply = meta_reasoning(decision_text, language)
    add_episode(project, "user", stored_msg, session_id, user_id, cpath)
    if summary_update_needed(project, session_id, user_id, cpath):
        defer_session_summary_update(update_session_summary_if_needed, project, session_id, user_id, cpath)
    return chat_response(
        reply=reply,
        mode="chat",
        needs_approval=False,
        actions=[],
        tool_calls=[],
        memory_writes={
            "source": "meta_question",
            "meta_reasoned": True,
            "real_write_attempted": False,
            "human_confirmation_required": False,
        },
        context_path=cpath,
    )


_MODEL_UNAVAILABLE = {
    "ru": ("Языковая модель сейчас не отвечает, и я не смог это разобрать. "
           "Скажи ещё раз, когда она вернётся."),
    "de": ("Das Sprachmodell antwortet gerade nicht, deshalb konnte ich das nicht verstehen. "
           "Sag es mir bitte noch einmal, wenn es wieder da ist."),
    "en": ("The language model is not answering right now, so I could not work this out. "
           "Please tell me again when it is back."),
}


def register_chat_routes(app_obj, stats_for, semantic_writeback):
    @router.post("/v1/chat_auto", response_model=ChatAutoResponse)
    def chat_auto(req: ChatAutoRequest):
        import command_runtime as _command_runtime

        ctx = prepare_chat_request_context(req, app_obj)
        project = ctx["project"]
        session_id = ctx["session_id"]
        user_id = ctx["user_id"]
        cpath = ctx["cpath"]
        raw_msg = ctx["raw_msg"]

        # The person is playing: the graphics card belongs to the game, so nothing below may
        # ask the model. The page shows the button that ends the pause.
        import game_mode_runtime as _game_mode_runtime

        if _game_mode_runtime.is_on():
            return ChatAutoResponse(
                reply=_game_mode_runtime.paused_reply(detect_language(ctx["decision_text"])),
                mode="chat", memory_writes={"source": "game_mode"})

        # A fast reply must not execute remembered summary work on its way. Pending
        # updates stay for the background worker; only the worker runs them off the reply.
        # Every gate before the model decides on the words of the message, not on the marker.
        decision_text = ctx["decision_text"]

        # The speed journal measures this answer from here; the reply path only queues
        # its entry at the end, the worker writes the row off the reply.
        try:
            speed_ctx = speed_journal_runtime.bind_speed_request(project, user_id)
            reply_started = time.perf_counter()
            turn_since_id = _last_episode_id(project)

            def record_and_answer(path, resp):
                _remember_gate_turn(project, session_id, user_id, cpath, ctx["stored_msg"],
                                    resp, turn_since_id)
                speed_journal_runtime.record_chat_answer(
                    project,
                    user_id,
                    path,
                    time.perf_counter() - reply_started,
                    speed_ctx["model_seconds"],
                    speed_ctx["model_calls"],
                    speed_ctx["model_queue_seconds"],
                    speed_ctx["model_queue_waited"],
                    len(req.message or ""),
                    stt_seconds=speed_ctx["stt_seconds"],
                    stt_calls=speed_ctx["stt_calls"],
                )
                return resp

            def answer_from_source(resp):
                source = (getattr(resp, "memory_writes", None) or {}).get("source") or ""
                return record_and_answer(speed_journal_runtime.path_for_source(source), resp)

            # A question that names a file path and asks where in it to fix / what you would do is
            # reasoned about, not executed: the owner wants the place and the next step named. This
            # returns before the conversation router, the understanding step and the mission/tool
            # path, so «Поручение не принято» / «Not a directory» never form and the reply stays cheap.
            # Only a home with a lab has that path.
            if mission_runtime.lab_is_connected() and is_meta_question(decision_text):
                return record_and_answer("meta", meta_answer(
                    decision_text, project, user_id, session_id, cpath,
                    detect_language(decision_text), ctx["stored_msg"]))

            # The conversation router decides before every other gate: a long letter or a
            # plain conversation is talked through by the model here, before the note,
            # multi-request and place gates can read its commas and «что» as commands.
            _route = route_message(decision_text, detect_language(decision_text), allow_model=False)
            if _route.get("route") == "conversation":
                return record_and_answer("conversation", model_conversation(
                    decision_text, project, user_id, session_id, cpath,
                    app_obj, semantic_writeback, bool(req.debug), ctx.get("ui_language")))

            # A question about the past is the model's job too, with a deep recall of the
            # old replies: it must reach the model BEFORE the word gates, or a gate that
            # reads «погода» or «список» answers a memory question with weather or a
            # shopping prompt instead of letting the owner hear his own past.
            if _route.get("route") == "past":
                return record_and_answer("past", model_conversation(
                    decision_text, project, user_id, session_id, cpath,
                    app_obj, semantic_writeback, bool(req.debug), ctx.get("ui_language")))

            # A Mesh card waits for an answer and the person says yes or no: the question was
            # already asked, so the answer is read here at once, before the understanding step
            # could take it for small talk and leave the card waiting for ever.
            _spoken = context_runtime.conversation_language(
                project, decision_text, user_id, session_id, cpath, ui_language=ctx.get("ui_language"))
            _card_answer = mesh_chat_runtime.pending_card_answer(
                decision_text, project, _spoken, mesh_chat_runtime.asked_in(_last_answer(project, session_id)))
            if _card_answer is not None:
                add_episode(project, "user", ctx["stored_msg"], session_id, user_id, cpath)
                add_episode(project, "assistant", _card_answer, session_id, user_id, cpath)
                if summary_update_needed(project, session_id, user_id, cpath):
                    defer_session_summary_update(
                        update_session_summary_if_needed, project, session_id, user_id, cpath)
                return record_and_answer("mesh_card", chat_response(
                    reply=_card_answer,
                    mode="chat",
                    needs_approval=False,
                    actions=[],
                    tool_calls=[],
                    memory_writes={
                        "source": "mesh_card",
                        "model_understood": False,
                        "real_write_attempted": True,
                        "human_confirmation_required": False,
                    },
                    context_path=cpath,
                ))

            for _source, _offered in (("update", _offered_update_answer), ("program_book", _offered_manual_answer),
                                       ("reach_cepuk", _offered_phone_answer)):
                _offer_answer = _offered(decision_text, project, user_id, session_id, cpath, _spoken)
                if _offer_answer is not None:
                    return record_and_answer(_source, chat_response(
                        reply=_offer_answer, mode="chat", needs_approval=False, actions=[], tool_calls=[],
                        memory_writes={"source": _source}, context_path=cpath))

            # The understanding step decides what the rules could not settle: it names the
            # skill and its slots from the meaning of the whole message, so a note asked for
            # in the owner's own words is a note, not a word salad of the gate. It runs
            # before the notes gate; when it has nothing to say the gates below answer.
            _understood = understanding_answer(
                decision_text, project, user_id, session_id, cpath, _spoken,
                parse_chat_command_context(decision_text, _command_runtime),
                ctx["stored_msg"])
            if isinstance(_understood, PartlyDone):
                return record_and_answer("conversation", model_conversation(
                    decision_text, project, user_id, session_id, cpath,
                    app_obj, semantic_writeback, bool(req.debug), ctx.get("ui_language"),
                    asked_to_act=_understood.work, done_already=_understood.said))
            if _understood is not None:
                return record_and_answer("understanding", _understood)

            # Gates a plugin gave for BEFORE the notes gate: a request that names the sandbox
            # files («запиши заметки в песочницу») is a file write, not a memory note, so it is
            # claimed here before the notes gate can put it in notes.json.
            for _gate_name, _plugin_gate in plugin_runtime.chat_gates("before_notes"):
                _gate_resp = _plugin_gate(
                    raw_msg=decision_text,
                    project=project,
                    user_id=user_id,
                    session_id=session_id,
                    cpath=cpath,
                    now_time_context=now_time_context,
                    chat_response=chat_response,
                    add_episode=add_episode,
                    update_session_summary_if_needed=update_session_summary_if_needed,
                )
                if _gate_resp is not None:
                    _gate_source = (getattr(_gate_resp, "memory_writes", None) or {}).get("source") or _gate_name
                    return record_and_answer(str(_gate_source), _gate_resp)

            # An explicit request for a note belongs to the notes gate: it must decide the message
            # before the multi-request split and before the gates that read «место» or the connective
            # «что» as a question about places.
            _notes_resp = notes_runtime.handle_notes_request(decision_text, project, user_id, session_id, cpath)
            if _notes_resp is not None:
                return record_and_answer("notes", _notes_resp)

            # Gates the plugins gave for this place of the path decide after the notes and
            # before the multi-request split, so a «подготовь продажу sell/… — сделай
            # объявления» stays one request.
            for _gate_name, _plugin_gate in plugin_runtime.chat_gates("after_notes"):
                _gate_resp = _plugin_gate(
                    raw_msg=decision_text,
                    project=project,
                    user_id=user_id,
                    session_id=session_id,
                    cpath=cpath,
                    now_time_context=now_time_context,
                    chat_response=chat_response,
                    add_episode=add_episode,
                    update_session_summary_if_needed=update_session_summary_if_needed,
                )
                if _gate_resp is not None:
                    _gate_source = (getattr(_gate_resp, "memory_writes", None) or {}).get("source") or _gate_name
                    return record_and_answer(str(_gate_source), _gate_resp)

            # A message with several requests is answered part by part in the order
            # of the requests; a single request stays on the fast path below.
            _multi_resp = execute_multi_request(decision_text, project, user_id, session_id, cpath)
            if _multi_resp is not None:
                extra = "".join(str(fn(decision_text, project) or "")
                            for fn in plugin_runtime.followups())
                if extra:
                    base = str(_multi_resp.get("answer") or _multi_resp.get("reply") or "")
                    _multi_resp = _multi_resp.model_copy(update={"answer": base + extra})
                return record_and_answer(speed_journal_runtime.path_for_source(
                    (_multi_resp.get("memory_writes") or {}).get("source") or ""), _multi_resp)

            _time_resp = handle_natural_time_question(
                raw_msg=decision_text,
                project=project,
                user_id=user_id,
                session_id=session_id,
                cpath=cpath,
                now_time_context=now_time_context,
                chat_response=chat_response,
                add_episode=_with_the_question(ctx["stored_msg"]),
                update_session_summary_if_needed=update_session_summary_if_needed,
                ui_language=ctx.get("ui_language"),
            )
            if _time_resp is not None:
                return record_and_answer("time", _time_resp)

            _weather_resp = handle_natural_weather_question(
                raw_msg=decision_text,
                project=project,
                user_id=user_id,
                session_id=session_id,
                cpath=cpath,
                now_time_context=now_time_context,
                chat_response=chat_response,
                add_episode=_with_the_question(ctx["stored_msg"]),
                update_session_summary_if_needed=update_session_summary_if_needed,
            )
            if _weather_resp is not None:
                return record_and_answer("weather", _weather_resp)

            # The gates the plugins gave for after the weather answer, in their registered
            # order: the robot family's cells, robot and places gates ride here through
            # the plugin runtime, and the journal keeps each gate's own name.
            for _gate_name, _plugin_gate in plugin_runtime.chat_gates("after_weather"):
                _gate_resp = _plugin_gate(
                    raw_msg=decision_text,
                    project=project,
                    user_id=user_id,
                    session_id=session_id,
                    cpath=cpath,
                    now_time_context=now_time_context,
                    chat_response=chat_response,
                    add_episode=add_episode,
                    update_session_summary_if_needed=update_session_summary_if_needed,
                )
                if _gate_resp is not None:
                    return record_and_answer(_gate_name, _gate_resp)

            command_ctx = parse_chat_command_context(decision_text, _command_runtime)
            cmd = command_ctx["cmd"]
            payload = command_ctx["payload"]

            add_episode(project, "user", ctx["stored_msg"], session_id, user_id, cpath)

            def hand_over():
                """The model left the message to the program: (the answer, or None when no skill took
                it; the kind of work it is; what the program has done of it already)."""
                done = understanding_answer(
                    decision_text, project, user_id, session_id, cpath,
                    context_runtime.conversation_language(
                        project, decision_text, user_id, session_id, cpath, ui_language=ctx.get("ui_language")),
                    None, None, left_to_us=True)
                if isinstance(done, PartlyDone):
                    return None, done.work, done.said
                return done, "", ""

            learning = (contextlib.nullcontext() if cmd else
                        _learning_from_corrections(ctx["stored_msg"], project, user_id, session_id))
            try:
                with learning:
                    resp = run_chat_phase_chain(
                        req=req.model_copy(update={"message": decision_text}),
                        app_obj=app_obj,
                        project=project,
                        session_id=session_id,
                        user_id=user_id,
                        cpath=cpath,
                        raw_msg=decision_text,
                        cmd=cmd,
                        payload=payload,
                        stats_for=stats_for,
                        semantic_writeback=semantic_writeback,
                        own_skills=_own_skills(),
                        hand_over=hand_over,
                    )
            except Exception:  # noqa: BLE001
                # Only messages that need the language model come this far. When the talk itself
                # could not answer (the model fell over or cannot be reached), the person gets an
                # honest answer instead of a failed request.
                return record_and_answer("model_unavailable", chat_response(
                    reply=_MODEL_UNAVAILABLE.get(
                        detect_language(raw_msg), _MODEL_UNAVAILABLE["en"]),
                    mode="chat",
                    needs_approval=False,
                    actions=[],
                    tool_calls=[],
                    memory_writes={
                        "source": "model_unavailable",
                        "real_write_attempted": False,
                        "human_confirmation_required": False,
                    },
                    context_path=cpath,
                ))

            # When the shopping list answered this message, the reply is already formed;
            # the session-summary work is remembered here, not run inside this reply,
            # and only for a conversation whose update is due.
            if (getattr(resp, "memory_writes", None) or {}).get("source") == "shopping_list" and summary_update_needed(project, session_id, user_id, cpath):
                defer_session_summary_update(update_session_summary_if_needed, project, session_id, user_id, cpath)

            extra = "".join(str(fn(decision_text, project) or "")
                            for fn in plugin_runtime.followups())
            if extra:
                base = str(resp.get("answer") or resp.get("reply") or "")
                resp = resp.model_copy(update={"answer": base + extra})
            return answer_from_source(resp)
        finally:
            speed_journal_runtime.release_speed_request()

    app_obj.include_router(router)
    return chat_auto


def _now_followup_ts():
    """Request clock for the weather follow-up window.

    _rules_own_the_message must judge the follow-up window on the SAME clock the
    weather gate uses further down this route (its request time context), not the
    wall clock, or a chat whose request clock is off the server clock gets a model
    call the gate would have answered itself. None lets weather_runtime fall back.
    """
    try:
        ctx = now_time_context()
        if isinstance(ctx, dict) and ctx.get("ts_unix"):
            return int(ctx["ts_unix"])
    except Exception:
        return None
    return None
