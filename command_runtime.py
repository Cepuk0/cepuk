#!/usr/bin/env python3
"""Reads slash commands and short words of consent such as «да», "ja" or "ok"."""

import re
from typing import Optional, Tuple

YES_WORDS = {"да", "дa", "yes", "y", "ok", "okay", "ja", "j", "exec", "execute"}
NO_WORDS = {"нет", "no", "n", "nein", "cancel", "cancel it", "stop", "отмена", "отмени"}

# -----------------------------
# Slash command parsing
# -----------------------------
# Unicode-safe: also accepts Cyrillic command names like /лаб.
_CMD_RE = re.compile(r"^/([^\W\d_][\w\-]*)")

def parse_command(message: str) -> Tuple[Optional[str], str]:
    msg = (message or "").strip()
    if not msg.startswith("/"):
        return None, msg
    m = _CMD_RE.match(msg)
    if not m:
        return None, msg
    cmd = m.group(1).lower()
    payload = msg[m.end():].lstrip()
    return cmd, payload

# -----------------------------
# Natural Confirm/Cancel/Status (no slash)
# -----------------------------
_STATUS_SET = {"status", "статус", "state", "pending",
               "подробнее", "подробности", "детали", "details", "einzelheiten"}

def map_natural_command(cmd: Optional[str], message: str) -> Optional[str]:
    if cmd is not None:
        return cmd
    import consent_runtime
    kind = consent_runtime.classify_consent(message)
    if kind == "yes":
        return "exec"
    if kind == "no":
        return "cancel"
    s = (message or "").strip().lower()
    if s in _STATUS_SET:
        return "status"
    return None
