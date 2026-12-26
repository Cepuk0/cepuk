"""The commands of Windows, macOS and Linux behind computer_control_runtime.

Every function does one small thing to the computer Cepuk runs on, without administrator rights
and never through a shell. What the system refuses ends in a ValueError with one plain reason.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cepuk_service_runtime as service

NO_DESKTOP = "Nobody is logged in at the screen of this computer"
NO_PERMISSION = "The system does not allow this"
NO_SOUND = "No sound device found"
NOT_DONE = "The computer did not do it"

POWER = ("shut_down", "restart", "sleep")
FOLDERS = ("home", "desktop", "documents", "downloads", "pictures", "music", "videos")

_PROGRAMS_KEEP = 300
_programs: Tuple[float, List[Dict[str, Any]]] = (0.0, [])


def _system() -> str:
    return "windows" if os.name == "nt" else "macos" if sys.platform == "darwin" else "linux"


def _run(argv: List[str], env: Optional[Dict[str, str]] = None, timeout: int = 30) -> Tuple[int, str]:
    """(exit code, what it said) of one command; a missing program is an exit code of its own."""
    try:
        done = subprocess.run(argv, env=env, timeout=timeout, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", stdin=subprocess.DEVNULL,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        return 124, ""
    except OSError:
        return 127, ""
    return done.returncode, done.stdout.strip()


def _must(argv: List[str], env: Optional[Dict[str, str]] = None, reason: str = NOT_DONE) -> str:
    code, said = _run(argv, env)
    if code:
        raise ValueError(reason)
    return said


def _desktop_env() -> Dict[str, str]:
    """The surroundings of the person's desktop on Linux: a service that started before the login
    does not have them, the keeper of the services does."""
    env = dict(os.environ)
    if not (env.get("DISPLAY") or env.get("WAYLAND_DISPLAY")):
        _code, said = _run(["systemctl", "--user", "show-environment"])
        env.update(line.split("=", 1) for line in said.splitlines()
                   if re.match(r"(DISPLAY|WAYLAND_DISPLAY|XAUTHORITY|XDG_[A-Z_]+|DBUS_SESSION_BUS_ADDRESS)=", line))
    if not (env.get("DISPLAY") or env.get("WAYLAND_DISPLAY")):
        raise ValueError(NO_DESKTOP)
    return env


# ------------------------------------------------------------------ programs, websites, folders

def _linux_programs() -> List[Dict[str, Any]]:
    data = os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share"
    places = [Path.home() / ".local/share", *(Path(part) for part in data.split(":") if part),
              Path.home() / ".local/share/flatpak/exports/share", Path("/var/lib/flatpak/exports/share"),
              Path("/var/lib/snapd/desktop")]
    found: Dict[str, Dict[str, Any]] = {}
    for place in dict.fromkeys(places):
        for path in sorted((place / "applications").glob("*.desktop")):
            if path.name in found:
                continue
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            entry = text.split("[Desktop Entry]", 1)[-1].split("\n[", 1)[0]
            values = dict(re.findall(r"(?m)^([A-Za-z]+(?:\[\w+\])?)[ \t]*=[ \t]*(.*?)[ \t]*$", entry))
            name = values.get("Name")
            hidden = "true" in (values.get("NoDisplay", "").lower(), values.get("Hidden", "").lower())
            found[path.name] = {} if hidden or not name else {
                "name": name, "target": str(path),
                "also": [value for key, value in values.items()
                         if re.fullmatch(r"(Generic)?Name(\[(ru|de|en)\])?", key)]}
    return [program for program in found.values() if program]


def _mac_programs() -> List[Dict[str, Any]]:
    places = [Path("/Applications"), Path("/Applications/Utilities"), Path("/System/Applications"),
              Path("/System/Applications/Utilities"), Path.home() / "Applications"]
    return [{"name": path.stem, "target": str(path), "also": []}
            for place in places for path in sorted(place.glob("*.app"))]


def _own_name(target: str) -> List[str]:
    """What Windows itself calls the program, in no language of the person: «Calculator» for the
    calculator of the store, «vlc» for vlc.exe."""
    found = (re.fullmatch(r"(?:.*\.)?(?:Windows|MS)?(\w+)_\w+!.+", target)
             or re.search(r"([^\\/]+)\.exe$", target, flags=re.I))
    return [found[1]] if found and not re.search("inst|setup", found[1], flags=re.I) else []


def _windows_programs() -> List[Dict[str, Any]]:
    """The start menu, programs of the store included, under the names the person sees there."""
    script = ("[Console]::OutputEncoding = [Text.Encoding]::UTF8; "
              "Get-StartApps | ForEach-Object { $_.Name + \"`t\" + $_.AppID }")
    said = _must(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                 service.powershell_environment())
    rows = [line.split("\t", 1) for line in said.splitlines() if "\t" in line]
    # A link to a page or a help file also stands in the start menu; it is no program.
    return [{"name": name.strip(), "target": target.strip(), "also": _own_name(target.strip())}
            for name, target in rows if name.strip()
            and not re.match(r"https?:|.*\.(txt|pdf|url|html?|chm|rtf|md)$", target.strip(), flags=re.I)]


def programs() -> List[Dict[str, Any]]:
    """What is installed, as {"name", "target", "also": other names}; read anew every few minutes."""
    global _programs
    if not _programs[1] or time.monotonic() - _programs[0] > _PROGRAMS_KEEP:
        listed = {"windows": _windows_programs, "macos": _mac_programs, "linux": _linux_programs}[_system()]()
        _programs = (time.monotonic(), sorted(listed, key=lambda program: program["name"].lower()))
    return _programs[1]


def _open_linux(argv: List[str]) -> None:
    env = _desktop_env()
    # In a scope of its own the program stays open when Cepuk is stopped or updated.
    scope = ["systemd-run", "--user", "--scope", "--collect", "--quiet", "--"]
    if shutil.which(scope[0]) and _run([*scope, "true"], env)[0] == 0:
        argv = scope + argv
    _must(argv, env)


def open_program(target: str) -> None:
    system = _system()
    if system == "windows":
        # The explorer reports an error even when the program has opened.
        _run(["explorer.exe", "shell:AppsFolder\\" + target])
    elif system == "macos":
        _must(["open", "-a", target])
    elif shutil.which("gio"):
        _open_linux(["gio", "launch", target])
    else:
        _open_linux(["gtk-launch", Path(target).name])


def _open(what: str) -> None:
    system = _system()
    if system == "windows":
        try:
            os.startfile(what)  # type: ignore[attr-defined]
        except OSError as exc:
            raise ValueError(NOT_DONE) from exc
    elif system == "macos":
        _must(["open", what])
    else:
        _open_linux(["xdg-open", what])


def open_website(address: str) -> None:
    _open(address)


def open_folder(folder: str) -> None:
    place = Path.home() if folder == "home" else Path.home() / ("Movies" if (
        folder == "videos" and _system() == "macos") else folder.capitalize())
    if _system() == "linux" and folder != "home":
        # Linux names these folders in the language of the person.
        word = {"downloads": "DOWNLOAD"}.get(folder, folder.upper())
        said = _run(["xdg-user-dir", word])[1]
        place = Path(said) if said else place
    if not place.is_dir():
        raise ValueError("Not a directory")
    _open(str(place))


# ------------------------------------------------------------------ sound and screen

def _windows_sound(percent: Optional[int], mute: Optional[bool]) -> Tuple[int, bool]:
    """Volume and mute of the usual speakers. Windows has no command for it, only this interface."""
    import ctypes
    from ctypes import POINTER, byref, c_float, c_int, c_uint32, c_void_p

    def guid(text: str) -> Any:
        value = (ctypes.c_byte * 16)()
        ctypes.oledll.ole32.CLSIDFromString(ctypes.c_wchar_p(text), byref(value))
        return value

    def call(thing: Any, slot: int, *args: Any, kinds: Tuple[Any, ...] = ()) -> None:
        table = ctypes.cast(thing, POINTER(POINTER(c_void_p)))[0]
        ctypes.WINFUNCTYPE(ctypes.HRESULT, c_void_p, *kinds)(table[slot])(thing, *args)

    def release(thing: Any) -> None:
        if thing:
            table = ctypes.cast(thing, POINTER(POINTER(c_void_p)))[0]
            ctypes.WINFUNCTYPE(c_uint32, c_void_p)(table[2])(thing)

    ole = ctypes.windll.ole32
    started = ole.CoInitializeEx(None, 0) >= 0
    devices, speakers, volume = c_void_p(), c_void_p(), c_void_p()
    try:
        ctypes.oledll.ole32.CoCreateInstance(
            byref(guid("{BCDE0395-E52F-467C-8E3D-C4579291692E}")), None, 23,
            byref(guid("{A95664D2-9614-4F35-A746-DE8DB63617E6}")), byref(devices))
        call(devices, 4, 0, 1, byref(speakers), kinds=(c_int, c_int, POINTER(c_void_p)))
        call(speakers, 3, byref(guid("{5CDF2C82-841E-4546-9722-0CF74078229A}")), 23, None, byref(volume),
             kinds=(c_void_p, c_uint32, c_void_p, POINTER(c_void_p)))
        if percent is not None:
            call(volume, 7, percent / 100, None, kinds=(c_float, c_void_p))
        if mute is not None:
            call(volume, 14, int(mute), None, kinds=(c_int, c_void_p))
        level, muted = c_float(), c_int()
        call(volume, 9, byref(level), kinds=(POINTER(c_float),))
        call(volume, 15, byref(muted), kinds=(POINTER(c_int),))
        return round(level.value * 100), bool(muted.value)
    except OSError as exc:
        raise ValueError(NO_SOUND) from exc
    finally:
        for thing in (volume, speakers, devices):
            release(thing)
        if started:
            ole.CoUninitialize()


def _linux_sound(percent: Optional[int], mute: Optional[bool]) -> Tuple[int, bool]:
    if shutil.which("wpctl"):
        speaker = "@DEFAULT_AUDIO_SINK@"
        if percent is not None:
            _must(["wpctl", "set-volume", speaker, f"{percent}%"], reason=NO_SOUND)
        if mute is not None:
            _must(["wpctl", "set-mute", speaker, str(int(mute))], reason=NO_SOUND)
        said = _must(["wpctl", "get-volume", speaker], reason=NO_SOUND)
        level = re.search(r"\d+[.,]\d+", said)
        if not level:
            raise ValueError(NO_SOUND)
        return round(float(level.group().replace(",", ".")) * 100), "MUTED" in said
    speaker = "@DEFAULT_SINK@"
    env = {**os.environ, "LC_ALL": "C"}
    if percent is not None:
        _must(["pactl", "set-sink-volume", speaker, f"{percent}%"], env, NO_SOUND)
    if mute is not None:
        _must(["pactl", "set-sink-mute", speaker, str(int(mute))], env, NO_SOUND)
    level = re.search(r"(\d+)%", _must(["pactl", "get-sink-volume", speaker], env, NO_SOUND))
    if not level:
        raise ValueError(NO_SOUND)
    return int(level.group(1)), "yes" in _must(["pactl", "get-sink-mute", speaker], env, NO_SOUND)


def _mac_sound(percent: Optional[int], mute: Optional[bool]) -> Tuple[int, bool]:
    if percent is not None:
        _must(["osascript", "-e", f"set volume output volume {percent}"], reason=NO_SOUND)
    if mute is not None:
        _must(["osascript", "-e", f"set volume output muted {str(mute).lower()}"], reason=NO_SOUND)
    said = _must(["osascript", "-e", "set now to get volume settings",
                  "-e", '(output volume of now as text) & " " & (output muted of now as text)'], reason=NO_SOUND)
    level = re.match(r"(\d+) (true|false)", said)
    if not level:
        raise ValueError(NO_SOUND)
    return int(level.group(1)), level.group(2) == "true"


def sound(percent: Optional[int] = None, mute: Optional[bool] = None) -> Tuple[int, bool]:
    """(volume in percent, muted?), after setting what is given."""
    return {"windows": _windows_sound, "macos": _mac_sound, "linux": _linux_sound}[_system()](percent, mute)


def lock_screen() -> None:
    system = _system()
    if system == "windows":
        import ctypes

        if not ctypes.windll.user32.LockWorkStation():
            raise ValueError(NOT_DONE)
    elif system == "macos":
        # The screen goes dark; whether it then asks for the password is a setting of the Mac.
        _must(["pmset", "displaysleepnow"])
    else:
        session = _run(["loginctl", "show-user", str(os.getuid()), "--property=Display", "--value"])[1]
        if not session:
            raise ValueError(NO_DESKTOP)
        _must(["loginctl", "lock-session", session])


# ------------------------------------------------------------------ power

def may_power(what: str) -> None:
    """Asks the system now whether it will obey later: at night nobody is there to say yes.
    On a Mac this makes the one question of the system appear while the person sits there."""
    system = _system()
    if system == "macos" and what != "sleep":
        code, _said = _run(["osascript", "-e", 'tell application "System Events" to get name'], timeout=90)
        if code:
            raise ValueError(NO_PERMISSION)
    elif system == "linux":
        word = {"shut_down": "CanPowerOff", "restart": "CanReboot", "sleep": "CanSuspend"}[what]
        code, said = _run(["busctl", "call", "org.freedesktop.login1", "/org/freedesktop/login1",
                           "org.freedesktop.login1.Manager", word])
        if code or '"yes"' not in said:
            raise ValueError(NO_PERMISSION)


def power(what: str) -> None:
    """Switches off, restarts or sends to sleep, right now. Programs with unsaved work may still
    object on Windows and macOS: then the computer stays on and nothing is lost."""
    system = _system()
    if system == "windows" and what == "sleep":
        import ctypes

        if not ctypes.windll.powrprof.SetSuspendState(0, 0, 0):
            raise ValueError(NOT_DONE)
    elif system == "windows":
        _must(["shutdown", "/s" if what == "shut_down" else "/r", "/t", "0"])
    elif system == "macos" and what == "sleep":
        _must(["pmset", "sleepnow"])
    elif system == "macos":
        word = "shut down" if what == "shut_down" else "restart"
        _must(["osascript", "-e", f'tell application "System Events" to {word}'])
    else:
        _must(["systemctl", {"shut_down": "poweroff", "restart": "reboot", "sleep": "suspend"}[what]])
