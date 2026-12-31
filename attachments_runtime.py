"""Read attachments the owner sends in chat (files mount: inbox/<date>/<name>): text, pdf, docx, xlsx, images via the vision model, audio via the STT server."""
import base64
import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

import requests

import stt_runtime
import tts_runtime
from infra.tool_runtime import ollama_base_url, ollama_num_ctx, resolve_chat_model
from infra.tools import _get_root, safe_join

DEFAULT_VISION_URL = "http://127.0.0.1:8080"
DEFAULT_VISION_MODEL = "qwen3.8-flash-next-iq2_xs"
# Read by the model that answers, so it can tell the person in their own language.
NO_PICTURE_READER = (
    "the model on this computer reads only text and cannot see pictures; nothing is broken, "
    "the person can type what the picture shows or send the text itself"
)
MAX_IMAGE_BYTES = 8 * 1024 * 1024
AUDIO_MARKER = "[Голосовое сообщение, расшифровка]"
VISION_PROMPT = (
    "Transcribe ALL visible text in the image exactly as it appears, keeping the original wording. "
    "Then briefly describe what the picture shows, in the language of the text: "
    "only what can be seen, no guesses about meaning or origin."
)
_VISION_MIME = {
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "webp": "image/webp",
    "gif": "image/gif",
}

# Code and settings are text: the agent must be able to read its own .py files.
# What is really binary is decided by the bytes (see is_probably_binary), not here.
_TEXT_EXTS = {
    "txt", "md", "csv", "json", "log",
    "py", "pyi", "ipynb", "js", "ts", "tsx", "jsx", "mjs", "cjs",
    "sh", "bash", "zsh", "bat", "ps1",
    "yaml", "yml", "toml", "ini", "cfg", "conf", "env", "properties",
    "html", "htm", "css", "scss", "xml", "sql", "graphql",
    "go", "rs", "java", "kt", "c", "h", "cpp", "hpp", "cc", "cs", "rb", "php", "pl", "lua", "r",
    "swift", "dart", "scala", "groovy", "vue", "svelte",
    "jsonl", "ndjson", "diff", "patch", "svg", "service", "timer", "socket",
}


def is_probably_binary(head: bytes) -> bool:
    """Real binary-ness from the bytes: a zero byte in the head is binary; text is not."""
    return b"\x00" in (head or b"")


# Known binary containers and file types: never text, even when their bytes
# happen to contain no zero bytes (a zip header followed by ASCII has none).
_BINARY_EXTS = {
    "zip", "jar", "war", "tar", "gz", "tgz", "bz2", "xz", "lz", "zst", "7z", "rar",
    "deb", "rpm", "apk", "iso", "img", "dmg", "msi", "exe", "dll", "so", "dylib",
    "class", "pyc", "pyo", "o", "a", "elf", "bin",
    "ttf", "otf", "woff", "woff2", "eot",
    "doc", "xls", "ppt",
    "mp4", "m4v", "mkv", "avi", "mov", "wmv", "flv", "mpg", "mpeg",
}

# Magic signatures of real binary formats: binary whatever the extension says.
_BINARY_SIGNATURES = (
    b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08",  # zip containers (.docx/.xlsx are handled before)
    b"%PDF", b"\x89PNG", b"GIF8", b"\xff\xd8",  # PDF, PNG, GIF, JPEG
    b"\x7fELF", b"\xd0\xcf\x11\xe0",  # ELF, OLE (.doc/.xls/.ppt)
)


def looks_binary(path: str, head: bytes) -> bool:
    """A known binary extension or a magic signature is binary even without zero
    bytes; only for a truly unknown format does the content (zero bytes) decide."""
    extension = path.lower().split('.')[-1]
    if extension in _BINARY_EXTS:
        return True
    if (head or b"").startswith(_BINARY_SIGNATURES):
        return True
    return is_probably_binary(head)


def _get_file_type(path: str) -> str:
    """Determine file type from extension."""
    extension = path.lower().split('.')[-1]
    
    if extension in _TEXT_EXTS:
        return 'text'
    elif extension == 'pdf':
        return 'pdf'
    elif extension == 'docx':
        return 'docx'
    elif extension == 'xlsx':
        return 'xlsx'
    elif extension in ('ogg', 'oga', 'opus', 'mp3', 'wav', 'm4a', 'webm', 'flac'):
        return 'audio'
    elif extension in ('png', 'jpg', 'jpeg', 'webp', 'gif', 'bmp', 'tiff'):
        return 'image'
    elif extension in ('mp4', 'mov', 'mkv', 'avi', 'm4v', '3gp'):
        return 'video'
    else:
        return 'unsupported'


def _read_text_file(path: Path) -> str:
    """Read text file content."""
    import plain_text_runtime

    return plain_text_runtime.decoded(path.read_bytes())[0].replace("\r\n", "\n")


def _read_pdf_file(path: Path) -> str:
    """Read PDF file content using PyPDF2."""
    from pypdf import PdfReader  # loaded with the first such file, not with the first answer
    reader = PdfReader(str(path))
    text = []
    for page in reader.pages:
        page_text = page.extract_text()
        if page_text:
            text.append(page_text)
    return '\n'.join(text)


def _read_docx_file(path: Path) -> str:
    """Read DOCX file content."""
    from docx import Document
    doc = Document(path)
    text = []
    
    # Read paragraphs
    for para in doc.paragraphs:
        if para.text.strip():
            text.append(para.text)
    
    # Read tables
    for table in doc.tables:
        for row in table.rows:
            row_text = []
            for cell in row.cells:
                if cell.text.strip():
                    row_text.append(cell.text)
            if row_text:
                text.append(' | '.join(row_text))
    
    return '\n'.join(text)


def _read_xlsx_file(path: Path) -> str:
    """Read XLSX file content: its formulas and its cells."""
    from table_runtime import read_table

    return read_table(path)


_READERS = {"text": "_read_text_file", "pdf": "_read_pdf_file", "docx": "_read_docx_file", "xlsx": "_read_xlsx_file"}


def _vision_mime(path: str) -> str:
    extension = path.lower().split('.')[-1]
    return _VISION_MIME.get(extension, f"image/{extension}")


def _picture_reader() -> tuple:
    """Who reads pictures in this home, as (address, model, whether it speaks the Ollama API).

    The server the owner named comes first, then the model that also talks, when it can see,
    then a Strata server on this computer that says it reads pictures. ("", "", False): nobody.
    """
    named = os.environ.get("AGENT_CORE_VISION_URL", "").strip().rstrip("/")
    model = os.environ.get("AGENT_CORE_VISION_MODEL", DEFAULT_VISION_MODEL)
    if named:
        return named, model, False
    url, talking = ollama_base_url().rstrip("/"), resolve_chat_model()
    try:
        shown = requests.post(f"{url}/api/show", json={"model": talking}, timeout=10).json()
        if "vision" in (shown.get("capabilities") or []):
            return url, talking, True
    except Exception:  # noqa: BLE001  a server without this question: it does not see
        pass
    try:
        health = requests.get(f"{DEFAULT_VISION_URL}/health", timeout=3).json()
        if health.get("service") == "strata" and health.get("images"):
            return DEFAULT_VISION_URL, model, False
    except Exception:  # noqa: BLE001  nothing listens there
        pass
    return "", "", False


def _read_image_with_vision(full: Path, prompt: str = VISION_PROMPT) -> tuple:
    """Ask the vision model about the picture. Returns (text, error), exactly one of them is empty."""
    url, model, ollama = _picture_reader()
    if not url:
        return "", NO_PICTURE_READER
    picture = base64.b64encode(full.read_bytes()).decode("ascii")
    if ollama:
        path = "/api/chat"
        payload = {
            "model": model,
            "messages": [{"role": "user", "content": prompt, "images": [picture]}],
            "stream": False,
            "think": False,
            "options": {"num_ctx": ollama_num_ctx(), "num_predict": 1500, "temperature": 0},
        }
    else:
        path = "/v1/chat/completions"
        payload = {
            "model": model,
            "messages": [{
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": f"data:{_vision_mime(str(full))};base64,{picture}"}},
                ],
            }],
            "max_tokens": 1500,
            "temperature": 0,
        }
    try:
        import game_mode_runtime

        game_mode_runtime.refuse_while_playing()
        # a computer without a graphics card needs minutes for one picture
        response = requests.post(f"{url}{path}", json=payload, timeout=600 if ollama else 120)
        response.raise_for_status()
        data = response.json()
    except Exception as e:  # noqa: BLE001  server down or bad answer: report, do not raise
        return "", f"vision model unavailable at {url}: {e}"
    choices = [data] if ollama else data.get("choices") or []
    content = (choices[0].get("message") or {}).get("content") if choices else None
    if not content:
        return "", f"vision model unavailable: empty answer from {url}"
    return content, ""


NO_FFMPEG = "to look into a video the free program ffmpeg is needed on the computer where Cepuk lives, and it is not installed there"
VIDEO_PROMPT = ("Six pictures from one video, in the order of time: the upper row from left to right, then the lower row. Say for each one, numbered 1 to 6, in one or two sentences what can be seen, "
                "and quote only words that are large enough to be read for certain. Then one sentence: what the video is about. Never copy lists, tables or rows of numbers, and no guesses.")
VIDEO_PICTURES, VIDEO_SOUND_SECONDS = 6, 180


def _read_video(full: Path) -> tuple:
    """Six pictures out of the film side by side for the model that sees, and what is said in its first minutes. (text, error)."""
    ffmpeg, ffprobe = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        return "", NO_FFMPEG
    try:
        told = json.loads(subprocess.run([ffprobe, "-v", "error", "-show_entries", "format=duration:stream=codec_type", "-of", "json", str(full)],
                                         capture_output=True, timeout=30, check=True).stdout)
        length, sound = float(told["format"]["duration"]), any(one.get("codec_type") == "audio" for one in told.get("streams") or [])
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        return "", "this video cannot be opened"
    said = [f"A video of {int(length // 60)}:{int(length % 60):02d} minutes. You do not see it as a film: below is what {VIDEO_PICTURES} pictures from it show, and what is said in it. Small writing in them may be read wrong. Say so when it matters."]
    with tempfile.TemporaryDirectory() as room:
        moments = [length * (number + 0.5) / VIDEO_PICTURES for number in range(VIDEO_PICTURES)]
        sheet = Path(room) / "sheet.jpg"
        try:
            for number, at in enumerate(moments):
                subprocess.run([ffmpeg, "-v", "error", "-y", "-ss", f"{at:.2f}", "-i", str(full), "-frames:v", "1", "-vf", "scale=640:640:force_original_aspect_ratio=decrease,pad=640:640:(ow-iw)/2:(oh-ih)/2",
                                str(Path(room) / f"{number}.jpg")], capture_output=True, timeout=60, check=True)
            subprocess.run([ffmpeg, "-v", "error", "-y", "-i", str(Path(room) / "%d.jpg"), "-vf", "tile=3x2", "-frames:v", "1", "-q:v", "4", str(sheet)], capture_output=True, timeout=60, check=True)
            seen, error = _read_image_with_vision(sheet, VIDEO_PROMPT)
        except (OSError, subprocess.SubprocessError):
            seen, error = "", "its pictures cannot be taken out"
        said.append(f"The pictures, at {', '.join(f'{int(at // 60)}:{int(at % 60):02d}' for at in moments)}, from left to right and from top to bottom:\n{seen}" if seen else f"The pictures could not be read: {error}")
        if sound:
            clip = Path(room) / "sound.wav"
            try:
                subprocess.run([ffmpeg, "-v", "error", "-y", "-i", str(full), "-t", str(VIDEO_SOUND_SECONDS), "-vn", "-ac", "1", "-ar", "16000", str(clip)], capture_output=True, timeout=120, check=True)
                heard = stt_runtime.transcribe(str(clip))
            except (OSError, subprocess.SubprocessError):
                heard = {"ok": False}
            said.append(f"What is said{' in the first three minutes' if length > VIDEO_SOUND_SECONDS else ''}: {heard['text']}" if heard.get("ok") and heard.get("text") else "No words were understood in its sound.")
    return "\n\n".join(said), "" if seen or len(said) > 2 and said[-1].startswith("What") else error


# What pictures showed, so that the next question about one does not wait for the model again.
_SEEN_PICTURES: dict = {}
_SEEN_PICTURES_LIMIT = 32


def _picture_key(full: Path) -> tuple:
    stat = full.stat()
    return str(full), stat.st_mtime_ns, stat.st_size


def picture_seen(project: str, path: str) -> str:
    """What was read from this picture since the program started, "" when it was not looked at."""
    try:
        return _SEEN_PICTURES.get(_picture_key(Path(safe_join(_get_root(project, "files"), path))), "")
    except Exception:  # noqa: BLE001  the file is gone or lies outside the files folder
        return ""


def text_of(full: Path) -> str | None:
    """A document of any place as text; None for what holds none, such as a picture."""
    kind = _get_file_type(full.name)
    if kind in ("image", "audio", "video"):
        return None
    if kind == "unsupported":
        with open(full, "rb") as file:
            if looks_binary(full.name, file.read(8192)):
                return None
        return _read_text_file(full)
    return globals()[_READERS[kind]](full)


def read_attachment(project: str, path: str, max_chars: int = 20000, language: str | None = None,
                    duration: float | None = None, expecting_answer: bool = False) -> dict:
    name = Path(path).name
    out = {"ok": False, "kind": _get_file_type(path), "name": name, "text": "", "chars": 0, "truncated": False, "error": None,
           "transcript": "", "language": None}
    out["path"] = path
    try:
        full = Path(safe_join(_get_root(project, "files"), path))
    except Exception as e:  # noqa: BLE001  path outside the files folder
        out["error"] = f"bad path: {e}"
        return out
    if out["kind"] == "unsupported":
        out["error"] = f"unsupported file type: {name}"
        return out
    if not full.is_file():
        out["error"] = f"file not found: {path}"
        return out
    if out["kind"] == "audio":
        import speed_journal_runtime as _sj

        # The speed journal must see how much of this answer the recognition ate; the
        # try/finally counts it even when the STT server fails mid-call.
        stt_started = time.perf_counter()
        try:
            transcript = stt_runtime.transcribe(str(full), language, duration, expecting_answer)
        finally:
            _sj.stt_call_done(time.perf_counter() - stt_started)
        if not transcript["ok"]:
            out["error"] = transcript["error"]
            return out
        text = f"{AUDIO_MARKER}\n{transcript['text']}"
        out.update(ok=True, chars=len(text), text=text[:max_chars], truncated=len(text) > max_chars,
                   transcript=transcript["text"][:max_chars],
                   language=transcript.get("language") or tts_runtime.guess_language(transcript["text"]))
        return out
    if out["kind"] in ("image", "video"):
        known = _SEEN_PICTURES.get(_picture_key(full), "") if out["kind"] == "video" else ""  # looking into it takes long
        size = full.stat().st_size
        if out["kind"] == "image" and size > MAX_IMAGE_BYTES:
            limit_mb = MAX_IMAGE_BYTES // (1024 * 1024)
            out["error"] = f"image too large: {size} bytes, limit is {limit_mb} MB"
            return out
        text, error = (known, "") if known else (_read_video if out["kind"] == "video" else _read_image_with_vision)(full)
        if error:
            out["error"] = error
            return out
        while len(_SEEN_PICTURES) >= _SEEN_PICTURES_LIMIT:
            _SEEN_PICTURES.pop(next(iter(_SEEN_PICTURES)), None)
        _SEEN_PICTURES[_picture_key(full)] = text
        out.update(ok=True, chars=len(text), text=text[:max_chars], truncated=len(text) > max_chars)
        return out
    try:
        text = globals()[_READERS[out["kind"]]](full)
    except Exception as e:  # noqa: BLE001  broken file: report, do not raise
        out["error"] = f"cannot read {name}: {e}"
        return out
    out.update(ok=True, chars=len(text), text=text[:max_chars], truncated=len(text) > max_chars)
    return out
