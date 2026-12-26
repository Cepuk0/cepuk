#!/usr/bin/env python3
"""Splits a message that carries several requests and answers each of them.

One message can carry several requests (the family speaks in long voice
sentences). The single-message gates claim the whole message, so only the first
request is answered. This module splits the message into requests in the order
they appear, decides each request with the same gates that decide a single
message, and executes every request with the handler that handles it alone.
A message with exactly one request is left to the existing single path
unchanged, so the fast gates stay fast and model-free.

Segmentation is rules: punctuation and conjunction tokens split the message.
A single unknown word is not a request of its own: it is an item continuation
of the request that introduced it, so the shopping phrase stays one request.
The model is asked only for a request its own rules cannot decide, the way
shopping_list_runtime.resolve_shopping_intent already does.
"""

import re
from typing import Any, Dict, List, Optional

import chat_honesty_runtime
import chat_response_runtime
import chat_conversation_router_runtime as conversation_router
import foundation_runtime
import llm_runtime
import main_time_runtime
import memory_runtime
import shopping_list_runtime as shopping
import weather_runtime

BANNED = ("id=", "Context:", "Actions:", "/exec", "mount")


def _segments(message: str, language: str) -> List[str]:
    v = shopping._vocab(language)
    conj = "|".join(re.escape(w) for w in sorted(v.get("conjunctions") or set(), key=len, reverse=True))
    # A period that sits between word characters is part of a word (a file name
    # «temp.txt», a number «1.5»), not a request boundary: it must not cut one
    # file request into a shopping «remove» plus a leftover.
    punct = "(?:[!?;:,\\n]+|\\.(?!\\w))"
    pattern = "(?:" + punct + "|\\b(?:" + conj + ")\\b)" if conj else punct
    return [s.strip() for s in re.split(pattern, message or "") if s.strip()]


def _rule_decision(segment: str, v: Dict[str, set]) -> Dict[str, Any]:
    clauses = shopping._clauses(segment, v)
    action = shopping._decide_action(clauses, v)
    return {"action": action or None, "items": shopping._extract_items(clauses, v, action)}


def _kind_of(segment: str, decision: Dict[str, Any]) -> str:
    # The same order as the chat route: time gate, weather gate, list gate.
    if main_time_runtime._is_time_question(segment):
        return "time"
    if weather_runtime.is_weather_request(segment):
        return "weather"
    if decision.get("action") and decision.get("action") != "none":
        return "shopping"
    return "other"


def asks_the_time(message: str, language: str) -> bool:
    """Is one part of the message a bare question about the clock or the date."""
    return any(main_time_runtime._is_time_question(part) for part in _segments(message, language))


def split_requests(message: str, language: str) -> List[Dict[str, Any]]:
    """The requests of one message, in the order they appear.

    Segments that the same gate answers as one request stay one request: the
    weather handler already covers "что надеть" in the same answer, and two
    segments of one list action stay one action. A phrase that no gate decides
    is not a request of its own when the message already has a list decision -
    as in a single message, its words belong to that request as items or
    context. Only segments decided by different gates, by different list
    actions, or a phrase nothing decides ("tell me a joke"), make the message
    a multi-request.
    """
    v = shopping._vocab(language)
    segments = _segments(message, language)
    if not segments:
        return []

    if conversation_router.is_long_letter(message, language):
        # A long letter is one thing the person wants talked through, not a run of
        # commands: cutting it by its commas turns a story into fake weather/list requests.
        return [{"kind": "conversation", "text": (message or "").strip(), "action": None, "items": []}]

    segs: List[Dict[str, Any]] = []
    for seg in segments:
        d = _rule_decision(seg, v)
        segs.append({"kind": _kind_of(seg, d), "text": seg,
                     "action": d.get("action"), "items": d.get("items") or []})

    def asks_something_else(seg: Dict[str, Any]) -> bool:
        # «расскажи анекдот», «скажи…»: a request of its own that no list gate answers
        return seg["kind"] == "other" and any(w.lower() in v.get("action", set())
                                              for w in re.findall(r"\w+", seg.get("text") or ""))

    if (len(segs) > 1 and all(s["kind"] in ("other", "shopping") for s in segs)
            and not any(asks_something_else(s) for s in segs)
            and shopping._list_named(shopping._clauses(message, v), v)):
        # the list is named and nothing asks another gate: the goods split by «и» are one list request
        whole = shopping.resolve_shopping_intent(message, language)
        if whole.get("action") not in (None, "", "none"):
            return [{"kind": "shopping", "text": (message or "").strip(),
                     "action": whole.get("action"), "items": whole.get("items") or []}]

    def has_action(seg: Dict[str, Any]) -> bool:
        return seg["action"] not in (None, "", "none")

    any_action = any(has_action(s) for s in segs)

    def is_single_word(seg: Dict[str, Any]) -> bool:
        return len((seg.get("text") or "").split()) == 1

    def belongs_to_list(seg: Dict[str, Any]) -> bool:
        words = {w.lower() for w in (seg.get("text") or "").split()}
        known = v.get("context", set()) | v.get("add", set()) | v.get("remove", set())
        known |= v.get("buy", set()) | v.get("bought", set()) | v.get("show", set())
        return bool(words & known)

    def is_goods_run(seg: Dict[str, Any]) -> bool:
        # A segment whose every word names a good is the goods run of the request that
        # introduced it: it has no verb of its own, so it is not a request, it is items.
        words = [w for w in re.findall(r"\w+(?:[-']\w+)*", seg.get("text") or "") if w]
        core = shopping._known_core(v)
        return bool(words) and all(not shopping._explained(w, v, core) for w in words)

    # owner[i] = the segment that started the request segment i belongs to
    owner = list(range(len(segs)))
    for i, seg in enumerate(segs):
        if seg["kind"] == "other":
            target = None
            if is_single_word(seg) or belongs_to_list(seg) or is_goods_run(seg):
                target = (_nearest_owner(owner, segs, i, has_action)
                          if any_action else _nearest_owner(owner, segs, i, lambda s: s["kind"] != "other"))
            if target is None:
                prev = next((j for j in range(i - 1, -1, -1) if segs[j]["kind"] == "other"), None)
                if prev is not None:
                    owner[i] = owner[prev]
                continue
            owner[i] = owner[target]
        else:
            prev = next((j for j in range(i - 1, -1, -1)
                         if segs[j]["kind"] == seg["kind"]
                         and (seg["kind"] != "shopping" or segs[j]["action"] == seg["action"])), None)
            if prev is not None:
                owner[i] = owner[prev]

    groups: Dict[int, Dict[str, Any]] = {}
    for i, seg in enumerate(segs):
        root = owner[i]
        if root not in groups:
            groups[root] = {"kind": seg["kind"], "text": seg["text"],
                            "action": seg["action"], "items": seg["items"]}
        else:
            g = groups[root]
            g["text"] = (g["text"] + " " + seg["text"]).strip()

    requests = [groups[root] for root in sorted(groups)]
    for req in requests:
        d = _rule_decision(req["text"], v)
        req["action"] = d.get("action")
        req["items"] = d.get("items") or []
        req["kind"] = _kind_of(req["text"], d)

    if len(requests) == 1:
        # One request: execute_multi_request leaves such a message to the single path,
        # whose gates decide it themselves. Asking the model here would only delay a
        # decision that is thrown away, so the single request stays rules-only.
        whole = _rule_decision(message, v)
        return [{"kind": _kind_of(message, whole), "text": (message or "").strip(),
                 "action": whole.get("action"), "items": whole.get("items") or []}]

    # Several requests: each is decided by its own gate; the model is asked at most once
    # for a request whose own rules cannot decide, as the single-message gate already does.
    # «Schreib mir eine Entschuldigung, mein Kind ist krank» has a verb of the list and nothing
    # else of it: such a part is asked about too, and one that is no list request stays a talk.
    for req in requests:
        verb_alone = req["kind"] == "shopping" and not shopping._rules_may_answer(
            shopping._clauses(req["text"], v), v, req["action"])
        if req["kind"] == "other" or verb_alone:
            decision = shopping.resolve_shopping_intent(req["text"], language)
            if decision.get("action") and decision.get("action") != "none":
                req["kind"] = "shopping"
                req["action"] = decision.get("action")
                req["items"] = decision.get("items") or []
            elif verb_alone:
                req.update(kind="other", action=None, items=[])
    if all(req["kind"] == "other" for req in requests):
        # nothing here belongs to a gate: the message was cut for no reason and stays whole
        return [{"kind": "other", "text": (message or "").strip(), "action": None, "items": []}]
    return requests


def _nearest_owner(owner: List[int], segs: List[Dict[str, Any]], i: int,
                   pred: Any) -> Optional[int]:
    for j in range(i - 1, -1, -1):
        if pred(segs[j]):
            return owner[j]
    for j in range(i + 1, len(segs)):
        if pred(segs[j]):
            return owner[j]
    return None


def _reply_of(resp: Any, language: str, own_words: bool = False) -> Optional[str]:
    """The words of one part. `own_words`: the model said them or they name what a person wrote
    («WhatsApp», «cepuk.de»), so they are no error of a tool and only a leaked address is cut out."""
    if resp is None:
        return None
    if isinstance(resp, str):
        reply = resp
    else:
        reply = resp.get("reply") if isinstance(resp, dict) else getattr(resp, "reply", None)
    # What a tool said goes through the honesty guard: the machine's own words (error message,
    # class or library name, host, port, traceback) are replaced by plain words of the language
    # of the message. Internal service command names are said plainly everywhere.
    guard = chat_honesty_runtime.strip_model_text if own_words else chat_honesty_runtime.strip_service_text
    reply = guard(str(reply or ""), language)
    reply = chat_honesty_runtime.strip_service_command_names(reply, language)
    for word in BANNED:
        reply = reply.replace(word, "")
    return reply.strip() or None


def _is_failure_statement(part: str, language: str, request_text: str) -> bool:
    """True when the part is the plain sentence of the honesty owner: what failed and what to do."""
    phrase = chat_honesty_runtime.public_failure_phrase(
        language, chat_honesty_runtime.source_of(request_text, language))
    return part.strip().startswith(phrase)


def _human_part(text: str, language: str) -> str:
    """A request its own handler cannot answer is named in plain human words."""
    templates = {
        "ru": "Не смог выполнить просьбу «{text}».",
        "de": "Diese Bitte «{text}» konnte ich nicht ausführen.",
        "en": "I could not do this request: «{text}».",
    }
    return templates.get((language or "ru").strip().lower(), templates["ru"]).format(text=(text or "").strip())


def _execute_request(req: Dict[str, Any], project: str, user_id: str, session_id: str,
                     cpath: str, language: str, show_list: bool = True) -> Optional[str]:
    """Run one request through the handler that handles it as a single message."""
    kind = req["kind"]
    kwargs = dict(raw_msg=req["text"], project=project, user_id=user_id,
                  session_id=session_id, cpath=cpath,
                  now_time_context=foundation_runtime.now_time_context,
                  chat_response=chat_response_runtime.chat_response,
                  add_episode=memory_runtime.add_episode,
                  update_session_summary_if_needed=memory_runtime.update_session_summary_if_needed)
    if kind == "time":
        resp = main_time_runtime.handle_natural_time_question(**kwargs)
    elif kind == "weather":
        resp = weather_runtime.handle_natural_weather_question(**kwargs, ask_the_model=True)
    elif kind == "shopping":
        resp = shopping.handle_shopping_request(req["text"], project, user_id, session_id, cpath,
                                                show_list=show_list)
    elif kind == "other":
        try:
            result = llm_runtime.llm_auto(project, user_id, session_id, cpath, req["text"])
        except Exception:
            return _human_part(req["text"], language)
        reply = result[1] if isinstance(result, (tuple, list)) else getattr(result, "reply", None)
        return _reply_of(reply, language, own_words=True) or _human_part(req["text"], language)
    else:
        return _human_part(req["text"], language)
    return _reply_of(resp, language, own_words=kind == "shopping") or _human_part(req["text"], language)


def execute_multi_request(message: str, project: str, user_id: str,
                          session_id: str, cpath: str) -> Any:
    """One chat response joining the request parts in the order of the requests.

    Returns None when the message has exactly one request, so the existing
    single-request path runs unchanged and stays as fast as today.
    """
    # A slash command («/write files: ...», «/plan») is one atomic command the person
    # wrote on purpose; it must never be cut into several list requests by the splitter.
    if str(message or "").lstrip().startswith("/"):
        return None
    language = shopping.detect_language(message)
    requests = split_requests(message, language)
    if len(requests) < 2:
        return None

    memory_runtime.add_episode(project, "user", message, session_id, user_id, cpath)

    entries: List[Dict[str, Any]] = []
    # When the message has several list requests, each action is stated plainly and
    # the final state is named once at the end; a message with one list request stays as today.
    one_final_list = sum(1 for r in requests if r["kind"] == "shopping") >= 2
    for req in requests:
        if one_final_list and req["kind"] == "shopping" and req.get("action") == "list":
            continue  # the one final statement names the list, this request asked for exactly it
        part = _execute_request(req, project, user_id, session_id, cpath, language,
                                show_list=not one_final_list)
        if part:
            entries.append({"text": part, "asked": req["text"]})
    if one_final_list:
        entries.append({"text": shopping.format_reply({"action": "list", "items": []}, project, user_id, language,
                                                       message=message),
                        "asked": ""})
    if not entries:
        return None

    # The honesty owner says plainly what could not be done, and that statement opens the answer;
    # every part that was answered keeps its place in the order of the message.
    lead = [chat_honesty_runtime.public_failure_phrase(
        language, chat_honesty_runtime.source_of(e["asked"], language)) for e in entries
        if _is_failure_statement(e["text"], language, e["asked"])]
    parts = lead + [e["text"] for e in entries]
    if not parts:
        return None

    return chat_response_runtime.chat_response(
        reply=" ".join(parts),
        mode="chat",
        needs_approval=False,
        actions=[],
        tool_calls=[],
        memory_writes={
            "source": "chat_multi_request",
            "language": language,
            "requests": [r["kind"] for r in requests],
            "executor_called": False,
            "human_confirmation_required": False,
        },
        context_path=cpath,
    )
