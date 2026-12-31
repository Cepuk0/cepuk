#!/usr/bin/env python3
"""The owner's choice about Mesh, the manifest of an official build and the passport of a home.

  * Mesh has NO default, neither yes nor no. Until somebody has chosen, it does not work and
    stays silent; it is explained once, with two equal answers.
  * There are no invitations and no lists. Trust rests on a passport: a home shows the
    fingerprint of its build (``build_id``), signed with its own key.
  * Any change of a core file switches Mesh off, and the owner can read why: ``verify_build``
    compares the real files with the signed ``release_manifest.json``.

The content of the cards is always checked in ``mesh_transport_runtime``: a card is data and never
a command. Here are only the gate, the manifest and the passport.
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization

import cepuk_settings_runtime as cepuk_settings
import core_context
import mesh_card_runtime as mesh

POLICY_FILE_NAME = "policy.json"
MANIFEST_FILE_NAME = "release_manifest.json"
SIG_FILE_NAME = "release_manifest.sig"
RELEASE_PUBLIC_FILE_NAME = "release_public.pem"

# Anchor of trust: the sha256 of the bytes of the owner's
# ``release_public.pem`` (shipped in the project root). A release build is trusted only
# when the key file it carries hashes to this value — checked BEFORE the signature, so a
# build whose key and manifest were swapped together no longer passes. Security rests on
# this check, not on the assumption that the key file was left untouched.
RELEASE_PUBLIC_SHA256 = "bdc3a76870a8467912741be72db2ce84dac147a6ca3d683a64afad78452bd375"

_logger = logging.getLogger("mesh_policy_runtime")
_TEST_RELEASE_KEY = False
_LOGGED_IGNORED_SETTING: set = set()

# The core files in the part ``files`` of the manifest. This list never changes: a home checks a new
# version with the list of its OLD one before installing it, and refuses a name it does not know.
CORE_PY = (
    "mesh_policy_runtime.py",
    "mesh_card_runtime.py",
    "mesh_chat_runtime.py",
    "mesh_transport_runtime.py",
)
# Core files that came later: signed and checked the same way in the part ``later``, which versions up to 1.1.14 skip.
LATER_PY = ("mesh_board_runtime.py",)
# The folder of the plugins, listed in the part ``plugins`` of the manifest: a plugin is loaded only
# when the signed manifest names it with its hashes. Same name as ``plugin_runtime.PLUGINS_DIRNAME``,
# repeated here so that the module of trust does not import the loader of plugins.
PLUGINS_DIR_NAME = "plugins"

_CHOICES = ("yes", "no")


def _policy_path(project: str) -> Path:
    return mesh.mesh_dir(project) / POLICY_FILE_NAME


def _read_policy(project: str) -> Dict[str, Any]:
    path = _policy_path(project)
    if not path.is_file():
        return {}
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return loaded if isinstance(loaded, dict) else {}


def _write_policy(project: str, data: Dict[str, Any]) -> None:
    path = _policy_path(project)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, sort_keys=True) + "\n",
                    encoding="utf-8")


def _by_the_board() -> bool:
    import mesh_board_runtime  # imports this module

    return mesh_board_runtime.used()


def mesh_choice(project: str) -> str:
    """The owner's choice: ``yes``, ``no`` or ``unset``. There is no default."""
    policy = _read_policy(project)
    choice = policy.get("choice")
    if choice == "yes" and _by_the_board() and policy.get("way") != "board":
        return "unset"  # that yes was given to an exchange among friends; the public board is asked about anew
    return choice if choice in _CHOICES else "unset"


def set_mesh_choice(project: str, choice: str) -> Dict[str, Any]:
    """Keep the owner's choice and write the event ``mesh_choice`` into the journal."""
    if choice not in _CHOICES:
        raise ValueError("choice: Mesh — только «yes» или «no», а не %r" % (choice,))
    policy = _read_policy(project)
    policy["choice"] = choice
    policy["way"] = "board" if _by_the_board() else "friends"
    _write_policy(project, policy)
    # A new choice ends the running hour of the exchange: right after switching it on, the next step
    # must not hear "too early". Imported here because the exchange imports this module.
    import mesh_exchange_runtime
    mesh_exchange_runtime.clear_step_marks(project)
    return mesh._append_journal(project, "mesh_choice", "", choice=choice)


def choice_date(project: str) -> str:
    """The date of the last choice, YYYY-MM-DD, from the journal; empty while there is none.

    It comes from the ``ts`` (UTC) of the last ``mesh_choice`` in the journal and not from the file
    of the choice, which can be edited by hand.
    """
    if mesh_choice(project) == "unset":
        return ""
    path = mesh.journal_path(project)
    if not path.is_file():
        return ""
    last = ""
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict) and row.get("event") == "mesh_choice":
            ts = str(row.get("ts") or "")
            if ts:
                last = ts
    return last[:10]


# ------------------------------------------------------------- the owner's choice


# Two equal answers and a short explanation of Mesh, in the language of the page for the card and
# the setting, and in the language of the talk for the reminder in the chat (``pending_reminder``).
# An unknown language is read as Russian.
QUESTION_WORDS: Dict[str, Dict[str, str]] = {
    "ru": {
        "intro": (
            "Mesh — это обмен проверенным опытом между Cepuk: они делятся проверенным "
            "опытом, чтобы становиться лучше. Личного там не бывает никогда; всё входящее "
            "проверяется, и чужие команды из карточек не исполняются сами."
        ),
        "lead": "Решает только хозяин, а пока ответа нет, Mesh выключен. Два равных варианта:",
        "yes": "Да  — участвовать в обмене опытом.",
        "no": "Нет — не участвовать, Mesh остаётся выключен.",
    },
    "de": {
        "intro": (
            "Mesh ist ein Austausch geprüfter Erfahrung zwischen den Cepuks: Sie teilen geprüfte "
            "Erfahrung, um besser zu werden. Persönliches gibt es dort niemals; alles Eingehende "
            "wird geprüft, und fremde Befehle aus den Karten werden nicht von allein ausgeführt."
        ),
        "lead": "Das entscheidet nur der Besitzer; bis dahin bleibt Mesh aus. Zwei gleichwertige Antworten:",
        "yes": "Ja — am Austausch von Erfahrung teilnehmen.",
        "no": "Nein — nicht teilnehmen, Mesh bleibt ausgeschaltet.",
    },
    "en": {
        "intro": (
            "Mesh is an exchange of proven experience between the Cepuks: they share proven "
            "experience in order to become better. Personal data is never part of it; everything "
            "incoming is checked, and other people's commands from the cards are not run on their own."
        ),
        "lead": "Only the owner decides, and until then Mesh stays off. Two equal answers:",
        "yes": "Yes — take part in the exchange of experience.",
        "no": "No — do not take part, Mesh stays off.",
    },
}


# What taking part means with the public board: who sees a card, and everything that leaves.
BOARD_WORDS: Dict[str, str] = {
    "ru": ("Карточки лежат на общей доске mesh.cepuk.de, их могут прочитать все. Свою карточку ты сначала "
           "видишь целиком, и без твоего «да» она не уходит. Ещё Cepuk раз в день под случайным номером "
           "говорит доске, что этот дом участвует, и помогли ли ему чужие карточки: так видно, сколько домов в Mesh."),
    "de": ("Die Karten liegen auf der gemeinsamen Tafel mesh.cepuk.de, jeder kann sie lesen. Deine eigene Karte "
           "siehst du vorher ganz, und ohne dein «Ja» geht sie nicht hinaus. Außerdem sagt Cepuk der Tafel einmal am "
           "Tag unter einer zufälligen Nummer, dass dieses Haus mitmacht und ob fremde Karten geholfen haben: So "
           "sieht man, wie viele Häuser im Mesh sind."),
    "en": ("The cards lie on the common board mesh.cepuk.de, where everybody can read them. You see your own card "
           "in full first, and without your yes it does not leave. Once a day Cepuk also tells the board, under a "
           "random number, that this home takes part and whether other people's cards helped: that shows how many "
           "homes are in Mesh."),
}


def _intro(language: str) -> str:
    intro = (QUESTION_WORDS.get(language) or QUESTION_WORDS["ru"])["intro"]
    return intro + (" " + (BOARD_WORDS.get(language) or BOARD_WORDS["ru"]) if _by_the_board() else "")


def _choice_options_block(language: str = "ru") -> str:
    """The lead and the two equal answers, without the sentence that explains what Mesh is."""
    words = QUESTION_WORDS.get(language) or QUESTION_WORDS["ru"]
    return "\n".join([words["lead"], "  " + words["yes"], "  " + words["no"]])


def choice_question(language: str = "ru") -> str:
    """A short explanation of Mesh and two equal answers, without a push in either direction.

    The texts are those of ``QUESTION_WORDS``; an unknown language is read as Russian.
    """
    return _intro(language) + "\n\n" + _choice_options_block(language)


def pending_reminder(project: str, language: str = "ru") -> str:
    """The reminder that a choice is open: said once, and empty after the choice.

    It stands inside the answer to "how is Mesh doing?", so it has only the lead and the two equal
    answers: what Mesh is, ``explain`` says to the person who asks for it.
    """
    if mesh_choice(project) != "unset":
        return ""
    policy = _read_policy(project)
    way = "board" if _by_the_board() else True
    if policy.get("reminder_shown") == way or (policy.get("reminder_shown") and policy.get("choice") != "yes"):
        return ""
    policy["reminder_shown"] = way
    _write_policy(project, policy)
    return _choice_options_block(language)


def explain(project: str, language: str = "ru") -> str:
    """What Mesh is, and the question with its two answers for as long as nobody has chosen."""
    if mesh_choice(project) == "unset":
        return choice_question(language)
    return _intro(language)


# --------------------------------------------------------- the manifest of the build


def _app_root() -> Path:
    """The root of the program at the moment of the call."""
    return Path(core_context.APP_ROOT)


def _root_or_app(root: Optional[Path]) -> Path:
    return Path(root) if root is not None else _app_root()


def core_files(root: Optional[Path] = None) -> List[str]:
    """The relative paths of the core files."""
    base = _root_or_app(root)
    return [name for name in CORE_PY if (base / name).is_file()]


def later_files(root: Optional[Path] = None) -> List[str]:
    """The core files that joined after 1.1.14."""
    base = _root_or_app(root)
    return [name for name in LATER_PY if (base / name).is_file()]


def _plugins_section_from_disk(base: Path) -> Dict[str, Dict[str, str]]:
    """The part ``plugins`` as it lies on the disk: ``{name: {path: sha256}}``.

    For every folder with a ``plugin.py`` that file and the other ``*.py`` beside it, exactly what is
    imported when the plugin is loaded. Folders inside are not looked at, and a folder without
    ``plugin.py`` is no plugin. Empty when there is no folder of plugins at all.
    """
    plugins_dir = base / PLUGINS_DIR_NAME
    section: Dict[str, Dict[str, str]] = {}
    if not plugins_dir.is_dir():
        return section
    for pdir in sorted(plugins_dir.iterdir()):
        if not pdir.is_dir() or not (pdir / "plugin.py").is_file():
            continue
        files: Dict[str, str] = {}
        for path in sorted(pdir.glob("*.py")):
            rel = "%s/%s/%s" % (PLUGINS_DIR_NAME, pdir.name, path.name)
            try:
                files[rel] = _sha256_bytes(path.read_bytes())
            except OSError:
                files[rel] = ""
        section[pdir.name] = files
    return section


def plugin_files(root: Optional[Path] = None) -> List[str]:
    """The relative paths, with «/», of the Python files of the plugins: for every folder with a
    ``plugin.py`` that file and the other ``*.py`` beside it. Empty without a folder of plugins.
    """
    base = _root_or_app(root)
    section = _plugins_section_from_disk(base)
    return sorted(rel for files in section.values() for rel in files)


def _existing_plugins_section(base: Path) -> Dict[str, Dict[str, str]]:
    """The part ``plugins`` of the manifest, filled in only once.

    A part that is already there stays as it is, even an empty one: a plugin put into the folder AFTER
    the release does not get a signature later. The disk is read only while there is no such part.
    """
    manifest_path = base / MANIFEST_FILE_NAME
    if manifest_path.is_file():
        try:
            prior = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            prior = None
        if isinstance(prior, dict) and isinstance(prior.get("plugins"), dict):
            return prior["plugins"]
    return _plugins_section_from_disk(base)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _files_hash_map(base: Path, names: Optional[Sequence[str]] = None) -> Dict[str, str]:
    result: Dict[str, str] = {}
    for rel in core_files(base) if names is None else names:
        path = base / rel
        try:
            result[rel] = _sha256_bytes(path.read_bytes())
        except OSError:
            result[rel] = ""
    return result


def _build_id(files: Dict[str, str]) -> str:
    lines = sorted("%s:%s" % (rel, sha) for rel, sha in files.items())
    return _sha256_bytes("\n".join(lines).encode("utf-8"))


def _canonical(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def _manifest_path(root: Path) -> Path:
    raw = cepuk_settings.get("mesh.manifest")
    return Path(raw) if raw else root / MANIFEST_FILE_NAME


# ------------------------------------------------------------- release key anchor


def release_key_fingerprint(public_pem: bytes) -> str:
    """Hex sha256 over the bytes of a PEM public key (the key's fingerprint)."""
    return _sha256_bytes(bytes(public_pem))


def _public_pem_bytes(source: Any) -> bytes:
    """Normalise bytes / PEM text / a path (str or ``Path``) to the key's raw bytes."""
    if isinstance(source, (bytes, bytearray)):
        return bytes(source)
    if isinstance(source, str):
        if source.lstrip().startswith("-----BEGIN"):
            return source.encode("utf-8")
        return Path(source).read_bytes()
    if hasattr(source, "read_bytes"):
        return source.read_bytes()
    return Path(str(source)).read_bytes()


def release_key_anchored(public_pem: Any) -> bool:
    """True only when the key (bytes / PEM text / path) hashes to the anchored fingerprint."""
    try:
        return release_key_fingerprint(_public_pem_bytes(public_pem)) == RELEASE_PUBLIC_SHA256
    except (OSError, ValueError, TypeError):
        return False


def allow_test_release_key(enabled: bool) -> None:
    """Turn the explicit test-only mode on/off (honest tests with their own keys)."""
    global _TEST_RELEASE_KEY
    _TEST_RELEASE_KEY = bool(enabled)


def release_key_test_enabled() -> bool:
    """Whether the test-only release-key mode is currently on."""
    return _TEST_RELEASE_KEY


def _effective_public_path(base: Path) -> Path:
    """Where ``verify_build`` reads the release key.

    Real mode ignores ``mesh.release_public`` (test-only), reads ``root/release_public.pem``
    and says once, honestly, in the journal that the setting is being ignored. Test mode
    honours the setting (honest tests keep living with their own keys)."""
    raw = cepuk_settings.get("mesh.release_public")
    if release_key_test_enabled():
        return Path(raw) if raw else base / RELEASE_PUBLIC_FILE_NAME
    if raw:
        if raw not in _LOGGED_IGNORED_SETTING:
            _LOGGED_IGNORED_SETTING.add(raw)
            _logger.warning(
                "mesh.release_public is ignored in real mode (настройка игнорируется): %s",
                raw)
    return base / RELEASE_PUBLIC_FILE_NAME


def _as_private_key(source: Any):
    if hasattr(source, "sign"):
        return source
    if isinstance(source, str):
        source = source.encode("utf-8")
    return serialization.load_pem_private_key(bytes(source), password=None)


def write_manifest(root: Path, release_private_key: Any) -> Path:
    """Write ``release_manifest.json`` and its ed25519 signature ``release_manifest.sig``."""
    base = Path(root)
    files = _files_hash_map(base)
    manifest = {"build_id": _build_id(files), "files": files,
                "later": _files_hash_map(base, later_files(base)),
                "plugins": _existing_plugins_section(base)}
    text = _canonical(manifest)
    manifest_path = base / MANIFEST_FILE_NAME
    manifest_path.write_text(text, encoding="utf-8")
    private = _as_private_key(release_private_key)
    signature = private.sign(text.encode("utf-8"))
    (base / SIG_FILE_NAME).write_text(base64.b64encode(signature).decode("ascii"),
                                      encoding="utf-8")
    return manifest_path


# Why Mesh does not work: one list of reasons, in the language of whoever asked.
WHY: Dict[str, Dict[str, str]] = {
    "ru": {
        "off": "Mesh выключен",
        "no_manifest": "нет манифеста официальной сборки",
        "manifest_unreadable": "манифест сборки не читается",
        "manifest_broken": "манифест сборки повреждён",
        "not_signed": "манифест не подписан",
        "no_key": "нет публичного ключа выпуска (release_public.pem)",
        "foreign_key": "сборка не подтверждена (ключ выпуска не совпадает с якорем)",
        "signature_unreadable": "подпись манифеста не читается",
        "key_unreadable": "публичный ключ выпуска не читается",
        "wrong_signature": "подпись манифеста не подтвердилась (не тот ключ выпуска)",
        "changed": "изменены файлы ядра ({files})",
        "other_build": "сборка не совпадает с манифестом",
        "said_no": "хозяин выбрал «Нет»",
        "not_chosen": "хозяин ещё не выбрал (Да/Нет)",
    },
    "de": {
        "off": "Mesh ist aus",
        "no_manifest": "das Verzeichnis der offiziellen Version fehlt",
        "manifest_unreadable": "das Verzeichnis der Version ist nicht lesbar",
        "manifest_broken": "das Verzeichnis der Version ist beschädigt",
        "not_signed": "das Verzeichnis der Version ist nicht unterschrieben",
        "no_key": "der öffentliche Schlüssel der Version fehlt (release_public.pem)",
        "foreign_key": "die Version ist nicht bestätigt (fremder Schlüssel)",
        "signature_unreadable": "die Unterschrift der Version ist nicht lesbar",
        "key_unreadable": "der öffentliche Schlüssel der Version ist nicht lesbar",
        "wrong_signature": "die Unterschrift der Version stimmt nicht (falscher Schlüssel)",
        "changed": "Dateien des Kerns wurden geändert ({files})",
        "other_build": "die Dateien passen nicht zum Verzeichnis der Version",
        "said_no": "du hast «Nein» gewählt",
        "not_chosen": "die Wahl steht noch aus (Ja/Nein)",
    },
    "en": {
        "off": "Mesh is off",
        "no_manifest": "the file list of the official build is missing",
        "manifest_unreadable": "the file list of the build cannot be read",
        "manifest_broken": "the file list of the build is damaged",
        "not_signed": "the file list of the build is not signed",
        "no_key": "the public release key is missing (release_public.pem)",
        "foreign_key": "the build is not confirmed (an unknown release key)",
        "signature_unreadable": "the signature of the build cannot be read",
        "key_unreadable": "the public release key cannot be read",
        "wrong_signature": "the signature of the build is wrong (another release key)",
        "changed": "core files were changed ({files})",
        "other_build": "the files do not match the list of the build",
        "said_no": "you chose «No»",
        "not_chosen": "nothing has been chosen yet (Yes/No)",
    },
}


def why(key: str, language: str = "ru", **values: Any) -> str:
    return (WHY.get(language) or WHY["en"])[key].format(**values)


def verify_build(root: Optional[Path] = None, language: str = "ru") -> Dict[str, Any]:
    """Is the build intact: the manifest is whole, the signature genuine and no file changed."""
    def refused(key: str, build_id: str = "", changed: Sequence[str] = ()) -> Dict[str, Any]:
        return {"ok": False, "build_id": build_id, "changed": list(changed),
                "reason": why(key, language, files=", ".join(changed))}

    base = _root_or_app(root)
    manifest_path = _manifest_path(base)
    if not manifest_path.is_file():
        return refused("no_manifest")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return refused("manifest_unreadable")
    if not isinstance(manifest, dict):
        return refused("manifest_broken")
    manifest_build = str(manifest.get("build_id") or "")
    declared = manifest.get("files") if isinstance(manifest.get("files"), dict) else {}

    sig_path = base / SIG_FILE_NAME
    if not sig_path.is_file():
        return refused("not_signed", manifest_build)
    public_path = _effective_public_path(base)
    if not public_path.is_file():
        return refused("no_key", manifest_build)
    # Anchor of trust: accept the key file only by its fingerprint, BEFORE checking the
    # signature — a key + manifest swapped together is no longer "OK" (test mode skips it).
    if not release_key_test_enabled() and not release_key_anchored(public_path):
        return refused("foreign_key", manifest_build)
    try:
        signature = base64.b64decode(sig_path.read_text(encoding="utf-8").strip(),
                                     validate=True)
    except (OSError, ValueError):
        return refused("signature_unreadable", manifest_build)
    try:
        public = serialization.load_pem_public_key(public_path.read_bytes())
    except (OSError, ValueError):
        return refused("key_unreadable", manifest_build)
    canonical = _canonical(manifest)
    try:
        public.verify(signature, canonical.encode("utf-8"))
    except (InvalidSignature, ValueError, TypeError):
        return refused("wrong_signature", manifest_build)

    actual = _files_hash_map(base)
    later = manifest.get("later") if isinstance(manifest.get("later"), dict) else {}
    actual_later = _files_hash_map(base, later_files(base))
    changed = sorted([rel for rel in set(declared) | set(actual) if declared.get(rel) != actual.get(rel)]
                     + [rel for rel in set(later) | set(actual_later) if later.get(rel) != actual_later.get(rel)])
    real_build = _build_id(actual)
    if changed:
        return refused("changed", manifest_build, changed)
    if real_build != manifest_build:
        return refused("other_build", manifest_build)
    return {"ok": True, "build_id": manifest_build, "reason": "", "changed": []}


def signed_plugin_hashes(root: Optional[Path] = None) -> Dict[str, Any]:
    """The part ``plugins`` of a manifest whose signature was really confirmed.

    The only source that says which plugins this build may load. Empty when the manifest is missing,
    unreadable or unsigned, when there is no public key, when the release key is not the anchored one
    or when the signature does not fit: a forged manifest allows not a single plugin.

    The plugin files themselves are not checked here: the loader of plugins compares these DECLARED
    hashes with the disk. What counts here is that the real release key signed the list.
    """
    base = _root_or_app(root)
    manifest_path = _manifest_path(base)
    if not manifest_path.is_file():
        return {}
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(manifest, dict):
        return {}
    sig_path = base / SIG_FILE_NAME
    if not sig_path.is_file():
        return {}
    public_path = _effective_public_path(base)
    if not public_path.is_file():
        return {}
    if not release_key_test_enabled() and not release_key_anchored(public_path):
        return {}
    try:
        signature = base64.b64decode(sig_path.read_text(encoding="utf-8").strip(),
                                     validate=True)
    except (OSError, ValueError):
        return {}
    try:
        public = serialization.load_pem_public_key(public_path.read_bytes())
        public.verify(signature, _canonical(manifest).encode("utf-8"))
    except (InvalidSignature, ValueError, TypeError, OSError):
        return {}
    plugins = manifest.get("plugins")
    return plugins if isinstance(plugins, dict) else {}


# ------------------------------------------------------------- the gate of Mesh


def mesh_gate(project: str, language: str = "ru") -> Dict[str, Any]:
    """The only gate of Mesh: the owner's yes AND an intact build AND a version that may take part.

    When a verified list of releases is at hand (``update_runtime.load_index``), what it says about
    the installed version (withdrawn, or older than Mesh needs) counts among the reasons.
    """
    def closed(reason: str) -> Dict[str, Any]:
        return {"allowed": False, "reason": f"{why('off', language)}: {reason}"}

    choice = mesh_choice(project)
    if choice == "yes":
        build = verify_build(language=language)
        if build.get("ok"):
            import update_runtime as update
            index = update.load_index()
            if index:
                verdict = update.version_gate(update.core_version(), index, language)
                if not verdict["allowed"]:
                    return closed(verdict["reason"])
            return {"allowed": True, "reason": ""}
        return closed(str(build.get("reason") or ""))
    return closed(why("said_no" if choice == "no" else "not_chosen", language))


def mesh_status(project: str, language: str = "ru") -> Dict[str, Any]:
    """The state of Mesh for the owner: ``on`` and the reason, which is empty only when it is on."""
    gate = mesh_gate(project, language)
    allowed = bool(gate.get("allowed"))
    return {"on": allowed, "reason": "" if allowed else str(gate.get("reason") or "")}


# ------------------------------------------------------------- the passport of a home


def make_passport(project: str) -> Dict[str, Any]:
    """The passport of a home: its key and the hash of the official build, signed with that key.

    Without an intact build there is no passport (``{}``): a home may not show a build it cannot
    confirm itself.
    """
    build = verify_build()
    if not build.get("ok"):
        return {}
    build_id = str(build.get("build_id") or "")
    if not build_id:
        return {}
    keys = mesh.load_or_create_keys(project)
    house = mesh.house_name(project)
    key_id = str(keys.get("key_id") or "")
    payload = "%s|%s|%s" % (house, key_id, build_id)
    value = base64.b64encode(keys["private"].sign(payload.encode("utf-8"))).decode("ascii")
    return {
        "house": house,
        "key_id": key_id,
        "build_id": build_id,
        "signature": {"key_id": key_id, "value": value},
    }


def _key_id_of_pem(public_pem: bytes) -> str:
    return hashlib.sha256(bytes(public_pem)).hexdigest()[:16]


def _as_public_key(source: Any):
    if isinstance(source, (bytes, bytearray)):
        return serialization.load_pem_public_key(bytes(source))
    if isinstance(source, str):
        return serialization.load_pem_public_key(source.encode("utf-8"))
    return source


def verify_passport(passport: Any, sender_public_pem: Any, official_build_id: str) -> bool:
    """Is a passport honest: all fields, the key, the signature by the public key and our build."""
    if not isinstance(passport, dict):
        return False
    for field in ("house", "key_id", "build_id", "signature"):
        if field not in passport:
            return False
    if not str(official_build_id or ""):
        return False
    house = str(passport.get("house") or "")
    key_id = str(passport.get("key_id") or "")
    build_id = str(passport.get("build_id") or "")
    signature = passport.get("signature")
    if not isinstance(signature, dict):
        return False
    value = signature.get("value")
    if not isinstance(value, str) or not value:
        return False
    if build_id != str(official_build_id):
        return False
    if not key_id or _key_id_of_pem(sender_public_pem) != key_id:
        return False
    try:
        payload_sig = base64.b64decode(value, validate=True)
        public = _as_public_key(sender_public_pem)
        public.verify(payload_sig, ("%s|%s|%s" % (house, key_id, build_id)).encode("utf-8"))
    except (InvalidSignature, ValueError, TypeError):
        return False
    return True
