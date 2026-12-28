#!/usr/bin/env python3
"""The shape every tool action must have before it may run.

`validate_action` takes whatever the model or a rule wrote and returns the clean pair
(tool name, arguments), or raises ValueError. Only names from ALLOWED_TOOLS pass; the code
of the program (`app`) and the project folder (`project`) can be read, never written.
"""

from typing import Any, Dict, Tuple

from computer_control_runtime import validate_computer_action
from foundation_runtime import ALLOWED_TOOLS
from home_assistant_runtime import validate_home_action
from program_book_chat_runtime import validate_read_manual
from table_tool_runtime import validate_make_table
from tool_validation_weather_runtime import validate_weather_action
from trash_runtime import validate_trash
from workshop_tool_runtime import validate_workshop

READ_ONLY_MOUNTS = ("app", "project")
_WRITING_TOOLS = ("write_file", "delete_file", "mkdir", "delete_dir", "move_file")
_PATH_TOOLS = ("list_dir", "read_file", "delete_file", "mkdir", "delete_dir")
_COPY_SOURCES = ("app", "project", "desktop", "documents")
_SERVICE_KEYS = ("name", "tool", "args", "id", "kind", "meta", "status")


def normalize_action_schema(action: Dict[str, Any]) -> Dict[str, Any]:
    """One shape for the ways a model writes an action: `name` or `tool`, and arguments
    either under `args` or next to the name."""
    out = dict(action)
    name = out.get("name") or out.get("tool")
    if name:
        out["name"] = out["tool"] = name
    if out.get("args") is None:
        out["args"] = {key: out.pop(key) for key in list(out) if key not in _SERVICE_KEYS}
    if not isinstance(out["args"], dict):
        out["args"] = {}
    return out


def _path(args: Dict[str, Any], key: str = "path") -> str:
    value = args.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Missing/invalid args.{key}")
    return value


def _mount(args: Dict[str, Any], key: str = "mount", default: str = "files") -> str:
    value = args.get(key, default)
    if not isinstance(value, str):
        raise ValueError(f"Missing/invalid args.{key}")
    return value.strip().lower()


def _validate_file_action(name: str, args: Dict[str, Any]) -> Dict[str, Any]:
    if name == "copy_file":
        src_mount = _mount(args, "src_mount", "app")
        dst_mount = _mount(args, "dst_mount", "files")
        if src_mount not in _COPY_SOURCES:
            raise ValueError("copy_file src_mount must be one of: " + ", ".join(_COPY_SOURCES))
        if dst_mount != "files":
            raise ValueError("copy_file dst_mount must be files")
        return {"src": _path(args, "src"), "dst": _path(args, "dst"),
                "src_mount": src_mount, "dst_mount": dst_mount}

    mount = _mount(args)
    if mount in READ_ONLY_MOUNTS and name in _WRITING_TOOLS:
        raise ValueError(f"{name} not allowed in mount={mount} (read-only)")
    if name == "move_file":
        return {"src": _path(args, "src"), "dst": _path(args, "dst"), "mount": mount}
    if name == "list_dir" and "path" in args and not str(args["path"] or "").strip():
        # an empty path is the root of the mount itself: «покажи, что в песочнице»
        return {"path": ".", "mount": mount}
    out = {"path": _path(args), "mount": mount}
    if name == "write_file":
        if not isinstance(args.get("content"), str):
            raise ValueError("Missing/invalid args.content")
        kind = out["path"].strip().lower().rpartition(".")[2]
        if kind in ("xlsx", "xlsm", "xls", "ods"):
            raise ValueError("write_file writes plain text, which is no Excel file: use make_table")
        if kind in ("docx", "doc", "odt", "pptx", "ppt"):
            raise ValueError(f"write_file writes plain text, which is no .{kind} file: write .txt or .md and say so")
        out["content"] = args["content"]
    return out


def validate_action(action: Dict[str, Any]) -> Tuple[str, Dict[str, Any]]:
    if not isinstance(action, dict):
        raise ValueError("Action must be an object")
    action = normalize_action_schema(action)
    name, args = action.get("name"), action["args"]
    if name not in ALLOWED_TOOLS:
        raise ValueError(f"Tool not allowed: {name}")

    if name in _PATH_TOOLS or name in ("write_file", "move_file", "copy_file"):
        return name, _validate_file_action(name, args)
    if name == "trash_file":
        return name, validate_trash(args)
    if name == "make_table":
        return name, validate_make_table(args)
    if name == "workshop":
        return name, validate_workshop(args)
    if name == "read_manual":
        return name, validate_read_manual(args)
    if name in ("home_state", "home_action"):
        return name, validate_home_action(name, args)
    if name in ("computer_state", "computer_action"):
        return name, validate_computer_action(name, args)
    checked = validate_weather_action(name, args)
    if checked is not None:
        return checked
    raise ValueError("Unknown tool")
