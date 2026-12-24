#!/usr/bin/env python3
"""The journal of what the installation changed on this computer, read later by the removal.

One JSON line per change in ``<root>/Cepuk/install_ledger.jsonl``: ``kind`` says whether Cepuk
``added`` the thing or only ``used`` what was there before, ``where`` it belongs, ``target``
names it. What was only used is never removed. Lines are added and never rewritten.

Only the standard library is used, so the journal can be read when the rest of Cepuk is broken.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

LEDGER_DIR_NAME = "Cepuk"
LEDGER_FILE_NAME = "install_ledger.jsonl"

KINDS = ("added", "used")
# A program or model, the start by itself, a file outside the folder, an entry of the registry.
WHERE = ("installed", "autostart", "files", "registry")


def ledger_path(root: Any) -> Path:
    return Path(root) / LEDGER_DIR_NAME / LEDGER_FILE_NAME


def record(root: Any, kind: str, where: str, target: str) -> None:
    """Write down one change; ``ValueError`` for something the removal would not understand."""
    if kind not in KINDS or where not in WHERE or not target.strip():
        raise ValueError(f"not an entry of the journal: {kind!r}, {where!r}, {target!r}")
    path = ledger_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    entry = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
             "kind": kind, "where": where, "target": target}
    with open(path, "a", encoding="utf-8") as out:
        out.write(json.dumps(entry, ensure_ascii=False) + "\n")


def read_ledger(root: Any) -> List[Dict[str, Any]]:
    """The entries in the order they were written. A damaged line does not hide the others."""
    try:
        lines = ledger_path(root).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    entries = []
    for line in lines:
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if isinstance(entry, dict):
            entries.append(entry)
    return entries
