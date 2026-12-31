#!/usr/bin/env python3
"""The plugin runtime: the core asks the plugins instead of importing one owner by name.

The core knows that plugins exist; it does not know what they can do. Each
``plugins/<name>/plugin.py`` gets a small ``api`` in its ``register(api)`` and hands the
core its chat gates, follow-ups, command recognizers, skills, home cards, routes, watch steps,
and context blocks and tools of the thinking loop through the nine ``add_*`` methods — nothing else. `reset` returns the core to the
state without any plugin (and with no argument re-attaches the project's plugins),
`load_plugins` attaches the plugins it finds, and a plugin that fails to import is
reported and skipped: the core lives without it. A plugin that says its private config is
not here (``PluginUnconfigured``) is that same skip, said in one line instead of a
traceback, because on a machine without the owner's private files it happens every start.

Importing this module attaches the project's own plugins once, so the registries that the
plugins fill (skills, home cards) are complete before the first page or message.
"""
from __future__ import annotations

import hashlib
import importlib
import logging
import sys
import threading
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

PLUGINS_DIRNAME = "plugins"

log = logging.getLogger("plugin_runtime")
CORE_ROOT = Path(__file__).resolve().parent


class PluginUnconfigured(RuntimeError):
    """A plugin that declines to load because its private config is not on this machine.

    The everyday state of a private plugin: the owner's forum or stage lives on the owner's
    server, and a lab or a fresh install has no business running it. Failing the load stays
    the way such a plugin keeps out of the core (and gets asked again once the config
    arrives), but the core says it differently from a crash: one line, no traceback, so a
    person reading the log sees a skipped plugin instead of a stack of exception noise —
    and a plugin that genuinely broke keeps its traceback, because that one is news.
    """


class Api:
    """The nine things a plugin may hand to the core; nothing else of it is public."""

    def __init__(self, name: str) -> None:
        self._name = name
        self._gates: List[Tuple[str, Callable, str]] = []
        self._followups: List[Callable] = []
        self._recognizers: List[Callable] = []
        self._hints: List[Callable] = []
        self._skills: Dict[str, Dict[str, Any]] = {}
        self._cards: Dict[str, Dict[str, Any]] = {}
        self._routes: List[Callable] = []
        self._watch_steps: List[Tuple[str, Callable]] = []
        self._context_blocks: List[Tuple[str, str, Callable]] = []
        self._loop_tools: Dict[str, Dict[str, Any]] = {}

    def add_chat_gate(self, name: str, gate: Callable, slot: str) -> None:
        self._gates.append((str(name), gate, str(slot)))

    def add_followup(self, fn: Callable) -> None:
        self._followups.append(fn)

    def add_command_recognizer(self, fn: Callable) -> None:
        self._recognizers.append(fn)

    def add_understanding_hint(self, fn: Callable) -> None:
        """``fn(text) -> bool``: the message may be about this plugin, so the model gets a chance to read
        it. The hint decides nothing: which skill answers, or none, stays the model's choice."""
        self._hints.append(fn)

    def add_skill(self, name: str, entry: Dict[str, Any]) -> None:
        self._skills[str(name)] = dict(entry)

    def add_home_card(self, key: str, handler: Callable, link: str = "",
                      labels: Optional[Dict[str, str]] = None, seconds: Optional[float] = None,
                      silent: Optional[Callable] = None) -> None:
        self._cards[str(key)] = {"handler": handler, "link": str(link or ""),
                                 "labels": dict(labels or {}), "seconds": seconds,
                                 "silent": silent}

    def add_routes(self, fn: Callable) -> None:
        self._routes.append(fn)

    def add_watch_step(self, name: str, fn: Callable) -> None:
        """A background step `fn(project, now)` the watch calls once per look, after the
        lab-status step; the watch keeps running when a step raises."""
        self._watch_steps.append((str(name), fn))

    def add_context_block(self, key: str, header: str, fn: Callable) -> None:
        """What the model should know about the plugin's own state: ``fn(project) -> str`` is
        read for every message and shown under ``header``; an empty answer shows nothing."""
        self._context_blocks.append((str(key), str(header), fn))

    def add_loop_tool(self, spec: Dict[str, Any], run: Callable, private: bool = False) -> None:
        """A tool the model may choose while it works a task out: ``spec`` is what the model reads
        (name, description, args), ``run(project, user_id, args) -> dict`` does it. What a
        ``private`` tool returned never goes into an experience card."""
        self._loop_tools[str(spec["name"])] = {"spec": dict(spec), "run": run, "private": bool(private)}


_LOCK = threading.RLock()
_PLUGINS_DIR: Optional[str] = None        # what reset(plugins_dir=) decided, None = the project's own
_ENABLED: List[str] = []                  # the plugin names found for the current directory
_REFUSED: Dict[str, str] = {}              # name -> reason (RU): refused by the signed-manifest gate
_LOGGED_UNSIGNED: set = set()              # directories already noted in the journal as "not a signed build"
_APIS: Dict[str, Api] = {}                # name -> the api `register` filled (kept while the directory stands)
_APIS_DIR: Optional[str] = None           # the directory these apis were imported from
_MODULES: Dict[str, str] = {}             # name -> imported module name
_LOADED_DIR: Optional[str] = None         # directory currently attached to the registries
_APIS_ORDER: List[Api] = []
_LOADING = False

_GATES: Dict[str, List[Tuple[str, Callable]]] = {}
_FOLLOWUPS: List[Callable] = []
_RECOGNIZERS: List[Callable] = []
_HINTS: List[Callable] = []
_SKILLS: Dict[str, Dict[str, Any]] = {}
_CARDS: Dict[str, Dict[str, Any]] = {}
_WATCH_STEPS: List[Tuple[str, Callable]] = []
_CONTEXT_BLOCKS: List[Tuple[str, str, Callable]] = []
_LOOP_TOOLS: Dict[str, Dict[str, Any]] = {}


def _directory(plugins_dir: Any = None) -> str:
    if plugins_dir is not None:
        return str(Path(plugins_dir))
    if _PLUGINS_DIR is not None:
        return _PLUGINS_DIR
    return str(CORE_ROOT / PLUGINS_DIRNAME)


def enabled_plugins(plugins_dir: Any = None) -> List[str]:
    """The names of the plugin directories present: a directory counts when it carries
    ``plugin.py``. Nothing is imported here — the list is a look at the disk."""
    directory = Path(_directory(plugins_dir))
    if not directory.is_dir():
        return []
    names = []
    for entry in directory.iterdir():
        if entry.is_dir() and (entry / "plugin.py").is_file():
            names.append(entry.name)
    return sorted(names)


def refused_plugins() -> Dict[str, str]:
    """name -> reason (in Russian) for the plugins the signed-manifest gate refused on the
    last load: not in the manifest, or a listed file whose sha256 no longer matches.
    Cleared on every ``reset`` and recomputed by every ``load_plugins`` of the build's own
    plugins directory."""
    with _LOCK:
        return dict(_REFUSED)


def _import_plugin(name: str, directory: str) -> Optional[Api]:
    """Import ``<name>.plugin`` and let it fill its api; None when it cannot be imported."""
    api = Api(name)
    module_name = f"plugins.{name}.plugin" if directory == str(CORE_ROOT / PLUGINS_DIRNAME) else f"{name}.plugin"
    path_added = False
    try:
        if module_name.startswith(f"{name}.") and directory not in sys.path:
            sys.path.insert(0, directory)
            path_added = True
        module = importlib.import_module(module_name)
        register = getattr(module, "register", None)
        if not callable(register):
            log.warning("plugin %s has no register(api) — skipped", name)
            return None
        register(api)
        _MODULES[name] = module_name
        return api
    except PluginUnconfigured as unconfigured:  # expected here: no private config on this machine
        log.warning("plugin %s skipped — %s", name, unconfigured)
        return None
    except Exception:  # noqa: BLE001 - one broken plugin must not take the core down
        log.exception("plugin %s failed to load — the core carries the others", name)
        return None
    finally:
        if path_added and directory in sys.path:
            sys.path.remove(directory)


def _forget_imported_plugins() -> None:
    """Drop plugin modules from the interpreter so another directory of the same plugin
    name is imported from its own files, not from the cache of the previous one."""
    packages = set()
    for module_name in _MODULES.values():
        sys.modules.pop(module_name, None)
        parts = module_name.split(".")
        for i in range(1, len(parts)):
            packages.add(".".join(parts[:i]))
    for pkg in packages:
        sys.modules.pop(pkg, None)
    _MODULES.clear()
    _APIS.clear()


def _publish(apis: List[Api]) -> None:
    """Fill the core registries from these apis, and tell the registries that live in core
    modules (skills, home cards) what the plugins contributed."""
    global _GATES, _FOLLOWUPS, _RECOGNIZERS, _SKILLS, _CARDS, _APIS_ORDER
    global _WATCH_STEPS, _CONTEXT_BLOCKS, _LOOP_TOOLS, _HINTS
    gates: Dict[str, List[Tuple[str, Callable]]] = {}
    followups: List[Callable] = []
    recognizers: List[Callable] = []
    skills: Dict[str, Dict[str, Any]] = {}
    cards: Dict[str, Dict[str, Any]] = {}
    watch_steps: List[Tuple[str, Callable]] = []
    context_blocks: List[Tuple[str, str, Callable]] = []
    loop_tools: Dict[str, Dict[str, Any]] = {}
    for api in apis:
        for gate_name, gate, slot in api._gates:
            gates.setdefault(slot, []).append((gate_name, gate))
        followups.extend(api._followups)
        recognizers.extend(api._recognizers)
        skills.update(api._skills)
        cards.update(api._cards)
        watch_steps.extend(api._watch_steps)
        context_blocks.extend(api._context_blocks)
        loop_tools.update(api._loop_tools)
    _GATES, _FOLLOWUPS, _RECOGNIZERS = gates, followups, recognizers
    _SKILLS, _CARDS, _APIS_ORDER = skills, cards, list(apis)
    _WATCH_STEPS = watch_steps
    _HINTS = [hint for api in apis for hint in api._hints]
    _CONTEXT_BLOCKS = context_blocks
    _LOOP_TOOLS = loop_tools
    try:
        import skills_registry_runtime
        skills_registry_runtime.sync_plugin_skills(skills)
    except Exception:  # noqa: BLE001 - a plugin must not take the core down
        log.exception("syncing plugin skills into skills_registry_runtime failed")
    try:
        import home_cards_runtime
        home_cards_runtime.sync_plugin_cards(cards)
    except Exception:  # noqa: BLE001 - a plugin must not take the core down
        log.exception("syncing plugin cards into home_cards_runtime failed")


def _signed_plugin_hashes() -> Optional[Dict[str, Any]]:
    """The plugins the release manifest declares, but only when the manifest signature
    verified (``mesh_policy_runtime.signed_plugin_hashes``). ``None`` when mesh_policy is
    unreachable; an empty dict is turned into ``None`` so the caller treats "no signed
    manifest" as the everyday lab/working-copy case (load everything, as before)."""
    try:
        import mesh_policy_runtime
        signed = mesh_policy_runtime.signed_plugin_hashes()
    except Exception:  # noqa: BLE001 - a policy hiccup must not block the core
        return None
    return signed or None


def _strict_signed_gate(directory: str) -> Optional[Dict[str, Any]]:
    """Signed-manifest rules apply ONLY when loading this build's own ``<APP_ROOT>/plugins``
    AND the manifest actually lists plugins. Anywhere else (a temp directory a test passes,
    no manifest, a manifest with no plugins section) → ``None`` = load as today."""
    try:
        import core_context
        own = Path(core_context.APP_ROOT) / PLUGINS_DIRNAME
    except Exception:  # noqa: BLE001
        return None
    try:
        same = Path(directory).resolve() == own.resolve()
    except OSError:
        same = str(Path(directory)) == str(own)
    if not same:
        return None
    return _signed_plugin_hashes()


def _verify_plugin_files(name: str, entry: Dict[str, Any], build_root: Path) -> Optional[str]:
    """The first declared file of ``name`` whose sha256 no longer matches the disk, or None
    when every listed file is intact (the path is returned for a human-readable reason)."""
    for rel, want in entry.items():
        path = build_root / str(rel)
        try:
            got = hashlib.sha256(path.read_bytes()).hexdigest()
        except OSError:
            got = None
        if got != want:
            return str(rel)
    return None


def _apply_signed_gate(names: List[str], directory: str,
                       signed: Dict[str, Any]) -> Tuple[List[str], Dict[str, str]]:
    """Keep only the plugins named in the signed manifest whose files still match; refuse
    the rest with one line of why. Import of a refused plugin never happens (its
    ``register`` is not called)."""
    build_root = Path(directory).resolve().parent
    accepted: List[str] = []
    refused: Dict[str, str] = {}
    for name in names:
        entry = signed.get(name)
        if not isinstance(entry, dict) or not entry:
            refused[name] = "plugin «%s» is not in the signed manifest of the build: not loaded" % name
            continue
        bad = _verify_plugin_files(name, entry, build_root)
        if bad is not None:
            refused[name] = "plugin «%s»: the file %s was changed: not loaded" % (name, bad)
            continue
        accepted.append(name)
    return accepted, refused


def _note_unsigned_build(directory: str) -> None:
    """One honest journal line that this plugins directory is not backed by a signed release
    manifest (the everyday working-copy / lab case); said once per directory."""
    if directory in _LOGGED_UNSIGNED:
        return
    _LOGGED_UNSIGNED.add(directory)
    log.info("plugins are loaded without a signed manifest of the build (a working copy): %s",
             directory)


def load_plugins(app: Any = None, plugins_dir: Any = None) -> List[str]:
    """Attach the plugins found in the plugins directory: import each, keep the api its
    ``register`` filled, publish the registries. Returns the plugin names it found; a
    plugin that fails to import is reported and skipped."""
    global _LOADED_DIR, _LOADING, _APIS_DIR
    with _LOCK:
        directory = _directory(plugins_dir)
        if _LOADING:  # a plugin import coming back here — the outer load is still running
            return list(_ENABLED)
        if _LOADED_DIR == directory:
            if app is not None:
                register_routes(app)
            return list(_ENABLED)
        if _APIS_DIR != directory:
            _forget_imported_plugins()
            _APIS_DIR = directory
        enabled = enabled_plugins(plugins_dir=directory)
        _REFUSED.clear()
        signed = _strict_signed_gate(directory)
        if signed is None:
            if enabled:
                _note_unsigned_build(directory)
        else:
            enabled, refused = _apply_signed_gate(enabled, directory, signed)
            _REFUSED.update(refused)
            for name in sorted(refused):
                log.warning("plugin refused — %s", refused[name])
        _ENABLED[:] = enabled
        _LOADING = True
        try:
            apis: List[Api] = []
            for name in enabled:
                api = _APIS.get(name)
                if api is None:
                    api = _import_plugin(name, directory)
                    if api is None:
                        continue
                    _APIS[name] = api
                apis.append(api)
            _publish(apis)
        finally:
            _LOADING = False
        _LOADED_DIR = directory
        if app is not None:
            register_routes(app)
        return list(enabled)


def reset(plugins_dir: Any = None) -> None:
    """Return the core to the state without any plugin. With a plugins_dir that directory
    becomes the plugins directory and is attached only when something asks for the
    plugins; with no argument the project's own plugins are re-attached at once."""
    global _PLUGINS_DIR, _LOADED_DIR
    with _LOCK:
        _PLUGINS_DIR = str(plugins_dir) if plugins_dir is not None else None
        _LOADED_DIR = None
        _REFUSED.clear()
        _APIS.clear()  # a plugin decides by its config of today, not of the first load
        _ENABLED[:] = enabled_plugins(plugins_dir=_PLUGINS_DIR)
        _publish([])
        if plugins_dir is None:
            load_plugins()


def _ensure() -> None:
    if _LOADED_DIR is None or _LOADED_DIR != _directory():
        load_plugins()


def chat_gates(slot: str) -> List[Tuple[str, Callable]]:
    """The gates a plugin gave for this slot, in registration order: ``(name, gate)``."""
    _ensure()
    return list(_GATES.get(str(slot), []))


def followups() -> List[Callable]:
    """``fn(text, project) -> str`` of every plugin, in registration order."""
    _ensure()
    return list(_FOLLOWUPS)


def knows_message(text: str, language: str = "ru") -> bool:
    """Whether any plugin's command recognizer claims this message as its own command."""
    _ensure()
    for recognizer in _RECOGNIZERS:
        if recognizer(text, language):
            return True
    return False


def may_mean_a_plugin(text: str) -> bool:
    """Whether a plugin asks the model to read this message."""
    _ensure()
    return any(hint(text) for hint in _HINTS)


def plugin_skills() -> Dict[str, Dict[str, Any]]:
    """The skill entries the plugins contributed, by skill name."""
    _ensure()
    return dict(_SKILLS)


def home_cards() -> Dict[str, Dict[str, Any]]:
    """The home cards the plugins contributed: key -> handler, link, labels, seconds, silent."""
    _ensure()
    return dict(_CARDS)


def card_enabled(key: str) -> bool:
    """Whether a card key answers at all: a core card always, a plugin card only while the
    plugin that carries it is attached."""
    _ensure()
    if str(key) in _CARDS:
        return True
    import home_cards_runtime
    return str(key) in home_cards_runtime.visible_card_keys()


def watch_steps() -> List[Tuple[str, Callable]]:
    """The background steps a plugin gave for the watch, in registration order:
    ``(name, fn)`` with ``fn(project, now)`` called once per watch look."""
    _ensure()
    return list(_WATCH_STEPS)


def context_blocks() -> List[Tuple[str, str, Callable]]:
    """What the plugins tell the model about their own state, in registration order:
    ``(key, header, fn)`` with ``fn(project) -> str``."""
    _ensure()
    return list(_CONTEXT_BLOCKS)


def read_context_blocks(project: Any) -> Dict[str, str]:
    """The current text of every plugin's context block, by key; a block that fails to read
    is empty, so one broken plugin never costs the person an answer."""
    texts: Dict[str, str] = {}
    for key, _header, fn in context_blocks():
        try:
            texts[key] = str(fn(project) or "")
        except Exception:  # noqa: BLE001 - one broken plugin must not take the answer down
            log.exception("context block %s failed to read", key)
            texts[key] = ""
    return texts


def register_routes(app: Any) -> None:
    """Let every attached plugin add its routes to this app."""
    _ensure()
    for api in list(_APIS_ORDER):
        for routes in list(api._routes):
            routes(app)


# The project's own plugins stand for the whole process: the registries they fill must be
# complete before the first home page, message or understanding prompt reads them.
reset()


def loop_tools() -> Dict[str, Dict[str, Any]]:
    """The tools the plugins gave the thinking loop: name -> spec, run, private."""
    _ensure()
    return dict(_LOOP_TOOLS)
