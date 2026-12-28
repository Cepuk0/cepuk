#!/usr/bin/env python3
"""The speech bubble of the small icon: one line to write to Cepuk, his answer, and his voice.

Part of the program ``floating_icon_window_runtime.py`` and, like it, made only of what Python
brings along. The bubble is slightly see-through. The line grows with the words and scrolls when
it is full. The voice is the one Windows has: it needs no internet and tells which word it is
saying, so the words still to come can stay pale.
"""
from __future__ import annotations

import json
import queue
import re
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image, ImageDraw

Box = Tuple[int, int, int, int]  # left, top, right, bottom

TEXTS: Dict[str, Dict[str, str]] = {
    "write": {"ru": "Написать сообщение …", "de": "Nachricht schreiben …", "en": "Write a message …"},
    "thinks": {"ru": "Думаю …", "de": "Ich denke nach …", "en": "Thinking …"},
    "stop": {"ru": "Стоп", "de": "Stopp", "en": "Stop"},
    "stops": {"ru": "Останавливаю …", "de": "Ich halte an …", "en": "Stopping …"},
    "yes": {"ru": "Да", "de": "Ja", "en": "Yes"},
    "no": {"ru": "Нет", "de": "Nein", "en": "No"},
    "failed": {"ru": "Не получилось ответить, попробуйте ещё раз.",
               "de": "Ich konnte nicht antworten, versucht es bitte noch einmal.",
               "en": "I could not answer, please try again."},
    "mend": {"ru": "Починить", "de": "Beheben", "en": "Fix it"},
    "stuck": {"ru": "Cepuk уже минуту не отвечает. Если это не пройдёт, перезагрузите компьютер.",
              "de": "Cepuk antwortet seit einer Minute nicht. Hört das nicht auf, startet den "
                    "Computer neu.",
              "en": "Cepuk has not answered for a minute. If that goes on, restart the computer."},
    "model": {"ru": "Программа, в которой работает модель (Ollama), не отвечает. Без неё я не могу "
                    "думать.",
              "de": "Das Programm, in dem das Modell läuft (Ollama), antwortet nicht. Ohne das kann "
                    "ich nicht denken.",
              "en": "The program the model runs in (Ollama) does not answer. Without it I cannot "
                    "think."},
    "room": {"ru": "На диске почти нет места. Скоро я не смогу ничего запомнить.",
             "de": "Auf der Festplatte ist fast kein Platz mehr. Bald kann ich mir nichts mehr merken.",
             "en": "The disk is almost full. Soon I will not be able to remember anything."},
    "looks": {"ru": "Если спросите об этом окне, я посмотрю в него:",
              "de": "Fragt ihr nach diesem Fenster, schaue ich hinein:",
              "en": "If you ask about this window, I look into it:"},
    "no_window": {"ru": "Щёлкните окно, о котором хотите спросить.",
                  "de": "Klickt das Fenster an, um das es geht.",
                  "en": "Click the window you want to ask about."},
    "no_voice": {"ru": "Для этого языка в Windows нет голоса.",
                 "de": "Für diese Sprache hat Windows keine Stimme.",
                 "en": "Windows has no voice for this language."},
}

BACK, LINE, FIELD = "#0f171b", "#2b4a55", "#1a262c"
SAID, PALE, HINT, ACCENT = "#f1f5f6", "#73858d", "#7f929a", "#38b6d1"
ALARM = "#ff8a80"
SEE_THROUGH = 0.9
NARROW, WIDE = 28, 44  # letters in a line
WRITE_LINES, READ_LINES = 6, 12
TAIL, ROUND, PAD = 12, 14, 12
LEAVE_AFTER = 0.8
LOST_AFTER = 20  # questions in a row without a word from the server
STUCK_AFTER = 3  # looks in a row, 20 seconds apart, without a word from the server


# ------------------------------------------------------------------ what needs no screen

def plain(said: str) -> str:
    """An answer without the marks a chat page would turn into bold letters and links."""
    text = re.sub(r"\[([^\]]+)\]\([^)\s]+\)", r"\1", str(said or ""))
    text = re.sub(r"^\s*(?:#{1,6}\s+|```\w*\s*$)", "", text, flags=re.MULTILINE)
    text = re.sub(r"^(\s*)[*-]\s+", r"\1• ", text, flags=re.MULTILINE)
    return re.sub(r"\*\*|__|`", "", text).strip()


def letters_until(text: str, position: int) -> int:
    """Windows counts in halves of 32 bits, Tk in letters; they differ after an emoji."""
    return len(text.encode("utf-16-le")[:2 * position].decode("utf-16-le", "ignore"))


def width_for(text: str) -> int:
    longest = max((len(line) for line in text.split("\n")), default=0)
    return max(NARROW, min(longest + 2, WIDE))


def short(title: str) -> str:
    return f"«{title if len(title) <= 60 else title[:59].rstrip() + '…'}»"


def reading_time(text: str) -> float:
    """How long an answer stays when nobody touches it."""
    return 12 + len(text) * 0.07


_WORDS = {"de": {"der", "die", "das", "und", "ist", "nicht", "ich", "zu", "ein", "eine", "es"},
          "en": {"the", "and", "is", "to", "of", "you", "it", "a", "not", "i", "in"}}


def language_of(text: str, usual: str) -> str:
    """The voice for this text: Cyrillic is Russian here, else whose small words are more."""
    letters = [c for c in text.lower() if c.isalpha()]
    if sum("а" <= c <= "я" or c == "ё" for c in letters) * 2 > len(letters):
        return "ru"
    words = re.findall(r"[^\W\d_]+", text.lower())
    count = {language: sum(w in small for w in words) for language, small in _WORDS.items()}
    if count["de"] == count["en"]:
        return usual if usual in _WORDS else "en"
    return max(count, key=lambda language: count[language])


def bubble_picture(width: int, height: int, tail_at: int, tail_right: bool, tail: int, curve: int,
                   words: Box) -> Any:
    """A rounded box whose tail points to the icon, drawn four times as large, so that its edge is
    smooth. The place of the words is left out: they have a window of their own there."""
    left, right = (0, width - tail) if tail_right else (tail, width)
    side, tip, out = (right, width, -1) if tail_right else (left, 0, 1)

    def shape(thinner: float) -> Any:
        mask = Image.new("L", (width * 4, height * 4), 0)
        draw = ImageDraw.Draw(mask)
        draw.rounded_rectangle([4 * (left + thinner), 4 * thinner, 4 * (right - thinner) - 1,
                                4 * (height - thinner) - 1], 4 * (curve - thinner), fill=255)
        inner_side, inner_tip = side + out * thinner, tip + out * thinner * 2 ** 0.5
        half = abs(inner_side - inner_tip)
        draw.polygon([(4 * inner_side, 4 * (tail_at - half)), (4 * inner_tip, 4 * tail_at),
                      (4 * inner_side, 4 * (tail_at + half))], fill=255)
        return mask.reduce(4)

    whole = shape(0)
    picture = Image.new("RGB", (width, height), LINE)
    picture.paste(BACK, mask=shape(1))
    whole = whole.point([round(value * SEE_THROUGH) for value in range(256)])
    whole.paste(0, words)
    picture.putalpha(whole)
    return picture


def bubble_place(icon: Box, width: int, height: int, area: Box,
                 left: Optional[bool]) -> Tuple[int, int, bool]:
    """Beside the icon and never beyond the edge of the screen; also whether it is left of the icon.
    It keeps its side while there is room, so that it does not jump to and fro on the way."""
    room_left, room_right = icon[0] - area[0], area[2] - icon[2]
    if left is None or (room_left if left else room_right) < width:
        left = room_left >= room_right
    x = icon[0] - width if left else icon[2]
    y = (icon[1] + icon[3] - height) // 2
    return (max(area[0], min(x, area[2] - width)), max(area[1], min(y, area[3] - height)), left)


class Talk:
    """What the icon asks the server of this home."""

    def __init__(self, url: str, user: str, language: str = "en"):
        self.url, self.user, self.language, self.seen = url, user, language, -1
        self.missed = 0
        self.job, self.can_stop = "", False  # the question he is working on

    def _messages(self, path: str, after: int) -> List[Dict[str, Any]]:
        asked = urllib.parse.urlencode({"user": self.user, "after": after})
        try:
            with urllib.request.urlopen(f"{self.url}{path}?{asked}", timeout=5) as answer:
                return json.load(answer)["messages"]
        except (OSError, ValueError, KeyError):
            return []

    def last_said(self) -> str:
        said = [m for m in self._messages("/chat/resume", 0) if m.get("role") == "assistant"]
        return plain(said[-1]["text"]) if said else ""

    def wrote_by_himself(self) -> bool:
        """Whether something came since the last look; the first look only learns where we are."""
        first = self.seen < 0
        fresh = [int(m["id"]) for m in self._messages("/chat/unasked", max(self.seen, 0))]
        self.seen = max([self.seen, 0, *fresh])
        return bool(fresh) and not first

    def how_he_is(self) -> Dict[str, Any]:
        """Whether a question waits, and what is wrong; a single miss is not trouble yet."""
        try:
            how = self._json("/icon/mood?" + urllib.parse.urlencode({"user": self.user}))
            self.missed = 0
        except (OSError, ValueError):
            self.missed += 1
            how = {"trouble": "stuck"} if self.missed >= STUCK_AFTER else {}
        return how

    def mend(self) -> None:
        try:
            self._json("/icon/mend", {})
        except (OSError, ValueError):
            pass  # the drop stays red then

    def _json(self, path: str, body: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        asked = urllib.request.Request(
            self.url + path, data=None if body is None else json.dumps(body).encode(),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(asked, timeout=20) as answer:
            return json.load(answer)

    def ask(self, message: str, window: int, tell: Any) -> None:
        """The same way as the chat page: a job, its steps, its answer. ``tell(kind, what)``.
        ``window`` is the one Cepuk may look into for this answer, 0 while the eye is shut."""
        try:
            job = self._json("/v1/chat_jobs", {
                "project": "agent_core", "user_id": self.user, "session_id": "chat",
                "message": message, "ui_language": self.language,
                "window": window})["job_id"]
        except (OSError, ValueError, KeyError):
            tell("failed", "")
            return
        self.job, self.can_stop, after, missed = job, False, 0, 0
        while missed < LOST_AFTER:
            time.sleep(0.7)
            try:
                state = self._json(f"/v1/chat_jobs/{job}?after={after}")
            except urllib.error.HTTPError:
                break  # the server was started anew and does not know this question any more
            except (OSError, ValueError):
                missed += 1
                continue
            missed = 0
            for step in state.get("steps") or []:
                after = max(after, int(step["i"]))
                tell("step", str(step.get("text") or ""))
            if bool(state.get("can_stop")) != self.can_stop:
                self.can_stop = not self.can_stop
                tell("can_stop", self.can_stop)
            if state.get("status") == "done":
                tell("answer", state.get("result") or {})
                return
            if state.get("status") == "error":
                tell("failed", str(state.get("error") or ""))
                return
        tell("failed", "")

    def stop(self) -> None:
        try:
            self._json(f"/v1/chat_jobs/{self.job}/stop", {})
        except (OSError, ValueError):
            self.can_stop = False  # the button comes back with the next look at the job


# ------------------------------------------------------------------ the voice

SPEAKER = r"""
$ErrorActionPreference='Stop'
[Console]::InputEncoding=New-Object System.Text.UTF8Encoding $false
$given=[Console]::In.ReadToEnd() | ConvertFrom-Json
Add-Type -AssemblyName System.Speech
$voice=New-Object System.Speech.Synthesis.SpeechSynthesizer
$fit=$voice.GetInstalledVoices() | Where-Object { $_.Enabled -and $_.VoiceInfo.Culture.TwoLetterISOLanguageName -eq $given.language } | Select-Object -First 1
if (-not $fit) { 'none'; exit }
$voice.SelectVoice($fit.VoiceInfo.Name)
Register-ObjectEvent $voice SpeakStarted -SourceIdentifier begin
Register-ObjectEvent $voice SpeakProgress -SourceIdentifier word
Register-ObjectEvent $voice SpeakCompleted -SourceIdentifier end
$null=$voice.SpeakAsync($given.text)
while ($true) {
  $e=Wait-Event; Remove-Event -EventIdentifier $e.EventIdentifier
  if ($e.SourceIdentifier -eq 'end') { 'end'; exit }
  if ($e.SourceIdentifier -eq 'begin') { [Console]::WriteLine('begin'); continue }
  $a=$e.SourceEventArgs
  [Console]::WriteLine('word ' + ($a.CharacterPosition + $a.CharacterCount) + ' ' + [int]$a.AudioPosition.TotalMilliseconds)
}
"""


class Voice:
    """Reads one text aloud in a program of its own, which is simply ended to be quiet."""

    def __init__(self, tell: Any):
        self.tell, self.program = tell, None  # type: Any, Optional["subprocess.Popen[bytes]"]

    def say(self, text: str, language: str) -> None:
        self.quiet()
        try:
            self.program = subprocess.Popen(
                ["powershell", "-NoProfile", "-NonInteractive", "-Command", SPEAKER],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            self.program.stdin.write(json.dumps({"text": text, "language": language}).encode("ascii"))
            self.program.stdin.close()
        except OSError:
            self.tell(None, "silent", 0)
            return
        threading.Thread(target=self._follow, args=(self.program, text), daemon=True).start()

    def _follow(self, program: Any, text: str) -> None:
        """A word is told when it sounds; Windows sometimes announces one earlier than that."""
        begun, ended = time.monotonic(), "silent"
        for line in program.stdout:
            kind, *numbers = line.decode("ascii", "ignore").split() or [""]
            if kind == "begin":
                begun = time.monotonic()
            elif kind == "word" and len(numbers) == 2:
                time.sleep(max(0.0, min(begun + int(numbers[1]) / 1000 - time.monotonic(), 20)))
                self.tell(program, "word", letters_until(text, int(numbers[0])))
            elif kind in ("none", "end"):
                ended = kind
        self.tell(program, ended, 0)

    def quiet(self) -> None:
        program, self.program = self.program, None
        if program is not None and program.poll() is None:
            program.kill()


# ------------------------------------------------------------------ the bubble

class Bubble:
    """``icon`` gives the place, the desk, the kept settings and the talk with the server."""

    def __init__(self, icon: Any):
        self.icon, self.tk, self.unit = icon, icon.tk, icon.desk.scale
        self.found: "queue.Queue[Any]" = queue.Queue()
        self.voice = Voice(lambda *what: self.found.put(("voice", what)))
        self.window: Any = None  # the words; around them, in a window of its own, the frame
        self.frame: Any = None
        self.said, self.draft = "", ""
        self.approval = self.waiting = self.reading = self.can_stop = False
        self.trouble, self.can_help = "", False
        self.touched = self.stays_until = 0.0
        self.left: Optional[bool] = None  # of the icon
        self.shape: Any = None
        self.place: Box = (0, 0, 0, 0)
        self.before = 0  # the window the person worked in
        self.seen, self.title = 0, ""  # the last one Cepuk could look into, and what it is called

    def words(self, key: str) -> str:
        return TEXTS[key].get(self.icon.talk.language, TEXTS[key]["en"])

    def dots(self, number: float) -> int:
        return int(number * self.unit)

    # --- building

    def open(self, write: bool = False) -> None:
        if self.window is None:
            self._build()
            self._fill()
        self.touched = time.monotonic()
        if write:
            self.window.focus_force()
            self.line.focus_set()

    def _build(self) -> None:
        tk = self.tk
        self.left = self.shape = None
        self.before = self.icon.desk.front()
        self.frame = tk.Toplevel(self.icon.window, bg=BACK)
        self.frame.withdraw()
        self.frame.title("Cepuk frame")
        self.frame.overrideredirect(True)
        self.frame.attributes("-topmost", True)
        self.back = tk.Canvas(self.frame, bg=BACK, highlightthickness=0, bd=0)
        self.back.pack(fill="both", expand=True)
        self.window = tk.Toplevel(self.icon.window, bg=BACK)
        self.window.withdraw()
        self.window.title("Cepuk bubble")
        self.window.overrideredirect(True)
        self.window.attributes("-topmost", True, "-alpha", SEE_THROUGH)
        self.inner = tk.Frame(self.window, bg=BACK)
        self.inner.place(x=0, y=0)
        self.inner.columnconfigure(0, weight=1)
        self.text = self._field(BACK, READ_LINES)
        self.text.tag_configure("pale", foreground=PALE)
        self.state = tk.Label(self.inner, text=self.words("thinks") if self.waiting else "",
                              bg=BACK, fg=HINT, anchor="w", justify="left",
                              wraplength=self.dots(280), font=("Segoe UI", 9))
        self.alarm = tk.Label(self.inner, bg=BACK, fg=ALARM, anchor="w", justify="left",
                              wraplength=self.dots(280), font=("Segoe UI", 9))
        self.repair = tk.Frame(self.inner, bg=BACK)
        self._button(self.repair, self.words("mend"), self._mend).pack(side="left")
        self.halt = tk.Frame(self.inner, bg=BACK)
        self._button(self.halt, self.words("stop"), self._stop).pack(side="left")
        self.choice = tk.Frame(self.inner, bg=BACK)
        for key in ("yes", "no"):
            self._button(self.choice, self.words(key), lambda k=key: self.send(self.words(k))
                         ).pack(side="left", padx=(0, self.dots(8)))
        self.below = tk.Frame(self.inner, bg=FIELD)
        self.below.columnconfigure(0, weight=1)
        self.line = self._field(FIELD, WRITE_LINES, self.below)
        self.line.configure(insertbackground=SAID, padx=self.dots(8), pady=self.dots(6))
        self.line.insert("1.0", self.draft)
        self.line.grid(row=0, column=0, sticky="ew")
        self.hint = tk.Label(self.line, text=self.words("write"), bg=FIELD, fg=HINT, cursor="xterm",
                             font=("Segoe UI", 10), bd=0, padx=0, pady=0)
        self.hint.bind("<Button-1>", lambda _: self.open(write=True))
        self.sound = self._button(self.below, "", self.switch_voice)
        self.sound.grid(row=0, column=2, sticky="s")
        self.eye = self._button(self.below, "👁", self.switch_eye)
        if self.icon.desk.can_look:
            self.eye.grid(row=0, column=1, sticky="s")
        self._button(self.below, "➤", self.send).grid(row=0, column=3, sticky="s")
        self.looks = tk.Label(self.inner, bg=BACK, fg=HINT, anchor="w", justify="left",
                              wraplength=self.dots(280), font=("Segoe UI", 8))
        self.line.bind("<Return>", self._enter)
        self.line.bind("<KeyRelease>", lambda _: self.fit())
        self.line.bind("<<Paste>>", lambda _: self.window.after_idle(self.fit))
        self.window.bind("<Escape>", lambda _: self.close())

    def _field(self, colour: str, lines: int, parent: Any = None) -> Any:
        field = self.tk.Text(parent or self.inner, wrap="word", bg=colour, fg=SAID, bd=0, height=1,
                             width=NARROW, highlightthickness=0, font=("Segoe UI", 10),
                             selectbackground=LINE, undo=True, cursor="xterm")
        field.most = lines
        return field

    def _button(self, parent: Any, text: str, does: Any) -> Any:
        button = self.tk.Label(parent, text=text, bg=FIELD, fg=ACCENT, cursor="hand2",
                               font=("Segoe UI Symbol", 10), padx=self.dots(9), pady=self.dots(5))
        button.bind("<ButtonRelease-1>", lambda _: does())
        return button

    def _fill(self) -> None:
        """The answer, the state and the buttons as they are now."""
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.insert("1.0", self.said, "pale" if self.reading else "")
        self.text.configure(state="disabled")
        gap = (0, self.dots(8))
        self.alarm.configure(text=self.words(self.trouble) if self.trouble else "")
        for row, (part, there) in enumerate(((self.alarm, self.trouble),
                                             (self.repair, self.can_help),
                                             (self.text, self.said and not self.waiting),
                                             (self.state, self.state.cget("text")),
                                             (self.halt, self.can_stop and self.waiting),
                                             (self.choice, self.approval and not self.waiting),
                                             (self.looks, self._may_look()),
                                             (self.below, True))):
            if there:
                part.grid(row=row, column=0, sticky="ew", pady=gap if part is not self.below else 0)
            else:
                part.grid_forget()
        self.sound.configure(text="🔊" if self.icon.kept.get("aloud") else "🔈",
                             fg=ACCENT if self.icon.kept.get("aloud") else HINT)
        self.eye.configure(fg=ACCENT if self._may_look() else HINT)
        self._name_window()
        self.fit()

    def _name_window(self) -> None:
        self.looks.configure(text=f"{self.words('looks')} {short(self.title)}" if self.title
                             else self.words("no_window"))

    def fit(self) -> None:
        """As large as the words need, up to a limit; from there on the words scroll."""
        if self.window is None:
            return
        written = self.line.get("1.0", "end-1c")
        if written:
            self.hint.place_forget()
        else:
            self.hint.place(x=0, y=0)
        letters = max(width_for(written), width_for(self.said) if not self.waiting else NARROW)
        self.text.configure(width=letters)
        self.line.configure(width=max(letters - 8, 12))
        # measured where it really stands: the first time the window is only as large as a dot
        self.window.update_idletasks()
        for field in (self.text, self.line):
            lines = field.count("1.0", "end", "displaylines") or (1,)
            lines = lines[0] if isinstance(lines, tuple) else lines
            field.configure(height=max(1, min(int(lines), field.most)))
        self.line.see("insert")
        self.window.update_idletasks()
        self._place()

    def _place(self) -> None:
        tail, pad, curve = self.dots(TAIL), self.dots(PAD), self.dots(ROUND)
        across, down = self.inner.winfo_reqwidth(), self.inner.winfo_reqheight()
        width, height, icon = across + 2 * pad + tail, down + 2 * pad, self.icon.box()
        x, y, self.left = bubble_place(icon, width, height,
                                       self.icon.desk.area(self.icon.window), self.left)
        self.place = (x, y, x + width, y + height)
        at = max(curve + tail, min((icon[1] + icon[3]) // 2 - y, height - curve - tail))
        begin = pad + (0 if self.left else tail)
        self.window.geometry(f"{across}x{down}+{x + begin}+{y + pad}")
        self.frame.geometry(f"{width}x{height}+{x}+{y}")
        shape = (width, height, at, self.left, tail, curve,
                 (begin, pad, begin + across, pad + down))
        if self.shape is None:
            self.frame.deiconify()
            self.frame.update_idletasks()
            self.icon.desk.dress(self.frame)
        if shape != self.shape:
            self.shape = shape
            self.icon.desk.show(self.back, bubble_picture(*shape))
        self.window.deiconify()

    def follow(self) -> None:
        """The icon is somewhere else now."""
        if self.window is not None:
            self._place()

    def close(self) -> None:
        """Gone from the screen; an answer still on its way brings the bubble back, and words not
        sent yet are there again next time."""
        self.voice.quiet()
        self.reading = False
        self.stays_until = 0.0
        if self.window is not None:
            self.draft = self.line.get("1.0", "end-1c")
            if self.before and self.icon.desk.in_front(self.window):
                self.icon.desk.to_front(self.before)
            self.window.destroy()
            self.frame.destroy()
            self.window = self.frame = None

    # --- writing and answering

    def _enter(self, event: Any) -> Optional[str]:
        if event.state & 1:  # with the shift key: a new line
            return None
        self.send()
        return "break"

    def send(self, message: str = "") -> None:
        written = self.line.get("1.0", "end-1c").strip()
        if self.waiting or not (message or written):
            return
        self.voice.quiet()
        if not message:  # a button leaves alone what stands in the line
            message = written
            self.line.delete("1.0", "end")
        self.waiting, self.approval, self.reading, self.can_stop = True, False, False, False
        self.state.configure(text=self.words("thinks"))
        self._fill()
        window = self.seen if self._may_look() and self.title else 0
        threading.Thread(target=self.icon.talk.ask, daemon=True,
                         args=(message, window, lambda *what: self.found.put(what))).start()

    def _may_look(self) -> bool:
        return self.icon.desk.can_look and self.icon.kept.get("look") is True

    def switch_eye(self) -> None:
        self.icon.keep(look=not self._may_look())
        self._fill()

    def _notice(self) -> None:
        """Which window a question would be about; what stands in it stays unread."""
        desk = self.icon.desk
        if desk.title(self.before):
            self.seen = self.before
        title = desk.title(self.seen)
        if title != self.title:
            self.title = title
            self._name_window()
            if self._may_look():
                self.fit()

    def switch_voice(self) -> None:
        on = not self.icon.kept.get("aloud")
        self.icon.keep(aloud=on)
        self.voice.quiet()
        self.reading = False
        if on and self.said and not self.waiting:
            self._read_aloud()
        self._fill()

    def _read_aloud(self) -> None:
        self.reading = True
        self.voice.say(self.said, language_of(self.said, self.icon.talk.language))

    def show_last(self, said: str) -> None:
        """What stands last in the chat; it may have gone on there since."""
        if said and said != self.said and not self.waiting and not self.reading:
            self.said = said
            self._refresh()

    def show_how(self, how: Dict[str, Any]) -> None:
        """A question may have come from the chat page, been answered there, or be too old now."""
        new = (bool(how.get("question")), how.get("trouble") or "", bool(how.get("can_help")))
        if not self.waiting and new != (self.approval, self.trouble, self.can_help):
            self.approval, self.trouble, self.can_help = new
            self._refresh()

    def _refresh(self) -> None:
        if self.window is not None:
            self._fill()

    def _mend(self) -> None:
        self.can_help = False
        self._fill()
        threading.Thread(target=self.icon.talk.mend, daemon=True).start()

    def _stop(self) -> None:
        self.can_stop = False
        self.state.configure(text=self.words("stops"))
        self._fill()
        threading.Thread(target=self.icon.talk.stop, daemon=True).start()

    def _answered(self, kind: str, what: Any) -> None:
        self.waiting = False
        self.said = (plain(what.get("reply") or "") if kind == "answer" else what
                     ) or self.words("failed")
        self.approval = kind == "answer" and bool(what.get("needs_approval"))
        if self.icon.hidden and self.window is None:
            self.icon.unread = True  # a film fills the screen: the answer waits, the drop tells it
            return
        if self.icon.kept.get("aloud"):
            self._read_aloud()
        self.open()
        self.state.configure(text="")
        self._fill()
        self.stays_until = time.monotonic() + reading_time(self.said)

    def _voiced(self, program: Any, kind: str, until: int) -> None:
        if program is not self.voice.program or self.window is None:
            return  # it was told to be quiet, or reads something else by now
        if kind == "word":
            self.text.tag_remove("pale", "1.0", f"1.0+{until}c")
            self.text.see(f"1.0+{until}c")
            return
        self.reading = False
        self.text.tag_remove("pale", "1.0", "end")
        self.stays_until = max(self.stays_until, time.monotonic() + 8)
        if kind == "none":
            self.state.configure(text=self.words("no_voice"))
            self._fill()

    # --- every moment

    def tick(self, pointer: Tuple[int, int]) -> None:
        while not self.found.empty():
            kind, *what = self.found.get()
            if kind == "voice":
                self._voiced(*what[0])
            elif kind == "step":
                if self.window is not None and self.waiting:
                    self.state.configure(text=what[0])
                    self.fit()
            elif kind == "can_stop":
                self.can_stop = what[0]
                self._refresh()
            else:
                self._answered(kind, what[0])
        if self.window is None:
            return
        now = time.monotonic()
        for box in (self.place, self.icon.box()):
            if box[0] <= pointer[0] < box[2] and box[1] <= pointer[1] < box[3]:
                self.touched = now
        # the keyboard is here as long as the person has not clicked anywhere else
        writes = self.icon.desk.in_front(self.window)
        if not writes:
            self.before = self.icon.desk.front()
        self._notice()
        busy = self.waiting or self.reading or writes
        if not busy and now > self.stays_until and now - self.touched > LEAVE_AFTER:
            self.close()
