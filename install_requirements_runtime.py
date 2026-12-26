#!/usr/bin/env python3
"""What this computer is and whether it can carry Cepuk: the first step of every installation.

The same questions on Linux, macOS and Windows: how much memory, which graphics card, which
system. The answers decide two things: whether we go on at all (before anything is downloaded or
changed) and which one model fits. A graphics card from 6 GB and 16 GB of memory are required;
a Mac with an Apple processor shares one memory between both and needs no card.

``--try-anyway`` lets a person with a weaker computer install the smallest model all the same,
told plainly that it will be slow. Only the standard library is used: this runs before anything
is installed.
"""
from __future__ import annotations

import os
import platform
import re
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List

MIN_VRAM_GB = 6.0
MIN_RAM_GB = 16.0
# The smallest model on the processor needs about this much; less is no use to anybody.
MIN_RAM_ANYWAY_GB = 8.0
MIN_MACOS = 14
MIN_WINDOWS_BUILD = 19045  # Windows 10 22H2

# A card or a computer sold as "16 GB" reports a little less: the firmware, the driver and an
# integrated graphics chip keep their part.
VRAM_SLACK_GB = 0.25
RAM_SHARE = 0.9

_GIB = 1024 ** 3
_AMD, _NVIDIA = "0x1002", "0x10de"
_WINDOWS_CARDS = (r"SYSTEM\CurrentControlSet\Control\Class"
                  r"\{4d36e968-e325-11ce-bfc1-08002be10318}")

_TEXTS: Dict[str, Dict[str, str]] = {
    "head": {
        "ru": "Этот компьютер пока не подходит для Cepuk. Ничего не установлено и не изменено.",
        "de": "Dieser Computer reicht für Cepuk leider nicht aus. Es wurde nichts installiert und "
              "nichts verändert.",
        "en": "This computer does not fit Cepuk. Nothing was installed and nothing was changed."},
    "gpu": {
        "ru": "Нужна видеокарта с памятью от {need} ГБ, найдено: {have} ГБ.",
        "de": "Nötig ist eine Grafikkarte mit mindestens {need} GB Speicher, gefunden: {have} GB.",
        "en": "A graphics card with at least {need} GB of memory is needed, found: {have} GB."},
    "gpu_driver": {
        "ru": "Видеокарта NVIDIA есть, но её драйвер не отвечает. Установите драйвер NVIDIA, "
              "перезагрузите компьютер и запустите установку ещё раз.",
        "de": "Eine NVIDIA-Grafikkarte ist da, aber ihr Treiber antwortet nicht. Bitte den "
              "NVIDIA-Treiber installieren, neu starten und die Installation wiederholen.",
        "en": "There is an NVIDIA graphics card, but its driver does not answer. Please install "
              "the NVIDIA driver, restart the computer and run the installation again."},
    "intel_mac": {
        "ru": "На Mac с процессором Intel модель работает без видеокарты: на один ответ уходит "
              "несколько минут. "
              "Рассчитано на Mac с процессором Apple (M1 и новее).",
        "de": "Auf einem Mac mit Intel-Prozessor läuft das Modell ohne Grafikkarte: eine Antwort "
              "dauert mehrere Minuten. Gedacht ist Cepuk für Macs mit Apple-Prozessor (M1 und neuer).",
        "en": "On a Mac with an Intel processor the model runs without the graphics card: one answer "
              "takes several minutes. Cepuk is made for Macs with an Apple processor (M1 and newer)."},
    "ram": {
        "ru": "Нужно от {need} ГБ оперативной памяти, найдено: {have} ГБ.",
        "de": "Nötig sind mindestens {need} GB Arbeitsspeicher, gefunden: {have} GB.",
        "en": "At least {need} GB of memory is needed, found: {have} GB."},
    "macos": {
        "ru": "Нужна macOS {need} или новее, здесь {have}.",
        "de": "Nötig ist macOS {need} oder neuer, hier läuft {have}.",
        "en": "macOS {need} or newer is needed, this is {have}."},
    "windows": {
        "ru": "Нужна Windows 10 версии 22H2 или Windows 11. Обновите Windows и попробуйте снова.",
        "de": "Nötig ist Windows 10 Version 22H2 oder Windows 11. Bitte Windows aktualisieren und "
              "es noch einmal versuchen.",
        "en": "Windows 10 version 22H2 or Windows 11 is needed. Please update Windows and try "
              "again."},
    "anyway": {
        "ru": "Можно всё равно попробовать с самой маленькой моделью. Ответа придётся ждать от "
              "половины минуты до нескольких минут, сложные задачи ей вряд ли по силам, а список "
              "покупок, заметки, погода и короткие вопросы получаются. Для этого запустите:\n  {command}",
        "de": "Ein Versuch mit dem kleinsten Modell ist trotzdem möglich. Eine Antwort dauert eine "
              "halbe Minute bis mehrere Minuten, schwierige Aufgaben schafft es kaum, aber "
              "Einkaufsliste, Notizen, Wetter und kurze Fragen klappen. Dafür bitte starten:\n  {command}",
        "en": "You can still try it with the smallest model. An answer takes from half a minute to "
              "several minutes and difficult tasks are hardly possible, but the shopping list, "
              "notes, the weather and short questions work. To do that, run:\n  {command}"},
    "how": {
        "ru": "Нужен компьютер с {ram} ГБ памяти и видеокартой от {vram} ГБ либо Mac с процессором "
              "Apple и macOS {macos} или новее. Скачайте архив на github.com/Cepuk0/cepuk, распакуйте его в "
              "свою папку и запустите: на Windows — Cepuk-Setup.cmd, на Linux и Mac — install.sh. "
              "Установка сама проверит компьютер, подберёт модель и в конце откроет чат. Если "
              "компьютер слабее, она скажет об этом и ничего не изменит.",
        "de": "Nötig ist ein Computer mit {ram} GB Arbeitsspeicher und einer Grafikkarte ab {vram} GB "
              "oder ein Mac mit Apple-Prozessor und macOS {macos} oder neuer. Das Archiv auf "
              "github.com/Cepuk0/cepuk herunterladen, in einen eigenen Ordner entpacken und starten: unter "
              "Windows Cepuk-Setup.cmd, unter Linux und auf dem Mac install.sh. Die Installation prüft "
              "den Computer, wählt das passende Modell und öffnet am Ende den Chat. Reicht der "
              "Computer nicht, sagt sie das und verändert nichts.",
        "en": "It takes a computer with {ram} GB of memory and a graphics card from {vram} GB, or a Mac "
              "with an Apple processor and macOS {macos} or newer. Download the archive from "
              "github.com/Cepuk0/cepuk, unpack it into a folder of its own and start it: on Windows "
              "Cepuk-Setup.cmd, on Linux and Mac install.sh. The installer checks the computer, picks "
              "the model that fits and opens the chat at the end. If the computer is too weak, it says "
              "so and changes nothing."},
}


def how_to_install(language: str = "en") -> str:
    """The answer to «how do I put Cepuk on another computer»."""
    texts = _TEXTS["how"]
    return texts.get(language, texts["en"]).format(
        ram=f"{MIN_RAM_GB:g}", vram=f"{MIN_VRAM_GB:g}", macos=MIN_MACOS)


# ------------------------------------------------------------------ asking the computer

def _output(argv: List[str], timeout: int = 20) -> str:
    """What a program prints; "" when it is missing or fails."""
    try:
        done = subprocess.run(argv, capture_output=True, encoding="utf-8",
                              errors="replace", timeout=timeout, stdin=subprocess.DEVNULL,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, ValueError, subprocess.SubprocessError):
        return ""
    return done.stdout.strip() if done.returncode == 0 else ""


def _number(text: str) -> float:
    try:
        return float(text)
    except ValueError:
        return 0.0


def _windows_ram_bytes() -> int:
    import ctypes

    class Status(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong)] + [
            (name, ctypes.c_ulonglong) for name in (
                "ullTotalPhys", "ullAvailPhys", "ullTotalPageFile", "ullAvailPageFile",
                "ullTotalVirtual", "ullAvailVirtual", "ullAvailExtendedVirtual")]

    status = Status()
    status.dwLength = ctypes.sizeof(Status)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
    return int(status.ullTotalPhys)


def _ram_gb() -> float:
    if os.name == "nt":
        return _windows_ram_bytes() / _GIB
    if sys.platform == "darwin":
        return _number(_output(["sysctl", "-n", "hw.memsize"])) / _GIB
    try:
        found = re.search(r"MemTotal:\s*(\d+)", Path("/proc/meminfo").read_text())
    except OSError:
        return 0.0
    return int(found[1]) / 1024 ** 2 if found else 0.0


def _nvidia_gb() -> float:
    """All NVIDIA cards together: the engine spreads one model over them."""
    lines = _output(["nvidia-smi", "--query-gpu=memory.total",
                     "--format=csv,noheader,nounits"]).splitlines()
    return sum(_number(line) for line in lines) / 1024


def card_name() -> str:
    """What the graphics card calls itself; "" when it cannot be asked."""
    if sys.platform == "darwin":
        return _output(["sysctl", "-n", "machdep.cpu.brand_string"])
    names = _output(["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"]).splitlines()
    return ", ".join(name.strip() for name in names if name.strip())


def _linux_cards() -> List[Path]:
    return [card / "device" for card in Path("/sys/class/drm").glob("card?")]


def _read(path: Path) -> str:
    try:
        return path.read_text().strip()
    except OSError:
        return ""


def _amd_linux_gb() -> float:
    return max((_number(_read(card / "mem_info_vram_total")) / _GIB for card in _linux_cards()
                if _read(card / "vendor") == _AMD), default=0.0)


def _windows_card_gb() -> float:
    """The largest card of any maker, as its driver wrote it into the registry."""
    import winreg

    best = 0
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, _WINDOWS_CARDS) as cards:
        for number in range(winreg.QueryInfoKey(cards)[0]):
            try:
                with winreg.OpenKey(cards, winreg.EnumKey(cards, number)) as card:
                    size = winreg.QueryValueEx(card, "HardwareInformation.qwMemorySize")[0]
            except OSError:
                continue
            if isinstance(size, bytes):
                size = int.from_bytes(size, "little")
            best = max(best, int(size))
    return best / _GIB


def detect_machine() -> Dict[str, Any]:
    """The facts everything else is decided on."""
    machine: Dict[str, Any] = {
        "os": {"darwin": "macos", "win32": "windows"}.get(sys.platform, "linux"),
        "arch": platform.machine().lower(), "cpu_cores": os.cpu_count() or 0,
        "ram_gb": round(_ram_gb(), 1), "vram_gb": 0.0, "unified": False, "version": ""}
    if machine["os"] == "macos":
        # An Intel shell on an Apple processor is told the wrong architecture.
        machine["unified"] = _output(["sysctl", "-n", "hw.optional.arm64"]) == "1"
        machine["version"] = _output(["sw_vers", "-productVersion"])
        return machine
    vram = _nvidia_gb()
    if machine["os"] == "windows":
        machine["version"] = str(sys.getwindowsversion().build)
        try:
            vram = max(vram, _windows_card_gb())
        except OSError:
            pass
    else:
        vram = max(vram, _amd_linux_gb())
        machine["driver_missing"] = not vram and any(
            _read(card / "vendor") == _NVIDIA for card in _linux_cards())
    machine["vram_gb"] = round(vram, 1)
    return machine


# ------------------------------------------------------------------ deciding

def _enough_ram(machine: Dict[str, Any], need: float) -> bool:
    return machine["ram_gb"] >= need * RAM_SHARE


def _enough_vram(machine: Dict[str, Any], need: float) -> bool:
    return machine["vram_gb"] >= need - VRAM_SLACK_GB


def problems(machine: Dict[str, Any], try_anyway: bool = False,
             own_model: bool = True) -> List[Dict[str, Any]]:
    """What stands in the way, [] when nothing does. ``own_model`` is False when the settings
    name a model on another computer: then this one needs neither a card nor much memory."""
    found = []

    def add(key: str, need: Any = "", have: Any = "", hard: bool = False) -> None:
        found.append({"key": key, "need": need, "have": have, "hard": hard})

    if not own_model:
        return found
    if machine["os"] == "macos" and _number(machine["version"].split(".")[0]) < MIN_MACOS:
        add("macos", MIN_MACOS, machine["version"], hard=True)
    if machine["os"] == "windows" and _number(machine["version"]) < MIN_WINDOWS_BUILD:
        add("windows", hard=True)
    if not _enough_ram(machine, MIN_RAM_ANYWAY_GB):
        add("ram", MIN_RAM_ANYWAY_GB, machine["ram_gb"], hard=True)
    elif not machine["unified"] and not try_anyway and not _enough_ram(machine, MIN_RAM_GB):
        add("ram", MIN_RAM_GB, machine["ram_gb"])
    if not machine["unified"] and not try_anyway and not _enough_vram(machine, MIN_VRAM_GB):
        if machine["os"] == "macos":
            add("intel_mac")
        elif machine.get("driver_missing"):
            add("gpu_driver")
        else:
            add("gpu", MIN_VRAM_GB, machine["vram_gb"])
    return found


def choose_profile(machine: Dict[str, Any]) -> str:
    """The one model profile that fits (``model_profile_runtime.PROFILES``)."""
    ram = machine["ram_gb"]
    if machine["unified"]:
        # One memory for the system, the browser and the model. The large model is a mixture of
        # small ones and answers faster than the 14b, so it is the choice as soon as it fits.
        return ("gpu16" if ram >= 30 else "gpu12" if ram >= 23 else "gpu8" if ram >= 15
                else "cpu_dense")
    if not _enough_vram(machine, MIN_VRAM_GB) or not _enough_ram(machine, MIN_RAM_GB):
        return "cpu_dense"
    if _enough_vram(machine, 16) and _enough_ram(machine, 32):
        return "gpu16"
    return "gpu12" if _enough_vram(machine, 12) else "gpu8"


def message(found: List[Dict[str, Any]], language: str) -> str:
    """The stop in plain words, with the way around it where there is one."""
    def say(key: str, **values: Any) -> str:
        return _TEXTS[key][language].format(**values)

    lines = [say("head")]
    lines += ["- " + say(p["key"], need=f"{p['need']:g}" if p["need"] else "", have=p["have"])
              for p in found]
    if not any(p["hard"] for p in found):
        # The whole path: the window may stand in another folder.
        here = Path(__file__).resolve().parent
        command = (f'"{here / "windows" / "Cepuk-Setup.cmd"}"' if os.name == "nt"
                   else "bash " + shlex.quote(str(here / "install.sh")))
        lines += ["", say("anyway", command=command + " --try-anyway")]
    return "\n".join(lines)
