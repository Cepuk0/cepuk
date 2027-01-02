#!/usr/bin/env python3
"""Receives files and voice messages from the chat page."""

from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, PlainTextResponse

from foundation_runtime import DEFAULT_CONTEXT_PATH, DEFAULT_SESSION_ID, DEFAULT_USER_ID, OWNER_USER_ID
from infra.tools import _get_root, safe_join
from main_time_runtime import defer_session_summary_update, flush_pending_behind_the_talk, flush_pending_session_summary_updates
from memory_runtime import add_episode, update_session_summary_if_needed
import voice_identity_runtime

router = APIRouter()

# FastAPI gives every real request its own BackgroundTasks; the default is the fallback
# for direct calls outside the framework (tests).
_DEFAULT_BACKGROUND = BackgroundTasks()


def _retryable_error(error) -> bool:
    # any recognition failure whose reason is not silence: the clip stays on the disk, so the page
    # can ask for the same file again instead of making the person repeat the words; only silence
    # (nothing was said on the clip) is dropped without a retry
    import stt_runtime

    return bool(error) and stt_runtime.error_reason(error) not in (None, "silence")


def _defer_upload_summary(project, session_id, user_id, context_path, background):
    # The answer is formed without waiting for the summary work; the update stays the
    # same work, remembered here and run after the response (the fast-answer pattern).
    defer_session_summary_update(update_session_summary_if_needed, project, session_id, user_id, context_path, words_follow=background is not None)
    if background is not None:
        background.add_task(flush_pending_behind_the_talk)
    else:
        flush_pending_session_summary_updates()


@router.post("/v1/upload", response_class=PlainTextResponse)
async def upload_file(
    file: UploadFile = File(...),
    project: str = Form(...),
    path: str = Form(...),
    user_id: str = Form(DEFAULT_USER_ID),
    session_id: str = Form(DEFAULT_SESSION_ID),
    context_path: str = Form(DEFAULT_CONTEXT_PATH),
    language: str = Form(""),
    duration: float = Form(0.0),
    phone: bool = Form(False),
    background: BackgroundTasks = _DEFAULT_BACKGROUND,
):
    if phone is True and user_id == DEFAULT_USER_ID:
        user_id = OWNER_USER_ID  # as in the chat: else its words are not found there and the clip is heard again
    # enforce mount=files
    root = _get_root(project, "files")
    p = safe_join(root, path)
    p.parent.mkdir(parents=True, exist_ok=True)

    data = await file.read()
    if len(data) > 50 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="File too large (>50MB)")

    p.write_bytes(data)
    upload_line = f"[upload] {file.filename} -> files:{path} ({len(data)} bytes)"

    import attachments_runtime

    if attachments_runtime._get_file_type(path) == "audio":
        # a question waiting for this person (an open plan or a note question) makes the next
        # words an answer: a one-word «ага» on a clip is then kept instead of dropped as filler
        import action_status_runtime
        import context_runtime
        import stt_runtime

        expecting_answer = action_status_runtime.get_last_executable_action_set_id(
            project, session_id, user_id, context_path) is not None
        # a clip under 2 s is asked for in the language of the person first: on one word
        # Whisper's own guessing turns «Да» into «Duck» and answers in the wrong language
        clip_language = stt_runtime.language_for_clip(
            language or None, duration or None,
            context_runtime.conversation_language(project, "", user_id, session_id, context_path))

        # the transcription call is blocking, so it runs off the event loop: another
        # request on the same server must be answered while it is mid-flight
        read = await run_in_threadpool(
            lambda: attachments_runtime.read_attachment(
                project, path, language=clip_language, duration=duration or None,
                expecting_answer=expecting_answer)
        )
        transcript = read.get("transcript") or ""
        error = read.get("error")

        if error == stt_runtime.NO_SPEECH_ERROR:
            # nothing was said on this clip: the live mode drops it silently — the file is kept,
            # but no phrase enters the chat: no episode, no chat message, no chat job, no summary
            voice_identity_runtime.write_card(project, path, user_id, False, "", duration or None)
            return JSONResponse(content={
                "ok": True,
                "name": file.filename,
                "path": f"files:{path}",
                "kind": "audio",
                "transcript": "",
                "language": read.get("language"),
                "error": error, "error_reason": stt_runtime.error_reason(error),
                "dropped": True,
            })

        if transcript:
            # one voice clip = one human turn: the recognized words go to memory as the person's
            # message and the file lives only in meta_text; no «Uploaded to …» service episode
            add_episode(project, "user", transcript, session_id, user_id, context_path,
                        meta_text=f"files:{path}")
        voice_identity_runtime.write_card(project, path, user_id, bool(transcript), transcript, duration or None)
        _defer_upload_summary(project, session_id, user_id, context_path, background)
        answer = {
            "ok": True,
            "name": file.filename,
            "path": f"files:{path}",
            "kind": "audio",
            "transcript": transcript,
            "language": read.get("language"),
            "error": read.get("error"),
        }
        reason = stt_runtime.error_reason(error)
        if reason:
            answer["error_reason"] = reason
        if _retryable_error(error):
            answer["retryable"] = True
        return JSONResponse(content=answer)

    add_episode(project, "user", upload_line, session_id, user_id, context_path)
    add_episode(project, "assistant", f"Uploaded to files:{path} ({len(data)} bytes).", session_id, user_id, context_path)
    _defer_upload_summary(project, session_id, user_id, context_path, background)
    return f"UPLOADED files:{path} ({len(data)} bytes)"


@router.post("/v1/upload/retry", response_class=PlainTextResponse)
async def upload_retry(
    project: str = Form(...),
    path: str = Form(...),
    user_id: str = Form(DEFAULT_USER_ID),
    session_id: str = Form(DEFAULT_SESSION_ID),
    context_path: str = Form(DEFAULT_CONTEXT_PATH),
    background: BackgroundTasks = _DEFAULT_BACKGROUND,
):
    # the person must not speak again: the clip of a failed upload is still on the disk, so
    # the heavy part — the recognition — is repeated by us over the same stored file
    rel = path[len("files:"):] if path.startswith("files:") else path

    import attachments_runtime

    read = await run_in_threadpool(lambda: attachments_runtime.read_attachment(project, rel))
    transcript = read.get("transcript") or ""
    error = read.get("error")
    voice_identity_runtime.write_card(project, rel, user_id, bool(transcript), transcript)
    name = Path(rel).name
    answer = {
        "ok": True,
        "name": name,
        "path": f"files:{rel}",
        "kind": "audio",
        "transcript": transcript,
        "language": read.get("language"),
        "error": error,
    }

    if transcript:
        add_episode(project, "user", transcript, session_id, user_id, context_path,
                    meta_text=f"files:{rel}")
        _defer_upload_summary(project, session_id, user_id, context_path, background)
        return JSONResponse(content=answer)

    import stt_runtime

    reason = stt_runtime.error_reason(error)
    if reason:
        answer["error_reason"] = reason
    if _retryable_error(error):
        answer["retryable"] = True
    elif error == stt_runtime.NO_SPEECH_ERROR:
        answer["dropped"] = True
    return JSONResponse(content=answer)


def register_upload_routes(app_obj):
    app_obj.include_router(router)
