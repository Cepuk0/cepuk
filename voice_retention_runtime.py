"""The sliding voice window and the cleanup of the family voice inbox.

The owner keeps, for the future voice key, only the last ``keep_per_person`` clips WITH SPEECH
per person; everything older goes away. Empty/silent clips live one day, a forgotten
``*.normalized.wav`` working copy dies at once, an unsigned clip (no owner could be found) dies by
the general age. Nothing here ever touches the network: this is local family biometry, and a
person's clips are deleted on their own request (or the owner's).

Age is always ``now - mtime`` of the clip itself — the file the owner uploaded.
"""
from __future__ import annotations

import difflib
import json
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cepuk_settings_runtime
import core_context
import family_runtime
import foundation_runtime as fr
from infra.tools import _get_root
from voice_identity_runtime import _AUDIO_EXTS, _CARD_SUFFIX

_DEFAULTS: Dict[str, int] = {"keep_per_person": 30, "webm_max_days": 7, "empty_max_days": 1}
_DAY = 86400.0


def retention_settings(project: str) -> Dict[str, Any]:
    """Limits from the ``voice_retention`` section of project.yaml, same read pattern as
    ``self_check_runtime.self_check_settings``; a missing section gives the defaults 30/7/1."""
    cfg = fr.load_yaml(core_context.project_dir(project) / "project.yaml").get("voice_retention")
    out: Dict[str, Any] = dict(_DEFAULTS)
    if isinstance(cfg, dict):
        for key in out:
            try:
                out[key] = int(cfg[key])
            except (KeyError, TypeError, ValueError):
                pass
    return out


def _root(project: str) -> Path:
    return _get_root(project, "files")


def _walk_clips(project: str, now: float) -> Tuple[Path, List[dict], List[Path]]:
    """Every inbox file that retention decides about.

    Returns ``(root, clips, normalized)``. A clip dict: ``rel``, ``path``, ``age_days``,
    ``size``, ``user_id`` (or None when no card), ``has_speech``. Cards, non-audio files and
    a missing inbox dir are not clips; ``*.normalized.wav`` come out separately.
    """
    root = _root(project)
    inbox = root / "inbox"
    clips: List[dict] = []
    normalized: List[Path] = []
    if not inbox.is_dir():
        return root, clips, normalized
    for path in sorted(inbox.rglob("*")):
        if not path.is_file():
            continue
        name = path.name
        if name.endswith(_CARD_SUFFIX):
            continue
        if name.endswith(".normalized.wav"):
            normalized.append(path)
            continue
        if path.suffix.lower().lstrip(".") not in _AUDIO_EXTS:
            continue
        try:
            st = path.stat()
        except OSError:
            continue
        card = None
        try:
            card = json.loads(path.with_name(path.stem + _CARD_SUFFIX).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            card = None
        user_id = None
        if isinstance(card, dict) and str(card.get("user_id") or "").strip():
            user_id = str(card["user_id"]).strip()
        clips.append({
            "rel": path.relative_to(root).as_posix(),
            "path": path,
            "age_days": (now - st.st_mtime) / _DAY,
            "size": st.st_size,
            "user_id": user_id,
            "has_speech": bool(card.get("has_speech")) if isinstance(card, dict) else False,
        })
    return root, clips, normalized


def plan_cleanup(project: str, now: Optional[float] = None) -> Dict[str, Any]:
    """What the retention rules would delete and keep, without touching the disk.

    ``delete``/``keep`` hold paths relative to the files mount (``inbox/...``) and never list
    cards or non-audio files. A clip with speech keeps its place only while it is among the
    last ``keep_per_person`` of its person AND not older than ``keep_per_person *
    webm_max_days`` days (the window a person of one-clip-per-``webm_max_days`` fills); a
    fresher clip that already fell out still stays up to ``webm_max_days``. ``kept_per_user``
    counts the speech clips kept inside the window; ``freed_bytes`` is the size of ``delete``.
    """
    ts = time.time() if now is None else float(now)
    st = retention_settings(project)
    keep_n = max(0, int(st["keep_per_person"]))
    webm_days = float(st["webm_max_days"])
    empty_days = float(st["empty_max_days"])
    _root_, clips, normalized = _walk_clips(project, ts)

    delete: List[str] = []
    keep: List[str] = []
    freed = 0

    def drop(clip: dict) -> None:
        delete.append(clip["rel"])
        freed_add(clip["size"])

    def freed_add(size: int) -> None:
        nonlocal freed
        freed += int(size or 0)

    for path in normalized:
        delete.append(path.relative_to(_root_).as_posix())
        try:
            freed_add(path.stat().st_size)
        except OSError:
            pass

    by_user: Dict[str, List[dict]] = {}
    for clip in clips:
        if clip["user_id"] is None:
            if clip["age_days"] > webm_days:
                drop(clip)
            else:
                keep.append(clip["rel"])
        elif not clip["has_speech"]:
            if clip["age_days"] > empty_days:
                drop(clip)
            else:
                keep.append(clip["rel"])
        else:
            by_user.setdefault(clip["user_id"], []).append(clip)

    kept_per_user: Dict[str, int] = {}
    window_age = keep_n * webm_days
    for user_id, user_clips in sorted(by_user.items()):
        ordered = sorted(user_clips, key=lambda c: c["age_days"])  # freshest first
        kept = 0
        for rank, clip in enumerate(ordered):
            if rank < keep_n and clip["age_days"] <= window_age:
                keep.append(clip["rel"])
                kept += 1
            elif rank >= keep_n and clip["age_days"] <= webm_days:
                keep.append(clip["rel"])
            else:
                drop(clip)
        kept_per_user[user_id] = kept
    return {"delete": delete, "keep": keep, "freed_bytes": freed, "kept_per_user": kept_per_user}


def run_cleanup(project: str, apply: bool = False, now: Optional[float] = None) -> Dict[str, Any]:
    """The same plan as ``plan_cleanup``; with ``apply=True`` really deletes ``delete`` files
    and the cards lying next to them. Without ``apply`` the disk is untouched."""
    plan = plan_cleanup(project, now=now)
    if not apply:
        return plan
    root = _root(project)
    for rel in plan.get("delete") or []:
        path = root / str(rel)
        try:
            path.unlink()
        except OSError:
            pass
        card = path.with_name(path.stem + _CARD_SUFFIX)
        try:
            card.unlink()
        except OSError:
            pass
    return plan


def delete_for_user(project: str, user_id: str) -> Dict[str, Any]:
    """On a person's request: delete exactly THIS person's clips and cards, whatever their
    age, and return ``{"deleted": n, "freed_bytes": n}``. Unknown user deletes nothing."""
    want = str(user_id or "").strip()
    result = {"deleted": 0, "freed_bytes": 0}
    if not want:
        return result
    _root_, clips, _norm = _walk_clips(project, time.time())
    for clip in clips:
        if clip["user_id"] != want:
            continue
        try:
            clip["path"].unlink()
        except OSError:
            continue
        card = clip["path"].with_name(clip["path"].stem + _CARD_SUFFIX)
        try:
            result["freed_bytes"] += int(card.stat().st_size)
            card.unlink()
        except OSError:
            pass
        result["deleted"] += 1
        result["freed_bytes"] += int(clip["size"] or 0)
    return result


def _mb(nbytes: int) -> str:
    return f"{int(nbytes or 0) / 1024 / 1024:.1f}"


_LIBRARY_TEXTS = {
    "ru": {
        "only_own": "Голосовые записи — очень личное: я удаляю их только по просьбе самого человека "
                    "или хозяина.",
        "whose": "Чьи голосовые записи удалить? Назовите, пожалуйста, имя.",
        "mine_gone": "Удалил ваши голосовые записи: {n} (освободил {mb} МБ).",
        "mine_none": "Ваших голосовых записей у меня нет.",
        "gone": "{name}: удалил голосовые записи, {n} (освободил {mb} МБ).",
        "none_of": "{name}: голосовых записей нет.",
        "kept": "Голосовые записи с речью: {who}.",
        "nobody": "Голосовых записей с речью сейчас нет ни у кого.",
        "window": "Храню последние {keep} на человека, остальные удаляю через {days} дн., пустые — через сутки.",
    },
    "de": {
        "only_own": "Sprachaufnahmen sind sehr persönlich: Ich lösche sie nur, wenn die Person selbst oder "
                    "der Besitzer darum bittet.",
        "whose": "Wessen Sprachaufnahmen soll ich löschen? Bitte den Namen nennen.",
        "mine_gone": "Deine Sprachaufnahmen sind gelöscht: {n} ({mb} MB frei).",
        "mine_none": "Von dir habe ich keine Sprachaufnahmen.",
        "gone": "{name}: Sprachaufnahmen gelöscht, {n} ({mb} MB frei).",
        "none_of": "{name}: keine Sprachaufnahmen vorhanden.",
        "kept": "Sprachaufnahmen mit Gesprochenem: {who}.",
        "nobody": "Zurzeit gibt es von niemandem Sprachaufnahmen mit Gesprochenem.",
        "window": "Ich behalte die letzten {keep} pro Person, ältere lösche ich nach {days} Tagen, "
                  "leere nach einem Tag.",
    },
    "en": {
        "only_own": "Voice recordings are very personal: I delete them only when the person themselves or "
                    "the owner asks.",
        "whose": "Whose voice recordings should I delete? Please tell me the name.",
        "mine_gone": "Deleted your voice recordings: {n} ({mb} MB freed).",
        "mine_none": "I have no voice recordings of you.",
        "gone": "{name}: voice recordings deleted, {n} ({mb} MB freed).",
        "none_of": "{name}: no voice recordings.",
        "kept": "Voice recordings with speech: {who}.",
        "nobody": "There are no voice recordings with speech from anybody right now.",
        "window": "I keep the last {keep} per person, delete older ones after {days} days and empty ones "
                  "after a day.",
    },
}


def _person_meant(project: str, who: str, counts: Dict[str, int]) -> str:
    """The user id behind a name as people say it, in any grammatical case; "" when nobody fits."""
    said = who.casefold()
    ids: Dict[str, str] = {uid.casefold(): uid for uid in counts}
    for uid, entry in family_runtime.members(project).items():
        for name in (uid, (entry or {}).get("name"), (entry or {}).get("name_latin")):
            if str(name or "").strip():
                ids[str(name).strip().casefold()] = uid
    if said in ids:
        return ids[said]
    near = {ids[name] for name in difflib.get_close_matches(said, ids, n=3, cutoff=0.7)}
    return near.pop() if len(near) == 1 else ""


def handle_voice_library_request(slots=None, text: str = "", project: str = "", user_id: str = "",
                                 session_id: str = "", cpath: str = "", language: Optional[str] = None,
                                 **kwargs) -> str:
    """How much of each person's voice is stored and for how long, or — on the person's own
    request — their clips deleted.

    Slot ``action`` = ``delete_mine`` deletes the ASKER's clips; with ``who`` naming someone
    else only the owner is obeyed (``mission_runtime.is_owner``). Anything else is the question.
    """
    slots = slots if isinstance(slots, dict) else {}
    say = _LIBRARY_TEXTS.get(language or cepuk_settings_runtime.language(), _LIBRARY_TEXTS["en"])
    who = str(slots.get("who") or "").strip()
    asker = str(user_id or "").strip()

    counts: Dict[str, int] = {}
    for clip in _walk_clips(project, time.time())[1]:
        if clip["user_id"] and clip["has_speech"]:
            counts[clip["user_id"]] = counts.get(clip["user_id"], 0) + 1

    if str(slots.get("action") or "").strip().lower() == "delete_mine":
        target = _person_meant(project, who, counts) if who else asker
        if target != asker:
            import mission_runtime

            if not mission_runtime.is_owner(project, asker):
                return say["only_own"]
        if not target:
            return say["whose"]
        got = delete_for_user(project, target)
        own = target == asker
        key = ("mine_gone" if own else "gone") if got["deleted"] else ("mine_none" if own else "none_of")
        return say[key].format(name=family_runtime.display_name(project, target, language or ""),
                               n=got["deleted"], mb=_mb(got["freed_bytes"]))

    if asker:
        counts.setdefault(asker, 0)
    kept = retention_settings(project)
    body = say["nobody"] if not any(counts.values()) else say["kept"].format(who=", ".join(
        f"{family_runtime.display_name(project, uid, language or '')}: {n}" for uid, n in sorted(counts.items())))
    return body + " " + say["window"].format(keep=kept["keep_per_person"], days=kept["webm_max_days"])
