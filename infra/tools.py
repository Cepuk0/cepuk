"""The file tools: look, write, move, copy and delete inside the project's own folders."""
from __future__ import annotations

import pathlib
import base64
import re
import shutil
from typing import Optional

from infra.tool_runtime import KEPT_BY_THE_PROGRAM, _get_root, _mounts, kept_from_people, own_name, safe_join

# A file with one of these names can be written from base64 text.
_BINARY_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".pdf", ".zip"}


def _persons_path(project: str, root: pathlib.Path, path: str) -> pathlib.Path:
    """The path inside `root`; refuses what Cepuk keeps for itself (own_name)."""
    p = safe_join(root, path)
    if own_name(project, p):
        raise ValueError(KEPT_BY_THE_PROGRAM)
    return p


def tool_list_dir(project: str, path: str, mount: str = "files") -> str:
    root = _get_root(project, mount)
    p = _persons_path(project, root, path)
    if not p.exists() or not p.is_dir():
        raise ValueError("Not a directory")
    items = sorted([x.name + ("/" if x.is_dir() else "") for x in p.iterdir() if not own_name(project, x)])
    return "\n".join(items)


def what_is_there(project: str, path: str, mount: str = "files", limit: int = 40) -> str:
    """What the nearest existing folder above a missing path holds, for a model that misspelt a
    name; "" when it may not be shown."""
    try:
        root = _get_root(project, mount).resolve()
        p = _persons_path(project, root, path)
        while p != root and not p.is_dir():
            p = p.parent
        names = tool_list_dir(project, p.relative_to(root).as_posix(), mount).split("\n")
    except (OSError, ValueError):
        return ""
    more = f" and {len(names) - limit} more" if len(names) > limit else ""
    where = p.relative_to(root).as_posix()
    return f"{where}: " + ", ".join(n for n in names[:limit] if n) + more if names[0] else f"{where}: empty"


def _maybe_decode_base64_for_binary(path: str, content: str) -> Optional[bytes]:
    ext = pathlib.Path(path).suffix.lower()
    if ext not in _BINARY_EXTS:
        return None
    s = (content or "").strip()
    if not s:
        return b""
    if s.startswith("base64:"):
        s = s.split(":", 1)[1].strip()
    if "content-type" in s.lower() or "application/json" in s.lower():
        return None
    if any(c.isspace() for c in s):
        s = "".join(s.split())
    if not re.fullmatch(r"[A-Za-z0-9+/=]+", s or ""):
        return None
    try:
        return base64.b64decode(s, validate=True)
    except Exception:
        return None


def tool_write_file(project: str, path: str, content: str, mount: str = "files", max_chars: int = 200000) -> str:
    if (mount or "files").strip().lower() != "files":
        raise ValueError("write_file allowed only in mount=files")
    root = _get_root(project, "files")
    p = _persons_path(project, root, path)
    p.parent.mkdir(parents=True, exist_ok=True)

    b = _maybe_decode_base64_for_binary(path, content)
    if b is not None:
        p.write_bytes(b)
        return f"WROTE files:{path} ({len(b)} bytes)"

    text = content or ""
    if len(text) > max_chars:
        raise ValueError(f"The text is too long for one file: {len(text)} characters, the limit is {max_chars}")
    p.write_text(text, encoding="utf-8")
    return f"WROTE files:{path} ({len(text)} chars)"


def tool_delete_file(project: str, path: str, mount: str = "files") -> str:
    if (mount or "files").strip().lower() != "files":
        raise ValueError("delete_file allowed only in mount=files")
    root = _get_root(project, "files")
    p = _persons_path(project, root, path)
    if not p.is_file():
        raise ValueError("Not a file")
    p.unlink()
    return f"DELETED_FILE files:{path}"


def tool_mkdir(project: str, path: str, mount: str = "files") -> str:
    if (mount or "files").strip().lower() != "files":
        raise ValueError("mkdir allowed only in mount=files")
    root = _get_root(project, "files")
    p = _persons_path(project, root, path)
    p.mkdir(parents=True, exist_ok=True)
    return f"MKDIR files:{path}"


def tool_delete_dir(project: str, path: str, mount: str = "files") -> str:
    if (mount or "files").strip().lower() != "files":
        raise ValueError("delete_dir allowed only in mount=files")
    root = _get_root(project, "files")
    p = _persons_path(project, root, path)
    if not p.is_dir():
        raise ValueError("Not a directory")
    if any(p.iterdir()):
        raise ValueError("Directory not empty")
    p.rmdir()
    return f"DELETED_DIR files:{path}"


def tool_move_file(project: str, src: str, dst: str, mount: str = "files") -> str:
    if (mount or "files").strip().lower() != "files":
        raise ValueError("move_file allowed only in mount=files")
    root = _get_root(project, "files")
    p_src = _persons_path(project, root, src)
    p_dst = _persons_path(project, root, dst)
    if not p_src.exists() or not p_src.is_file():
        raise ValueError("Source not a file")
    p_dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(p_src), str(p_dst))
    return f"MOVED files:{src} -> files:{dst}"


def tool_copy_file(project: str, src: str, dst: str, src_mount: str = "app", dst_mount: str = "files") -> str:
    sm = (src_mount or "app").strip().lower()
    dm = (dst_mount or "files").strip().lower()

    if dm != "files":
        raise ValueError("copy_file destination must be mount=files")
    # The owner's points (desktop:, documents:) are copy sources too; the sandbox
    # itself and any unknown mount are not. Unconfigured points fail on lookup.
    if sm == "files" or sm not in _mounts(project):
        raise ValueError("copy_file source must be mount=app or mount=project")

    src_root = _get_root(project, sm)
    dst_root = _get_root(project, "files")

    p_src = _persons_path(project, src_root, src)
    if kept_from_people(project, p_src):
        raise ValueError(KEPT_BY_THE_PROGRAM)
    if not p_src.exists() or not p_src.is_file():
        raise ValueError("Source not a file")

    p_dst = _persons_path(project, dst_root, dst)
    p_dst.parent.mkdir(parents=True, exist_ok=True)

    data = p_src.read_bytes()
    p_dst.write_bytes(data)
    return f"COPIED {sm}:{src} -> files:{dst} ({len(data)} bytes)"


