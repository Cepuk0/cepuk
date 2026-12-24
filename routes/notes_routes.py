"""The notes page and the API behind it.

The page shows the notes of the project as the person reads them: titles by date, the newest
on top, a title opens the text, the text is edited in a field and saved with «Сохранить». The
page is self-contained for a phone: it downloads nothing and asks only its own routes.

Nothing here invents a note. The page and the API show only what notes_runtime really stores;
an id that is not in the data gets plain words in the language of the request, guarded the same
way the chat answers are guarded (chat_honesty_runtime.strip_service_text). The project is the
one the request names, else the one this run prepared (foundation_runtime._p).
"""
from __future__ import annotations

import json
from html import escape
from typing import Any, Dict, Optional
from urllib.parse import quote

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

import chat_honesty_runtime
import home_page_runtime
import notes_runtime
from api_models import NotesSaveRequest
from foundation_runtime import _p

router = APIRouter()

# The honest words when the person asks for a note that is not in the data. These are the only
# wording this module has: the note itself is taken from notes_runtime, never invented.
MISSING_NOTE = {
    "ru": "Заметки с таким номером нет: посмотрите список заметок.",
    "de": "Eine Notiz mit dieser Nummer fehlt: schauen Sie die Liste der Notizen nach.",
    "en": "The note with that number is not found: look at the list of notes.",
}

NOTE_KEYS = ("id", "title", "text", "author", "created_at")

# The words of the page itself, in the language of the household or of this visit.
PAGE_WORDS = {
    "ru": {"title": "Заметки", "save": "Сохранить", "saved": "Сохранено", "failed": "Не сохранилось, попробуй ещё раз",
           "empty": "Заметок пока нет. Скажи мне в чате «запиши заметку…», и она появится здесь.",
           "which": "Какая из них?"},
    "de": {"title": "Notizen", "save": "Speichern", "saved": "Gespeichert", "failed": "Nicht gespeichert, versuch es noch einmal",
           "empty": "Noch keine Notizen. Sag mir im Chat „Schreib eine Notiz …“, dann steht sie hier.",
           "which": "Welche davon?"},
    "en": {"title": "Notes", "save": "Save", "saved": "Saved", "failed": "Not saved, please try again",
           "empty": "No notes yet. Tell me in the chat “write a note…”, and it will be here.",
           "which": "Which one?"},
}


def _note_json(note: Dict[str, Any], language: str) -> Dict[str, Any]:
    """One note as the person sees it: the stored fields, the text through the chat guard."""
    out = {}
    for key in NOTE_KEYS:
        value = note.get(key)
        if key == "text":
            value = notes_runtime.human_text(str(value or ""), language)
        out[key] = value
    return out


def _reply(text: str, language: str) -> str:
    """A sentence the person reads: guarded the same way as a chat answer."""
    lang = chat_honesty_runtime.language_of(text)
    return chat_honesty_runtime.strip_service_text(text, lang)


def _missing_reply(language: str) -> str:
    lang = chat_honesty_runtime.template_language(language)
    return _reply(MISSING_NOTE.get(lang, MISSING_NOTE["en"]), lang)


def _page(project: str, chosen: Optional[Dict[str, Any]], lang: str = "ru") -> str:
    words = PAGE_WORDS[chat_honesty_runtime.template_language(lang)]
    notes = notes_runtime.list_notes(project)
    links = "".join(
        f'<li><a href="/notes?project={quote(project)}&note={quote(str(n.get("id")))}">'
        f'{escape(str(n.get("title") or ""))}</a></li>'
        for n in notes
    )
    if not notes:
        return home_page_runtime.document_page(
            words["title"], f'<section><p>{escape(words["empty"])}</p></section>', lang)
    open_note = chosen or notes[0]
    path = f"/v1/notes/{quote(str(open_note.get('id')))}"
    body = (
        f'<section><ul>{links}</ul></section>'
        f'<section><h2>{escape(str(open_note.get("title") or ""))}</h2>'
        f'<form method="post" action="{path}">'
        f'<textarea id="text" rows="8">{escape(str(open_note.get("text") or ""))}</textarea>'
        f'<button type="submit">{escape(words["save"])}</button></form>'
        f'<p id="message" class="time" role="status"></p></section>'
    )
    said = json.dumps({"project": project, "saved": words["saved"], "failed": words["failed"]},
                      ensure_ascii=False).replace("<", "\\u003c")
    script = (
        'const W=' + said + ',f=document.querySelector("form"),m=document.getElementById("message");'
        'f.addEventListener("submit",async e=>{e.preventDefault();m.textContent="";try{'
        'const r=await fetch(f.action,{method:"post",headers:{"content-type":"application/json"},'
        'body:JSON.stringify({text:document.getElementById("text").value,project:W.project})});'
        'const j=await r.json();m.textContent=r.ok?(j.reply||W.saved):W.failed;'
        '}catch(_){m.textContent=W.failed;}});'
    )
    return home_page_runtime.document_page(words["title"], body, lang, script)


def register_notes_routes(app_obj):
    @router.get("/notes", response_class=HTMLResponse)
    def notes_page(request: Request, project: Optional[str] = None, note: Optional[str] = None):
        p = _p(project)
        notes = notes_runtime.list_notes(p)
        chosen = None
        if note is not None:
            chosen = next((n for n in notes if str(n.get("id")) == str(note)), None)
        lang = home_page_runtime.page_language(p, request.headers.get("accept-language"),
                                               request.query_params.get("lang"),
                                               request.cookies.get(home_page_runtime.LANGUAGE_COOKIE))
        return _page(p, chosen, lang)

    @router.get("/v1/notes")
    def notes_list(project: Optional[str] = None):
        p = _p(project)
        notes = notes_runtime.list_notes(p)
        language = chat_honesty_runtime.language_of(" ".join(str(n.get("title") or "") for n in notes))
        return [_note_json(n, language) for n in notes]

    @router.get("/v1/notes/{title}")
    def one_note(title: str, project: Optional[str] = None):
        p = _p(project)
        found = notes_runtime.get_note(p, title)
        if not found:
            return {"reply": _missing_reply(chat_honesty_runtime.language_of(title))}
        language = chat_honesty_runtime.language_of(str(found.get("title") or ""))
        if found.get("ask"):
            titles = [str(n.get("title") or "") for n in notes_runtime.list_notes(p)
                      if str(n.get("id")) in [str(x) for x in found["ask"]]]
            words = PAGE_WORDS[chat_honesty_runtime.template_language(language)]["which"]
            return {"reply": f"{words} {', '.join(titles)}"}
        return _note_json(found, language)

    @router.post("/v1/notes/{note_id}")
    def save_note(note_id: str, req: NotesSaveRequest):
        p = _p(req.project)
        language = chat_honesty_runtime.language_of(req.text)
        stored = notes_runtime.update_note(p, note_id, req.text)
        if not stored:
            return {"reply": _missing_reply(language)}
        return _note_json(stored, language)

    app_obj.include_router(router)
