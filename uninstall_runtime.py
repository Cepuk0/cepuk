#!/usr/bin/env python3
"""Removes Cepuk from this computer. ``uninstall.sh`` and ``windows/Cepuk-Uninstall.cmd`` start it.

Two ways: ``keep_data`` takes the program away and leaves memory and settings, ``remove_all`` takes
those too, after a second question and the offer of a copy. Whoever says no, or says nothing, loses
nothing.

Only what belongs to Cepuk goes: the files of the release list, what the installer and the server
made in this folder, the start by itself, the icon and the entry among the Windows apps. Somebody
who unpacked the archive into a folder of their own keeps everything else in it. A copy of the
source code has no such list and is left for its owner to delete.

Only the standard library is needed, no settings and no running server: a broken Cepuk can be
removed as well.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional

import cepuk_service_runtime as service
import engine_memory_runtime
import install_ledger_runtime
import update_install_runtime

LANGUAGES = ("ru", "de", "en")
VARIANTS = ("keep_data", "remove_all")
EXIT_REFUSED = 2

# What the installer and the server make inside the folder, beside the files of the release.
MADE_HERE = (".venv", ".python", "__pycache__")
EVENTS = "logs/execution_events"  # what the running server notes about its own steps
PERSONAL = ("projects", "config")
SHORTCUTS = ("Cepuk.url", "Cepuk.webloc", "cepuk.desktop")
OLLAMA_URL = "http://127.0.0.1:11434"
YES_WORDS = {"да", "д", "ja", "j", "yes", "y"}

TEXTS: Dict[str, Dict[str, str]] = {
    "keep_data_label": {
        "ru": "Удалить программу, сохранить мои данные",
        "de": "Programm entfernen, meine Daten behalten",
        "en": "Remove the program, keep my data"},
    "remove_all_label": {
        "ru": "Удалить всё: и память, и настройки",
        "de": "Alles entfernen: auch Gedächtnis und Einstellungen",
        "en": "Remove everything: memory and settings too"},
    "variant_question": {
        "ru": "Что сделать? 1 или 2:", "de": "Was soll passieren? 1 oder 2:",
        "en": "What shall I do? 1 or 2:"},
    "confirm_first": {
        "ru": "Удалить Cepuk из папки {root}? (да/нет)",
        "de": "Cepuk aus dem Ordner {root} entfernen? (ja/nein)",
        "en": "Remove Cepuk from the folder {root}? (yes/no)"},
    "confirm_second": {
        "ru": "Всё, что Cepuk запомнил, исчезнет навсегда. Точно удалить? (да/нет)",
        "de": "Alles, was Cepuk sich gemerkt hat, ist dann für immer weg. Wirklich entfernen? "
              "(ja/nein)",
        "en": "Everything Cepuk remembers will be gone for good. Really remove it? (yes/no)"},
    "copy_question": {
        "ru": "Сохранить перед этим копию памяти и настроек одним файлом? (да/нет)",
        "de": "Vorher eine Kopie von Gedächtnis und Einstellungen in einer Datei sichern? "
              "(ja/nein)",
        "en": "Save a copy of the memory and settings in one file first? (yes/no)"},
    "model_question": {
        "ru": "Модель {model} скачана для Cepuk и занимает много места. Удалить и её? (да/нет)",
        "de": "Das Modell {model} wurde für Cepuk geladen und braucht viel Platz. Auch entfernen? "
              "(ja/nein)",
        "en": "The model {model} was downloaded for Cepuk and takes a lot of space. Remove it "
              "too? (yes/no)"},
    "refused": {
        "ru": "Ничего не удалено.", "de": "Es wurde nichts entfernt.",
        "en": "Nothing was removed."},
    "copy_failed": {
        "ru": "Копию сохранить не получилось: {reason}\nПоэтому ничего не удалено.",
        "de": "Die Kopie ließ sich nicht sichern: {reason}\nDeshalb wurde nichts entfernt.",
        "en": "The copy could not be saved: {reason}\nSo nothing was removed."},
    "not_stopped": {
        "ru": "Cepuk ещё работает, и остановить его не получилось. Ничего не удалено.",
        "de": "Cepuk läuft noch und ließ sich nicht beenden. Es wurde nichts entfernt.",
        "en": "Cepuk is still running and could not be stopped. Nothing was removed."},
    "removed": {
        "ru": "Cepuk удалён.", "de": "Cepuk ist entfernt.", "en": "Cepuk is removed."},
    "data_here": {
        "ru": "Память и настройки остались здесь: {root}\nЧтобы вернуть Cepuk, распакуйте архив "
              "в эту же папку и запустите установку.",
        "de": "Gedächtnis und Einstellungen liegen weiter hier: {root}\nWenn Cepuk zurückkommen "
              "soll: das Archiv in denselben Ordner entpacken und die Installation starten.",
        "en": "Memory and settings are still here: {root}\nTo bring Cepuk back, unpack the archive "
              "into the same folder and start the installation."},
    "copy_here": {
        "ru": "Копия памяти: {file}\nЧтобы вернуть её, распакуйте файл в папку Cepuk.",
        "de": "Kopie des Gedächtnisses: {file}\nZum Zurückholen die Datei in den Cepuk-Ordner "
              "entpacken.",
        "en": "Copy of the memory: {file}\nTo bring it back, unpack the file into the Cepuk "
              "folder."},
    "model_removed": {
        "ru": "Модель {model} удалена.", "de": "Das Modell {model} ist entfernt.",
        "en": "The model {model} is removed."},
    "model_stays": {
        "ru": "Модель {model} осталась. Удалить её можно командой: ollama rm {model}",
        "de": "Das Modell {model} ist noch da. Entfernen lässt es sich mit: ollama rm {model}",
        "en": "The model {model} is still here. You can remove it with: ollama rm {model}"},
    "ollama_stays": {
        "ru": "Программа Ollama осталась: ею могут пользоваться и другие. Как её убрать: {how}",
        "de": "Das Programm Ollama ist noch da, vielleicht nutzen es auch andere Programme. So "
              "lässt es sich entfernen: {how}",
        "en": "The program Ollama is still here, other programs may be using it. To remove it: "
              "{how}"},
    "how_windows": {
        "ru": "Параметры Windows, «Приложения», Ollama.",
        "de": "Windows-Einstellungen, „Apps“, Ollama.",
        "en": "Windows Settings, “Apps”, Ollama."},
    "how_mac": {
        "ru": "закройте Ollama (значок вверху экрана) и перенесите её из папки «Программы» в корзину.",
        "de": "Ollama beenden (Symbol oben am Bildschirm), dann aus dem Ordner „Programme“ in den "
              "Papierkorb ziehen.",
        "en": "quit Ollama (icon at the top of the screen), then move it from the Applications folder "
              "to the Trash."},
    "how_linux": {
        "ru": "https://docs.ollama.com/linux, раздел Uninstall.",
        "de": "https://docs.ollama.com/linux, Abschnitt „Uninstall“.",
        "en": "https://docs.ollama.com/linux, section “Uninstall”."},
    "after_close": {
        "ru": "Последние файлы исчезнут сами, когда вы закроете это окно.",
        "de": "Die letzten Dateien verschwinden von selbst, sobald dieses Fenster zu ist.",
        "en": "The last files go away by themselves once this window is closed."},
    "others": {
        "ru": "В папке {root} остались файлы, которые не принадлежат Cepuk: {names}",
        "de": "Im Ordner {root} liegen noch Dateien, die nicht zu Cepuk gehören: {names}",
        "en": "The folder {root} still has files that do not belong to Cepuk: {names}"},
    "failed": {
        "ru": "Это удалить не получилось, уберите вручную: {names}",
        "de": "Das ließ sich nicht entfernen, bitte von Hand löschen: {names}",
        "en": "This could not be removed, please delete it by hand: {names}"},
    "source_copy": {
        "ru": "Cepuk остановлен и больше не запускается сам. Это копия исходного кода, поэтому "
              "папку {root} удалите самостоятельно.",
        "de": "Cepuk ist beendet und startet nicht mehr von allein. Das hier ist eine Kopie des "
              "Quellcodes, den Ordner {root} bitte selbst löschen.",
        "en": "Cepuk is stopped and no longer starts by itself. This is a copy of the source code, "
              "so please delete the folder {root} yourself."},
}


def text(key: str, language: str, **values: Any) -> str:
    entry = TEXTS[key]
    return (entry.get(language) or entry["en"]).format(**values)


def variant_labels(language: str) -> List[Dict[str, str]]:
    """The two ways, in the order in which the window and the settings show them."""
    return [{"id": variant, "label": text(f"{variant}_label", language)} for variant in VARIANTS]


def uninstall_command() -> str:
    """What a person starts in order to remove the Cepuk of this folder."""
    if os.name == "nt":
        return f'"{service.ROOT / "windows" / "Cepuk-Uninstall.cmd"}"'
    return f'bash "{service.ROOT / "uninstall.sh"}"'


# ------------------------------------------------------------------ the questions

def ask(question: str) -> str:
    """One answer from the window; "" when nobody is there to give one."""
    print(question, end=" ", flush=True)
    line = sys.stdin.readline() if sys.stdin is not None else ""
    if not line:
        print()
    return line.strip().lower()


def agrees(question: str) -> bool:
    return ask(question) in YES_WORDS


def ask_variant(language: str) -> str:
    for number, way in enumerate(variant_labels(language), start=1):
        print(f"{number}. {way['label']}")
    return {"1": "keep_data", "2": "remove_all"}.get(ask(text("variant_question", language)), "")


# ------------------------------------------------------------------ the copy of the memory

def save_copy() -> Path:
    """Memory and settings in one archive beside the folder, readable only for its owner."""
    root = service.ROOT
    folder = root.parent if os.access(root.parent, os.W_OK) else Path.home()
    path = folder / time.strftime("Cepuk-memory-%Y-%m-%d-%H%M%S.zip")
    try:
        with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as raw:
            # An old date of a file must not stop the copy: archives begin with the year 1980.
            with zipfile.ZipFile(raw, "w", zipfile.ZIP_DEFLATED, strict_timestamps=False) as archive:
                for top in PERSONAL:
                    for file in sorted((root / top).rglob("*")):
                        if file.is_file():
                            archive.write(file, file.relative_to(root).as_posix())
    except OSError:
        path.unlink(missing_ok=True)
        raise
    return path


# ------------------------------------------------------------------ outside the folder

def remove_shortcuts() -> List[str]:
    """The icons the journal remembers; returns those that could not be removed."""
    stuck = []
    for entry in install_ledger_runtime.read_ledger(service.ROOT):
        path = Path(str(entry.get("target") or ""))
        if entry.get("where") == "files" and path.name in SHORTCUTS and not remove(path):
            stuck.append(str(path))
    return stuck


def remove_windows_app() -> None:
    """Take this folder's Cepuk off the list of installed apps."""
    if os.name != "nt":
        return
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, service.WINDOWS_APP_KEY) as key:
            ours = Path(winreg.QueryValueEx(key, "InstallLocation")[0]) == service.ROOT
        if ours:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, service.WINDOWS_APP_KEY)
    except OSError:
        pass  # not on the list


def installed(kind: str) -> List[str]:
    """The programs and models the journal calls ``added`` (by us) or ``used`` (here before)."""
    return [str(entry.get("target")) for entry in install_ledger_runtime.read_ledger(service.ROOT)
            if entry.get("where") == "installed" and entry.get("kind") == kind]


def _ask_engine(method: str, path: str, body: Dict[str, object]) -> bool:
    request = urllib.request.Request(OLLAMA_URL + path, method=method, data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(request, timeout=60) as answer:
            return answer.status == 200
    except OSError:
        return False


def remove_model(model: str) -> bool:
    # Deleted from the disk alone it would stay in the memory of the computer for half an hour.
    _ask_engine("POST", "/api/generate", {"model": model, "keep_alive": 0})
    return _ask_engine("DELETE", "/api/delete", {"model": model})


# ------------------------------------------------------------------ the folder itself

def remove(path: Path) -> bool:
    """Delete a file, a link or a whole folder; True when it is gone. One file in use does not
    stop the rest of its folder from going."""
    try:
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path, ignore_errors=True)
        else:
            path.unlink(missing_ok=True)
    except OSError:
        pass
    return not os.path.lexists(path)


def _remove_empty(folder: Path) -> None:
    """Delete the folders below ``folder``, and itself, as far as nothing is left in them."""
    for path in sorted((p for p in folder.rglob("*") if p.is_dir() and not p.is_symlink()),
                       key=lambda p: len(p.parts), reverse=True):
        _remove_if_empty(path)
    _remove_if_empty(folder)


def _remove_if_empty(folder: Path) -> None:
    try:
        folder.rmdir()
    except OSError:
        pass


def remove_program(files: List[str]) -> List[Path]:
    """Delete the release and what was made beside it; returns what could not be deleted."""
    root = service.ROOT
    stuck = [root / rel for rel in files + [update_install_runtime.LIST_FILE]
             if not remove(root / rel)]
    for top in sorted({rel.split("/")[0] for rel in files if "/" in rel}):
        for cache in list((root / top).rglob("__pycache__")):
            remove(cache)
        _remove_empty(root / top)
    # Everything the server wrote down for itself, but not the journal: the next installation
    # goes on with it.
    journal = install_ledger_runtime.ledger_path(root)
    own = [path for path in service.run_dir().glob("*") if path != journal]
    stuck += [p for p in [root / name for name in (*MADE_HERE, EVENTS)] + own if not remove(p)]
    _remove_if_empty((root / EVENTS).parent)
    return stuck


def stop_programs_of_folder() -> None:
    """Windows never deletes a file in use, so whatever still runs from this folder is stopped.
    This process and its launcher are spared."""
    prefix = str(service.ROOT).replace("'", "''") + "\\"
    script = (f"Get-CimInstance Win32_Process | Where-Object {{ $_.ExecutablePath -and "
              f"$_.ExecutablePath.StartsWith('{prefix}', 'OrdinalIgnoreCase') -and "
              f"$_.ProcessId -notin {os.getpid()},{os.getppid()} }} | "
              "ForEach-Object { Stop-Process -Id $_.ProcessId -Force }")
    subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                   stdin=subprocess.DEVNULL, capture_output=True, check=False,
                   env=service.powershell_environment())


def finish_after_exit(paths: List[Path]) -> bool:
    """Windows: delete what this very program holds open, its own Python, once it has ended.
    Tries for up to ten minutes; the folder itself goes only when nothing else is in it."""
    names = {f"CEPUK_{number}": str(path) for number, path in enumerate(paths)}
    steps = " & ".join(f'rmdir /s /q "%{name}%" 2>nul' for name in names)
    first_left = " ".join(f'if not exist "%{name}%"' for name in names)
    command = (f'cmd.exe /d /s /c "for /l %i in (1,1,300) do @({steps} & '
               f'{first_left} (rmdir "%CEPUK_ROOT%" 2>nul & exit) & ping -n 3 127.0.0.1 >nul)"')
    try:
        subprocess.Popen(command, cwd=tempfile.gettempdir(), stdin=subprocess.DEVNULL,
                         env={**os.environ, **names, "CEPUK_ROOT": str(service.ROOT)},
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except OSError:
        return False
    return True


# ------------------------------------------------------------------ the removal

def uninstall(variant: str, language: str, copy: bool = False, model_too: bool = False) -> int:
    """Everything was asked before: from here on nothing is asked, only done and reported."""
    root = service.ROOT
    say = lambda key, **values: print(text(key, language, **values), flush=True)  # noqa: E731
    files = update_install_runtime.read_list(root)
    added = installed("added")
    os.chdir(tempfile.gettempdir())
    if not service.stop()["ok"]:
        say("not_stopped")
        return 1
    saved: Optional[Path] = None
    if copy:
        try:
            saved = save_copy()
        except OSError as problem:
            say("copy_failed", reason=problem)
            service.start(wait=0)
            return 1
    service.disable()
    if os.name == "nt":
        stop_programs_of_folder()
    stuck = remove_shortcuts()
    remove_windows_app()
    engine_memory_runtime.forget(root)
    if not files:
        say("source_copy", root=root)
        if saved is not None:
            say("copy_here", file=saved)
        return 0

    models = [name for name in added if name != "Ollama"]
    gone = [name for name in models if model_too and remove_model(name)]
    left = remove_program(files)
    if variant == "remove_all":
        left += [root / name for name in (*PERSONAL, service.RUN_DIR_NAME)
                 if not remove(root / name)]
        _remove_if_empty(root)
    later = [path for path in left if path.name in MADE_HERE and path.parent == root]
    if os.name == "nt" and later and finish_after_exit(later):
        left = [path for path in left if path not in later]
    else:
        later = []

    say("removed")
    if variant == "keep_data":
        say("data_here", root=root)
    if saved is not None:
        say("copy_here", file=saved)
    for name in models:
        say("model_removed" if name in gone else "model_stays", model=name)
    if "Ollama" in added:
        how = {"nt": "how_windows"}.get(os.name) or (
            "how_mac" if sys.platform == "darwin" else "how_linux")
        say("ollama_stays", how=text(how, language))
    if later:
        say("after_close")
    stuck += [str(path) for path in left]
    if stuck:
        say("failed", names=", ".join(stuck))
    known = {*PERSONAL, service.RUN_DIR_NAME} if variant == "keep_data" else set()
    known |= {path.relative_to(root).parts[0] for path in [*later, *left]}
    others = sorted(p.name for p in root.iterdir() if p.name not in known) if root.is_dir() else []
    if others:
        say("others", root=root, names=", ".join(others))
    return 1 if stuck else 0


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="uninstall", description="Removes Cepuk.")
    parser.add_argument("--language", choices=LANGUAGES)
    parser.add_argument("--variant", choices=VARIANTS)
    parser.add_argument("--confirm", action="count", default=0,
                        help="says yes in advance; remove_all needs it twice")
    parser.add_argument("--copy", choices=("yes", "no"), help="save a copy of the memory first")
    parser.add_argument("--model", choices=("remove", "keep"), help="the downloaded model")
    args = parser.parse_args(argv)
    language = args.language or service.person_language()

    variant = args.variant or ask_variant(language)
    questions = ["confirm_first"] + ["confirm_second"] * (variant == "remove_all")
    if not variant or not all(agrees(text(key, language, root=service.ROOT))
                              for key in questions[args.confirm:]):
        print(text("refused", language))
        return EXIT_REFUSED
    copy = args.copy == "yes" or (variant == "remove_all" and args.copy is None
                                  and agrees(text("copy_question", language)))
    models = [name for name in installed("added") if name != "Ollama"]
    model_too = args.model == "remove" or (
        bool(models) and args.model is None
        and agrees(text("model_question", language, model=", ".join(models))))
    return uninstall(variant, language, copy=copy, model_too=model_too)


if __name__ == "__main__":
    sys.exit(main())
