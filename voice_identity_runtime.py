"""Identity card for every family voice clip: who brought it, when, how long, what was said.

Local family biometry only. This module reads and writes the disk next to the clip and reads the
project's own ``episodes`` table; it NEVER uses the network — no ``requests`` here at all, so a
clip's identity never leaves the house.

The card is a tiny ``<clip>.card.json`` that lives beside the recording, e.g.
``inbox/2026-11-20/voice_1.webm`` gets ``inbox/2026-11-20/voice_1.card.json``. The signature is
about the DEVICE/entry, not a verified voice: ``identity_source`` is always ``"устройство"``
(a tablet is a child's device, but an adult can speak into it).
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from infra.tools import _get_root

# The signature records the device/entry, never a recognized voice.
IDENTITY_SOURCE = "устройство"
_CARD_SUFFIX = ".card.json"
# audio extensions, mirroring attachments_runtime._get_file_type so a card never reads as audio
_AUDIO_EXTS = {"ogg", "oga", "opus", "mp3", "wav", "m4a", "webm", "flac"}


def _card_path(root: Path, rel_path: str) -> Path:
    return (root / rel_path).with_name(Path(rel_path).stem + _CARD_SUFFIX)


def _payload(user_id, has_speech, text, duration, ts) -> dict:
    return {
        "user_id": user_id,
        "identity_source": IDENTITY_SOURCE,
        "ts": int(time.time()) if ts is None else int(ts),
        "duration_s": duration,
        "text": text,
        "has_speech": bool(has_speech),
    }


def write_card(project: str, rel_path: str, user_id: str, has_speech: bool,
               text: str = "", duration: float | None = None, ts: int | None = None) -> str:
    """Write the identity card next to the clip and return its path relative to the files mount."""
    root = _get_root(project, "files")
    card = _card_path(root, rel_path)
    card.parent.mkdir(parents=True, exist_ok=True)
    card.write_text(json.dumps(_payload(user_id, has_speech, text, duration, ts), ensure_ascii=False),
                    encoding="utf-8")
    return card.relative_to(root).as_posix()


def read_card(project: str, rel_path: str) -> dict | None:
    """The stored card for a signed clip, or None when there is no card or it cannot be read."""
    card = _card_path(_get_root(project, "files"), rel_path)
    try:
        return json.loads(card.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _episode_for_file(conn, rel: str):
    return conn.execute(
        "SELECT ts, user_id, content FROM episodes WHERE meta_text = ? ORDER BY ts DESC LIMIT 1",
        ("files:" + rel,),
    ).fetchone()


def recover_cards(project: str) -> dict:
    """Re-sign old clips that have no card from their upload episode.

    Walks audio files under ``files/inbox`` that have no card, looks up an episode whose
    ``meta_text`` is ``files:<rel path>`` (the same key ``context_runtime._upload_episode_transcript``
    reads) and signs the clip with that episode's ``user_id``/``ts``/``content``. A clip with no card
    and no episode stays unsigned and is counted. Returns ``{"restored": int, "unsigned": int}``.
    """
    root = _get_root(project, "files")
    inbox = root / "inbox"
    restored = 0
    unsigned = 0
    if not inbox.is_dir():
        return {"restored": restored, "unsigned": unsigned}

    from infra.db import db_conn

    conn = db_conn(project)
    try:
        for path in sorted(inbox.rglob("*")):
            if not path.is_file():
                continue
            name = path.name
            if name.endswith(_CARD_SUFFIX) or name.endswith(".normalized.wav"):
                continue
            if path.suffix.lower().lstrip(".") not in _AUDIO_EXTS:
                continue
            card = path.with_name(path.stem + _CARD_SUFFIX)
            if card.exists():
                continue
            rel = path.relative_to(root).as_posix()
            row = _episode_for_file(conn, rel)
            if row is None:
                unsigned += 1
                continue
            card.parent.mkdir(parents=True, exist_ok=True)
            card.write_text(json.dumps(_payload(row["user_id"], True, row["content"] or "", None, row["ts"]),
                                       ensure_ascii=False), encoding="utf-8")
            restored += 1
    finally:
        conn.close()
    return {"restored": restored, "unsigned": unsigned}
