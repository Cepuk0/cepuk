#!/usr/bin/env python3
"""The second half of an update: a process of its own that swaps the files of Cepuk.

A server cannot replace itself while it runs, so ``update_runtime`` prepares and verifies the new
version, writes a job and starts this file next to the server. Here the server is stopped, every
file about to change is kept, the new files are put in place, the server is started again and
asked for its version. When it does not come back as the new version, the old files return and the
old version starts.

What belongs to the person is never written: ``projects/``, ``config/cepuk.yaml``, the ``Cepuk/``
folder, the interpreter and any file no release list names (a plugin of their own, for example).
Only the standard library and ``cepuk_service_runtime`` are used, all imported before the first
file changes.
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import sqlite3
import subprocess
import sys
import time
import urllib.request
from pathlib import Path, PurePosixPath
from typing import Any, Dict, List

import cepuk_service_runtime as service

log = logging.getLogger("update_install")

JOB_FILE = "job.json"
RESULT_FILE = "result.json"
STAGED_DIR = "staged"
BACKUPS_DIR = "backups"
PRESENT_DIR = "present"  # what was there before a step back, until that step has worked
LIST_FILE = "release_files.txt"
VERSION_FILE = "VERSION"
REQUIREMENTS_FILE = "requirements.txt"
KEEP_BACKUPS = 2
# The answer «I am updating now» must reach the person before the server goes down.
REPLY_PAUSE = 3

_PERSONAL_TOPS = {"projects", "cepuk", ".venv", ".python", ".git", "backups", "logs"}


def update_dir() -> Path:
    return service.run_dir() / "update"


def allowed(rel: str) -> bool:
    """Whether a release may write this path: inside the folder and nothing of the person's."""
    path = PurePosixPath(rel)
    if (not rel or "\\" in rel or ":" in rel or path.is_absolute()
            or ".." in path.parts or str(path) != rel):
        return False
    return path.parts[0].lower() not in _PERSONAL_TOPS and rel.lower() != "config/cepuk.yaml"


def read_list(folder: Path) -> List[str]:
    """The files a release consists of; [] for a build made before there was such a list."""
    try:
        lines = (folder / LIST_FILE).read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    return [line for line in lines if line and allowed(line)]


def read_json(path: Path) -> Dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def write_json(path: Path, data: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    draft = path.with_name(path.name + ".tmp")
    draft.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.replace(draft, path)


def _put(source: Path, target: Path) -> None:
    """One file in one step: whoever looks sees the old file or the new one, never a half."""
    target.parent.mkdir(parents=True, exist_ok=True)
    draft = target.with_name(target.name + ".cepuk-new")
    shutil.copyfile(source, draft)
    if os.access(source, os.X_OK):
        draft.chmod(0o755)
    os.replace(draft, target)


def _same(one: Path, other: Path) -> bool:
    return one.is_file() and other.is_file() and one.read_bytes() == other.read_bytes()


# ------------------------------------------------------------------ keeping and returning

def backups() -> List[Path]:
    """The kept copies that are whole, oldest first."""
    folder = update_dir() / BACKUPS_DIR
    found = [p for p in folder.glob("*") if (p / "backup.json").is_file()]
    return sorted(found, key=lambda p: p.name)


def _keep(changed: List[str], versions: Dict[str, str], place: Path) -> None:
    """Copy aside every file that is about to change."""
    shutil.rmtree(place, ignore_errors=True)
    kept, added = [], []
    for rel in changed:
        source = service.ROOT / rel
        if source.is_file():
            _put(source, place / "files" / rel)
            kept.append(rel)
        else:
            added.append(rel)
    write_json(place / "backup.json", {**versions, "kept": kept, "added": added})


def _keep_memory(place: Path) -> None:
    """A copy only for a human in need: going back never overwrites what was said meanwhile."""
    for database in (service.ROOT / "projects").glob("*/memory.sqlite"):
        copy = place / "memory" / database.parent.name / database.name
        copy.parent.mkdir(parents=True, exist_ok=True)
        before, after = sqlite3.connect(database), sqlite3.connect(copy)
        try:
            before.backup(after)
        finally:
            before.close()
            after.close()


def _give_back(place: Path) -> None:
    note = read_json(place / "backup.json")
    before = _requirements()
    for rel in note.get("kept", []):
        if allowed(rel):
            _put(place / "files" / rel, service.ROOT / rel)
    for rel in note.get("added", []):
        if allowed(rel):
            (service.ROOT / rel).unlink(missing_ok=True)
    if _requirements() != before:
        _install_requirements()


# ------------------------------------------------------------------ the new files

def _requirements() -> bytes:
    try:
        return (service.ROOT / REQUIREMENTS_FILE).read_bytes()
    except OSError:
        return b""


def _install_requirements() -> bool:
    python = service.server_argv()[0]
    done = subprocess.run([python, "-m", "pip", "install", "--disable-pip-version-check", "-r",
                           str(service.ROOT / REQUIREMENTS_FILE)], cwd=str(service.ROOT),
                          stdin=subprocess.DEVNULL, stdout=sys.stdout, stderr=sys.stderr)
    return done.returncode == 0


def _swap(staged: Path, new: List[str], gone: List[str]) -> str:
    """Put the new version in place; "" or the reason why it could not be done."""
    before = _requirements()
    for rel in new:
        _put(staged / rel, service.ROOT / rel)
    for rel in gone:
        (service.ROOT / rel).unlink(missing_ok=True)
    if _requirements() != before and not _install_requirements():
        return "requirements"
    return ""


def _comes_back(version: str) -> str:
    """Start the server; "" when it answers as ``version`` and opens its page."""
    started = service.start()
    if not started["ok"]:
        return started["reason"]
    if service.fetch_json("/version", timeout=15).get("version") != version:
        return "wrong_version"
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(service.url() + "/", timeout=30) as page:
            return "" if page.status == 200 else "no_page"
    except OSError:
        return "no_page"


# ------------------------------------------------------------------ the two jobs

def _install(job: Dict[str, Any], note: Any) -> str:
    staged = update_dir() / STAGED_DIR
    new = read_list(staged)
    if not new or any(not (staged / rel).is_file() for rel in new):
        return "incomplete"
    changed = [rel for rel in new if not _same(staged / rel, service.ROOT / rel)]
    gone = [rel for rel in read_list(service.ROOT) if rel not in set(new)
            and (service.ROOT / rel).is_file()]
    if not service.stop()["ok"]:
        return "not_stopped"
    place = update_dir() / BACKUPS_DIR / time.strftime("%Y%m%d-%H%M%S")
    try:
        _keep_memory(place)
        _keep(changed + gone, {"from": job["from"], "to": job["version"]}, place)
    except (OSError, sqlite3.Error):
        log.exception("the old version could not be kept")
        shutil.rmtree(place, ignore_errors=True)
        service.start()
        return "no_backup"
    note(stage="swapping", backup=str(place))
    try:
        trouble = _swap(staged, changed, gone)
    except OSError:
        log.exception("the new files could not be put in place")
        trouble = "copy_failed"
    if not trouble:
        note(stage="checking")
        trouble = _comes_back(job["version"])
    if trouble:
        log.error("version %s did not come up (%s), going back", job["version"], trouble)
        service.stop()
        note(stage="swapping")
        _give_back(place)
        note(stage="returned")
        service.start()
        shutil.rmtree(place, ignore_errors=True)
        return trouble
    for old in backups()[:-KEEP_BACKUPS]:
        shutil.rmtree(old, ignore_errors=True)
    return ""


def _rollback(job: Dict[str, Any], note: Any) -> str:
    place = backups()[-1] if backups() else None
    if place is None:
        return "no_backup"
    if not service.stop()["ok"]:
        return "not_stopped"
    kept = read_json(place / "backup.json")
    present = update_dir() / PRESENT_DIR
    _keep(kept.get("kept", []) + kept.get("added", []), {"from": job["from"]}, present)
    note(stage="swapping", backup=str(place))
    _give_back(place)
    note(stage="checking")
    trouble = _comes_back(str(kept.get("from") or ""))
    if trouble:
        log.error("the previous version does not start (%s), keeping this one", trouble)
        service.stop()
        note(stage="swapping", backup=str(present))
        _give_back(present)
        note(stage="returned")
        service.start()
    else:
        shutil.rmtree(place, ignore_errors=True)
    shutil.rmtree(present, ignore_errors=True)
    return trouble


def run_job() -> int:
    path = update_dir() / JOB_FILE
    job = read_json(path)
    if job.get("kind") not in ("install", "rollback"):
        return 2

    def note(**changes: Any) -> None:
        job.update(changes)
        write_json(path, job)

    note(pid=os.getpid(), stage="waiting")
    time.sleep(REPLY_PAUSE)
    log.info("%s: %s -> %s", job["kind"], job.get("from"), job.get("version"))
    try:
        trouble = (_install if job["kind"] == "install" else _rollback)(job, note)
    except Exception:  # noqa: BLE001 - the person must get their Cepuk back whatever happened
        log.exception("the update broke off")
        trouble = "broke_off"
        _return_half_done(job)
        service.start()
    _close(job, trouble)
    log.info("done: %s", trouble or "ok")
    return 1 if trouble else 0


def _close(job: Dict[str, Any], trouble: str) -> None:
    """Write the result down for the server to tell, and forget the job."""
    write_json(update_dir() / RESULT_FILE, {
        "ok": not trouble, "reason": trouble, "kind": job["kind"], "from": job.get("from", ""),
        "version": job.get("version", ""), "asked_by": job.get("asked_by") or {},
        "at": time.time()})
    shutil.rmtree(update_dir() / STAGED_DIR, ignore_errors=True)
    (update_dir() / JOB_FILE).unlink(missing_ok=True)


def _return_half_done(job: Dict[str, Any]) -> None:
    # A version nobody has seen answering yet is not trusted either: it may be the broken one.
    if job.get("stage") in ("swapping", "checking") and job.get("backup"):
        log.warning("an update was interrupted, the kept files come back")
        _give_back(Path(job["backup"]))


def helper_alive(pid: int) -> bool:
    return pid > 0 and "update_install_runtime.py" in service.command_line(pid)


def job_running() -> bool:
    """Whether an update is under way: its process lives or was asked to start just now."""
    job = read_json(update_dir() / JOB_FILE)
    if job.get("pid"):
        return helper_alive(int(job["pid"]))
    return bool(job) and time.time() - float(job.get("asked_at") or 0) < 60


def recover() -> None:
    """Finish what a power cut interrupted. A folder left between two versions gets the kept files
    back; the server calls this before it loads anything else of Cepuk."""
    job = read_json(update_dir() / JOB_FILE)
    if job.get("kind") not in ("install", "rollback") or job_running():
        return
    _return_half_done(job)
    try:
        now = (service.ROOT / VERSION_FILE).read_text(encoding="utf-8").strip()
    except OSError:
        now = ""
    _close(job, "" if now == job.get("version") else "broke_off")


if __name__ == "__main__":
    os.chdir(service.ROOT)
    update_dir().mkdir(parents=True, exist_ok=True)
    _stream = open(update_dir() / "update.log", "a", encoding="utf-8", buffering=1)  # noqa: SIM115
    os.dup2(_stream.fileno(), 1)
    os.dup2(_stream.fileno(), 2)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    # The settings are read with a library of the environment: load it before pip may change it.
    service.bind_address()
    raise SystemExit(run_job())
