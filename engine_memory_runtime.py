#!/usr/bin/env python3
"""Keeps the program of the model (Ollama) from filling the memory of a small computer.

Ollama keeps what it has read before, up to 8 GB, however much memory there is. On a laptop with
8 GB its engine grew to 12 GB within two hours and an answer took ten minutes instead of two. The
engine reads its limit from the environment. A limit the person has set stays as it is.
"""
from __future__ import annotations

import os
from typing import Dict

import install_ledger_runtime

NAME = "LLAMA_ARG_CACHE_RAM"
ENTRY = r"HKCU\Environment" + "\\" + NAME  # as the journal of the installation names it


def limit_mb(ram_gb: float) -> int:
    """How much may be kept; 0 leaves it to Ollama. A computer sold with 16 GB reports a little less."""
    return 0 if ram_gb <= 0 or ram_gb > 33 else 1024 if ram_gb <= 17 else 2048


def _limit() -> int:
    import install_requirements_runtime

    return limit_mb(install_requirements_runtime._ram_gb())


def environment() -> Dict[str, str]:
    """For an Ollama that Cepuk starts himself."""
    known, limit = dict(os.environ), _limit()
    if limit and not known.get(NAME):
        known[NAME] = str(limit)
    return known


def keep(root: object) -> bool:
    """On Windows Ollama starts with the computer, not through Cepuk: so the limit is left in the
    person's own environment, where it counts from the next start of Ollama on. True when it was
    written now. The journal knows about it, and the removal takes it away again."""
    limit = _limit() if os.name == "nt" else 0
    if not limit or os.environ.get(NAME):
        return False
    import winreg

    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, "Environment", 0,
                            winreg.KEY_READ | winreg.KEY_WRITE) as key:
        try:
            winreg.QueryValueEx(key, NAME)
            return False
        except FileNotFoundError:
            pass
        install_ledger_runtime.record(root, "added", "registry", ENTRY)
        winreg.SetValueEx(key, NAME, 0, winreg.REG_SZ, str(limit))
    _tell_windows()
    return True


def forget(root: object) -> None:
    """Take the limit away again, if Cepuk wrote it."""
    if os.name != "nt" or not any(entry.get("target") == ENTRY and entry.get("kind") == "added"
                                  for entry in install_ledger_runtime.read_ledger(root)):
        return
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0,
                            winreg.KEY_READ | winreg.KEY_WRITE) as key:
            if winreg.QueryValueEx(key, NAME)[0] != str(_limit()):
                return  # changed by the person since then
            winreg.DeleteValue(key, NAME)
    except OSError:
        return  # taken away by somebody already
    _tell_windows()


def _tell_windows() -> None:
    """Programs opened from now on know the change; without it only after the next sign-in."""
    import ctypes

    ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0, "Environment", 2, 2000, None)
