#!/usr/bin/env python3
"""Installs Cepuk: the one installer for Linux, macOS and Windows.

``install.sh`` and ``windows/setup.ps1`` only give the folder a Python of its own and start this
file. From here on every system goes the same way: is the computer good enough, the libraries,
the check of the signed build, the settings, the model engine (Ollama), one model, one short
answer as proof, the start by itself, the icon and the chat in the browser.

Nothing is changed before the computer has passed the check. Every change outside this folder is
written into the journal (``install_ledger_runtime``), which the removal reads later. A second run
repairs: what is already there stays, the settings of the person too.

Exit codes: 0 installed, 1 something failed, 3 this computer is not suitable.
"""
from __future__ import annotations

import argparse
import importlib
import json
import os
import platform
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import time
import webbrowser
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

import cepuk_service_runtime as service
import engine_memory_runtime
import install_ledger_runtime
import install_requirements_runtime as requirements
from model_profile_runtime import PROFILES

ROOT = Path(__file__).resolve().parent
EXIT_UNSUITABLE = 3
OLLAMA_URL = "http://127.0.0.1:11434"
OLLAMA_SCRIPTS = {"nt": "https://ollama.com/install.ps1", "posix": "https://ollama.com/install.sh"}
# Room beyond the model's own size: the engine and the parts it unpacks; the libraries of Cepuk.
ENGINE_GB, LIBRARIES_GB = 3.0, 1.5
PULL_ATTEMPTS = 8
ANSWER_TIMEOUT = 600  # the first answer loads the model from the disk
REPORT_NAME = "Cepuk-install-report.txt"

TEXTS: Dict[str, Dict[str, str]] = {
    "welcome": {
        "ru": "Устанавливаю Cepuk. Компьютер подходит: {machine}.",
        "de": "Cepuk wird installiert. Der Computer passt: {machine}.",
        "en": "Installing Cepuk. This computer fits: {machine}."},
    "disk": {
        "ru": "Мало места на диске ({place}): нужно около {need} ГБ, свободно {have} ГБ. "
              "Ничего не установлено.",
        "de": "Zu wenig Platz auf der Festplatte ({place}): nötig sind etwa {need} GB, frei sind "
              "{have} GB. Es wurde nichts installiert.",
        "en": "Not enough disk space ({place}): about {need} GB is needed, {have} GB is free. "
              "Nothing was installed."},
    "remote_silent": {
        "ru": "В настройках указана модель на другом компьютере ({url}), но он не отвечает.",
        "de": "Laut Einstellungen läuft das Modell auf einem anderen Computer ({url}), aber der "
              "antwortet nicht.",
        "en": "The settings name a model on another computer ({url}), but it does not answer."},
    "remote_no_model": {
        "ru": "На компьютере с моделью ({url}) нет {model}. Выполните там: ollama pull {model}",
        "de": "Auf dem Computer mit dem Modell ({url}) fehlt {model}. Bitte dort ausführen: "
              "ollama pull {model}",
        "en": "The computer with the model ({url}) does not have {model}. Please run there: "
              "ollama pull {model}"},
    "stop_old": {
        "ru": "Останавливаю работающий Cepuk этой папки.",
        "de": "Der laufende Cepuk aus diesem Ordner wird beendet.",
        "en": "Stopping the Cepuk that runs from this folder."},
    "libraries": {
        "ru": "Ставлю библиотеки в папку Cepuk. Это может занять несколько минут.",
        "de": "Die Bibliotheken kommen in den Cepuk-Ordner. Das kann ein paar Minuten dauern.",
        "en": "Putting the libraries into the Cepuk folder. This can take a few minutes."},
    "libraries_failed": {
        "ru": "Библиотеки поставить не получилось. Проверьте интернет и запустите установку ещё "
              "раз.",
        "de": "Die Bibliotheken ließen sich nicht installieren. Bitte die Internetverbindung "
              "prüfen und die Installation noch einmal starten.",
        "en": "The libraries could not be installed. Please check the internet connection and run "
              "the installation again."},
    "build_ok": {
        "ru": "Сборка проверена: файлы подлинные.",
        "de": "Der Download ist geprüft: die Dateien sind echt.",
        "en": "The download is verified: the files are genuine."},
    "build_unsigned": {
        "ru": "Это копия исходного кода, а не подписанная сборка. Подписанная: github.com/Cepuk0/cepuk/releases",
        "de": "Das ist eine Kopie des Quellcodes, kein signierter Download. Den gibt es hier: "
              "github.com/Cepuk0/cepuk/releases",
        "en": "This is a copy of the source code, not a signed release. That one is here: github.com/Cepuk0/cepuk/releases"},
    "build_bad": {
        "ru": "Файлы Cepuk повреждены или изменены. Скачайте архив заново (github.com/Cepuk0/cepuk/releases) "
              "и распакуйте его в новую папку.",
        "de": "Die Dateien von Cepuk sind beschädigt oder verändert. Bitte das Archiv neu laden "
              "(github.com/Cepuk0/cepuk/releases) und in einen neuen Ordner entpacken.",
        "en": "The files of Cepuk are damaged or changed. Please download the archive again "
              "(github.com/Cepuk0/cepuk/releases) and unpack it into a new folder."},
    "profile_kept": {
        "ru": "Оставляю модель из ваших настроек ({kept}). Этому компьютеру больше подходит "
              "{better}: её можно указать в config/cepuk.yaml, строка model_profile: {profile}.",
        "de": "Das Modell aus euren Einstellungen bleibt ({kept}). Besser zu diesem Computer passt "
              "{better}: das geht in config/cepuk.yaml mit der Zeile model_profile: {profile}.",
        "en": "Keeping the model from your settings ({kept}). {better} fits this computer better: "
              "you can choose it in config/cepuk.yaml with the line model_profile: {profile}."},
    "engine": {
        "ru": "Ставлю Ollama: эта программа запускает модель.",
        "de": "Jetzt kommt Ollama: dieses Programm führt das Modell aus.",
        "en": "Installing Ollama, the program that runs the model."},
    "engine_old": {
        "ru": "Модели нужна Ollama {need} или новее, здесь стоит {have}. Обновляю её.",
        "de": "Das Modell braucht Ollama {need} oder neuer, hier ist {have}. Ollama wird jetzt "
              "aktualisiert.",
        "en": "The model needs Ollama {need} or newer, this is {have}. Updating it now."},
    "engine_wait": {
        "ru": "Загрузка большая: несколько минут может казаться, что ничего не происходит. "
              "Не закрывайте это окно.",
        "de": "Der Download ist groß: Einige Minuten lang sieht es vielleicht so aus, als ob nichts "
              "passiert. Bitte dieses Fenster offen lassen.",
        "en": "The download is large: for some minutes it may look as if nothing happens. Please "
              "keep this window open."},
    "engine_password": {
        "ru": "Система может спросить ваш пароль.",
        "de": "Das System fragt vielleicht nach eurem Passwort.",
        "en": "The system may ask for your password."},
    "engine_failed": {
        "ru": "Ollama поставить не получилось. Её можно поставить самостоятельно с ollama.com и "
              "запустить установку Cepuk ещё раз.",
        "de": "Ollama ließ sich nicht installieren. Ihr könnt es selbst von ollama.com holen und "
              "die Installation von Cepuk noch einmal starten.",
        "en": "Ollama could not be installed. You can get it yourself from ollama.com and run the "
              "installation of Cepuk again."},
    "engine_silent": {
        "ru": "Ollama установлена, но не отвечает. Перезагрузите компьютер и запустите установку "
              "ещё раз.",
        "de": "Ollama ist installiert, antwortet aber nicht. Bitte den Computer neu starten und "
              "die Installation wiederholen.",
        "en": "Ollama is installed but does not answer. Please restart the computer and run the "
              "installation again."},
    "model": {
        "ru": "Скачиваю модель {model}, около {size} ГБ. Если связь прервётся, загрузка продолжится "
              "с того же места.",
        "de": "Das Modell {model} wird geladen, etwa {size} GB. Nach einer Unterbrechung geht es an "
              "derselben Stelle weiter.",
        "en": "Downloading the model {model}, about {size} GB. After an interruption it goes on "
              "from the same place."},
    "model_failed": {
        "ru": "Модель скачать не получилось: {reason}\nЗапустите установку ещё раз, загрузка "
              "продолжится.",
        "de": "Das Modell ließ sich nicht laden: {reason}\nBitte die Installation noch einmal "
              "starten, der Download geht dann weiter.",
        "en": "The model could not be downloaded: {reason}\nPlease run the installation again, the "
              "download will go on."},
    "answer": {
        "ru": "Проверяю, что модель отвечает.",
        "de": "Kurze Probe, ob das Modell antwortet.",
        "en": "Checking that the model answers."},
    "answer_failed": {
        "ru": "Модель скачана, но не отвечает: {reason}",
        "de": "Das Modell ist da, antwortet aber nicht: {reason}",
        "en": "The model is here but does not answer: {reason}"},
    "start": {
        "ru": "Запускаю Cepuk.", "de": "Cepuk wird gestartet.", "en": "Starting Cepuk."},
    "done": {
        "ru": "Готово. Cepuk открывается в браузере: {url}\nИконка Cepuk ведёт туда же.",
        "de": "Fertig. Cepuk öffnet sich im Browser: {url}\nDas Cepuk-Symbol führt an dieselbe "
              "Stelle.",
        "en": "Done. Cepuk opens in the browser: {url}\nThe Cepuk icon leads to the same place."},
    "no_autostart": {
        "ru": "Запускаться сам Cepuk здесь не сможет. После перезагрузки запустите его: {command}",
        "de": "Von allein startet Cepuk hier nicht. Nach einem Neustart bitte so starten: "
              "{command}",
        "en": "Cepuk cannot start by itself here. After a restart, start it with: {command}"},
    "unexpected": {
        "ru": "Установка прервалась: {reason}",
        "de": "Die Installation ist abgebrochen: {reason}",
        "en": "The installation stopped: {reason}"},
    "report": {
        "ru": "Подробности без личных данных записаны в файл {file}. С ним вам помогут здесь: "
              "github.com/Cepuk0/cepuk/issues",
        "de": "Die Einzelheiten ohne persönliche Daten stehen in {file}. Damit bekommt ihr hier "
              "Hilfe: github.com/Cepuk0/cepuk/issues",
        "en": "The details, without personal data, are in {file}. With it you get help "
              "here: github.com/Cepuk0/cepuk/issues"},
}


class Stop(Exception):
    """The installation cannot go on; the message is already in the person's language."""

    def __init__(self, message: str, code: int = 1) -> None:
        super().__init__(message)
        self.code = code


class Installer:
    """One run of the installation, with what it knows about this computer."""

    def __init__(self, language: str, try_anyway: bool = False, browser: bool = True) -> None:
        self.language = language
        self.try_anyway = try_anyway
        self.browser = browser
        self.machine: Dict[str, Any] = {}
        self.profile = ""
        self.server_log_from = -1  # where this run's part of the server's log begins
        self.changing = False  # nothing is written, not even a log, before the checks passed

    # -------------------------------------------------------------- talking and remembering

    def text(self, key: str, **values: Any) -> str:
        return TEXTS[key][self.language].format(**values)

    def say(self, key: str, **values: Any) -> None:
        message = self.text(key, **values)
        print(message, flush=True)
        self.log(message)

    def log(self, line: str) -> None:
        if self.changing:
            path = log_file()
            path.parent.mkdir(parents=True, exist_ok=True)
            with open(path, "a", encoding="utf-8") as out:
                out.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {line}\n")

    def remember(self, kind: str, where: str, target: str) -> None:
        """One line in the journal; a second run does not repeat what is known."""
        known = {(e.get("where"), e.get("target")) for e in install_ledger_runtime.read_ledger(ROOT)}
        if target and (where, target) not in known:
            install_ledger_runtime.record(ROOT, kind, where, target)

    # -------------------------------------------------------------- the way

    def run(self) -> None:
        self.machine = requirements.detect_machine()
        address = model_address()
        remote = is_remote(address)
        if remote and not engine_version(address):
            raise Stop(self.text("remote_silent", url=address))
        found = requirements.problems(self.machine, self.try_anyway, own_model=not remote)
        if found:
            raise Stop(requirements.message(found, self.language), EXIT_UNSUITABLE)
        best = "gpu8" if remote else requirements.choose_profile(self.machine)
        self.profile = chosen_profile() or best
        model = PROFILES[self.profile]["model"]
        self.check_disk(address, model, remote)

        self.changing = True
        self.log(about_line(self.machine))
        self.say("welcome", machine=machine_words(self.machine))
        if service.running_pid():
            self.say("stop_old")
            self.must_work(service.stop())
        self.install_libraries()
        self.check_build()
        if self.profile != best and not remote and model:
            self.say("profile_kept", kept=model, better=PROFILES[best]["model"], profile=best)
        write_settings(self.profile, self.language)
        if remote:
            if model and not has_model(address, model):
                raise Stop(self.text("remote_no_model", url=address, model=model))
        else:
            self.provide_engine(address)
            if model:
                self.provide_model(address, model)
        if model:
            self.ask_model(address, model)
        self.start_service()
        self.add_shortcuts()
        self.say("done", url=service.url())
        if self.browser and can_show_browser():
            webbrowser.open(service.url())

    def must_work(self, done: Dict[str, Any]) -> None:
        if not done["ok"]:
            raise Stop(service.text(done["reason"], self.language, url=service.url(),
                                    port=service.bind_address()["port"], log=service.log_file()))

    def check_disk(self, address: str, model: Optional[str], remote: bool) -> None:
        needs = [(ROOT, LIBRARIES_GB)]
        if model and not remote and not has_model(address, model):
            needs.append((models_folder(), PROFILES[self.profile]["download_gb"] + ENGINE_GB))
        disks: Dict[int, List[Any]] = {}
        for folder, size in needs:
            place = existing(folder)
            disks.setdefault(place.stat().st_dev, [place, 0.0])[1] += size
        for place, need in disks.values():
            free = shutil.disk_usage(place).free / 1024 ** 3
            if free < need:
                raise Stop(self.text("disk", place=place, need=f"{need:.0f}", have=f"{free:.0f}"),
                           EXIT_UNSUITABLE)

    def install_libraries(self) -> None:
        self.say("libraries")
        argv = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check",
                "--no-warn-script-location", "-r", str(ROOT / "requirements.txt")]
        done = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                              errors="replace")
        self.log(done.stdout)
        if done.returncode:
            raise Stop(self.text("libraries_failed"))
        importlib.invalidate_caches()

    def check_build(self) -> None:
        import mesh_policy_runtime

        if not (ROOT / mesh_policy_runtime.MANIFEST_FILE_NAME).exists():
            self.say("build_unsigned")
            return
        build = mesh_policy_runtime.verify_build(ROOT)
        if not build["ok"]:
            self.log(f"{build['reason']}: {build['changed']}")
            raise Stop(self.text("build_bad"))
        self.say("build_ok")

    # -------------------------------------------------------------- the model

    def provide_engine(self, address: str) -> None:
        """Ollama answers and is new enough for the model."""
        need = PROFILES[self.profile].get("ollama", "")
        engine_memory_runtime.keep(ROOT)
        if find_ollama() or engine_version(address):
            self.remember("used", "installed", "Ollama")
        else:
            self.say("engine")
            if not self.install_ollama() or not find_ollama():
                raise Stop(self.text("engine_failed"))
            self.remember("added", "installed", "Ollama")
        if not wait_for_engine(address, 10):
            start_ollama(find_ollama())
            if not wait_for_engine(address, 90):
                raise Stop(self.text("engine_silent"))
        have = engine_version(address)
        if new_enough(have, need):
            return
        self.say("engine_old", need=need, have=have)
        if not self.install_ollama() or not find_ollama():
            raise Stop(self.text("engine_failed"))
        if not wait_for_engine(address, 20, need):
            start_ollama(find_ollama())
            if not wait_for_engine(address, 90, need):
                raise Stop(self.text("engine_silent"))

    def install_ollama(self) -> bool:
        """Run the official script of ollama.com, in the open: it shows what it does."""
        import requests

        if sys.platform.startswith("linux") and not install_tools(["curl", "zstd"]):
            return False
        self.say("engine_wait")
        if os.name != "nt":
            self.say("engine_password")
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / ("install.ps1" if os.name == "nt" else "install.sh")
            try:
                answer = requests.get(OLLAMA_SCRIPTS[os.name], timeout=60)
                answer.raise_for_status()
            except requests.RequestException as problem:
                self.log(f"ollama script: {problem}")
                return False
            script.write_bytes(answer.content)
            argv = (["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                     str(script)] if os.name == "nt" else ["sh", str(script)])
            environment = service.powershell_environment()
            if sys.platform == "darwin":
                # Right after the installation macOS may not know the new app by its name yet, and
                # the script would call that a failure. We start it ourselves, by its place.
                environment["OLLAMA_NO_START"] = "1"
            code = subprocess.run(argv, env=environment).returncode
        self.log(f"ollama script: exit {code}")
        return code == 0

    def provide_model(self, address: str, model: str) -> None:
        if has_model(address, model):
            self.remember("used", "installed", model)
            return
        self.say("model", model=model, size=f"{PROFILES[self.profile]['download_gb']:g}")
        reason = pull_model(address, model, self.log, PROFILES[self.profile]["download_gb"])
        if reason:
            raise Stop(self.text("model_failed", reason=reason))
        self.remember("added", "installed", model)

    def ask_model(self, address: str, model: str) -> None:
        import requests

        self.say("answer")
        question = {"model": model, "stream": False, "think": False,
                    "messages": [{"role": "user", "content": "Hi"}],
                    "options": {"num_predict": 1, "num_ctx": PROFILES[self.profile]["num_ctx"]}}
        try:
            answer = local_session().post(f"{address}/api/chat", json=question,
                                          timeout=ANSWER_TIMEOUT)
            if not answer.ok:
                raise Stop(self.text("answer_failed", reason=answer.text[:300]))
        except requests.RequestException as problem:
            raise Stop(self.text("answer_failed", reason=problem)) from problem

    # -------------------------------------------------------------- Cepuk itself

    def start_service(self) -> None:
        self.say("start")
        enabled = service.enable()
        if enabled["file"]:
            self.remember("added", "autostart", enabled["file"])
        server_log = service.log_file()
        self.server_log_from = server_log.stat().st_size if server_log.exists() else 0
        self.must_work(service.start())
        if not enabled["ok"]:
            self.say("no_autostart", command="bash run_agent.sh")

    def add_shortcuts(self) -> None:
        """The icon of Cepuk. Without it everything still works, so a failure is only noted."""
        try:
            self.remember("added", "files", str(write_shortcut(service.url())))
            if os.name == "nt":
                self.remember("added", "registry", add_windows_app())
        except OSError as problem:
            self.log(f"shortcut: {problem}")


# ------------------------------------------------------------------ this folder

def log_file() -> Path:
    return ROOT / install_ledger_runtime.LEDGER_DIR_NAME / "install.log"


def settings_file() -> Path:
    return ROOT / "config" / "cepuk.yaml"


def _settings_text() -> str:
    try:
        return settings_file().read_text(encoding="utf-8")
    except OSError:
        return ""


def chosen_profile() -> str:
    """The profile this folder already has, "" when there is none we know. The settings are read
    as text: the library for them is not here yet."""
    found = re.search(r"(?m)^model_profile:[ \t]*[\"']?([\w-]+)", _settings_text())
    return found[1] if found and found[1] in PROFILES else ""


def model_address() -> str:
    """Where the model answers: another computer when the settings name one."""
    found = re.search(r"(?m)^models:.*\n(?:[ \t]+.*\n|\s*\n)*?[ \t]+llm:[ \t]*[\"']?(http[^\s\"'#]+)",
                      _settings_text())
    address = os.environ.get("OLLAMA_URL", "").strip() or (found[1] if found else "")
    return (address or OLLAMA_URL).rstrip("/")


def is_remote(address: str) -> bool:
    return urlparse(address).hostname not in ("localhost", "127.0.0.1", "::1", "0.0.0.0", None)


def write_settings(profile: str, language: str) -> None:
    """Add what is missing and leave everything the person has written as it is."""
    old = _settings_text()
    content = old or "# The settings of Cepuk. All of them: config/cepuk.example.yaml\n"
    if not chosen_profile():
        content = re.sub(r"(?m)^model_profile:.*\n?", "", content)
    wanted = {"language": language, "model_profile": profile}
    for key, value in wanted.items():
        if not re.search(rf"(?m)^{key}:[ \t]*[^\s#]", content):
            content = re.sub(rf"(?m)^{key}:.*\n?", "", content)
            content = content.rstrip("\n") + f"\n{key}: {value}\n"
    # Who opened Cepuk to the home network decides alone whether everybody there may use this.
    if not re.search(r"(?m)^computer:", content) and "0.0.0.0" not in content:
        content = content.rstrip("\n") + "\ncomputer:\n  control: true\n"
    if content != old:
        settings_file().parent.mkdir(parents=True, exist_ok=True)
        settings_file().write_text(content, encoding="utf-8")


def machine_words(machine: Dict[str, Any]) -> str:
    memory = f"{machine['ram_gb']:g} GB RAM"
    return memory + (f", {machine['vram_gb']:g} GB VRAM" if machine["vram_gb"] else "")


def about_line(machine: Dict[str, Any]) -> str:
    """For the log only: which Cepuk met which computer, so nobody has to be asked afterwards."""
    try:
        version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        version = ""  # a checkout of the source code
    parts = [f"Cepuk {version}".strip(), f"{machine['os']} {machine['version']}".strip(),
             machine["arch"], f"{machine['cpu_cores']} cores", requirements.card_name()]
    return ", ".join(part for part in parts if part)


# ------------------------------------------------------------------ disks

def existing(folder: Path) -> Path:
    """The folder itself or the nearest one above it that is already there."""
    while not os.path.exists(folder):  # unlike Path.exists: a closed folder is no error
        folder = folder.parent
    return folder


def models_folder() -> Path:
    """Where Ollama keeps its models: on Linux it runs as a user of its own."""
    if os.environ.get("OLLAMA_MODELS"):
        return Path(os.environ["OLLAMA_MODELS"])
    if sys.platform.startswith("linux"):
        return Path("/usr/share/ollama/.ollama/models")
    return Path.home() / ".ollama" / "models"


# ------------------------------------------------------------------ the engine

def local_session() -> Any:
    """Talks to the engine directly: a proxy of the system does not know this address."""
    import requests

    session = requests.Session()
    session.trust_env = False
    return session


def _engine_json(address: str, path: str) -> Dict[str, Any]:
    """An answer of the engine, {} when there is none. Works before the libraries are here."""
    import urllib.request

    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(address + path, timeout=5) as answer:
            data = json.loads(answer.read().decode("utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def engine_version(address: str) -> str:
    return str(_engine_json(address, "/api/version").get("version") or "")


def has_model(address: str, model: str) -> bool:
    models = _engine_json(address, "/api/tags").get("models") or []
    return any(entry.get("name") == model for entry in models)


def new_enough(have: str, need: str) -> bool:
    """A build that Ollama's own developers made calls itself 0.0.0 and counts as new."""
    def numbers(version: str) -> List[int]:
        return [int(part) for part in re.findall(r"\d+", version.split("-")[0])[:3]]

    return bool(have) and (not any(numbers(have)) or numbers(have) >= numbers(need))


def wait_for_engine(address: str, seconds: float, need: str = "") -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if new_enough(engine_version(address), need):
            return True
        time.sleep(1)
    return False


def find_ollama() -> str:
    """The program itself; a fresh installation is not on the PATH of this window yet."""
    places = [shutil.which("ollama") or "", "/usr/local/bin/ollama", "/usr/bin/ollama",
              "/opt/homebrew/bin/ollama", "/Applications/Ollama.app/Contents/Resources/ollama"]
    if os.name == "nt":
        places = [places[0], os.path.expandvars(r"%LOCALAPPDATA%\Programs\Ollama\ollama.exe")]
    return next((place for place in places if place and Path(place).is_file()), "")


def start_ollama(program: str) -> None:
    if sys.platform == "darwin" and Path("/Applications/Ollama.app").exists():
        opened = subprocess.run(["open", "/Applications/Ollama.app", "--args", "hidden"],
                                timeout=60)
        if opened.returncode == 0:
            return
    app = Path(program).with_name("ollama app.exe")
    argv, options = [program, "serve"], {"start_new_session": True}
    if os.name == "nt":
        argv = [str(app)] if app.is_file() else argv
        options = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
    subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, env=engine_memory_runtime.environment(), **options)


def install_tools(names: List[str]) -> bool:
    """The script of Ollama needs these; a fresh Linux often comes without them."""
    missing = [name for name in names if not shutil.which(name)]
    if not missing:
        return True
    ways = {"apt-get": ["install", "-y"], "dnf": ["install", "-y"],
            "zypper": ["--non-interactive", "install"], "pacman": ["-S", "--noconfirm"]}
    manager = next((name for name in ways if shutil.which(name)), "")
    if not manager:
        return False
    become = [] if os.geteuid() == 0 else ["sudo"]
    if become and not shutil.which("sudo"):
        return False
    if manager == "apt-get":
        subprocess.run(become + ["apt-get", "update"])
    return subprocess.run(become + [manager] + ways[manager] + missing).returncode == 0


def pull_model(address: str, model: str, log: Any, size_gb: float = 0.0) -> str:
    """Download the model through the engine; "" when it is here, else the reason. The engine
    names the size of a part only when it begins with it, so the whole is told to us."""
    import requests

    reason, shown = "", -1
    for attempt in range(PULL_ATTEMPTS):
        if attempt:
            time.sleep(min(30, 3 * attempt))
        parts: Dict[str, Any] = {}
        try:
            with local_session().post(f"{address}/api/pull", json={"model": model}, stream=True,
                                      timeout=(10, 300)) as answer:
                for raw in answer.iter_lines():
                    news = json.loads(raw) if raw else {}
                    if news.get("error"):
                        raise ValueError(news["error"])
                    if news.get("total"):
                        parts[news["digest"]] = (news.get("completed") or 0, news["total"])
                        shown = _show_progress(parts, shown, size_gb * 1e9)
                    if news.get("status") == "success":
                        if parts:   # we were told a rounded size: what came is the whole
                            _show_progress(parts, shown)
                        _end_progress()
                        return ""
            reason = f"HTTP {answer.status_code}"
        except (requests.RequestException, ValueError) as problem:
            reason = str(problem)
        log(f"pull {model}, attempt {attempt + 1}: {reason}")
    _end_progress()
    return reason


def _show_progress(parts: Dict[str, Any], shown: int, expected: float = 0.0) -> int:
    done, total = (sum(part[i] for part in parts.values()) for i in (0, 1))
    total = max(total, expected)
    percent = int(100 * done / total)
    terminal = sys.stdout.isatty()
    if percent == shown or (not terminal and percent // 10 <= shown // 10):
        return max(shown, percent) if not terminal else shown
    line = f"  {percent:3d} %  {done / 1e9:.1f} / {total / 1e9:.1f} GB"
    print("\r" + line if terminal else line, end="" if terminal else "\n", flush=True)
    return percent


def _end_progress() -> None:
    if sys.stdout.isatty():
        print(flush=True)


# ------------------------------------------------------------------ icon, browser, report

def desktop_folder() -> Path:
    """The desktop as the person sees it; Windows may keep it in OneDrive."""
    folder = Path.home() / "Desktop"
    if os.name == "nt":
        import winreg

        shell = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, shell) as key:
                folder = Path(os.path.expandvars(winreg.QueryValueEx(key, "Desktop")[0]))
        except OSError:
            pass
    elif sys.platform.startswith("linux"):
        named = requirements._output(["xdg-user-dir", "DESKTOP"])
        folder = Path(named) if named else folder
    return folder if folder.is_dir() else Path.home()


def write_shortcut(url: str) -> Path:
    icons = ROOT / "web" / "brand"
    if os.name == "nt":
        path = desktop_folder() / "Cepuk.url"
        path.write_text(f"[InternetShortcut]\nURL={url}\nIconFile={icons / 'favicon.ico'}\n"
                        "IconIndex=0\n", encoding="utf-8")
    elif sys.platform == "darwin":
        path = desktop_folder() / "Cepuk.webloc"
        path.write_bytes(plistlib.dumps({"URL": url}))
    else:
        data = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
        path = Path(data) / "applications" / "cepuk.desktop"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("[Desktop Entry]\nType=Application\nName=Cepuk\n"
                        f"Exec=xdg-open {url}\nIcon={icons / 'icon_clear.png'}\n"
                        "Terminal=false\nCategories=Utility;\n", encoding="utf-8")
    return path


def add_windows_app() -> str:
    """List Cepuk among the installed apps of Windows, with its own way to remove it."""
    import winreg

    from build_version_runtime import released_version

    values = {"DisplayName": "Cepuk", "DisplayVersion": released_version(), "Publisher": "Cepuk",
              "DisplayIcon": str(ROOT / "web" / "brand" / "favicon.ico"),
              "InstallLocation": str(ROOT),
              "UninstallString": f'"{ROOT / "windows" / "Cepuk-Uninstall.cmd"}"'}
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, service.WINDOWS_APP_KEY) as key:
        for name, value in values.items():
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)
        for name in ("NoModify", "NoRepair"):
            winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, 1)
    return "HKCU\\" + service.WINDOWS_APP_KEY


def can_show_browser() -> bool:
    """Without a screen Python would open a text browser inside this very window."""
    return (not sys.platform.startswith("linux")
            or bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")))


def redact_personal(content: str) -> str:
    """Take the name of the person out of a text that will be shown to strangers."""
    content = re.sub(r"(\bUsers\\+)[^\\/:\n\"'<>|]+", r"\1<user>", content)  # may hold a space
    content = re.sub(r"(/Users/|/home/)[^/\s\"':]+", r"\1<user>", content)
    for name in {Path.home().name, os.environ.get("USERNAME", ""), os.environ.get("USER", ""),
                 platform.node()}:
        if len(name) > 2 and name.lower() not in ("root", "user", "cepuk", "ollama"):
            content = re.sub(rf"(?<!\w){re.escape(name)}(?!\w)", "<user>", content,
                             flags=re.IGNORECASE)
    return content


def _log_from(path: Path, start: int = 0) -> str:
    try:
        return f"--- {path.name}\n{path.read_bytes()[start:].decode('utf-8', 'replace')[-60000:]}"
    except OSError:
        return ""


def write_report(machine: Dict[str, Any], problem: str, server_log_from: int = -1) -> Path:
    """The file for the forum. Of the server's log it shows only the start that has just failed:
    what stands before it belongs to the person."""
    journals = [_log_from(log_file())]
    if server_log_from >= 0:
        journals.append(_log_from(service.log_file(), server_log_from))
    try:
        version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        version = "source"
    content = "\n".join([f"Cepuk {version}", f"{platform.platform()}, Python {sys.version}",
                         json.dumps(machine), "", problem, ""] + journals)
    path = desktop_folder() / REPORT_NAME
    path.write_text(redact_personal(content), encoding="utf-8")
    return path


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="install", description="Installs Cepuk.")
    parser.add_argument("--try-anyway", action="store_true",
                        help="install the smallest model on a computer that is too weak")
    parser.add_argument("--no-browser", action="store_true", help="do not open the browser")
    parser.add_argument("--language", choices=("ru", "de", "en"))
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    installer = Installer(args.language or service.system_language(), args.try_anyway,
                          not args.no_browser)
    try:
        installer.run()
        return 0
    except Stop as stop:
        problem, code = str(stop), stop.code
    except KeyboardInterrupt:
        return 1
    except Exception as error:  # noqa: BLE001 - the person needs words and a report, not a trace
        import traceback

        installer.log(traceback.format_exc())
        problem, code = installer.text("unexpected", reason=f"{type(error).__name__}: {error}"), 1
    installer.log(problem)
    print("\n" + problem, flush=True)
    if installer.changing:
        try:
            report = write_report(installer.machine, problem, installer.server_log_from)
            print(installer.text("report", file=report))
        except OSError:
            pass
    return code


if __name__ == "__main__":
    raise SystemExit(main())
