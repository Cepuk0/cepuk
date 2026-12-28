#!/usr/bin/env python3
"""Brings the actions a model wrote to the one shape the tools accept."""
from core_context import within_files


def _normalize_plan_path(path: str) -> str:
    path = str(within_files(path) or "").strip().replace("\\\\", "/")
    while path.startswith("../"):
        path = path[3:]

    if path in ("./files", "files", "/files", "files:"):
        return "."
    if path in ("./project", "project", "/project", "project:"):
        return "."
    if path in ("./app", "app", "/app", "app:"):
        return "."

    if path.startswith("./files/"):
        path = path[len("./files/"):]
    elif path.startswith("files/"):
        path = path[len("files/"):]
    elif path.startswith("files:"):
        path = path[len("files:"):].lstrip("/")
    elif path.startswith("./project/"):
        path = path[len("./project/"):]
    elif path.startswith("project/"):
        path = path[len("project/"):]
    elif path.startswith("project:"):
        path = path[len("project:"):].lstrip("/")
    elif path.startswith("./app/"):
        path = path[len("./app/"):]
    elif path.startswith("app/"):
        path = path[len("app/"):]
    elif path.startswith("app:"):
        path = path[len("app:"):].lstrip("/")

    if path.startswith("./"):
        path = path[2:]

    while "//" in path:
        path = path.replace("//", "/")

    return path.strip("/")


INVENTED_HISTORY_SOURCE_FILES = {
    "recent_messages.txt",
    "last_messages.txt",
    "chat_history.txt",
    "conversation_history.txt",
    "message_history.txt",
    "history.txt",
}


def _looks_like_invented_history_source_action(action: dict) -> bool:
    if not isinstance(action, dict):
        return False

    name = str(action.get("name") or action.get("tool") or "").strip()
    if name != "read_file":
        return False

    args = action.get("args") or {}
    if not isinstance(args, dict):
        return False

    path = str(args.get("path") or "").strip().replace("\\", "/")
    base = path.rsplit("/", 1)[-1].lower()

    return base in INVENTED_HISTORY_SOURCE_FILES


def _normalize_plan_actions(raw_actions, user_message: str = "", explicit_mount: str = ""):
    out = []
    if not isinstance(raw_actions, list):
        return out

    for a in raw_actions:
        if not isinstance(a, dict):
            continue

        if "name" in a and isinstance(a.get("args"), dict):
            name = str(a.get("name") or "").strip()
            args = dict(a.get("args") or {})
        else:
            name = str(a.get("tool") or a.get("name") or "").strip()
            args = {}
            for k, v in a.items():
                if k in ("tool", "name"):
                    continue
                args[k] = v

        if not name:
            continue

        if _looks_like_invented_history_source_action({"name": name, "args": args}):
            continue

        if "path" in args:
            args["path"] = _normalize_plan_path(args.get("path", ""))

        if name == "make_table" and args.get("source"):
            args["source"] = _normalize_plan_path(args["source"])

        # Apply explicit mount if provided
        if explicit_mount and explicit_mount in ("files", "app", "project"):
            if name in ("read_file", "list_dir", "delete_file", "mkdir", "delete_dir", "write_file", "move_file", "copy_file"):
                args["mount"] = explicit_mount

        # Set default mount only if not explicitly set
        if name in ("read_file", "list_dir", "delete_file", "mkdir", "delete_dir", "write_file"):
            args.setdefault("mount", "files")

        if name == "write_file":
            args.setdefault("path", "")

        if name in ("move_file", "copy_file"):
            if "src" in args:
                args["src"] = _normalize_plan_path(args.get("src", ""))
            if "dst" in args:
                args["dst"] = _normalize_plan_path(args.get("dst", ""))

        out.append({"name": name, "args": args})

    return out
