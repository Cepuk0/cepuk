#!/usr/bin/env python3
"""Model profiles: which model Cepuk uses on this computer, through Ollama.

One short word in the settings (``model_profile``) names the model and the size of its window, so
Cepuk stays honestly inside what the machine can hold. The profile is a setting, not a judgement
about anybody's words. Without one the profile is ``own_server``: a model
server that is looked after by hand, with ``OLLAMA_MODEL`` and ``OLLAMA_NUM_CTX`` naming the
model and its window. Set, these two also win over any other profile.

The models are the public Q4_K_M builds of the Ollama library:
  * gpu8      -> qwen3:8b            a card of 8 GB (from 6 GB)
  * gpu12     -> qwen3:14b           a card of 12 GB
  * gpu16     -> qwen3:30b-a3b-instruct  a card from 16 GB and 32 GB of memory; a mixture of
                                     experts, about 3B of them active at a time
  * cpu_dense -> qwen3.5:4b          no card, the whole model in memory
  * cpu_moe   -> qwen3:30b-a3b-instruct  no card, the experts are loaded from the disk

A home does not wait for a hidden chain of thought, so a model must be able to answer without
one. The short names ``qwen3:4b`` and ``qwen3:30b`` now lead to builds that always think first.

``size_gb`` is what the model keeps in memory (for the mixtures only the active part),
``download_gb`` what Ollama downloads, ``ollama`` the oldest version of Ollama that knows the
model. Which profile fits a machine is decided once, by
``install_requirements_runtime.choose_profile``.
"""
from __future__ import annotations

import os
from typing import Any, Dict

import cepuk_settings_runtime

PROFILES: Dict[str, Dict[str, Any]] = {
    "own_server": {
        "label": "свой сервер моделей",
        "labels": {"de": "eigener Modellserver", "en": "own model server"},
        "family": "own_server",
        "model": None,
        "num_ctx": None,
        "size_gb": None,
        "loading": "ram_dense",
    },
    "gpu8": {
        "label": "видеокарта 8 ГБ",
        "labels": {"de": "Grafikkarte mit 8 GB", "en": "8 GB graphics card"},
        "family": "gpu8",
        "model": "qwen3:8b",
        "num_ctx": 8192,
        "size_gb": 5.2,
        "download_gb": 5.2,
        "loading": "ram_dense",
    },
    "gpu12": {
        "label": "видеокарта 12 ГБ",
        "labels": {"de": "Grafikkarte mit 12 GB", "en": "12 GB graphics card"},
        "family": "gpu8",
        "model": "qwen3:14b",
        "num_ctx": 8192,
        "size_gb": 9.0,
        "download_gb": 9.3,
        "loading": "ram_dense",
    },
    "gpu16": {
        "label": "видеокарта от 16 ГБ",
        "labels": {"de": "Grafikkarte ab 16 GB", "en": "graphics card of 16 GB or more"},
        "family": "gpu8",
        "model": "qwen3:30b-a3b-instruct-2507-q4_K_M",
        "num_ctx": 8192,
        "size_gb": 2.0,
        "download_gb": 18.6,
        "loading": "disk_moe",
    },
    "cpu_dense": {
        "label": "только процессор (плотная в памяти)",
        "labels": {"de": "nur Prozessor (Modell ganz im Speicher)", "en": "processor only (the whole model in memory)"},
        "family": "cpu",
        "model": "qwen3.5:4b-q4_K_M",
        "num_ctx": 8192,
        "size_gb": 3.4,
        "download_gb": 3.3,
        "ollama": "0.30.0",
        "loading": "ram_dense",
    },
    "cpu_moe": {
        "label": "только процессор (MoE с подгрузкой экспертов)",
        "labels": {"de": "nur Prozessor (Modell wird stückweise nachgeladen)", "en": "processor only (the model is loaded in pieces)"},
        "family": "cpu",
        "model": "qwen3:30b-a3b-instruct-2507-q4_K_M",
        "num_ctx": 8192,
        "size_gb": 2.0,
        "download_gb": 18.6,
        "loading": "disk_moe",
    },
}


def active_profile_id() -> str:
    """env ``AGENT_CORE_MODEL_PROFILE`` > ``config/cepuk.yaml`` ``model_profile`` > ``own_server``.

    An unknown value is no error, it means ``own_server``."""
    raw = os.environ.get("AGENT_CORE_MODEL_PROFILE", "").strip()
    if raw:
        return raw if raw in PROFILES else "own_server"
    cfg = cepuk_settings_runtime.get("model_profile")
    cfg = str(cfg).strip() if cfg is not None else ""
    if cfg in PROFILES:
        return cfg
    return "own_server"


def active_profile() -> Dict[str, Any]:
    """The fields of the active profile and its id as ``model_profile_id``."""
    pid = active_profile_id()
    row = dict(PROFILES[pid])
    row["model_profile_id"] = pid
    return row


_LINES = {
    "ru": ("ТЕКУЩИЙ ПРОФИЛЬ МОДЕЛИ: {label} (id: {pid}); модель {model}{note}; окно контекста {window} "
           "токенов. Это настройка компьютера, а не твоё решение."),
    "de": ("AKTUELLES MODELLPROFIL: {label} (id: {pid}); Modell {model}{note}; Kontextfenster {window} "
           "Token. Das ist eine Einstellung des Rechners, nicht deine Entscheidung."),
    "en": ("CURRENT MODEL PROFILE: {label} (id: {pid}); model {model}{note}; context window {window} "
           "tokens. This is a setting of the computer, not your decision."),
}
_OWNER_MODEL_NOTES = {
    "ru": " (её задал хозяин переменной OLLAMA_MODEL)",
    "de": " (vom Besitzer über OLLAMA_MODEL gesetzt)",
    "en": " (set by the owner through OLLAMA_MODEL)",
}


def _label(pid: str, language: str) -> str:
    row = PROFILES[pid]
    return row["labels"].get(language) or row["label"]


def prompt_line(language: str = "ru") -> str:
    """The line of the system prompt about the model that really answers and its window."""
    import infra.tool_runtime as _tool_runtime

    lang = language if language in _LINES else "en"
    pid = active_profile_id()
    model = _tool_runtime.resolve_chat_model()
    chosen_by_owner = model == os.environ.get("OLLAMA_MODEL", "").strip()
    return _LINES[lang].format(
        label=_label(pid, lang), pid=pid, model=model,
        note=_OWNER_MODEL_NOTES[lang] if chosen_by_owner else "",
        window=_tool_runtime.ollama_num_ctx())
