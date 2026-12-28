#!/usr/bin/env python3
"""The small icon of Cepuk on top of the screen: a program of its own, started by the server.

``floating_icon_runtime.py`` starts it and hands it one line of JSON on its standard input. That
input stays open as long as the server lives; when it ends, this program ends at once, so nothing
of it holds a file while Cepuk is updated or removed. It uses only what Python brings along.

Resting on the icon opens a speech bubble (``floating_icon_talk_runtime.py``) with the last words of
Cepuk and a line to write to him; Ctrl+Alt+Space does the same from any program. A click opens the
chat in a small window beside the icon and folds it away again, the right button has the rest. The
icon can be dragged; it steps aside while another program fills the whole screen. The drop in the
sign tells how he is: it shimmers while he thinks, is green when he has written something nobody
has read yet, orange when a question waits for a yes or no, and red when something keeps him from
working. The icon does not look at the screen.
"""
from __future__ import annotations

import json
import os
import queue
import re
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image, ImageDraw

import floating_icon_talk_runtime as talk

ROOT = Path(__file__).resolve().parent
CHAT_TITLE = "Cepuk"  # the small page calls itself exactly so, a browser window never does
OUR_WINDOWS = re.compile(r"Cepuk($| (icon|bubble|frame)$| [-–—] )")  # also the chat page in a browser
CHAT_SIZE = (420, 640)
ICON_SIZE = 72
EDGE_GAP = 12
HOVER_MS = 400
DRAG_FROM = 6
LOOK_EVERY = 20
# Browsers that can show one page as a window without tabs and address line.
APP_BROWSERS = ("msedge.exe", "chrome.exe", "brave.exe", "vivaldi.exe", "chromium.exe")

TEXTS: Dict[str, Dict[str, str]] = {
    "small": {"ru": "Маленькое окно", "de": "Kleines Fenster", "en": "Small window"},
    "full": {"ru": "Большое окно", "de": "Großes Fenster", "en": "Large window"},
    "hide": {"ru": "Убрать значок", "de": "Symbol ausblenden", "en": "Remove the icon"},
}

Box = talk.Box
Colour = Tuple[int, int, int]
DROP: Box = (348, 203, 440, 320)  # where the drop hangs in the sign of 512 dots
SHADES = 24  # steps from the usual drop to the changed one
MOODS: Dict[str, Colour] = {"thinks": (190, 245, 255), "news": (70, 205, 80),
                            "question": (255, 140, 25), "trouble": (240, 45, 40)}


# ------------------------------------------------------------------ what needs no screen

def inside(x: int, y: int, size: int, area: Box) -> Tuple[int, int]:
    """The nearest place where the whole icon can be seen."""
    left, top, right, bottom = area
    return max(left, min(x, right - size)), max(top, min(y, bottom - size))


def beside(icon: Box, wanted: Tuple[int, int], area: Box) -> Box:
    """Where a window next to the icon goes: on the side with more room, never off the screen."""
    left, top, right, bottom = area
    width = min(wanted[0], right - left)
    height = min(wanted[1], bottom - top)
    if icon[0] - left >= right - icon[2]:
        x = icon[0] - EDGE_GAP - width
    else:
        x = icon[2] + EDGE_GAP
    x = max(left, min(x, right - width))
    y = max(top, min(icon[3] - height, bottom - height))
    return x, y, x + width, y + height


def drop_colour(usual: Colour, mood: str, much: float) -> Colour:
    """One dot of the drop in another mood: its shadows and its shine stay. What is dark is the
    ground behind the drop and stays as it is."""
    light, shine = max(usual) / 255, max(0.0, (min(usual) - 60) / 195)
    changed = tuple(light * (value + shine * (255 - value)) for value in MOODS[mood])
    much *= max(0.0, min((max(usual) - 80) / 80, 1.0))
    return tuple(round(old + much * (new - old)) for old, new in zip(usual, changed))


def round_sign(size: int) -> Any:
    """The sign as a circle whose edge fades into whatever lies behind it."""
    with Image.open(ROOT / "web" / "brand" / "icon_full.png") as picture:
        sign = picture.convert("RGB").resize((size, size), Image.Resampling.LANCZOS)
    circle = Image.new("L", (size * 8, size * 8), 0)
    ImageDraw.Draw(circle).ellipse((0, 0, size * 8 - 1, size * 8 - 1), fill=255)
    sign.putalpha(circle.resize((size, size), Image.Resampling.BOX))
    return sign


def with_drop(sign: Any, mood: str, much: float) -> Any:
    box = tuple(value * sign.width // 512 for value in DROP)
    drop = sign.crop(box).convert("RGB")
    dots = drop.tobytes()
    drop.frombytes(bytes(value for at in range(0, len(dots), 3)
                         for value in drop_colour(tuple(dots[at:at + 3]), mood, much)))
    changed = sign.copy()
    changed.paste(drop, box[:2])
    return changed


def program_of(command: str) -> str:
    """The program in a command line of the registry, quoted or not."""
    found = re.match(r'\s*(?:"([^"]+)"|(.+?\.exe)(?=\s|$))', command, re.IGNORECASE)
    return (found.group(1) or found.group(2)) if found else ""


def chat_command(browser: str, url: str, place: Box, scale: float) -> List[str]:
    """The browser counts in its own units, the screen in dots."""
    x, y, right, bottom = place
    return [browser, f"--app={url}/?small=1&splash=0",
            f"--window-size={int((right - x) / scale)},{int((bottom - y) / scale)}",
            f"--window-position={int(x / scale)},{int(y / scale)}"]


def write_json(path: Path, data: Dict[str, Any]) -> None:
    draft = path.with_name(path.name + ".tmp")
    draft.write_text(json.dumps(data), encoding="utf-8")
    os.replace(draft, path)


def read_json(path: Path) -> Dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


# ------------------------------------------------------------------ the system underneath

class Desk:
    """A system without its own tricks: the chat opens in the browser, the icon simply stays."""

    can_look = False  # whether Cepuk can see into the windows of other programs

    def __init__(self) -> None:
        self.scale = 1.0

    def dress(self, window: Any) -> None:
        pass

    def show(self, canvas: Any, picture: Any) -> None:
        """What this window looks like from now on."""
        from PIL import ImageTk

        canvas.shown = ImageTk.PhotoImage(picture, master=canvas)
        canvas.delete("all")
        canvas.configure(width=picture.width, height=picture.height)
        canvas.create_image(0, 0, image=canvas.shown, anchor="nw")

    def area(self, window: Any) -> Box:
        return 0, 0, window.winfo_screenwidth(), window.winfo_screenheight()

    def everything(self, window: Any) -> Box:
        return self.area(window)

    def covered(self, window: Any) -> bool:
        return False

    def front(self) -> int:
        return 0

    def in_front(self, window: Any) -> bool:
        return bool(window.tk.call("focus"))

    def to_front(self, handle: int) -> None:
        pass

    def title(self, handle: int) -> str:
        """Of an open window of another program that Cepuk could look at; else nothing."""
        return ""

    def on_keys(self, does: Any) -> None:
        pass

    def ask_with(self, window: Any, menu: Any, x: int, y: int) -> None:
        menu.tk_popup(x, y)

    def chat_window(self) -> int:
        return 0

    def folded(self, chat: int) -> bool:
        return False

    def fold(self, chat: int) -> None:
        pass

    def bring(self, chat: int, place: Optional[Box] = None) -> None:
        pass

    def app_browser(self) -> str:
        return ""


class WindowsDesk(Desk):
    can_look = True

    def __init__(self) -> None:
        import ctypes
        from ctypes import wintypes

        self.ct, self.wt = ctypes, wintypes
        self.user = ctypes.WinDLL("user32", use_last_error=True)
        self.gdi = ctypes.WinDLL("gdi32", use_last_error=True)
        self._declare()
        try:
            self.user.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # each screen its own
        except AttributeError:
            self.user.SetProcessDPIAware()
        try:
            self.scale = self.user.GetDpiForSystem() / 96
        except AttributeError:
            self.scale = 1.0

    def _declare(self) -> None:
        """A window handle is as wide as an address; undeclared it would be cut to 32 bits."""
        ct, wt, user = self.ct, self.wt, self.user

        class MonitorInfo(ct.Structure):
            _fields_ = [("size", wt.DWORD), ("whole", wt.RECT), ("work", wt.RECT),
                        ("flags", wt.DWORD)]

        class PictureHead(ct.Structure):
            _fields_ = [("size", wt.DWORD), ("width", wt.LONG), ("height", wt.LONG),
                        ("planes", wt.WORD), ("bits", wt.WORD), ("rest", wt.DWORD * 6)]

        self.MonitorInfo, self.PictureHead = MonitorInfo, PictureHead
        self.EachWindow = ct.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
        for name, takes, gives in (
                ("GetWindowLongW", [wt.HWND, ct.c_int], wt.LONG),
                ("SetWindowLongW", [wt.HWND, ct.c_int, wt.LONG], wt.LONG),
                ("GetDC", [wt.HWND], wt.HDC),
                ("ReleaseDC", [wt.HWND, wt.HDC], ct.c_int),
                ("UpdateLayeredWindow", [wt.HWND, wt.HDC, ct.c_void_p, ct.POINTER(wt.SIZE), wt.HDC,
                                         ct.POINTER(wt.POINT), wt.DWORD, ct.c_void_p, wt.DWORD],
                 wt.BOOL),
                ("SetWindowPos", [wt.HWND, wt.HWND] + [ct.c_int] * 4 + [wt.UINT], wt.BOOL),
                ("ShowWindow", [wt.HWND, ct.c_int], wt.BOOL),
                ("SetForegroundWindow", [wt.HWND], wt.BOOL),
                ("GetForegroundWindow", [], wt.HWND),
                ("GetWindowRect", [wt.HWND, ct.POINTER(wt.RECT)], wt.BOOL),
                ("GetClassNameW", [wt.HWND, wt.LPWSTR, ct.c_int], ct.c_int),
                ("GetWindowTextW", [wt.HWND, wt.LPWSTR, ct.c_int], ct.c_int),
                ("IsWindowVisible", [wt.HWND], wt.BOOL),
                ("IsIconic", [wt.HWND], wt.BOOL),
                ("EnumWindows", [self.EachWindow, wt.LPARAM], wt.BOOL),
                ("MonitorFromWindow", [wt.HWND, wt.DWORD], wt.HANDLE),
                ("GetMonitorInfoW", [wt.HANDLE, ct.POINTER(MonitorInfo)], wt.BOOL),
                ("RegisterHotKey", [wt.HWND, ct.c_int, wt.UINT, wt.UINT], wt.BOOL),
                ("GetMessageW", [ct.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT], ct.c_int),
                ("GetSystemMetrics", [ct.c_int], ct.c_int)):
            function = getattr(user, name)
            function.argtypes, function.restype = takes, gives
        for name, takes, gives in (
                ("CreateCompatibleDC", [wt.HDC], wt.HDC),
                ("CreateDIBSection", [wt.HDC, ct.POINTER(PictureHead), wt.UINT,
                                      ct.POINTER(ct.c_void_p), wt.HANDLE, wt.DWORD], wt.HANDLE),
                ("SelectObject", [wt.HDC, wt.HANDLE], wt.HANDLE),
                ("DeleteObject", [wt.HANDLE], wt.BOOL),
                ("DeleteDC", [wt.HDC], wt.BOOL)):
            function = getattr(self.gdi, name)
            function.argtypes, function.restype = takes, gives

    @staticmethod
    def _handle(window: Any) -> int:
        return int(window.wm_frame(), 16)

    def dress(self, window: Any) -> None:
        """No button in the task bar, and a click takes the keyboard from nobody."""
        handle = self._handle(window)
        style = self.user.GetWindowLongW(handle, -20)
        self.user.SetWindowLongW(handle, -20, style | 0x08000000 | 0x00080000 | 0x00000080)

    def show(self, canvas: Any, picture: Any) -> None:
        """Windows mixes every dot with what lies behind it, so that the edge is smooth."""
        ct, wt = self.ct, self.wt
        width, height = picture.size
        dots = picture.convert("RGBa").tobytes("raw", "BGRa")
        head = self.PictureHead(ct.sizeof(self.PictureHead), width, -height, 1, 32)
        where, screen = ct.c_void_p(), self.user.GetDC(None)
        paper = self.gdi.CreateCompatibleDC(screen)
        sheet = self.gdi.CreateDIBSection(screen, ct.byref(head), 0, ct.byref(where), None, 0)
        try:
            if sheet:
                ct.memmove(where, dots, len(dots))
                usual = self.gdi.SelectObject(paper, sheet)
                self.user.UpdateLayeredWindow(
                    self._handle(canvas.winfo_toplevel()), screen, None,
                    ct.byref(wt.SIZE(width, height)), paper, ct.byref(wt.POINT(0, 0)), 0,
                    (ct.c_ubyte * 4)(0, 0, 255, 1), 2)
                self.gdi.SelectObject(paper, usual)
                self.gdi.DeleteObject(sheet)
        finally:
            self.gdi.DeleteDC(paper)
            self.user.ReleaseDC(None, screen)

    def front(self) -> int:
        return self.user.GetForegroundWindow() or 0

    def in_front(self, window: Any) -> bool:
        return self.front() == self._handle(window)

    def to_front(self, handle: int) -> None:
        self.user.SetForegroundWindow(handle)

    def title(self, handle: int) -> str:
        if (not self.user.IsWindowVisible(handle) or self.user.IsIconic(handle)
                or self._class(handle) in ("Progman", "WorkerW", "Shell_TrayWnd")):
            return ""
        title = self.ct.create_unicode_buffer(300)
        self.user.GetWindowTextW(handle, title, 300)
        return "" if OUR_WINDOWS.match(title.value) else " ".join(title.value.split())

    def on_keys(self, does: Any) -> None:
        """Ctrl+Alt+Space from any program; if another one has these keys, they stay with it."""
        if not self.user.RegisterHotKey(None, 1, 0x4003, 0x20):
            return
        message = self.wt.MSG()
        while self.user.GetMessageW(self.ct.byref(message), None, 0, 0) > 0:
            if message.message == 0x0312:
                does()

    def _screen_of(self, handle: int) -> Any:
        info = self.MonitorInfo()
        info.size = self.ct.sizeof(info)
        self.user.GetMonitorInfoW(self.user.MonitorFromWindow(handle, 2), self.ct.byref(info))
        return info

    @staticmethod
    def _box(rect: Any) -> Box:
        return rect.left, rect.top, rect.right, rect.bottom

    def area(self, window: Any) -> Box:
        return self._box(self._screen_of(self._handle(window)).work)

    def everything(self, window: Any) -> Box:
        x, y, width, height = (self.user.GetSystemMetrics(n) for n in (76, 77, 78, 79))
        return x, y, x + width, y + height

    def _class(self, handle: int) -> str:
        name = self.ct.create_unicode_buffer(80)
        self.user.GetClassNameW(handle, name, 80)
        return name.value

    def covered(self, window: Any) -> bool:
        """A film, a game or a talk on slides fills the screen the icon is on."""
        front = self.user.GetForegroundWindow()
        if not front or self._class(front) in ("Progman", "WorkerW", "Shell_TrayWnd"):
            return False
        rect = self.wt.RECT()
        self.user.GetWindowRect(front, self.ct.byref(rect))
        # the screen of the program in front, and the icon must be on that one
        whole = self._box(self._screen_of(front).whole)
        x, y = window.winfo_x(), window.winfo_y()
        return (self._box(rect) == whole and whole[0] <= x < whole[2] and whole[1] <= y < whole[3])

    def ask_with(self, window: Any, menu: Any, x: int, y: int) -> None:
        """A menu closes by Esc or a click beside it only while its window is the one in front."""
        front, handle = self.user.GetForegroundWindow(), self._handle(window)
        self.user.SetForegroundWindow(handle)
        menu.tk_popup(x, y)  # returns when the menu is gone
        if front and self.user.GetForegroundWindow() == handle:
            self.user.SetForegroundWindow(front)

    def chat_window(self) -> int:
        found: List[int] = []

        def look(handle: int, _: int) -> bool:
            title = self.ct.create_unicode_buffer(80)
            self.user.GetWindowTextW(handle, title, 80)
            if (title.value == CHAT_TITLE and self.user.IsWindowVisible(handle)
                    and self._class(handle).startswith("Chrome_WidgetWin")):
                found.append(handle)
            return True

        self.user.EnumWindows(self.EachWindow(look), 0)
        return found[0] if found else 0

    def folded(self, chat: int) -> bool:
        return bool(self.user.IsIconic(chat))

    def fold(self, chat: int) -> None:
        self.user.ShowWindow(chat, 6)

    def bring(self, chat: int, place: Optional[Box] = None) -> None:
        if self.folded(chat):
            self.user.ShowWindow(chat, 9)
        x, y, right, bottom = place or (0, 0, 0, 0)
        self.user.SetWindowPos(chat, -1, x, y, right - x, bottom - y, 0x40 if place else 0x43)
        self.user.SetForegroundWindow(chat)

    def app_browser(self) -> str:
        """The browser of the person if it can do it, else Edge, which every Windows has."""
        import winreg

        def value(root: Any, key: str, name: str = "") -> str:
            try:
                with winreg.OpenKey(root, key) as opened:
                    return str(winreg.QueryValueEx(opened, name)[0])
            except OSError:
                return ""

        chosen = value(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\Shell\Associations"
                       r"\UrlAssociations\http\UserChoice", "ProgId")
        programs = [program_of(value(winreg.HKEY_CLASSES_ROOT, rf"{chosen}\shell\open\command"))
                    if chosen else ""]
        for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            programs.append(value(root, r"Software\Microsoft\Windows\CurrentVersion\App Paths"
                                        r"\msedge.exe").strip('"'))
        for program in programs:
            if program and Path(program).name.lower() in APP_BROWSERS and Path(program).is_file():
                return program
        return ""


# ------------------------------------------------------------------ the icon itself

class Icon:
    def __init__(self, desk: Desk, given: Dict[str, Any]):
        import tkinter

        self.tk, self.desk, self.given = tkinter, desk, given
        self.talk = talk.Talk(given["url"], given.get("user") or "", given.get("language") or "en")
        self.place_file = Path(given["place_file"])
        self.kept = read_json(self.place_file)  # where it stands, whether answers are read aloud, whether the eye is open
        self.answers: "queue.Queue[Tuple[str, Any]]" = queue.Queue()
        self.hover: Any = None
        self.grip: Optional[Tuple[int, int]] = None
        self.dragged = self.hidden = self.waiting = False
        self.window = tkinter.Tk(className="Cepuk")
        self.window.withdraw()
        self.window.title("Cepuk icon")
        self.window.overrideredirect(True)
        self.window.attributes("-topmost", True)
        self._draw()
        self._put()
        self._bind()
        self.bubble = talk.Bubble(self)
        self.window.after(100, self._listen)
        self.window.after(200, self._live)
        self.window.after(1500, self._step_aside)
        threading.Thread(target=self._watch, daemon=True).start()
        threading.Thread(target=desk.on_keys, args=(lambda: self.answers.put(("keys", None)),),
                         daemon=True).start()

    def words(self, key: str) -> str:
        return TEXTS[key].get(self.given.get("language") or "en", TEXTS[key]["en"])

    def _draw(self) -> None:
        self.size = round(ICON_SIZE * self.desk.scale)
        self.sign, self.faces = round_sign(self.size), {}  # type: Any, Dict[Tuple[str, int], Any]
        self.canvas = self.tk.Canvas(self.window, width=self.size, height=self.size, bd=0,
                                     highlightthickness=0, bg="#04151d", cursor="hand2")
        self.unread, self.mood, self.shade = False, "thinks", 0
        self.canvas.pack()

    def _show(self) -> None:
        look = (self.mood, self.shade)
        if look not in self.faces:
            self.faces[look] = with_drop(self.sign, self.mood, self.shade / SHADES)
        self.desk.show(self.canvas, self.faces[look])

    def _dress(self) -> None:
        self.window.update()
        self.desk.dress(self.window)
        self._show()

    def _live(self) -> None:
        """25 pictures a second, but only while the drop changes."""
        changed = self._breathe()
        self.window.after(40 if changed else 200, self._live)

    def _breathe(self) -> bool:
        """One step towards the drop as it should be now; a mood ends before the next begins.
        What needs the person moves as well: not everybody can tell green, orange and red apart."""
        mood, beat, least = (("thinks", 1.2, 0) if self.bubble.waiting else
                             ("trouble", 0.6, SHADES // 3) if self.bubble.trouble else
                             ("question", 1.6, SHADES // 3) if self.bubble.approval else
                             ("news", 0, SHADES) if self.unread else (self.mood, 0, 0))
        wanted = least
        if beat:
            wanted += round((SHADES - least) * abs(time.monotonic() / beat % 2 - 1))
        if mood != self.mood and self.shade:
            wanted, mood = 0, self.mood
        shade = self.shade + max(-3, min(wanted - self.shade, 3))
        if (mood, shade) != (self.mood, self.shade):
            self.mood, self.shade = mood, shade
            self._show()
        return bool(beat) or shade != wanted

    def _put(self) -> None:
        area = self.desk.area(self.window)
        try:
            x, y = inside(int(self.kept["x"]), int(self.kept["y"]), self.size,
                          self.desk.everything(self.window))
        except (KeyError, TypeError, ValueError):
            x = area[2] - self.size - EDGE_GAP
            y = area[1] + (area[3] - area[1]) * 2 // 3
        self.window.geometry(f"{self.size}x{self.size}+{x}+{y}")
        self.window.deiconify()
        self._dress()

    def _bind(self) -> None:
        for event, does in (("<ButtonPress-1>", self._press), ("<B1-Motion>", self._drag),
                            ("<ButtonRelease-1>", self._release), ("<Button-3>", self._menu),
                            ("<Enter>", self._enter), ("<Leave>", self._leave)):
            self.canvas.bind(event, does)

    def box(self) -> Box:
        x, y = self.window.winfo_x(), self.window.winfo_y()
        return x, y, x + self.size, y + self.size

    # --- moving and clicking

    def _press(self, event: Any) -> None:
        self._leave(event)
        self.grip, self.dragged = (event.x, event.y), False

    def _drag(self, event: Any) -> None:
        if self.grip is None:
            return
        if max(abs(event.x - self.grip[0]), abs(event.y - self.grip[1])) >= DRAG_FROM:
            self.dragged = True
        if self.dragged:
            self._move(event.x_root - self.grip[0], event.y_root - self.grip[1])

    def _release(self, event: Any) -> None:
        self.grip = None
        if not self.dragged:
            self._quiet()
            self.toggle()
            return
        self._come_inside()
        x, y = self.box()[:2]
        self.keep(x=x, y=y)

    def _move(self, x: int, y: int) -> None:
        """What he is saying goes along."""
        self.window.geometry(f"+{x}+{y}")
        self.window.update_idletasks()
        self.bubble.follow()

    def _come_inside(self) -> None:
        here = self.box()[:2]
        wanted = inside(*here, self.size, self.desk.area(self.window))
        if wanted != here:
            self._move(*wanted)

    def keep(self, **changed: Any) -> None:
        self.kept.update(changed)
        try:
            write_json(self.place_file, self.kept)
        except OSError:
            pass  # then it starts as usual next time

    def toggle(self) -> None:
        """The chat beside the icon: open it, or fold it away when it is there."""
        self.unread = False
        chat = self.desk.chat_window()
        if chat and not self.desk.folded(chat):
            self.desk.fold(chat)
        elif chat:
            self.desk.bring(chat)
        elif not self.waiting:
            self._open_small()

    def _open_small(self) -> None:
        browser = self.desk.app_browser()
        if not browser:
            self.open_full()
            return
        scale = self.desk.scale
        place = beside(self.box(), (int(CHAT_SIZE[0] * scale), int(CHAT_SIZE[1] * scale)),
                       self.desk.area(self.window))
        try:
            # its own folder: a browser that stays open must not hold the folder of Cepuk
            subprocess.Popen(chat_command(browser, self.given["url"], place, scale),
                             cwd=str(Path.home()), stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            self.open_full()
            return
        self.waiting = True
        self._catch(place, time.monotonic() + 20)

    def _catch(self, place: Box, until: float) -> None:
        """The new window appears after a moment; then it goes beside the icon and stays on top."""
        chat = self.desk.chat_window()
        if chat:
            self.desk.bring(chat, place)
        if chat or time.monotonic() > until:
            self.waiting = False
        else:
            self.window.after(150, self._catch, place, until)

    def open_full(self) -> None:
        webbrowser.open(self.given["url"])

    def _menu(self, event: Any) -> None:
        self._quiet()
        menu = self.tk.Menu(self.window, tearoff=0, font=("Segoe UI", 10))
        menu.add_command(label=self.words("small"), command=self.toggle)
        menu.add_command(label=self.words("full"), command=self.open_full)
        menu.add_separator()
        menu.add_command(label=self.words("hide"), command=self.remove)
        self.desk.ask_with(self.window, menu, event.x_root, event.y_root)

    def remove(self) -> None:
        """Gone until the person switches it on again in the settings."""
        self._quiet()
        try:
            write_json(Path(self.given["state_file"]), {"on": False})
        finally:
            self.window.destroy()

    # --- the bubble

    def _enter(self, _: Any) -> None:
        self._leave(_)
        self.hover = self.window.after(HOVER_MS, self.speak)

    def _leave(self, _: Any) -> None:
        if self.hover is not None:
            self.window.after_cancel(self.hover)
            self.hover = None

    def _quiet(self) -> None:
        self._leave(None)
        self.bubble.close()

    def speak(self, write: bool = False) -> None:
        """The bubble at once; the last words follow as soon as the server has told them."""
        self.hover = None
        self.unread = False
        self.bubble.open(write)
        threading.Thread(target=self._look, daemon=True).start()

    def _look(self) -> None:
        self.answers.put(("said", self.talk.last_said()))
        self.answers.put(("how", self.talk.how_he_is()))

    def _watch(self) -> None:
        while True:
            if self.talk.wrote_by_himself():
                self.answers.put(("wrote", None))
            self.answers.put(("how", self.talk.how_he_is()))
            time.sleep(LOOK_EVERY)

    def _listen(self) -> None:
        """Only this thread may touch the window; the others leave their finds in the queue."""
        while not self.answers.empty():
            about, what = self.answers.get()
            if about == "wrote":
                self.unread = True
            elif about == "keys":
                self.speak(write=True)
            elif about == "how":
                self.bubble.show_how(what)
            else:
                self.bubble.show_last(what)
        self.bubble.tick(self.window.winfo_pointerxy())
        self.window.after(100, self._listen)

    def _step_aside(self) -> None:
        covered = self.desk.covered(self.window)
        if covered != self.hidden:
            self.hidden = covered
            self._quiet()
            if covered:
                self.window.withdraw()
            else:
                self.window.deiconify()
                self.window.attributes("-topmost", True)
                self._dress()
        if self.grip is None and not self.hidden:
            self._come_inside()  # a screen was unplugged or became smaller
        self.window.after(1500, self._step_aside)


def end_with(stream: Any, quiet: Any = None) -> None:
    """The server holds the other end; it closes even when the server is ended by force."""
    try:
        while stream.readline():
            pass
    except (OSError, ValueError):
        pass
    try:
        if quiet is not None:
            quiet()
    finally:
        os._exit(0)


def main() -> int:
    given = json.loads(sys.stdin.readline())
    icon = Icon(WindowsDesk() if os.name == "nt" else Desk(), given)
    threading.Thread(target=end_with, args=(sys.stdin, icon.bubble.voice.quiet), daemon=True).start()
    icon.window.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
