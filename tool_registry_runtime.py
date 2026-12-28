#!/usr/bin/env python3
"""The tools a planned action can use: public name -> the function that does the work.

The names here are the names in foundation_runtime.ALLOWED_TOOLS. A module is imported
only when its tool is used, so a home without lamps or weather never loads them.
"""

import importlib
from typing import Callable, Dict, Tuple

TOOLS: Dict[str, Tuple[str, str]] = {
    "list_dir": ("infra.tools", "tool_list_dir"),
    "read_file": ("infra.tool_runtime", "tool_read_file"),
    "write_file": ("infra.tools", "tool_write_file"),
    "make_table": ("table_tool_runtime", "tool_make_table"),
    "workshop": ("workshop_tool_runtime", "tool_workshop"),
    "delete_file": ("infra.tools", "tool_delete_file"),
    "mkdir": ("infra.tools", "tool_mkdir"),
    "delete_dir": ("infra.tools", "tool_delete_dir"),
    "move_file": ("infra.tools", "tool_move_file"),
    "copy_file": ("infra.tools", "tool_copy_file"),
    "trash_file": ("trash_runtime", "tool_trash_file"),
    "read_manual": ("program_book_chat_runtime", "tool_read_manual"),
    "home_state": ("home_assistant_runtime", "tool_home_state"),
    "home_action": ("home_assistant_runtime", "tool_home_action"),
    "computer_state": ("computer_control_runtime", "tool_computer_state"),
    "computer_action": ("computer_control_runtime", "tool_computer_action"),
    "weather_outfit": ("weather_runtime", "tool_weather_outfit"),
}


def tool_function(name: str) -> Callable:
    """The function behind a tool name; ValueError for a name that is not a tool."""
    if name not in TOOLS:
        raise ValueError(f"Unknown tool: {name}")
    module, function = TOOLS[name]
    return getattr(importlib.import_module(module), function)
