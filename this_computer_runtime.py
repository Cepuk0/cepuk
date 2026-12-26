"""What Cepuk knows about the computer it lives on: system, memory, graphics card, free disk space.

A person asks "is there still room on the computer?" and expects an answer, so the facts stand in
the prompt beside the clock. This module only looks, and nothing of it leaves the computer.
"""
from __future__ import annotations

import os
import shutil
from functools import lru_cache
from pathlib import Path
from typing import List

import install_requirements_runtime
from core_context import APP_ROOT

_GB = 1024 ** 3
_SYSTEMS = {"windows": "Windows, build", "macos": "macOS"}


@lru_cache(maxsize=1)
def _hardware() -> List[str]:
    """What does not change while Cepuk runs; asking the graphics card takes a moment."""
    machine = install_requirements_runtime.detect_machine()
    name = install_requirements_runtime.card_name() or "name not known"
    if machine["unified"]:
        card = f"{name}, shares the memory of the computer"
    elif machine["vram_gb"]:
        card = f"{name}, {machine['vram_gb']:g} GB of its own memory"
    else:
        card = "none found that Cepuk could use"
    return [f"System: {_SYSTEMS.get(machine['os'], 'Linux')} {machine['version']}".strip(),
            f"Processor cores: {machine['cpu_cores']}",
            f"Memory (RAM): {machine['ram_gb']:g} GB in all",
            f"Graphics card: {card}"]


def _disks() -> List[str]:
    lines, seen = [], set()
    for name, place in (("System disk", Path(Path.home().anchor)), ("Disk of the personal files", Path.home()),
                        ("Disk of Cepuk", APP_ROOT)):
        try:
            device, disk = os.stat(place).st_dev, shutil.disk_usage(place)
        except OSError:
            continue
        if device not in seen:
            seen.add(device)
            # a small model reads «887 GB free of 931 GB» as 887 GB taken, so each number has its own word
            lines.append(f"{name}: free {disk.free / _GB:.0f} GB, used {(disk.total - disk.free) / _GB:.0f} GB, "
                         f"size {disk.total / _GB:.0f} GB")
    return lines


def facts() -> str:
    """The computer in a few lines, the free space as it is right now."""
    return "\n".join(_hardware() + _disks())
