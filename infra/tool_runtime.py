#!/usr/bin/env python3
"""Where files live (the mounts and the paths allowed in them) and the call to the local model."""
import contextlib
import json
import os
import pathlib
from typing import Any, Dict, List, Optional

import requests

from core_context import APP_ROOT, PROJECTS_ROOT, project_dir


def _owner_mount_roots(project: str) -> Dict[str, pathlib.Path]:
    """The owner's points from projects/<project>/sandbox_mounts.json, e.g.
    {"desktop": "~/Desktop"}. A missing or unreadable file simply means
    nothing is configured. Hidden roots ("/.../.x"), system roots like "/" or
    "/etc", relative paths and the sandbox mount names are never added."""
    out: Dict[str, pathlib.Path] = {}
    try:
        raw = json.loads((project_dir(project) / "sandbox_mounts.json").read_text(encoding="utf-8"))
    except Exception:
        return out
    if not isinstance(raw, dict):
        return out
    for key, value in raw.items():
        name = str(key).strip().lower()
        if not name or name in ("files", "project", "app"):
            continue
        path = str(value or "").strip()
        if not path or not os.path.isabs(path):
            continue
        try:
            resolved = pathlib.Path(path).resolve()
        except Exception:
            continue
        if any(p.startswith(".") for p in resolved.parts):
            continue
        if str(resolved) in ("/", "/etc"):
            continue
        out[name] = resolved
    return out


def _mounts(project: str) -> Dict[str, pathlib.Path]:
    pdir = project_dir(project)
    roots: Dict[str, pathlib.Path] = {
        "files": (pdir / "files").resolve(),
        "project": pdir.resolve(),
        "app": pathlib.Path(__file__).resolve().parent.parent.resolve(),
    }
    for name, root in _owner_mount_roots(project).items():
        roots.setdefault(name, root)
    return roots


def _reject_relpath(rel_path: str) -> str:
    rp = (rel_path or "").strip().replace("\\", "/")
    if rp.startswith("/"):
        raise ValueError("Absolute paths not allowed")
    if "\x00" in rp:
        raise ValueError("Invalid path")
    parts = [p for p in rp.split("/") if p not in ("", ".")]
    if any(p == ".." for p in parts):
        raise ValueError("Path traversal not allowed")
    if any(p.startswith(".") for p in parts):
        raise ValueError("Hidden paths not allowed")
    return "/".join(parts)


def _has_symlink_component(root: pathlib.Path, rel_posix: str) -> bool:
    cur = root
    if not rel_posix:
        return False
    for part in rel_posix.split("/"):
        cur = cur / part
        try:
            if cur.exists() and cur.is_symlink():
                return True
        except Exception:
            return True
    return False


# Used only when both the env OLLAMA_URL and models.llm of the settings are empty.
OLLAMA_DEFAULT_URL = "http://127.0.0.1:11434"
DEFAULT_MODEL = os.environ.get("OLLAMA_MODEL", "qwen3:8b")


def ollama_base_url() -> str:
    """The address of Ollama, read at the moment of the call.

    Order: a non-blank ``OLLAMA_URL`` from the environment, then ``models.llm`` from the
    settings, then ``OLLAMA_DEFAULT_URL``. A blank ``OLLAMA_URL`` never wins: it once
    turned into the address ``http:// /api/chat``."""
    raw = os.environ.get("OLLAMA_URL", "").strip()
    if raw:
        return raw
    try:
        import cepuk_settings_runtime
        cfg = str(cepuk_settings_runtime.model_url("llm") or "").strip()
    except Exception:
        cfg = ""
    return cfg or OLLAMA_DEFAULT_URL


# Ollama defaults to a 4096-token window and silently truncates the prompt start
# (system prompt with memory). Every call goes through ollama_chat, so set it here.
DEFAULT_NUM_CTX = 16384


def ollama_num_ctx() -> int:
    """The size of the model's window: env OLLAMA_NUM_CTX, then the active profile, then
    DEFAULT_NUM_CTX (also when the profile is unknown or names no window)."""
    raw = os.environ.get("OLLAMA_NUM_CTX", "").strip()
    if raw:
        try:
            value = int(raw)
        except ValueError:
            value = 0
        if value > 0:
            return value
    try:
        import model_profile_runtime
        profile_ctx = model_profile_runtime.active_profile().get("num_ctx")
    except Exception:
        profile_ctx = None
    if isinstance(profile_ctx, int) and profile_ctx > 0:
        return profile_ctx
    return DEFAULT_NUM_CTX


def resolve_chat_model(requested: Optional[str] = None) -> str:
    """The model for an ordinary answer: the one asked for, then env OLLAMA_MODEL, then
    the model of the active profile, then DEFAULT_MODEL."""
    if requested:
        return requested
    env_model = os.environ.get("OLLAMA_MODEL", "").strip()
    if env_model:
        return env_model
    try:
        import model_profile_runtime
        profile_model = model_profile_runtime.active_profile().get("model")
    except Exception:
        profile_model = None
    if profile_model:
        return profile_model
    return DEFAULT_MODEL


def _get_root(project: str, mount: str) -> pathlib.Path:
    m = (mount or "files").strip().lower()
    mounts = _mounts(project)
    if m not in mounts:
        raise ValueError(f"Invalid mount: {m}. Allowed: {sorted(mounts.keys())}")
    return mounts[m]


def safe_join(root: pathlib.Path, rel_path: str) -> pathlib.Path:
    rp = _reject_relpath(rel_path)
    root_res = root.resolve()
    p = (root_res / rp).resolve()
    try:
        p.relative_to(root_res)
    except Exception:
        raise ValueError("Path escapes sandbox")
    if _has_symlink_component(root_res, rp):
        raise ValueError("Symlinks not allowed in sandbox paths")
    return p


def _binary_note(name: str, size: int) -> str:
    return f"[binary file {name}, {size} bytes: not readable as text]"


# What Cepuk itself keeps at the top of `files`, next to the files of the person: notes,
# the shopping list, the mind, caches. A person changes it by asking for the thing itself
# ("delete the note"), never as a file, so the file tools neither list nor change it.
OWN_NAMES = frozenset({"mind", "private", "voice", "weather", "cleaning",
                       "notes.json", "shopping_list.txt", "lab_status.json", "sell_network.jsonl"})
KEPT_BY_THE_PROGRAM = "Kept by the program"


def own_name(project: str, path: pathlib.Path) -> str:
    """The name from OWN_NAMES a resolved path lies in, "" for a file of the person."""
    try:
        parts = path.relative_to(_get_root(project, "files").resolve()).parts
    except ValueError:
        return ""
    name = parts[0].casefold() if parts else ""  # Windows and macOS ignore the case
    return name if name in OWN_NAMES else ""


# What may be read in the folder of the program: its code and its documents. Settings and data
# hold tokens and private things, so a kind of file that is not named here stays closed.
_PROGRAM_TEXTS = frozenset({".py", ".md", ".html", ".css", ".js", ".sh", ".ps1", ".txt"})


def kept_from_people(project: str, path: pathlib.Path) -> bool:
    """True for a resolved path nobody may read through Cepuk: what it keeps private, the memory,
    the settings and the keys. The files of the person and the owner's points stay open."""
    if path.is_relative_to(_get_root(project, "files").resolve()):
        return own_name(project, path) in ("private", "voice")
    if path.is_relative_to(PROJECTS_ROOT.resolve()) or path.is_relative_to(project_dir(project).resolve()):
        return True
    if path.is_relative_to(APP_ROOT):
        inside = path.relative_to(APP_ROOT)
        return (path.suffix.lower() not in _PROGRAM_TEXTS and path.name not in ("LICENSE", "NOTICE")
                or any(part.startswith(".") for part in inside.parts))
    return False


def tool_read_file(project: str, path: str, mount: str = "files", max_bytes: int = 20000) -> str:
    root = _get_root(project, mount)
    p = safe_join(root, path)
    if kept_from_people(project, p):
        raise ValueError(KEPT_BY_THE_PROGRAM)
    if not p.exists() or not p.is_file():
        raise ValueError("Not a file")

    # lazy import: attachments_runtime imports infra.tools, which imports this module
    import attachments_runtime

    kind = attachments_runtime._get_file_type(path)
    if kind == "text":
        return p.read_bytes()[:max_bytes].decode("utf-8", errors="replace")
    if kind == "unsupported":
        head = p.read_bytes()[:max(8192, max_bytes)]
        if not attachments_runtime.looks_binary(path, head):
            # An unknown extension is not a binary: a settings or code file without
            # a known suffix still has to read as text. Known containers and magic
            # signatures stay binary even when their head has no zero bytes.
            return head[:max_bytes].decode("utf-8", errors="replace")
    if mount == "files":
        out = attachments_runtime.read_attachment(project, path, max_chars=max_bytes)
        if out.get("ok"):
            return out.get("text") or ""
    return _binary_note(p.name, p.stat().st_size)


def merge_system_messages(messages: List[Dict[str, str]]) -> List[Dict[str, str]]:
    """Join all system messages into ONE leading system message (order kept).

    Some chat templates (e.g. Qwen3-Coder in Ollama) keep only the first system message and silently drop the
    rest, which removed the protocol and the whole memory context from every prompt.
    """
    systems = [m.get("content") or "" for m in messages if m.get("role") == "system"]
    rest = [m for m in messages if m.get("role") != "system"]
    return ([{"role": "system", "content": "\n\n".join(systems)}] if systems else []) + rest


def ollama_chat(messages: List[Dict[str, str]], model: Optional[str] = None, num_predict: Optional[int] = None,
                temperature: Optional[float] = None, form: Optional[Dict[str, Any]] = None) -> str:
    """One answer of the model. `form` is a JSON schema the answer has to fit."""
    import game_mode_runtime

    game_mode_runtime.refuse_while_playing()
    from progress_runtime import report_step
    report_step("think")
    model = resolve_chat_model(model)
    # Reflect mode (answer_provenance_runtime.REFLECT_TEMPERATURE) samples hotter than an
    # ordinary answer; without an explicit temperature nothing changes: the usual 0.3.
    options = {"temperature": 0.3 if temperature is None else float(temperature), "num_ctx": ollama_num_ctx()}
    if num_predict:
        options["num_predict"] = int(num_predict)
    payload = {"model": model, "messages": merge_system_messages(messages), "stream": False, "options": options}
    if form:
        payload["format"] = form
    import cepuk_settings_runtime
    import model_profile_runtime

    family = model_profile_runtime.active_profile()["family"]
    think = cepuk_settings_runtime.get("model_think")
    if think is False or (family != "own_server" and think is not True):
        # Without the top-level key `think` a model that can think writes a hidden chain of
        # thought first; on a home computer that takes longer than the answer itself.
        payload["think"] = False
    if family != "own_server":
        payload["keep_alive"] = "30m"
    timeout = 600 if family == "cpu" else 180
    url = ollama_base_url()
    import prompt_start_runtime
    with prompt_start_runtime.around(url, payload) if family == "cpu" else contextlib.nullcontext():
        r = requests.post(f"{url}/api/chat", json=payload, timeout=timeout)
    r.raise_for_status()
    data = r.json()
    return data["message"]["content"]
