"""Fetching sources without a model, and the throwaway sandbox it is done in.

It fetches scientific and engineering sources (arXiv, GitHub releases, Hugging Face, RSS). No model
decides anything here: parsers take out the headlines, and the topics come from our own files (the
missions, the journal of the self-check).

The wall: only the hosts in ALLOWED_HOSTS, derived from the sources, are let through; a refused
attempt makes no connection but is written into the network journal. The child process puts Landlock
on itself: it reads only system folders, writes only into the sandbox and sees neither the files of
the home nor its secret environment variables.
"""
from __future__ import annotations

import ctypes
import html as html_mod
import json
import os
import re
import shutil
import struct
import subprocess
import tempfile
import time
import urllib.parse
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List

import core_context

MAX_TEXT_BYTES = 200000
SOURCES_PATH = core_context.APP_ROOT / "research" / "sources.json"
DEFAULT_JOURNAL_PATH = core_context.APP_ROOT / "research" / "network_journal.jsonl"


BUILTIN_SOURCES: List[Dict[str, str]] = [
    {"id": "arxiv_cs_ai", "kind": "arxiv", "host": "export.arxiv.org",
     "url": "http://export.arxiv.org/api/query?search_query=cat:cs.AI&sortBy=submittedDate&sortOrder=descending&max_results=20",
     "topic": "интеллект"},
    {"id": "arxiv_cs_cl", "kind": "arxiv", "host": "export.arxiv.org",
     "url": "http://export.arxiv.org/api/query?search_query=cat:cs.CL&sortBy=submittedDate&sortOrder=descending&max_results=20",
     "topic": "язык"},
    {"id": "arxiv_cs_ma", "kind": "arxiv", "host": "export.arxiv.org",
     "url": "http://export.arxiv.org/api/query?search_query=cat:cs.MA&sortBy=submittedDate&sortOrder=descending&max_results=20",
     "topic": "агенты"},
    {"id": "arxiv_cs_lg", "kind": "arxiv", "host": "export.arxiv.org",
     "url": "http://export.arxiv.org/api/query?search_query=cat:cs.LG&sortBy=submittedDate&sortOrder=descending&max_results=20",
     "topic": "обучение"},
    {"id": "gh_llama_cpp", "kind": "github_release", "host": "api.github.com",
     "url": "https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=5",
     "topic": "инференс"},
    {"id": "gh_ollama", "kind": "github_release", "host": "api.github.com",
     "url": "https://api.github.com/repos/ollama/ollama/releases?per_page=5",
     "topic": "инференс"},
    {"id": "gh_vllm", "kind": "github_release", "host": "api.github.com",
     "url": "https://api.github.com/repos/vllm-project/vllm/releases?per_page=5",
     "topic": "инференс"},
    {"id": "hf_daily_papers", "kind": "hf_papers", "host": "huggingface.co",
     "url": "https://huggingface.co/api/daily_papers?limit=20",
     "topic": "модели"},
    {"id": "anthropic", "kind": "rss", "host": "www.anthropic.com",
     "url": "https://www.anthropic.com/rss.xml", "topic": "новости лабораторий"},
    {"id": "openai", "kind": "rss", "host": "openai.com",
     "url": "https://openai.com/news/rss.xml", "topic": "новости лабораторий"},
    {"id": "deepmind", "kind": "rss", "host": "deepmind.google",
     "url": "https://deepmind.google/blog/rss.xml", "topic": "новости лабораторий"},
    {"id": "meta-ai", "kind": "rss", "host": "ai.meta.com",
     "url": "https://ai.meta.com/blog/rss/", "topic": "новости лабораторий"},
    {"id": "mistral", "kind": "rss", "host": "mistral.ai",
     "url": "https://mistral.ai/rss.xml", "topic": "новости лабораторий"},
]


def research_sources() -> List[Dict[str, str]]:
    """The built-in sources plus those of research/sources.json; a broken file leaves the built-in ones."""
    sources = [dict(s) for s in BUILTIN_SOURCES]
    by_id = {s["id"]: i for i, s in enumerate(sources)}
    try:
        extra = json.loads(Path(SOURCES_PATH).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return sources
    if isinstance(extra, dict):
        extra = extra.get("sources")
    if not isinstance(extra, list):
        return sources
    for entry in extra:
        if not isinstance(entry, dict):
            continue
        if not all(entry.get(k) for k in ("id", "kind", "url", "host", "topic")):
            continue
        src = {k: str(entry[k]) for k in ("id", "kind", "url", "host", "topic")}
        if src["id"] in by_id:
            sources[by_id[src["id"]]] = src
        else:
            sources.append(src)
            by_id[src["id"]] = len(sources) - 1
    return sources


ALLOWED_HOSTS: List[str] = sorted({s["host"] for s in research_sources()})


def allowed_host(url: str, hosts: Iterable[str]) -> bool:
    """Let through only http(s) to a host of the list, itself or a subdomain of it."""
    try:
        parsed = urllib.parse.urlparse(str(url))
    except ValueError:
        return False
    if parsed.scheme not in ("http", "https"):
        return False
    hostname = (parsed.hostname or "").lower().rstrip(".")
    if not hostname:
        return False
    for h in hosts or ():
        needle = str(h).lower().strip().lstrip(".").rstrip(".")
        if not needle:
            continue
        if hostname == needle or hostname.endswith("." + needle):
            return True
    return False


def _topic_words(value: Any, out: List[str]) -> None:
    if isinstance(value, str):
        text = " ".join(value.split())
        if len(text) >= 4:
            out.append(text[:120])
    elif isinstance(value, dict):
        for key in ("name", "focus", "title", "topic", "summary", "current_focus",
                    "now", "next", "later", "blocked"):
            if key in value:
                _topic_words(value[key], out)
        for key, item in value.items():
            if key not in ("name", "focus", "title", "topic", "summary",
                           "current_focus", "now", "next", "later", "blocked"):
                _topic_words(item, out)
    elif isinstance(value, list):
        for item in value:
            _topic_words(item, out)


def topics_from_project(project: str) -> List[str]:
    """Our own topics: the state of the missions and the journal of the self-check. Never raises."""
    topics: List[str] = []
    try:
        import mission_runtime
        status = mission_runtime.mission_status()
        if isinstance(status, dict) and status.get("ok"):
            _topic_words(status.get("missions"), topics)
    except Exception:  # noqa: BLE001
        pass
    try:
        import self_check_runtime
        _topic_words(self_check_runtime.load_history(project), topics)
    except Exception:  # noqa: BLE001
        pass
    unique: List[str] = []
    seen = set()
    for t in topics:
        key = t.lower()
        if key not in seen:
            seen.add(key)
            unique.append(t)
    return unique[:30]


def _fetch_http(url: str) -> str:
    import requests
    resp = requests.get(url, timeout=30,
                        headers={"User-Agent": "cepuk-research-fetch/1.0"})
    resp.raise_for_status()
    return resp.text


def _journal_write(journal_path: str, row: Dict[str, Any]) -> None:
    path = Path(journal_path)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    except OSError:
        pass


def fetch_all(sources: Iterable[Dict[str, str]],
              fetch: Callable[[str], str] = None,
              journal_path: str = None,
              allowed_hosts: List[str] = None) -> Dict[str, Any]:
    """Fetch the allowed sources; anything outside the list is refused without a connection.

    Every attempt, allowed or refused, gets a line in the network journal. Returns
    documents/denied/errors. The text of a document is not cleaned here: that is the work of the
    reader, and the parsers of the headlines need the original.
    """
    fetch = fetch or _fetch_http
    journal_path = str(journal_path or DEFAULT_JOURNAL_PATH)
    hosts = list(ALLOWED_HOSTS if allowed_hosts is None else allowed_hosts)
    documents: List[Dict[str, Any]] = []
    denied: List[Dict[str, Any]] = []
    errors: List[Dict[str, Any]] = []
    for src in sources or []:
        url = str(src.get("url") or "")
        host = str(src.get("host") or "") or str(
            urllib.parse.urlparse(url).hostname or "")
        base = {"ts": time.time(), "url": url, "host": host,
                "source_id": src.get("id"), "topic": src.get("topic"),
                "kind": src.get("kind")}
        if not allowed_host(url, hosts):
            denied.append(dict(base, reason="host not in ALLOWED_HOSTS"))
            _journal_write(journal_path, {"ts": base["ts"], "url": url, "host": host,
                                          "allowed": False, "bytes": 0})
            continue
        try:
            text = fetch(url)
        except Exception as exc:  # noqa: BLE001 - the network is hostile, the round goes on
            status_code = getattr(getattr(exc, "response", None), "status_code", None)
            err = dict(base, error=f"{type(exc).__name__}: {exc}")
            row = {"ts": base["ts"], "url": url, "host": host,
                   "allowed": True, "bytes": 0, "error": type(exc).__name__}
            if status_code is not None:
                err["http_status"] = status_code
                row["http_status"] = status_code
            errors.append(err)
            _journal_write(journal_path, row)
            continue
        text = str(text)
        documents.append(dict(base, text=text))
        _journal_write(journal_path, {"ts": base["ts"], "url": url, "host": host,
                                      "allowed": True,
                                      "bytes": len(text.encode("utf-8"))})
    return {"documents": documents, "denied": denied, "errors": errors}


class SandboxPathError(RuntimeError):
    """The path is no throwaway sandbox, so it must not be deleted."""


SANDBOX_PREFIX = "research-sandbox-"


def make_sandbox() -> str:
    """A throwaway sandbox outside the project and its working folder: in the temporary folder of the
    process (`TMPDIR`/`%TEMP%`) and not in a literal `/tmp`, which Windows does not have."""
    return tempfile.mkdtemp(prefix=SANDBOX_PREFIX)


def _protected_roots() -> List[str]:
    roots = [os.path.abspath(os.getcwd()),
             str(core_context.APP_ROOT), str(core_context.PROJECTS_ROOT)]
    out = []
    for r in roots:
        try:
            out.append(os.path.realpath(r))
        except OSError:
            out.append(os.path.abspath(r))
    return out


def cleanup_sandbox(path: str) -> None:
    """Delete a sandbox; anything else is refused.

    Only a folder with the prefix of `make_sandbox()` inside the temporary folder of the process
    (`tempfile.gettempdir()`: `TMPDIR`, on Windows `%TEMP%`) counts as a sandbox. A literal `/tmp` would
    leave the sandbox on Windows and delete anything at all under /tmp on Linux."""
    ap = os.path.realpath(os.path.abspath(str(path)))
    temp = os.path.realpath(tempfile.gettempdir())
    if not (ap.startswith(temp + os.sep) and
            os.path.basename(ap).startswith(SANDBOX_PREFIX)):
        raise SandboxPathError(
            f"not a sandbox path (sandbox must be a {SANDBOX_PREFIX}* dir "
            f"inside {temp}): {path}")
    for root in _protected_roots():
        if ap == root or ap.startswith(root + os.sep):
            raise SandboxPathError(f"sandbox path inside protected root {root}: {path}")
    if os.path.isdir(ap):
        shutil.rmtree(ap)


_SYS_LANDLOCK_CREATE = 444
_SYS_LANDLOCK_ADD_RULE = 445
_SYS_LANDLOCK_RESTRICT_SELF = 446
_PRCTL_NO_NEW_PRIVS = 38
_RULE_PATH_BENEATH = 1
_FS_ALL = (1 << 14) - 1
_FS_READ_ONLY = (1 << 0) | (1 << 2) | (1 << 3)  # EXECUTE|READ_FILE|READ_DIR
_SANDBOX_READ_PATHS = ("/usr", "/lib", "/lib64", "/bin", "/sbin", "/etc", "/proc", "/dev")
RESOLV_CONF_PATH = "/etc/resolv.conf"
# Never open such a folder as a whole: /run holds the socket of systemd, "/" is the entire tree.
_NEVER_READ_DIRS = ("", "/", "/run")


def resolver_read_paths(resolv_conf: str = RESOLV_CONF_PATH) -> List[str]:
    """The folders that have to be readable for DNS to work inside the sandbox.

    /etc/resolv.conf is often a link to ../run/systemd/resolve/stub-resolv.conf, and Landlock without
    access to the folder of the target breaks getaddrinfo ("Temporary failure in name resolution").
    os.path.realpath follows the whole chain of links, so exactly the folder of the target is allowed
    (and the folder of resolv.conf itself when it is a plain file outside the system roots), but never
    all of /run or "/".
    """
    if not os.path.lexists(str(resolv_conf)):
        return []
    resolved = os.path.realpath(str(resolv_conf))
    out: List[str] = []
    for candidate in (os.path.dirname(resolved),
                      os.path.dirname(os.path.abspath(str(resolv_conf)))):
        directory = os.path.realpath(candidate)
        if directory in _NEVER_READ_DIRS or directory in out:
            continue
        out.append(directory)
    return out


def _sandbox_read_paths() -> List[str]:
    """The system folders plus those needed to read resolv.conf, without /run."""
    out: List[str] = []
    for path in list(_SANDBOX_READ_PATHS) + resolver_read_paths():
        if path not in out:
            out.append(path)
    return out


def _libc():
    lib = ctypes.CDLL("libc.so.6", use_errno=True)
    lib.syscall.restype = ctypes.c_long
    return lib


def landlock_abi() -> int:
    """The version of Landlock in this kernel; 0 when there is none."""
    try:
        rc = _libc().syscall(ctypes.c_long(_SYS_LANDLOCK_CREATE),
                             ctypes.c_void_p(0), ctypes.c_size_t(0), ctypes.c_uint(1))
    except OSError:
        return 0
    return int(rc) if rc >= 0 else 0


def isolation_available() -> bool:
    """Is there anything to confine the child process with: Landlock, or bwrap/unshare."""
    if landlock_abi() >= 1:
        return True
    return any(shutil.which(tool) for tool in ("bwrap", "unshare"))


def _landlock_apply(sandbox: str) -> None:
    """Put Landlock on the calling (child) process: the system read-only, the sandbox read-write,
    everything else forbidden, and no new privileges."""
    lib = _libc()
    handled = ctypes.c_ulonglong(_FS_ALL)
    fd = lib.syscall(ctypes.c_long(_SYS_LANDLOCK_CREATE), ctypes.byref(handled),
                     ctypes.c_size_t(8), ctypes.c_uint(0))
    if fd < 0:
        raise OSError(ctypes.get_errno(), "landlock_create_ruleset")
    open_fds = []
    try:
        rules = [(_FS_ALL, os.open(sandbox, os.O_PATH | os.O_CLOEXEC))]
        for root in _sandbox_read_paths():
            if os.path.exists(root):
                rules.append((_FS_READ_ONLY, os.open(root, os.O_PATH | os.O_CLOEXEC)))
        for mask, rule_fd in rules:
            open_fds.append(rule_fd)
            buf = ctypes.create_string_buffer(struct.pack("<Qi", mask, rule_fd))
            rc = lib.syscall(ctypes.c_long(_SYS_LANDLOCK_ADD_RULE), ctypes.c_int(fd),
                             ctypes.c_uint(_RULE_PATH_BENEATH),
                             ctypes.byref(buf), ctypes.c_uint(0))
            if rc != 0:
                raise OSError(ctypes.get_errno(), "landlock_add_rule")
        if lib.prctl(_PRCTL_NO_NEW_PRIVS, 1, 0, 0, 0) != 0:
            raise OSError("prctl(PR_SET_NO_NEW_PRIVS)")
        rc = lib.syscall(ctypes.c_long(_SYS_LANDLOCK_RESTRICT_SELF),
                         ctypes.c_int(fd), ctypes.c_uint(0))
        if rc != 0:
            raise OSError(ctypes.get_errno(), "landlock_restrict_self")
    finally:
        try:
            os.close(fd)
        except OSError:
            pass
        for rule_fd in open_fds:
            try:
                os.close(rule_fd)
            except OSError:
                pass


def run_restricted(argv: List[str], sandbox: str, timeout: int = 120,
                   extra_env: Dict[str, str] = None) -> Dict[str, Any]:
    """Run a command in the sandbox under Landlock with a minimal environment.

    The environment holds only PATH and HOME (the sandbox itself), never a secret variable of the home.
    When Landlock cannot be applied the return code is 123: an unprotected process is never started in
    silence.
    """
    sandbox = os.path.abspath(str(sandbox))
    env = {"PATH": "/usr/bin:/bin", "HOME": sandbox}
    env.update(extra_env or {})

    def _preexec() -> None:  # noqa: S106 - called in the child before exec
        try:
            _landlock_apply(sandbox)
        except BaseException:  # noqa: BLE001
            os._exit(123)

    try:
        proc = subprocess.run([str(a) for a in argv], cwd=sandbox, env=env,
                              preexec_fn=_preexec, capture_output=True,
                              text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return {"returncode": None, "stdout": "", "stderr": f"timeout {timeout}s"}
    return {"returncode": proc.returncode, "stdout": proc.stdout,
            "stderr": proc.stderr}


_SCRIPT_STYLE_RE = re.compile(r"<(script|style)\b.*?</\1\s*>",
                              re.IGNORECASE | re.DOTALL)
_TAG_RE = re.compile(r"<[^>]*>")
_WS_RE = re.compile(r"\s+")


def clean_text(markup: str) -> str:
    """The text without markup: script and style are dropped whole, then the tags and &nbsp;."""
    text = _SCRIPT_STYLE_RE.sub(" ", str(markup or ""))
    text = _TAG_RE.sub(" ", text)
    text = html_mod.unescape(text).replace("\xa0", " ")
    return _WS_RE.sub(" ", text).strip()


def limit_text(text: str, max_bytes: int = MAX_TEXT_BYTES):
    """At most max_bytes of utf-8, cut at the end of a line, with the flag truncated."""
    raw = str(text).encode("utf-8")
    if len(raw) <= max_bytes:
        return str(text), False
    cut = raw[:max_bytes].decode("utf-8", errors="ignore")
    idx = cut.rfind("\n")
    if idx > 0:
        cut = cut[:idx]
    return cut, True


def _state_path(project: str) -> Path:
    return core_context.project_dir(project) / "research" / "state.json"


def _load_state(project: str) -> Dict[str, Any]:
    try:
        doc = json.loads(_state_path(project).read_text(encoding="utf-8"))
        return doc if isinstance(doc, dict) else {}
    except (OSError, ValueError):
        return {}


def mark_research_run(kind: str, project: str = None, now: float = None) -> Dict[str, Any]:
    """Note in research/state.json of the project that the round of this kind is done."""
    if project is None:
        import foundation_runtime
        project = foundation_runtime._p()
    state = _load_state(project)
    state[f"last_{kind}_ts"] = float(now if now is not None else time.time())
    path = _state_path(project)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    return state
