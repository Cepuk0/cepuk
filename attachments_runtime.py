"""Read attachments the owner sends in chat (files mount: inbox/<date>/<name>): text, pdf, docx, xlsx, images via the vision model, audio via the STT server."""
import base64
import os
import time
from pathlib import Path

import requests

import stt_runtime
import tts_runtime
from infra.tools import _get_root, safe_join

DEFAULT_VISION_URL = "http://127.0.0.1:8080"
DEFAULT_VISION_MODEL = "qwen3.8-flash-next-iq2_xs"
MAX_IMAGE_BYTES = 8 * 1024 * 1024
AUDIO_MARKER = "[Голосовое сообщение, расшифровка]"
VISION_PROMPT = (
    "Transcribe ALL visible text in the image exactly as it appears, keeping the original wording. "
    "Then briefly describe what the picture shows, in the language of the text."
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
    else:
        return 'unsupported'


def _read_text_file(path: Path) -> str:
    """Read text file content."""
    try:
        return path.read_text(encoding='utf-8', errors='replace')
    except Exception:
        return path.read_text(encoding='utf-8', errors='ignore')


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
    """Read XLSX file content."""
    from openpyxl import load_workbook
    wb = load_workbook(filename=path, read_only=True, data_only=True)
    text = []
    
    for sheet_name in wb.sheetnames:
        text.append(f"## {sheet_name}")
        sheet = wb[sheet_name]
        
        for row in sheet.iter_rows(values_only=True):
            row_text = []
            for cell in row:
                cell_str = str(cell) if cell is not None else ''
                row_text.append(cell_str)
            
            if any(row_text):
                text.append('\t'.join(row_text))
    
    wb.close()
    return '\n'.join(text)


_READERS = {"text": "_read_text_file", "pdf": "_read_pdf_file", "docx": "_read_docx_file", "xlsx": "_read_xlsx_file"}


def _vision_mime(path: str) -> str:
    extension = path.lower().split('.')[-1]
    return _VISION_MIME.get(extension, f"image/{extension}")


def _read_image_with_vision(full: Path) -> tuple:
    """Ask the vision model about the picture. Returns (text, error), exactly one of them is empty."""
    url = os.environ.get("AGENT_CORE_VISION_URL", DEFAULT_VISION_URL).rstrip("/")
    model = os.environ.get("AGENT_CORE_VISION_MODEL", DEFAULT_VISION_MODEL)
    data_url = f"data:{_vision_mime(str(full))};base64,{base64.b64encode(full.read_bytes()).decode('ascii')}"
    payload = {
        "model": model,
        "messages": [{
            "role": "user",
            "content": [
                {"type": "text", "text": VISION_PROMPT},
                {"type": "image_url", "image_url": {"url": data_url}},
            ],
        }],
        "max_tokens": 1500,
    }
    try:
        import game_mode_runtime

        game_mode_runtime.refuse_while_playing()
        response = requests.post(f"{url}/v1/chat/completions", json=payload, timeout=120)
        response.raise_for_status()
        data = response.json()
    except Exception as e:  # noqa: BLE001  server down or bad answer: report, do not raise
        return "", f"vision model unavailable at {url}: {e}"
    choices = data.get("choices") or []
    content = (choices[0].get("message") or {}).get("content") if choices else None
    if not content:
        return "", f"vision model unavailable: empty answer from {url}"
    return content, ""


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
    if out["kind"] == "image":
        size = full.stat().st_size
        if size > MAX_IMAGE_BYTES:
            limit_mb = MAX_IMAGE_BYTES // (1024 * 1024)
            out["error"] = f"image too large: {size} bytes, limit is {limit_mb} MB"
            return out
        text, error = _read_image_with_vision(full)
        if error:
            out["error"] = error
            return out
        out.update(ok=True, chars=len(text), text=text[:max_chars], truncated=len(text) > max_chars)
        return out
    try:
        text = globals()[_READERS[out["kind"]]](full)
    except Exception as e:  # noqa: BLE001  broken file: report, do not raise
        out["error"] = f"cannot read {name}: {e}"
        return out
    out.update(ok=True, chars=len(text), text=text[:max_chars], truncated=len(text) > max_chars)
    return out
