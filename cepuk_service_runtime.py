#!/usr/bin/env python3
"""How Cepuk is started, stopped and kept running on Linux, macOS and Windows.

One place for the installers, the start and stop scripts, the updater and the uninstaller:

    python cepuk_service_runtime.py start|stop|restart|status|enable|disable|run

``run`` IS the server: it writes down its own pid and start id and serves on the host and port
of the settings. The other commands only look after it. Where the system has a keeper of its own
(``systemd --user``, ``launchd``) that keeper holds the server; elsewhere it is a separate process
known by the pid file. Only this folder's own server is ever stopped: never another program on
the port and never the model engine.

Everything outside the standard library is imported late, so the uninstaller can use this file
even when Cepuk itself is broken.
"""
from __future__ import annotations

import hashlib
import json
import os
import plistlib
import re
import signal
import socket
import ssl
import subprocess
import sys
import time
import urllib.request
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parent
# Where the server keeps its own traces. The installer's journal lives here too, and neither an
# update nor «remove but keep my data» touches it.
RUN_DIR_NAME = "Cepuk"
PID_FILE = "server.pid"
LOG_FILE = "server.log"
LOG_MAX_BYTES = 5_000_000

WINDOWS_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
# The entry in the list of installed apps, made by the installer and taken away by the removal.
WINDOWS_APP_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\Cepuk"

# "process" forbids the system keepers: a container, a test, a second home on one machine.
KIND_ENV = "CEPUK_SERVICE_KIND"
START_WAIT = 90
STOP_WAIT = 20
# The exit code of a server that found its port taken: starting it again would not help.
EXIT_PORT_BUSY = 48

TEXTS: Dict[str, Dict[str, str]] = {
    "started": {"ru": "Cepuk запущен: {url}", "de": "Cepuk läuft: {url}",
                "en": "Cepuk is running: {url}"},
    "already": {"ru": "Cepuk уже работает: {url}", "de": "Cepuk läuft bereits: {url}",
                "en": "Cepuk is already running: {url}"},
    "stopped": {"ru": "Cepuk остановлен.", "de": "Cepuk ist beendet.", "en": "Cepuk is stopped."},
    "not_running": {"ru": "Cepuk сейчас не работает.", "de": "Cepuk läuft gerade nicht.",
                    "en": "Cepuk is not running."},
    "port_busy": {"ru": "Порт {port} занят другой программой. Другой порт можно указать в "
                        "config/cepuk.yaml (http: port).",
                  "de": "Der Port {port} wird von einem anderen Programm benutzt. Einen anderen "
                        "Port kann man in config/cepuk.yaml eintragen (http: port).",
                  "en": "Another program is using port {port}. You can set a different port in "
                        "config/cepuk.yaml (http: port)."},
    "exited": {"ru": "Cepuk остановился сразу после запуска. Подробности: {log}",
               "de": "Cepuk hat sich gleich nach dem Start beendet. Einzelheiten: {log}",
               "en": "Cepuk stopped right after the start. Details: {log}"},
    "silent": {"ru": "Cepuk запущен, но пока не отвечает. Подробности: {log}",
               "de": "Cepuk wurde gestartet, antwortet aber noch nicht. Einzelheiten: {log}",
               "en": "Cepuk was started but does not answer yet. Details: {log}"},
    "not_stopped": {"ru": "Не получилось остановить Cepuk.", "de": "Cepuk ließ sich nicht beenden.",
                    "en": "Cepuk could not be stopped."},
    "enabled": {"ru": "Cepuk будет запускаться сам.", "de": "Cepuk startet ab jetzt von allein.",
                "en": "Cepuk will start by itself from now on."},
    "disabled": {"ru": "Cepuk больше не запускается сам.",
                 "de": "Cepuk startet nicht mehr von allein.",
                 "en": "Cepuk will no longer start by itself."},
    "not_enabled": {"ru": "Автозапуск настроить не получилось.",
                    "de": "Der automatische Start ließ sich nicht einrichten.",
                    "en": "Automatic start could not be set up."},
}


# Primary language numbers of Windows (the low ten bits of a LANGID).
_WINDOWS_LANGUAGES = {0x07: "de", 0x09: "en", 0x19: "ru"}


def system_language() -> str:
    """The language this computer speaks with its person: "ru", "de" or "en"."""
    if os.name == "nt":
        import ctypes

        return _WINDOWS_LANGUAGES.get(
            ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF, "en")
    raw = ""
    if sys.platform == "darwin":  # the terminal often says nothing, the system always does
        try:
            raw = subprocess.run(["defaults", "read", "-g", "AppleLanguages"], timeout=15,
                                 capture_output=True, text=True).stdout.strip(' ()\n"')
        except (OSError, subprocess.SubprocessError):
            pass
    raw = raw or (os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES")
                  or os.environ.get("LANG") or "")
    return raw[:2].lower() if raw[:2].lower() in ("ru", "de", "en") else "en"


def person_language() -> str:
    """The language chosen in the settings of this folder, else the one of the computer."""
    try:
        import cepuk_settings_runtime

        chosen = cepuk_settings_runtime.chosen_language()
    except Exception:  # noqa: BLE001 - no yaml library yet, or a folder half removed
        chosen = ""
    return chosen or system_language()


def text(key: str, language: Optional[str] = None, **values: Any) -> str:
    entry = TEXTS[key]
    return (entry.get(language or person_language()) or entry["en"]).format(**values)


# ------------------------------------------------------------------ this folder's server

def run_dir() -> Path:
    return ROOT / RUN_DIR_NAME


def log_file() -> Path:
    return run_dir() / LOG_FILE


def bind_address() -> Dict[str, Any]:
    """The host and port of the settings of this folder."""
    import cepuk_settings_runtime

    return {"host": cepuk_settings_runtime.http_host(), "port": cepuk_settings_runtime.http_port()}


def _own_host(host: str) -> str:
    """The address under which this very machine reaches the server."""
    return "127.0.0.1" if host in ("", "0.0.0.0", "::") else host


def url() -> str:
    where = bind_address()
    host = _own_host(where["host"])
    return f"http://{'localhost' if host == '127.0.0.1' else host}:{where['port']}"


def fetch_json(path: str, timeout: float = 2.0) -> Dict[str, Any]:
    """What the server of the settings answers at ``path``; {} when it does not answer."""
    where = bind_address()
    address = f"http://{_own_host(where['host'])}:{where['port']}{path}"
    try:
        # No proxy: this is always our own machine.
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(address, timeout=timeout) as answer:
            data = json.loads(answer.read().decode("utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def server_argv() -> List[str]:
    """The one way the server is started: the folder's own interpreter, this file, ``run``."""
    windows = ROOT / ".venv" / "Scripts" / "python.exe"
    posix = ROOT / ".venv" / "bin" / "python"
    own = windows if windows.is_file() else posix
    return [str(own) if own.is_file() else sys.executable,
            str(ROOT / "cepuk_service_runtime.py"), "run", "--log"]


def powershell_environment() -> Dict[str, str]:
    """For the PowerShell that every Windows has. A window of the newer PowerShell 7 hands on its
    own list of modules, and with that list the old one does not find its own commands."""
    return {k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"}


def command_line(pid: int) -> str:
    """The command line of a live process; "" when there is none."""
    try:
        if os.name == "nt":
            return _windows_command_line(int(pid)).strip()
        if sys.platform.startswith("linux"):
            raw = Path(f"/proc/{int(pid)}/cmdline").read_bytes()
            return raw.replace(b"\0", b" ").decode("utf-8", "replace").strip()
        out = subprocess.run(["ps", "-ww", "-o", "command=", "-p", str(int(pid))],
                             capture_output=True, encoding="utf-8", errors="replace", timeout=15)
        return out.stdout.strip()
    except (OSError, ValueError, subprocess.SubprocessError):
        return ""


def _windows_command_line(pid: int) -> str:
    """Asks Windows itself. A program in between would answer in the code page of the window,
    where a folder named «Müller» is no longer readable, and would take seconds."""
    import ctypes
    from ctypes import wintypes

    kernel, native = ctypes.WinDLL("kernel32"), ctypes.WinDLL("ntdll")
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    ask = native.NtQueryInformationProcess
    ask.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.ULONG,
                    ctypes.POINTER(wintypes.ULONG)]
    ask.restype = ctypes.c_long
    process = kernel.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not process:
        return ""
    try:
        size = wintypes.ULONG(0)
        ask(process, 60, None, 0, ctypes.byref(size))  # 60: ProcessCommandLineInformation
        answer = ctypes.create_string_buffer(max(size.value, 1))
        if ask(process, 60, answer, size.value, ctypes.byref(size)) != 0:
            return ""
        # A UNICODE_STRING: the length in bytes, then a pointer, then the text itself.
        start, length = 2 * ctypes.sizeof(ctypes.c_void_p), int.from_bytes(answer.raw[:2], "little")
        return answer.raw[start:start + length].decode("utf-16-le", "replace")
    finally:
        kernel.CloseHandle(process)


def _pid_note() -> Dict[str, Any]:
    try:
        note = json.loads((run_dir() / PID_FILE).read_text(encoding="utf-8"))
        return note if isinstance(note, dict) and int(note.get("pid") or 0) > 0 else {}
    except (OSError, ValueError, TypeError):
        return {}


def running_pid() -> int:
    """The pid of this folder's live server, 0 when it does not run. A number left over in the
    file and meanwhile given to another program is not ours: the command line decides."""
    pid = int(_pid_note().get("pid") or 0)
    return pid if pid and _alive_as_server(pid) else 0


def answers() -> bool:
    """Whether the server that wrote the pid file is the one answering on the port."""
    start_id = str(_pid_note().get("start_id") or "")
    return bool(start_id) and fetch_json("/healthz").get("start_id") == start_id


def _port_taken(host: str, port: int) -> bool:
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    with socket.socket(family, socket.SOCK_STREAM) as probe:
        if os.name != "nt":  # on Windows this option would let us share a taken port
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind((host, port))
        except OSError:
            return True
    return False


# ------------------------------------------------------------------ the server itself

def _redirect_to_log() -> None:
    path = log_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        if path.stat().st_size > LOG_MAX_BYTES:
            os.replace(path, path.with_suffix(".log.1"))
    except OSError:
        pass
    stream = open(path, "a", encoding="utf-8", errors="replace", buffering=1)  # noqa: SIM115
    os.dup2(stream.fileno(), 1)
    os.dup2(stream.fileno(), 2)
    sys.stdout = sys.stderr = stream


def _know_certificates() -> None:
    """The Python the installer brings along finds no root certificates on some systems, macOS
    above all; then every https address would look unsafe. The ones of ``certifi`` serve there."""
    known = ssl.get_default_verify_paths()
    if os.name != "nt" and not known.cafile and not known.capath:
        import certifi

        os.environ["SSL_CERT_FILE"] = certifi.where()


def _limit_the_engine() -> None:
    """For a Cepuk that was installed before there was a limit."""
    try:
        import engine_memory_runtime
        import install_script_runtime

        if not install_script_runtime.is_remote(install_script_runtime.model_address()):
            engine_memory_runtime.keep(ROOT)
    except Exception as error:  # an answer matters more than the limit
        print(f"the memory of the model stays without a limit: {error}", flush=True)


def run(log: bool = False) -> int:
    """Serve until told to stop."""
    os.chdir(ROOT)
    if log:
        _redirect_to_log()
    if (run_dir() / "update" / "job.json").exists():
        import update_install_runtime

        update_install_runtime.recover()
    where = bind_address()
    if _port_taken(where["host"], where["port"]):
        print(text("port_busy", port=where["port"]), flush=True)
        return EXIT_PORT_BUSY
    start_id = os.environ.setdefault("CEPUK_START_ID", uuid.uuid4().hex)
    note = run_dir() / PID_FILE
    note.parent.mkdir(parents=True, exist_ok=True)
    note.write_text(json.dumps({"pid": os.getpid(), "start_id": start_id}), encoding="utf-8")

    import uvicorn

    _know_certificates()
    _limit_the_engine()
    try:
        uvicorn.run("main:app", host=where["host"], port=where["port"])
    finally:
        if _pid_note().get("pid") == os.getpid():
            note.unlink(missing_ok=True)
    return 0


# ------------------------------------------------------------------ the system's own keeper

def _call(argv: List[str], timeout: int = 60) -> int:
    try:
        return subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, timeout=timeout).returncode
    except (OSError, subprocess.SubprocessError):
        return -1


def _keeper() -> str:
    """Which keeper this machine offers: "systemd", "launchd" or "" (a plain process)."""
    if os.environ.get(KIND_ENV) == "process" or os.name == "nt":
        return ""
    if sys.platform == "darwin":
        return "launchd"
    return "systemd" if _call(["systemctl", "--user", "show-environment"], 15) == 0 else ""


def _keeper_file(keeper: str, name: str) -> Path:
    if keeper == "launchd":
        return Path.home() / "Library" / "LaunchAgents" / f"de.{name.replace('-', '.')}.agent.plist"
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "systemd" / "user" / f"{name}.service"


def _names() -> List[str]:
    """The first Cepuk of a machine is "cepuk"; a second folder gets a name of its own."""
    return ["cepuk", "cepuk-" + hashlib.sha256(str(ROOT).encode()).hexdigest()[:6]]


def _speaks_of(path: Path) -> bool:
    """Whether a keeper file starts the server of this folder."""
    try:
        if path.suffix == ".plist":
            return plistlib.loads(path.read_bytes()).get("WorkingDirectory") == str(ROOT)
        wanted = "WorkingDirectory=" + str(ROOT).replace("%", "%%")
        return wanted in path.read_text(encoding="utf-8").splitlines()
    except (OSError, ValueError, plistlib.InvalidFileException):
        return False


def keeper_file(keeper: Optional[str] = None) -> Optional[Path]:
    """The keeper file already set up for this folder, or None."""
    keeper = _keeper() if keeper is None else keeper
    if not keeper:
        return None
    for name in _names():
        path = _keeper_file(keeper, name)
        if _speaks_of(path):
            return path
    return None


def _unit_text() -> str:
    program, *arguments = ('"' + part.replace("\\", "\\\\").replace('"', '\\"')
                           .replace("%", "%%") + '"' for part in server_argv())
    # systemd replaces $NAME in the arguments, but takes the program's own path as it stands.
    argv = " ".join([program] + [part.replace("$", "$$") for part in arguments])
    folder = str(ROOT).replace("%", "%%")
    return ("[Unit]\nDescription=Cepuk\nAfter=network.target\n\n"
            f"[Service]\nWorkingDirectory={folder}\nExecStart={argv}\n"
            f"Restart=on-failure\nRestartSec=3\nRestartPreventExitStatus={EXIT_PORT_BUSY}\n\n"
            "[Install]\nWantedBy=default.target\n")


def _agent_plist(label: str) -> bytes:
    return plistlib.dumps({
        "Label": label,
        "ProgramArguments": server_argv(),
        "WorkingDirectory": str(ROOT),
        "RunAtLoad": True,
        "KeepAlive": {"SuccessfulExit": False},
        "ThrottleInterval": 10,
        # launchd gives a bare PATH; the model engine usually sits in one of the first two.
        "EnvironmentVariables": {
            "PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"},
    })


def _domain() -> str:
    return f"gui/{os.getuid()}"


def _keeper_start(path: Path) -> bool:
    if path.suffix == ".plist":
        # A second bootstrap of a loaded agent fails, a kickstart starts it.
        return (_call(["launchctl", "bootstrap", _domain(), str(path)]) == 0
                or _call(["launchctl", "kickstart", f"{_domain()}/{path.stem}"]) == 0)
    _call(["systemctl", "--user", "reset-failed", path.name])
    return _call(["systemctl", "--user", "start", path.name]) == 0


def _keeper_stop(path: Path) -> None:
    if path.suffix == ".plist":
        _call(["launchctl", "bootout", f"{_domain()}/{path.stem}"])
    else:
        _call(["systemctl", "--user", "stop", path.name])


def _run_entry(command: Optional[str] = None, remove: bool = False) -> str:
    """The "start with Windows" entry of this folder: read it, write ``command`` or remove it.
    Returns its place in the registry, "" when there is none."""
    import winreg

    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, WINDOWS_RUN_KEY, 0,
                            winreg.KEY_READ | winreg.KEY_WRITE) as key:
        taken = {}
        for name in _names():
            try:
                taken[name] = str(winreg.QueryValueEx(key, name)[0])
            except OSError:
                pass
        ours = [name for name, line in taken.items()
                if f'"{ROOT / "cepuk_service_runtime.py"}"'.lower() in line.lower()]
        if remove:
            for name in ours:
                winreg.DeleteValue(key, name)
        elif command and not ours:
            ours = [name for name in _names() if name not in taken][:1] or _names()[1:]
        if command:
            winreg.SetValueEx(key, ours[0], 0, winreg.REG_SZ, command)
    return f"HKCU\\{WINDOWS_RUN_KEY}\\{ours[0]}" if ours else ""


def enable() -> Dict[str, Any]:
    """Make Cepuk start by itself when the person logs in. Returns {"ok", "file"}: the file is
    what the installer's journal must remember (on Windows an entry of the registry)."""
    if os.name == "nt":
        # pythonw has no console, so nothing flashes on the screen at log-in.
        quiet = ROOT / ".venv" / "Scripts" / "pythonw.exe"
        entry = _run_entry(f'"{quiet}" "{ROOT / "cepuk_service_runtime.py"}" start')
        return {"ok": bool(entry), "file": entry, "reason": "" if entry else "not_enabled"}
    keeper = _keeper()
    if not keeper:
        return {"ok": False, "file": "", "reason": "not_enabled"}
    path = keeper_file(keeper)
    if path is None:
        first, second = (_keeper_file(keeper, name) for name in _names())
        path = second if first.exists() else first
    path.parent.mkdir(parents=True, exist_ok=True)
    if keeper == "launchd":
        path.write_bytes(_agent_plist(path.stem))
        return {"ok": True, "file": str(path), "reason": ""}
    path.write_text(_unit_text(), encoding="utf-8")
    _call(["systemctl", "--user", "daemon-reload"])
    ok = _call(["systemctl", "--user", "enable", path.name]) == 0
    return {"ok": ok, "file": str(path), "reason": "" if ok else "not_enabled"}


def disable() -> Dict[str, Any]:
    """Take the automatic start away; a server that runs now goes down with it."""
    if os.name == "nt":
        return {"ok": True, "file": _run_entry(remove=True), "reason": ""}
    path = keeper_file()
    if path is not None:
        _keeper_stop(path)
        if path.suffix == ".service":
            _call(["systemctl", "--user", "disable", path.name])
        path.unlink(missing_ok=True)
        if path.suffix == ".service":
            _call(["systemctl", "--user", "daemon-reload"])
    return {"ok": True, "file": str(path or ""), "reason": ""}


# ------------------------------------------------------------------ start and stop

def start(wait: float = START_WAIT) -> Dict[str, Any]:
    """Start the server and wait until it really answers. ``reason`` is "", "already",
    "port_busy", "exited" or "silent"; the last three are failures."""
    if running_pid():
        return _wait_for_answer(wait, already=True)
    where = bind_address()
    if _port_taken(where["host"], where["port"]):
        return {"ok": False, "reason": "port_busy"}
    (run_dir() / PID_FILE).unlink(missing_ok=True)
    path = keeper_file()
    child = None
    if path is None or not _keeper_start(path):
        child = _spawn()
    return _wait_for_answer(wait, child=child)


def _spawn() -> "subprocess.Popen[bytes]":
    environment = {k: v for k, v in os.environ.items() if k != "CEPUK_START_ID"}
    options: Dict[str, Any] = {"start_new_session": True}
    if os.name == "nt":
        environment["PYTHONUTF8"] = "1"  # else files and answers are read in an old code page
        # A console without a window: the programs the server calls share it and flash nothing.
        options = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)
                   | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)}
    return subprocess.Popen(server_argv(), cwd=str(ROOT), env=environment,
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, **options)


def _wait_for_answer(wait: float, child: Any = None,
                     already: bool = False) -> Dict[str, Any]:
    deadline = time.monotonic() + wait
    while time.monotonic() < deadline:
        if answers():
            return {"ok": True, "reason": "already" if already else ""}
        if child is not None and child.poll() is not None:
            busy = child.returncode == EXIT_PORT_BUSY
            return {"ok": False, "reason": "port_busy" if busy else "exited"}
        time.sleep(0.5)
    return {"ok": False, "reason": "silent" if running_pid() else "exited"}


def stop(wait: float = STOP_WAIT) -> Dict[str, Any]:
    """Stop this folder's server, politely first. ``reason`` "not_running" is fine too."""
    pid = running_pid()
    path = keeper_file()
    if path is not None:
        _keeper_stop(path)  # also when it is between two attempts to start
    if not pid:
        return {"ok": True, "reason": "not_running"}
    for number in (signal.SIGTERM, getattr(signal, "SIGKILL", signal.SIGTERM)):
        if not running_pid() and not _alive_as_server(pid):
            break
        try:
            os.kill(pid, number)
        except OSError:
            pass
        deadline = time.monotonic() + wait
        while _alive_as_server(pid) and time.monotonic() < deadline:
            time.sleep(0.2)
    if _alive_as_server(pid):
        return {"ok": False, "reason": "not_stopped"}
    (run_dir() / PID_FILE).unlink(missing_ok=True)
    return {"ok": True, "reason": ""}


def _alive_as_server(pid: int) -> bool:
    return bool(re.search(r'[\\/]cepuk_service_runtime\.py"? run( |$)', command_line(pid)))


def main(argv: Optional[List[str]] = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    command = args[0] if args else "status"
    if command == "run":
        return run(log="--log" in args)
    if command == "restart":
        stopped = stop()
        if not stopped["ok"]:
            print(text(stopped["reason"]))
            return 1
        command = "start"
    if command == "start":
        done = start()
        key = done["reason"] or "started"
    elif command == "stop":
        done = stop()
        key = done["reason"] or "stopped"
    elif command == "enable":
        done = enable()
        key = done["reason"] or "enabled"
    elif command == "disable":
        done = disable()
        key = "disabled"
    elif command == "status":
        done = {"ok": bool(running_pid())}
        key = "already" if done["ok"] else "not_running"
    else:
        print("start | stop | restart | status | enable | disable | run")
        return 2
    if sys.stdout is not None:  # pythonw has none
        print(text(key, url=url(), port=bind_address()["port"], log=log_file()))
    return 0 if done["ok"] else EXIT_PORT_BUSY if key == "port_busy" else 1


if __name__ == "__main__":
    raise SystemExit(main())
