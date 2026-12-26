#!/usr/bin/env python3
"""How Cepuk learns about a new version of itself and gets it.

The releases are listed in one small file, signed with the release key whose fingerprint is part
of the code. Once a day (``update.check: false`` in the settings turns that off) the list is
fetched; nothing about the home is sent. A newer version is offered, and installed when the owner
says so, or by itself when the owner allowed that once and nobody is talking to Cepuk.

``install`` downloads the archive, compares its size and hash with the signed list, unpacks it next
to the running version, checks the build and hands over to ``update_install_runtime``: that process
swaps the files, starts the new version and brings the old one back if it does not come up. The
result is told to the person in the chat, because the server that promised it is gone by then.

A checkout of the source code is updated by whoever works on it, never from here.
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import shutil
import stat
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization

import cepuk_service_runtime as service
import cepuk_settings_runtime as cepuk_settings
import foundation_runtime
import mesh_policy_runtime
import update_install_runtime as installer

log = logging.getLogger("update_runtime")

PROJECT_URL = "https://github.com/Cepuk0/cepuk"
# Every release on GitHub carries the signed list; "latest" leads to the one of the newest.
INDEX_URL = PROJECT_URL + "/releases/latest/download/releases.json"
INDEX_FILE = "release_index.json"
STATE_FILE = "state.json"
VERSION_FILE = installer.VERSION_FILE
ARCHIVE_TOP = "Cepuk/"

DAY = 86400
FIRST_LOOK_SECONDS = 600
LOOK_EVERY_SECONDS = 1800
QUIET_SECONDS = 1800
# The news of a version only waits for a pause in the talk, and looks for one more often.
NOTICE_QUIET_SECONDS = 300
CHAT_SESSION = "chat"  # the one conversation of the chat page
INDEX_MAX_BYTES = 1_000_000
ARCHIVE_MAX_BYTES = 500_000_000
UNPACKED_MAX_BYTES = 1_500_000_000

TEXTS: Dict[str, Dict[str, str]] = {
    "offer": {
        "ru": "Вышла новая версия Cepuk: {version} (сейчас стоит {current}).{notes}\n"
              "Скажи — и я обновлюсь: память и настройки останутся, меня не будет около минуты.",
        "de": "Es gibt eine neue Version von Cepuk: {version} (installiert ist {current}).{notes}\n"
              "Sag Bescheid, dann aktualisiere ich mich: Gedächtnis und Einstellungen bleiben, "
              "ich bin etwa eine Minute weg.",
        "en": "There is a new version of Cepuk: {version} (you have {current}).{notes}\n"
              "Tell me and I will update: memory and settings stay, I will be away for about a "
              "minute."},
    "not_now": {"ru": "Хорошо, остаюсь на версии {current}. Захочешь обновить — скажи.",
                "de": "Gut, ich bleibe bei Version {current}. Wenn du sie doch willst, sag es mir.",
                "en": "All right, I stay on version {current}. Tell me if you change your mind."},
    "newest": {"ru": "Стоит самая свежая версия: {current}.",
               "de": "Die neueste Version ist installiert: {current}.",
               "en": "You have the newest version: {current}."},
    "recalled": {
        "ru": "Версию {current}, которая сейчас стоит, разработчик отозвал: в ней нашли серьёзную "
              "ошибку.",
        "de": "Die installierte Version {current} wurde zurückgezogen: Darin wurde ein ernster "
              "Fehler gefunden.",
        "en": "Version {current}, the one installed here, was recalled: a serious fault was found "
              "in it."},
    "started": {
        "ru": "Версия {version} скачана и проверена, обновляюсь. Меня не будет около минуты, "
              "потом напишу, как прошло.",
        "de": "Version {version} ist geladen und geprüft, ich aktualisiere mich. Ich bin etwa eine "
              "Minute weg und schreibe danach, wie es gelaufen ist.",
        "en": "Version {version} is downloaded and checked, updating now. I will be away for about "
              "a minute and then tell you how it went."},
    "going_back": {
        "ru": "Возвращаю версию {version}. Меня не будет около минуты, потом напишу, как прошло.",
        "de": "Ich kehre zur Version {version} zurück. Ich bin etwa eine Minute weg und schreibe "
              "danach, wie es gelaufen ist.",
        "en": "Going back to version {version}. I will be away for about a minute and then tell "
              "you how it went."},
    "auto_on": {
        "ru": "Хорошо, новые версии буду ставить сам, когда со мной никто не разговаривает. "
              "О каждой напишу.",
        "de": "Gut, neue Versionen installiere ich selbst, wenn gerade niemand mit mir spricht. "
              "Über jede schreibe ich.",
        "en": "All right, I will install new versions myself when nobody is talking to me, and "
              "tell you about each one."},
    "auto_off": {"ru": "Хорошо, без твоего слова обновляться не буду.",
                 "de": "Gut, ohne dein Wort aktualisiere ich mich nicht.",
                 "en": "All right, I will not update without your word."},
    "owner_only": {"ru": "Обновлять Cepuk может только хозяин дома.",
                   "de": "Cepuk aktualisieren darf nur der Besitzer.",
                   "en": "Only the owner of the home can update Cepuk."},
    "done_install": {"ru": "Я обновился до версии {version}.{notes}",
                     "de": "Ich bin jetzt auf Version {version}.{notes}",
                     "en": "I am now on version {version}.{notes}"},
    "done_rollback": {"ru": "Вернулся на версию {version}.",
                      "de": "Ich bin zurück auf Version {version}.",
                      "en": "I am back on version {version}."},
    "failed_install": {
        "ru": "Обновиться до версии {version} не вышло: {why}. Работаю на прежней версии, "
              "ничего не потеряно.",
        "de": "Die Aktualisierung auf Version {version} hat nicht geklappt: {why}. Ich laufe auf "
              "der bisherigen Version, nichts ist verloren.",
        "en": "Updating to version {version} did not work: {why}. I am running the previous "
              "version, nothing is lost."},
    "failed_rollback": {"ru": "Вернуться на версию {version} не вышло: {why}.",
                        "de": "Die Rückkehr zur Version {version} hat nicht geklappt: {why}.",
                        "en": "Going back to version {version} did not work: {why}."},
    "notes": {"ru": " Что нового:", "de": " Neu darin:", "en": " What is new:"},
    # Why something did not happen, as a whole sentence for the person.
    "unreachable": {"ru": "Не смог проверить обновления: сайт сейчас не отвечает.",
                    "de": "Ich konnte nicht nach Updates sehen: Die Seite antwortet gerade nicht.",
                    "en": "I could not check for updates: the site does not answer right now."},
    "not_trusted": {
        "ru": "Список версий пришёл без верной подписи разработчика, поэтому я ему не верю и "
              "ничего не ставлю.",
        "de": "Die Versionsliste kam ohne gültige Unterschrift des Entwicklers. Ich vertraue ihr "
              "nicht und installiere nichts.",
        "en": "The list of versions came without a valid signature of the developer, so I do not "
              "trust it and install nothing."},
    "old_list": {
        "ru": "Сайт отдал список версий старее того, что я уже видел. Беру тот, что новее.",
        "de": "Die Seite hat eine ältere Versionsliste geschickt, als ich schon kenne. Ich bleibe "
              "bei der neueren.",
        "en": "The site sent a list of versions older than the one I already know. I keep the "
              "newer one."},
    "nothing_new": {"ru": "Новой версии нет, обновлять нечего.",
                    "de": "Es gibt keine neue Version, nichts zu aktualisieren.",
                    "en": "There is no new version, nothing to update."},
    "source": {
        "ru": "Этот Cepuk запущен из исходного кода, его обновляют там же, а не отсюда.",
        "de": "Dieser Cepuk läuft aus dem Quellcode und wird dort aktualisiert, nicht von hier.",
        "en": "This Cepuk runs from its source code and is updated there, not from here."},
    "by_hand": {
        "ru": "Этот Cepuk запущен вручную, и сам себя перезапустить он не сможет. Запусти его "
              "обычным способом и попробуй снова.",
        "de": "Dieser Cepuk wurde von Hand gestartet und kann sich nicht selbst neu starten. "
              "Starte ihn auf dem üblichen Weg und versuch es noch einmal.",
        "en": "This Cepuk was started by hand and cannot restart itself. Start it the usual way "
              "and try again."},
    "busy": {"ru": "Обновление уже идёт.", "de": "Eine Aktualisierung läuft bereits.",
             "en": "An update is already running."},
    "download": {"ru": "Новую версию не удалось скачать целиком. Попробуй позже.",
                 "de": "Die neue Version ließ sich nicht vollständig laden. Versuch es später.",
                 "en": "The new version could not be downloaded completely. Try again later."},
    "damaged": {
        "ru": "Скачанная версия не совпала с подписанной разработчиком. Я её выбросил и ничего не "
              "менял.",
        "de": "Die geladene Version stimmt nicht mit der unterschriebenen überein. Ich habe sie "
              "verworfen und nichts geändert.",
        "en": "The downloaded version does not match the signed one. I threw it away and changed "
              "nothing."},
    "no_space": {"ru": "На диске не хватает места для обновления.",
                 "de": "Auf der Festplatte ist nicht genug Platz für die Aktualisierung.",
                 "en": "There is not enough disk space for the update."},
    "no_backup": {"ru": "Прежней версии на этом компьютере нет, возвращаться не к чему.",
                  "de": "Auf diesem Computer liegt keine frühere Version, zu der ich zurück könnte.",
                  "en": "There is no previous version on this computer to go back to."},
    "not_launched": {"ru": "Не получилось запустить установку. Ничего не изменилось.",
                     "de": "Die Installation ließ sich nicht starten. Es hat sich nichts geändert.",
                     "en": "The installation could not be started. Nothing has changed."},
}

# The short half sentence inside "did not work: …" for what the installing process reports.
WHY: Dict[str, Dict[str, str]] = {
    "requirements": {"ru": "не скачались нужные ей части",
                     "de": "die nötigen Teile ließen sich nicht laden",
                     "en": "the parts it needs could not be downloaded"},
    "not_stopped": {"ru": "прежняя версия не остановилась",
                    "de": "die bisherige Version ließ sich nicht beenden",
                    "en": "the previous version did not stop"},
    "copy_failed": {"ru": "файлы не удалось заменить",
                    "de": "die Dateien ließen sich nicht ersetzen",
                    "en": "the files could not be replaced"},
    "broke_off": {"ru": "установка прервалась", "de": "die Installation wurde unterbrochen",
                  "en": "the installation was interrupted"},
    "no_backup": {"ru": "прежние файлы не удалось сохранить",
                  "de": "die bisherigen Dateien ließen sich nicht sichern",
                  "en": "the previous files could not be kept"},
    "": {"ru": "она не запустилась", "de": "sie ist nicht gestartet",
         "en": "it did not start"},
}

_LOCK = threading.Lock()
_LOOP: Dict[str, Any] = {"thread": None, "stop": None}


class Trouble(Exception):
    """An update that cannot go on; ``reason`` is a key of TEXTS."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def _words(table: Dict[str, Dict[str, str]], key: str, language: Optional[str]) -> str:
    entry = table.get(key) or table[""]
    return entry.get(language or cepuk_settings.language()) or entry["en"]


def text(key: str, language: Optional[str] = None, **values: Any) -> str:
    return _words(TEXTS, key, language).format(**values)


# ------------------------------------------------------------------ the signed list

def _canonical(obj: Any) -> str:
    """The one byte-exact JSON a signature is made over: sorted keys, no spaces."""
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def verify_release_list(raw: Any, sig_b64: Any, public_pem: Any) -> Dict[str, Any]:
    """``{"ok": True, "index": …}`` only when ``sig_b64`` is the ed25519 signature of exactly
    this list by the owner of ``public_pem`` (PEM bytes, text or path)."""
    try:
        index = json.loads(raw)
        signature = base64.b64decode(str(sig_b64 or "").strip(), validate=True)
        public = serialization.load_pem_public_key(mesh_policy_runtime._public_pem_bytes(public_pem))
        public.verify(signature, _canonical(index).encode("utf-8"))
    except (InvalidSignature, ValueError, TypeError, AttributeError, OSError):
        return {"ok": False, "reason": "the release signature is not valid"}
    return {"ok": True, "index": index}


def _releases_of(index: Any) -> List[Dict[str, Any]]:
    found = index.get("releases") if isinstance(index, dict) else None
    return [r for r in found if isinstance(r, dict)] if isinstance(found, list) else []


def _version_key(version: Any) -> Tuple[int, ...]:
    """Versions compare as numbers, so 1.10.0 is newer than 1.9.0."""
    parts = []
    for chunk in str(version or "").split("."):
        digits = chunk[:len(chunk) - len(chunk.lstrip("0123456789"))]
        parts.append(int(digits or 0))
    return tuple(parts + [0] * (3 - len(parts)))


def _is_revoked(release: Dict[str, Any]) -> bool:
    return release.get("revoked") is True


_NOT_IN_MESH = {
    "ru": {"recalled": "версия {version} отозвана",
           "too_old": "версия {version} ниже минимальной разрешённой {minimum}"},
    "de": {"recalled": "die Version {version} wurde zurückgezogen",
           "too_old": "die Version {version} ist älter als die kleinste erlaubte {minimum}"},
    "en": {"recalled": "version {version} was recalled",
           "too_old": "version {version} is older than the oldest one allowed, {minimum}"},
}


def version_gate(version: Any, index: Any, language: str = "ru") -> Dict[str, Any]:
    """May this version take part in Mesh? Not when it was recalled or is older than the list's
    ``minimum_mesh_version``."""
    words = _NOT_IN_MESH.get(language) or _NOT_IN_MESH["en"]
    if any(str(r.get("version")) == str(version) and _is_revoked(r) for r in _releases_of(index)):
        return {"allowed": False, "reason": words["recalled"].format(version=version)}
    minimum = str(index.get("minimum_mesh_version") or "") if isinstance(index, dict) else ""
    if minimum and _version_key(version) < _version_key(minimum):
        return {"allowed": False,
                "reason": words["too_old"].format(version=version, minimum=minimum)}
    return {"allowed": True, "reason": ""}


# ------------------------------------------------------------------ what this home knows

def core_version() -> str:
    """The installed version; "" in a checkout of the source code."""
    try:
        return (service.ROOT / VERSION_FILE).read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def load_index() -> Dict[str, Any]:
    """The last list that passed the signature check; {} before the first one."""
    return installer.read_json(installer.update_dir() / INDEX_FILE)


def _state() -> Dict[str, Any]:
    return installer.read_json(installer.update_dir() / STATE_FILE)


def _remember(**changes: Any) -> None:
    installer.write_json(installer.update_dir() / STATE_FILE, {**_state(), **changes})


def auto_update_enabled() -> bool:
    return _state().get("auto") is True


def set_auto_update(enabled: bool) -> None:
    _remember(auto=bool(enabled))


def _from_source() -> bool:
    return not core_version() or (service.ROOT / ".git").exists()


# ------------------------------------------------------------------ looking for a new version

def _open(url: str, timeout: float) -> Any:
    if urllib.parse.urlsplit(url).scheme not in ("https", "http"):
        raise Trouble("unreachable")
    request = urllib.request.Request(url, headers={"User-Agent": "Cepuk"})
    answer = urllib.request.urlopen(request, timeout=timeout)
    if answer.headers.get_content_type() == "text/html":
        # A login page of the network, not the file. Another address alone says nothing: GitHub keeps
        # its files on a server of its own, and what is believed is the signature.
        answer.close()
        raise Trouble("unreachable")
    return answer


def _index_url() -> str:
    return str(cepuk_settings.get("update.index_url", INDEX_URL))


def _fetch_index() -> Tuple[bytes, str]:
    try:
        with _open(_index_url(), 15) as answer:
            raw = answer.read(INDEX_MAX_BYTES)
        with _open(_index_url() + ".sig", 15) as answer:
            return raw, answer.read(10_000).decode("ascii", "replace")
    except (OSError, ValueError) as error:
        raise Trouble("unreachable") from error


def _trusted_key() -> bytes:
    try:
        key = (service.ROOT / "release_public.pem").read_bytes()
    except OSError as error:
        raise Trouble("not_trusted") from error
    if not (mesh_policy_runtime.release_key_anchored(key)
            or mesh_policy_runtime.release_key_test_enabled()):
        raise Trouble("not_trusted")
    return key


def check() -> str:
    """Fetch the list now. "" or the reason why this home still knows only the old one."""
    if _from_source():
        return "source"
    try:
        raw, signature = _fetch_index()
        verified = verify_release_list(raw, signature, _trusted_key())
        if not verified["ok"] or not isinstance(verified["index"], dict):
            raise Trouble("not_trusted")
        index = verified["index"]
        if float(index.get("issued") or 0) < float(load_index().get("issued") or 0):
            # An old list with a good signature would hide a recall.
            raise Trouble("old_list")
        installer.write_json(installer.update_dir() / INDEX_FILE, index)
        reason = ""
    except Trouble as trouble:
        reason = trouble.reason
    _remember(last_look=time.time(), last_reason=reason)
    return reason


def offer() -> Optional[Dict[str, Any]]:
    """The newest release that is newer than this one and was not recalled."""
    if _from_source():
        return None
    current = _version_key(core_version())
    newer = [r for r in _releases_of(load_index()) if not _is_revoked(r)
             and _version_key(r.get("version")) > current and r.get("url") and r.get("sha256")]
    return max(newer, key=lambda r: _version_key(r["version"])) if newer else None


def recalled() -> bool:
    current = core_version()
    return bool(current) and any(str(r.get("version")) == current and _is_revoked(r)
                                 for r in _releases_of(load_index()))


def notes_of(version: str, language: Optional[str] = None) -> List[str]:
    language = language or cepuk_settings.language()
    for release in _releases_of(load_index()):
        notes = release.get("notes")
        if str(release.get("version")) == version and isinstance(notes, dict):
            return [str(n) for n in notes.get(language) or notes.get("en") or []]
    return []


def _notes_text(version: str, language: Optional[str]) -> str:
    notes = notes_of(version, language)
    return "".join([text("notes", language)] + [f"\n• {n}" for n in notes]) if notes else ""


# ------------------------------------------------------------------ getting it

def _download(release: Dict[str, Any], target: Path) -> None:
    size = int(release.get("size") or 0)
    if not 0 < size <= ARCHIVE_MAX_BYTES:
        raise Trouble("damaged")
    if shutil.disk_usage(target.parent).free < size * 6:
        raise Trouble("no_space")
    digest, got = hashlib.sha256(), 0
    try:
        with _open(urllib.parse.urljoin(_index_url(), str(release["url"])), 60) as answer, \
                open(target, "wb") as out:
            while chunk := answer.read(1 << 20):
                got += len(chunk)
                if got > size:
                    raise Trouble("damaged")
                digest.update(chunk)
                out.write(chunk)
    except (OSError, ValueError) as error:
        raise Trouble("download") from error
    if got < size:
        raise Trouble("download")
    if digest.hexdigest() != release["sha256"]:
        raise Trouble("damaged")


def _unpack(archive: Path, staged: Path) -> None:
    """Unpack only plain files under ``Cepuk/``, none of them the person's own."""
    found, total = [], 0
    try:
        with zipfile.ZipFile(archive) as box:
            for item in box.infolist():
                if item.is_dir():
                    continue
                rel = item.filename.removeprefix(ARCHIVE_TOP)
                mode = item.external_attr >> 16
                total += item.file_size
                if (rel == item.filename or not installer.allowed(rel) or stat.S_ISLNK(mode)
                        or total > UNPACKED_MAX_BYTES):
                    raise Trouble("damaged")
                target = staged / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                with box.open(item) as source, open(target, "wb") as out:
                    shutil.copyfileobj(source, out)
                if mode & 0o111:
                    target.chmod(0o755)
                found.append(rel)
    except (zipfile.BadZipFile, NotImplementedError, RuntimeError) as error:
        raise Trouble("damaged") from error
    except OSError as error:
        raise Trouble("no_space") from error
    if sorted(found) != sorted(installer.read_list(staged)):
        raise Trouble("damaged")


def _prepare(release: Dict[str, Any]) -> None:
    folder = installer.update_dir()
    staged, archive = folder / installer.STAGED_DIR, folder / "download.zip"
    shutil.rmtree(staged, ignore_errors=True)
    staged.mkdir(parents=True)
    try:
        _download(release, archive)
        _unpack(archive, staged)
        version = (staged / VERSION_FILE).read_text(encoding="utf-8").strip()
        if version != release["version"] or not mesh_policy_runtime.verify_build(staged).get("ok"):
            raise Trouble("damaged")
    except BaseException:
        shutil.rmtree(staged, ignore_errors=True)
        raise
    finally:
        archive.unlink(missing_ok=True)


def _hand_over(job: Dict[str, Any]) -> None:
    """Start the process that outlives this server. Under systemd it needs a unit of its own:
    everything inside the server's unit is stopped together with the server."""
    path = installer.update_dir() / installer.JOB_FILE
    installer.write_json(path, {**job, "asked_at": time.time()})
    argv = [service.server_argv()[0], str(service.ROOT / "update_install_runtime.py")]
    keeper = service.keeper_file()
    quiet = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL,
             "stderr": subprocess.DEVNULL, "cwd": str(service.ROOT)}
    try:
        if keeper is not None and keeper.suffix == ".service":
            subprocess.run(["systemd-run", "--user", "--collect", "--quiet",
                            f"--working-directory={service.ROOT}", *argv],
                           check=True, timeout=30, **quiet)
        elif os.name == "nt":
            subprocess.Popen(argv, creationflags=subprocess.CREATE_NO_WINDOW
                             | subprocess.CREATE_NEW_PROCESS_GROUP, **quiet)
        else:
            subprocess.Popen(argv, start_new_session=True, **quiet)
    except (OSError, subprocess.SubprocessError) as error:
        log.exception("the installing process did not start")
        path.unlink(missing_ok=True)
        raise Trouble("not_launched") from error


def _begin(kind: str, asked_by: Dict[str, Any], auto: bool) -> Dict[str, Any]:
    if not _LOCK.acquire(blocking=False):
        return {"ok": False, "reason": "busy", "version": ""}
    version = ""
    try:
        if _from_source():
            raise Trouble("source")
        if service.running_pid() != os.getpid():
            raise Trouble("by_hand")
        if installer.job_running():
            raise Trouble("busy")
        if kind == "install":
            release = offer()
            if release is None:
                raise Trouble("nothing_new")
            version = release["version"]
            _prepare(release)
        else:
            version = previous_version()
            if not version:
                raise Trouble("no_backup")
        _hand_over({"kind": kind, "from": core_version(), "version": version, "auto": auto,
                    "asked_by": asked_by})
        return {"ok": True, "reason": "", "version": version}
    except Trouble as trouble:
        return {"ok": False, "reason": trouble.reason, "version": version}
    finally:
        _LOCK.release()


def install(asked_by: Optional[Dict[str, Any]] = None, auto: bool = False) -> Dict[str, Any]:
    """Get the offered version and hand over to the installing process, which stops this server a
    few seconds later. ``asked_by`` says where the result is told: project, user, session, path
    and language. Returns {"ok", "reason", "version"}; the reason is a key of TEXTS."""
    return _begin("install", asked_by or {}, auto)


def rollback(asked_by: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Go back to the version before the last update."""
    return _begin("rollback", asked_by or {}, False)


def previous_version() -> str:
    kept = installer.backups()
    return str(installer.read_json(kept[-1] / "backup.json").get("from") or "") if kept else ""


# ------------------------------------------------------------------ telling how it went

def result_text(result: Dict[str, Any], language: Optional[str] = None) -> str:
    kind, version = result.get("kind"), str(result.get("version") or "")
    if result.get("ok"):
        notes = _notes_text(version, language) if kind == "install" else ""
        return text(f"done_{kind}", language, version=version, notes=notes)
    why = _words(WHY, str(result.get("reason") or ""), language)
    return text(f"failed_{kind}", language, version=version, why=why)


def tell_result() -> None:
    """After the restart: say in the chat how the update went, once, and remember a version that
    did not work here so it is not installed by itself again."""
    path = installer.update_dir() / installer.RESULT_FILE
    result = installer.read_json(path)
    if not result or result.get("told"):
        return
    installer.write_json(path, {**result, "told": True})
    unwanted = result.get("from") if result.get("kind") == "rollback" else result.get("version")
    if unwanted and bool(result.get("ok")) == (result.get("kind") == "rollback"):
        _remember(skip=sorted({*_state().get("skip", []), str(unwanted)}))
    from memory_runtime import UNASKED, add_episode

    where = result.get("asked_by") or {}
    add_episode(foundation_runtime._p(where.get("project")), "assistant",
                result_text(result, where.get("language")), where.get("session"),
                where.get("user") or foundation_runtime.OWNER_USER_ID, where.get("path"),
                meta_text=UNASKED)


# ------------------------------------------------------------------ the daily look

def _nobody_is_talking(quiet: float = QUIET_SECONDS) -> bool:
    import infra.db as dbi
    import memory_maintenance_trigger_runtime

    if not memory_maintenance_trigger_runtime.model_is_free():
        return False
    connection = dbi.db_conn(foundation_runtime._p(None))
    try:
        last = connection.execute("SELECT MAX(ts) FROM episodes WHERE role = 'user'").fetchone()[0]
    finally:
        connection.close()
    return time.time() - float(last or 0) > quiet


def _tell_the_offer(release: Dict[str, Any]) -> bool:
    """Write the news of this version into the owner's chat, once; False while they are talking.

    It stands in the conversation of the page, so a plain «yes» there installs it."""
    if _state().get("announced") == release["version"]:
        return True
    if not _nobody_is_talking(NOTICE_QUIET_SECONDS):
        return False
    import cepuk_report_runtime
    import memory_runtime

    project = foundation_runtime._p(None)
    _remember(announced=release["version"])
    memory_runtime.add_episode(project, "assistant", report(cepuk_report_runtime.message_language(project)),
                               CHAT_SESSION, foundation_runtime.OWNER_USER_ID, None,
                               meta_text=memory_runtime.UNASKED)
    return True


def look_once() -> bool:
    """One turn of the background look: the daily check, then the installation if it is allowed,
    else the news in the chat. True when that news still waits for a pause in the talk."""
    if _from_source() or cepuk_settings.get("update.check", True) is False:
        return False
    if not 0 <= time.time() - float(_state().get("last_look") or 0) < DAY:
        check()
    release = offer()
    if not release or release["version"] in _state().get("skip", []):
        return False
    if not auto_update_enabled():
        return not _tell_the_offer(release)
    if _nobody_is_talking():
        done = install(auto=True)
        if not done["ok"]:
            log.warning("the update to %s was not installed: %s", done["version"], done["reason"])
    return False


def _loop(stop: threading.Event) -> None:
    pause = FIRST_LOOK_SECONDS
    # After an update the installing process still checks this very server: wait for its word.
    while installer.job_running():
        if stop.wait(2):
            return
    try:
        tell_result()
    except Exception:  # noqa: BLE001 - a message that cannot be stored must not stop the looks
        log.exception("the result of the update could not be told")
    while not stop.wait(pause):
        pause = LOOK_EVERY_SECONDS
        try:
            if look_once():
                pause = NOTICE_QUIET_SECONDS
        except Exception:  # noqa: BLE001 - tomorrow is another day
            log.exception("looking for a new version failed")


def start_update_watch() -> None:
    if _LOOP["thread"] is not None and _LOOP["thread"].is_alive():
        return
    stop = threading.Event()
    thread = threading.Thread(target=_loop, args=(stop,), name="cepuk-update", daemon=True)
    _LOOP.update(thread=thread, stop=stop)
    thread.start()


def stop_update_watch() -> None:
    if _LOOP["thread"] is None:
        return
    _LOOP["stop"].set()
    _LOOP["thread"].join(timeout=2.0)
    _LOOP.update(thread=None, stop=None)


# ------------------------------------------------------------------ the chat and the settings

def report(language: Optional[str] = None) -> str:
    """What there is to say about the version, from the list this home already has."""
    current = core_version()
    parts = [text("recalled", language, current=current)] if recalled() else []
    release = offer()
    if release:
        parts.append(text("offer", language, version=release["version"], current=current,
                          notes=_notes_text(release["version"], language)))
    elif not parts:
        parts.append(text("newest", language, current=current))
    return "\n".join(parts)


def is_offer(said: str) -> bool:
    """Whether this answer of Cepuk ended with the offer to update."""
    last_line = str(said or "").strip().rsplit("\n", 1)[-1]
    return any(last_line == words.rsplit("\n", 1)[-1] for words in TEXTS["offer"].values())


def act(action: str, asked_by: Dict[str, Any], language: Optional[str] = None) -> str:
    """Do what was asked and say what comes of it."""
    if action in ("auto_on", "auto_off"):
        set_auto_update(action == "auto_on")
        return text(action, language)
    if action == "rollback":
        done = rollback(asked_by)
        return text("going_back" if done["ok"] else done["reason"], language,
                    version=done["version"])
    reason = "source" if _from_source() else check()
    if action != "install":
        return text(reason, language) if reason else report(language)
    if reason and offer() is None:
        return text(reason, language)
    done = install(asked_by)
    return text("started" if done["ok"] else done["reason"], language, version=done["version"])


def handle_core_update(slots: Any, message: str, project: str, user_id: str, session_id: str,
                       cpath: str, language: Optional[str] = None) -> str:
    """The skill ``core_update``: the model read what the person wants into the slot ``action``."""
    import mission_runtime

    action = str((slots or {}).get("action") or "").strip().lower()
    if action not in ("install", "rollback", "auto_on", "auto_off"):
        action = "check"
    elif not mission_runtime.is_owner(project, user_id):
        return text("owner_only", language)
    said = act(action, {"project": project, "user": user_id, "session": session_id, "path": cpath,
                        "language": language}, language)
    if is_offer(said) and mission_runtime.is_owner(project, user_id):
        _remember(announced=offer()["version"])  # the owner has just read it
    return said


def page_state(language: Optional[str] = None) -> Dict[str, Any]:
    """Everything the settings gear shows about the version."""
    release = offer()
    result = installer.read_json(installer.update_dir() / installer.RESULT_FILE)
    recent = 0 <= time.time() - float(result.get("at") or 0) < DAY
    return {
        "version": core_version(),
        "source": _from_source(),
        "offer": release["version"] if release else "",
        "notes": notes_of(release["version"], language) if release else [],
        "recalled": text("recalled", language, current=core_version()) if recalled() else "",
        "previous": previous_version(),
        "auto": auto_update_enabled(),
        "running": installer.job_running(),
        "last": result_text(result, language) if recent else "",
    }
