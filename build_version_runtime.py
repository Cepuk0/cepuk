#!/usr/bin/env python3
"""The build label the server advertises: WHEN the last deploy happened, not when we booted.

Every production deploy is a commit whose message starts with "Deploy from lab", so the
history of the working repository is a truthful deploy log. `deploy_commits()` reads it
(newest first, `hash`/`when`/`label`/`subject`), `version_line()` turns the newest entry
into what a person reads — "04.12 22:11 · d0f0965" — and `build_version()` answers exactly
that for the whole system, or the honest "unknown" when git is unavailable, the
directory is not a repository or no deploy was ever made. A restart without a new deploy
changes nothing, so the update banner only reacts to a real update. `changelog()` groups
the laboratory commits between two deploys into the human "What's new" list.

A released build has no such history: its version is the word in the file `VERSION`, and
that word is the answer everywhere. What came with a release is told by `update_runtime`.

The value is read by `GET /version` (which tells the browser what is deployed), embedded
into every served page as `<meta name="cepuk-version">` and as the `?v=` suffix on the
brand static files (so a new version is not stuck in the phone cache); `web/brand/update.js`
polls `/version` and compares it with the page's own meta. `settings_version_block()` puts the
same answer, plus the "What's new" list, at the bottom of the settings gear of the chat page.
Nothing here writes anything or asks a model.
"""
from __future__ import annotations

import html
import re
import subprocess
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Dict

from core_context import APP_ROOT

# A deploy commit is recognised by the start of its message, never by the date in the text:
# the moment of a deploy is the commit DATE, taken from git itself.
DEPLOY_PREFIX = "Deploy from lab"
UNKNOWN_VERSION = "unknown"
# The words the block itself reads, per page language: `version` is the label in front of the last
# deploy's moment, `whats_new` the summary of the disclosure and `unknown` the honest answer when
# git cannot name a version. The entries under `whats_new` (deploy dates, mission names) are never
# translated — a mission written in Russian stays Russian in a German block. An unknown code is ru.
VERSION_WORDS: Dict[str, Dict[str, str]] = {
    "ru": {"version": "Версия:", "whats_new": "Что нового", "unknown": "Версия неизвестна"},
    "de": {"version": "Version:", "whats_new": "Was gibt es Neues", "unknown": "Version unbekannt"},
    "en": {"version": "Version:", "whats_new": "What's new", "unknown": "Version unknown"},
}

_FIELD_SEP = "\x1f"
_RECORD_SEP = "\x1e"
_LOG_FORMAT = f"%h{_FIELD_SEP}%cI{_FIELD_SEP}%B{_RECORD_SEP}"
_PAGE = 200
# Leading service noise of a laboratory commit message: the mission id (m1120_2129) or the tail of
# it the lab writes when the message is trimmed (_3), the chunk marker and the spaces, "-"
# and ":" around them. Stripped as a whole prefix.
_PREFIX_RE = re.compile(r"^[ \t:\-]*(?:(?:m\d+_\d+|_\d+|T\d+)[ \t:\-]*)+")
# What the owner reads the interface in is Russian, so a commit line with no Russian word is the
# machine's own note about its code (fix deploy_commits version_line helpers), never a name.
_HUMAN_WORDS_RE = re.compile(r"[\u0400-\u04FF]")
# Git's own messages about joining and rewriting history, and the latin tag the lab and the mentor
# put in front of their notes ("mentor: add lesson …", "chore: …") — none of them is a mission.
_GIT_MACHINE_RE = re.compile(r"^(?:merge|rebase|squash|amend|fixup|revert)\b", re.IGNORECASE)
_SERVICE_TAG_RE = re.compile(r"^[a-z][a-z0-9_-]*:")


def _git_log_page(repo, skip: int) -> list[tuple[str, datetime, str]] | None:
    """Commits of `repo`, newest first, `skip` newest ones left out; [] when none.

    Returns None only when git itself could not run. A failed git (not a repository, no
    commits yet) is honestly no history: []. Records with an unparseable date are skipped —
    without a real moment there is no truthful label to build from them.
    """
    try:
        proc = subprocess.run(
            ["git", "log", f"--pretty=format:{_LOG_FORMAT}",
             f"--max-count={_PAGE}", f"--skip={skip}"],
            cwd=str(repo), capture_output=True, text=True, timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return []
    records = []
    for raw in (proc.stdout or "").split(_RECORD_SEP):
        parts = raw.split(_FIELD_SEP, 2)
        if len(parts) != 3:
            continue
        try:
            when = datetime.fromisoformat(parts[1].strip())
        except ValueError:
            continue
        records.append((parts[0].strip(), when, parts[2].strip()))
    return records


def _head(repo) -> str:
    """The commit `repo` stands on; "" when `repo` is not itself a git checkout.

    An install lies wherever the person put it, perhaps inside a repository of their own:
    that history is not ours, so the checkout must begin in `repo`.
    """
    if not (Path(repo) / ".git").exists():
        return ""
    try:
        proc = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(repo),
                              capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return ""
    return proc.stdout.strip() if proc.returncode == 0 else ""


@lru_cache(maxsize=8)
def _deploys_at(repo: str, head: str, limit: int) -> tuple:
    """The newest deploys of the history that ends at `head`. A commit never changes, so its
    history is read once and not on every served page."""
    found = []
    for sha, when, message in _walk_history(repo):
        if not _is_deploy(message):
            continue
        found.append({"hash": sha, "when": when,
                      "label": when.strftime("%d.%m %H:%M"), "subject": message})
        if len(found) >= limit:
            break
    return tuple(found)


def _walk_history(repo):
    """Yield every commit of `repo` as (hash, when, message), newest first."""
    skip = 0
    while True:
        page = _git_log_page(repo, skip)
        if page is None:
            return
        for record in page:
            yield record
        if len(page) < _PAGE:
            return
        skip += _PAGE


def _is_deploy(message: str) -> bool:
    return message.splitlines()[0].strip().startswith(DEPLOY_PREFIX) if message else False


def _mission_name(message: str) -> str:
    """The human mission name: the first line without its leading service prefix."""
    line = message.splitlines()[0] if message else ""
    return _PREFIX_RE.sub("", line, count=1).strip()


def _is_service_commit(name: str) -> bool:
    """True when a commit names no mission: git joining or rewriting history on its own, a note
    tagged with a latin service word, or a line with no human words of the interface language.

    `name` is the first line already freed of its mission id and chunk marker. The owner reads the
    interface in Russian, so an English line — an English note about the lab's own helpers, the
    words of an acceptance repair — is the machine talking to itself and stays out of «Что нового».
    """
    if not name:
        return True
    return bool(_GIT_MACHINE_RE.match(name) or _SERVICE_TAG_RE.match(name)
                or not _HUMAN_WORDS_RE.search(name))


def _once_per_deploy(names: list[str]) -> list[str]:
    """One line per mission under a deploy: the same mission repaired twice is one line the owner
    reads; the first (oldest) wording of the name is the one kept."""
    kept: list[str] = []
    seen: set[str] = set()
    for name in names:
        key = " ".join(name.split()).casefold()
        if key not in seen:
            seen.add(key)
            kept.append(name)
    return kept


def deploy_commits(repo=None, limit: int = 10) -> list[dict]:
    """Deploys of `repo` (the app checkout by default), newest first, at most `limit`.

    Each entry: `hash` (short, as `git rev-parse --short`), `when` (datetime from the commit
    date), `label` (that moment as `%d.%m %H:%M`) and `subject` (the full message). No git,
    no repository or no commits -> []; this never raises.
    """
    if limit <= 0:
        return []
    repo = APP_ROOT if repo is None else repo
    head = _head(repo)
    return [dict(d) for d in _deploys_at(str(repo), head, limit)] if head else []


def version_line(repo=None) -> str | None:
    """What a person reads as the version: "04.12 22:11 · <short hash>" of the last deploy.

    None when there is no deploy commit, no git or no repository — no invented value.
    """
    deploys = deploy_commits(repo, limit=1)
    if not deploys:
        return None
    newest = deploys[0]
    return f"{newest['label']} · {newest['hash']}"


def changelog(repo=None, limit: int = 10) -> list[dict]:
    """The recent deploys for "What's new": newest first, at most `limit`.

    Each entry: `deploy` (the deploy's `%d.%m %H:%M` label), `hash` and `missions` — the
    human names of the laboratory commits between this deploy and the previous one, oldest
    first, one line per mission: the mission id and the chunk marker are cut off, merges,
    repairs and the mentor's notes name no mission, and a mission that was repaired twice is
    still one line. No git or no repository -> []; this never raises.
    """
    if limit <= 0:
        return []
    repo = APP_ROOT if repo is None else repo
    entries: list[dict] = []
    current: dict | None = None
    for sha, when, message in _walk_history(repo):
        if _is_deploy(message):
            if current is not None:
                current["missions"] = _once_per_deploy(current["missions"])
                entries.append(current)
                current = None
            if len(entries) >= limit:
                break
            current = {"deploy": when.strftime("%d.%m %H:%M"), "hash": sha, "missions": []}
        elif current is not None:
            name = _mission_name(message)
            if not _is_service_commit(name):
                current["missions"].insert(0, name)
    if current is not None and len(entries) < limit:
        current["missions"] = _once_per_deploy(current["missions"])
        entries.append(current)
    return entries


def released_version(repo=None) -> str:
    """The version of a released build; "" in a checkout of the source code."""
    try:
        return (Path(repo or APP_ROOT) / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def build_version() -> str:
    """The build label for the whole system: the released version, the last deploy, else honest
    words; never empty.

    The repository is the module constant `APP_ROOT`, read at call time.
    """
    line = released_version(APP_ROOT) or version_line(APP_ROOT)
    return line if line is not None else UNKNOWN_VERSION


def settings_version_block(repo=None, language: str = "ru") -> str:
    """The HTML of the version line and "What's new" for the bottom of the settings gear.

    `language` picks the block's own labels from `VERSION_WORDS` (the page's language, the same
    cookie the cards follow); an unknown code reads them in Russian. A released build shows its
    version and nothing to open. In a checkout, known version: `<version>
    04.12 22:11` — the moment of the last deploy, without a hash, since a person reads the moment
    and not the object name — and under it a `<whats_new>` disclosure holding one line per deploy
    of `changelog()` (newest first, at most ten) with the human mission names that went into it
    below; those entries keep the language they were written in. No git, no repository, no deploy
    yet: `<unknown>` and nothing to open. The block is words and markup only — no script, no link
    out — and it never raises: a settings menu is not worth a broken page, so a history we cannot
    read becomes honest ignorance.
    """
    words = VERSION_WORDS.get(language) or VERSION_WORDS["ru"]
    released = released_version(repo)
    if released:
        return (f'<div class="settings-version"><div class="settings-version-line">'
                f'{words["version"]} {html.escape(released)}</div></div>')
    try:
        deploys = deploy_commits(repo, limit=1)
        entries = changelog(repo, limit=10) if deploys else []
    except Exception:  # noqa: BLE001 - unreadable history is an unknown version, not a traceback
        deploys, entries = [], []
    if not deploys:
        return f'<div class="settings-version"><div>{words["unknown"]}</div></div>'
    parts = [f'<div class="settings-version"><div class="settings-version-line">'
             f'{words["version"]} '
             f'{html.escape(str(deploys[0]["label"]))}</div>',
             f'<details class="settings-changelog"><summary>{words["whats_new"]}</summary>']
    for entry in entries:
        parts.append(f'<div class="settings-changelog-deploy">{html.escape(str(entry.get("deploy", "")))}</div>')
        missions = [str(name) for name in (entry.get("missions") or [])]
        if missions:
            parts.append('<ul class="settings-changelog-missions">'
                         + "".join(f"<li>{html.escape(name)}</li>" for name in missions) + "</ul>")
    parts.append("</details></div>")
    return "".join(parts)
