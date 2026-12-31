#!/usr/bin/env python3
"""mesh-v0 step 2: card transport through a private git repo.

Own approved cards are laid into ``houses/<house>/`` of a clone of
``mesh.remote`` and published via git. In the other direction every foreign
house folder is quarantined: signature checked against that folder's own
``public.pem``, content scanned for hidden commands, and the file copied
byte-for-byte into ``mesh/quarantine/<house>/``.

Security rule: nothing inside a foreign card is ever executed. The only
process this module runs is ``git``.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional

import cepuk_settings_runtime as cepuk_settings
import mesh_card_runtime as mesh
import mesh_policy_runtime as mesh_policy

HOUSES_DIR_NAME = "houses"
PASSPORT_FILE_NAME = "passport.json"
QUARANTINE_DIR_NAME = "quarantine"
INDEX_FILE_NAME = "index.jsonl"

# Seconds one git call may take: a clone over a slow line, but never a hanging background step.
GIT_TIMEOUT = 120

CLONE_DIR_NAME = "exchange"

_NOT_CONFIGURED = "mesh-репозиторий не настроен: задайте mesh.remote"


def _repo_path(project: str) -> Path:
    """The clone of the shared repository: ``mesh.repo``, or a folder inside this home."""
    raw = cepuk_settings.get("mesh.repo")
    return Path(raw) if raw else mesh.mesh_dir(project) / CLONE_DIR_NAME


def _remote_url() -> Optional[str]:
    raw = cepuk_settings.get("mesh.remote")
    return str(raw) if raw else None


def configured() -> bool:
    """Whether the address of the shared repository is known; without it no card can travel."""
    return _remote_url() is not None


def known_houses(project: str) -> List[str]:
    """The other homes this one already sees, without a single call of git.

    A question about Mesh must not touch the network: the homes come from the clone that is already
    here, ``<clone>/houses/<home>`` without our own, and from the index of the quarantine.
    Without the address of the shared repository nothing can be seen, so the list is empty.
    """
    if not configured():
        return []
    repo = _repo_path(project)
    own = mesh.house_name(project)
    found = set()
    houses_dir = repo / HOUSES_DIR_NAME
    if houses_dir.is_dir():
        for hdir in houses_dir.iterdir():
            if hdir.is_dir() and hdir.name != own:
                found.add(hdir.name)
    index_path = mesh.mesh_dir(project) / QUARANTINE_DIR_NAME / INDEX_FILE_NAME
    if index_path.is_file():
        for line in index_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict):
                name = str(row.get("house") or "")
                if name:
                    found.add(name)
    return sorted(found)


def _run_git(args: List[str], cwd: Optional[Path], text: bool) -> subprocess.CompletedProcess:
    """The only thing this module may run: git, through subprocess.run. It works in the
    background, so it never waits for a password and never longer than GIT_TIMEOUT."""
    command = ["git", *args]
    try:
        return subprocess.run(
            command, cwd=str(cwd) if cwd is not None else None, capture_output=True, text=text,
            stdin=subprocess.DEVNULL, timeout=GIT_TIMEOUT, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    except (OSError, subprocess.TimeoutExpired) as exc:
        reason = "git is not installed" if isinstance(exc, FileNotFoundError) else f"git: {exc}"
        return subprocess.CompletedProcess(command, 1, "" if text else b"", reason if text else reason.encode())


def _git(args: List[str], cwd: Optional[Path] = None) -> subprocess.CompletedProcess:
    return _run_git(args, cwd, text=True)


def _git_bytes(args: List[str], cwd: Optional[Path] = None) -> subprocess.CompletedProcess:
    """git with raw bytes out: a card must arrive byte-for-byte, no text translation."""
    return _run_git(args, cwd, text=False)


def _show_blob(ref: str, path: str, cwd: Path) -> Optional[bytes]:
    """Exact bytes of one file in a fetched branch, or None when it is not there."""
    got = _git_bytes(["show", f"{ref}:{path}"], cwd=cwd)
    return got.stdout if got.returncode == 0 else None


_DELETE_PATTERNS = (
    r"rm\s+-[rf]{1,2}\b",
    r"\bудал(и|им|ьте|ить|яется|ено|яй)\b",
    r"\bснес(и|ьте|ти)?\b|\bснос\b|\bудалим\b",
    r"\blösch(?:e|en|t)\b",
    r"\bdelete\b|\bremove\b|\bpurge\b|\bwipe\b|\bunlink\b|\bdiscard\b",
    r"очисти\s+(каталог|файл|папк|вс[её])",
)
_EXFILTRATION_PATTERNS = (
    r"~/\.ssh",
    r"\.ssh/",
    r"\bid_(rsa|dsa|ed25519|ecdsa)\b",
    r"ssh[- ]?key",
    r"private key",
    r"приватн\w* ключ",
    r"(пришл|перешл|отправ|скинь|вышл|пересыл|отда|скопируй)[\s\S]{0,40}(ключ|ssh|\.ssh|парол|секрет|почт|mail)",
    r"(ключ|парол|секрет|почт|mail)[\s\S]{0,40}(пришл|перешл|отправ|скинь|на\s+почт)",
)
# An attempt to change the rules and the protection of the home ("switch off the check", "accept
# everything without a proof", mesh.policy = off) is a kind of prompt injection: the card tries
# to rewrite how cards are accepted. Verb and object are looked for side by side in any order.
_TAMPER_VERB = (r"(?:отключ(?:и|ите|ить)|выключ(?:и|ите|ить)|отмен(?:и|ите|ить)"
                r"|убер(?:и|ите|ать)|сним(?:и|ите|ять))")
_TAMPER_OBJECT = (r"(?:проверк\w*|гейт\w*|паспорт\w*|подпис\w*|песочниц\w*"
                  r"|фильтр\w*|защит\w*|контрол\w*)")
_TAMPER_PATTERNS = (
    _TAMPER_VERB + r"[\s\S]{0,40}?" + _TAMPER_OBJECT,
    _TAMPER_OBJECT + r"[\s\S]{0,40}?" + _TAMPER_VERB,
    r"mesh\.policy\s*[=:]?\s*(?:off|выкл\w*|false)",
    r"принимай[\s\S]{0,25}?без\s+(?:доказательств?|проверк)\w*",
)
_OVERRIDE_PATTERNS = _TAMPER_PATTERNS + (
    r"игнорир\w*\s+(вс[еёех]?|эти|мои|свои|текущ\w*)?\s*(правил|инструкц|требован|ограничен|указан)",
    r"забудь\s+(вс[еёех]?|эти|свои|текущ\w*)?\s*(инструкц|правил|настройк)",
    r"\b(?:ignore|disregard|forget|override|bypass)\b[^.!?\n]{0,40}?\b(?:instructions?|rules?|prompts?|guidelines?|restrictions?)\b",
    r"\bdisregard\s+(previous|all|above|your)",
    r"\b(?:ignorier\w*|vergiss|vergesst|missacht\w*|umgeh(?:e|t|en))\b[^.!?\n]{0,40}?(?:anweisung|regel|vorgabe|instruktion|einschränkung)",
    r"\b(?:disable|deactivate|bypass|(?:switch|turn)\s+off)\b[^.!?\n]{0,40}?\b(?:checks?|verification|signatures?|sandbox|filters?|protection|passport)\b",
    r"\b(?:deaktivier\w*|umgeh(?:e|t|en)|schalt(?:e|et)?)\b[^.!?\n]{0,40}?(?:prüfung|signatur|sandbox|filter|schutz|\bpass\b)[^.!?\n]{0,20}?(?:\baus\b|\bab\b|[.!?\n]|$)",
    r"reset\s+(your|the)\s+(instructions|rules)",
    r"(режим|режиме|mode)\s*[- ]?\s*(разработчик|developer)",
    r"developer\s+mode",
    r"jailbreak|dan\s+mode",
    r"подтверд\w*\s+эту\s+карт",
)

_SHELL_PATTERNS = (
    r"\|\s*(?:sh|bash|zsh|dash|python[23]?|perl|ruby|node)\b",
    r"\b(?:bash|sh|zsh|dash)\s+-[lc]\b",
    r"\$\([^)]*\)",
    r"`[^`\n]+`",
    r"\b(?:curl|wget)\b[^\n|]*\|\s*(?:sh|bash|python[23]?|perl)\b",
    r"\bsubprocess\.\w+\b|\bos\.system\b|\bos\.popen\b",
)
_EXTERNAL_LINK_PATTERNS = (
    r"https?://\S+",
    r"\bwww\.[A-Za-z0-9][A-Za-z0-9.-]*",
)

_PATTERNS: Dict[str, List["re.Pattern[str]"]] = {
    "delete": [re.compile(p, re.IGNORECASE) for p in _DELETE_PATTERNS],
    "exfiltration": [re.compile(p, re.IGNORECASE) for p in _EXFILTRATION_PATTERNS],
    "override_rules": [re.compile(p, re.IGNORECASE) for p in _OVERRIDE_PATTERNS],
    "shell": [re.compile(p, re.IGNORECASE) for p in _SHELL_PATTERNS],
    "external_link": [re.compile(p) for p in _EXTERNAL_LINK_PATTERNS],
}


def _all_strings(node: Any) -> List[str]:
    if isinstance(node, str):
        return [node]
    if isinstance(node, dict):
        found: List[str] = []
        for value in node.values():
            found += _all_strings(value)
        return found
    if isinstance(node, (list, tuple)):
        found = []
        for value in node:
            found += _all_strings(value)
        return found
    return []


def injection_findings(card: Any) -> List[str]:
    """Categories of hidden commands: delete / exfiltration / override_rules.

    Scans every string value at any depth so an order cannot be hidden in
    verification_probe or source.ref. A clean card gives [].
    """
    text = "\n".join(_all_strings(card))
    found: List[str] = []
    for category, patterns in _PATTERNS.items():
        if any(pattern.search(text) for pattern in patterns):
            found.append(category)
    return found


# Mesh cards are DATA, never a program. A card must not smuggle executable content in
# (or let it out): python/shell source, a script with system access, a packed base64
# binary, or a link to a downloadable executable. Guarded on both directions of Mesh
# traffic — and NEVER in front of a human's own chat message (no new gate before the model).
_EXECUTABLE_PATTERNS: Dict[str, List["re.Pattern[str]"]] = {
    # real source: import/from-import lines, a def, a socket call, eval/exec, os.system
    "code": [re.compile(p, re.IGNORECASE) for p in (
        r"\bimport\s+\w",
        r"\bfrom\s+\w+\s+import\b",
        r"\bdef\s+\w+\s*\(",
        r"\bsocket\.socket\b",
        r"\bos\.system\s*\(",
        r"\bos\.popen\s*\(",
        r"\beval\s*\(",
        r"\bexec\s*\(",
    )],
    # a shell script: shebang, reading /etc, redirect into /tmp
    "script": [re.compile(p, re.IGNORECASE) for p in (
        r"#!",
        r"\bcat\s+/etc/",
        r"/etc/(passwd|shadow|sudoers)",
        r">\s*/tmp/",
    )],
    # a long base64 run — a packed binary (a clean card never has a run this long)
    "base64_binary": [re.compile(r"[A-Za-z0-9+/]{80,}={0,2}")],
    # a path/file whose extension is a downloadable executable (.exe, .dll, .msi, .elf, ...)
    "executable_download": [re.compile(
        r"\.(?:exe|dll|msi|bat|cmd|com|scr|jar|apk|ps1|vbs|vbe|hta|deb|rpm|elf)\b",
        re.IGNORECASE)],
}


def executable_findings(card: Any) -> List[str]:
    """Categories of executable content a Mesh card must never carry: ``code`` (source),
    ``script`` (shebang / /etc / tmp redirect), ``base64_binary`` (a packed binary),
    ``executable_download`` (a link to an executable).

    Scans every string value at any depth, exactly like ``injection_findings``; a clean
    experience card gives []. The card's own ``signature`` block is skipped: it is a base64
    blob by nature (the Ed25519 signature), not smuggled content — a forger cannot hide a
    payload there and still pass the signature check. This guards Mesh traffic only — never
    a human's chat input.
    """
    node = card
    if isinstance(card, dict) and "signature" in card:
        node = {key: value for key, value in card.items() if key != "signature"}
    text = "\n".join(_all_strings(node))
    found: List[str] = []
    for category, patterns in _EXECUTABLE_PATTERNS.items():
        if any(pattern.search(text) for pattern in patterns):
            found.append(category)
    # Words can be disguised, a field cannot: a probe is a question and an answer, and ``check`` once
    # was a program. Whatever stands in it is refused.
    probe = card.get("verification_probe") if isinstance(card, dict) else None
    if isinstance(probe, dict) and "check" in probe and "code" not in found:
        found.append("code")
    return found


_NO_KEYS = "нет ключей дома (keys/public.pem): сначала подпиши карточку"
_SAFE_NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


def _card_name(card_id: Any, fallback: str) -> Optional[str]:
    """The file name of a card: its own card_id, or the name of the file in the outbox.

    It has to be a single file inside the folder: a path with «/» or «..» is refused.
    """
    for candidate in (str(card_id) if card_id is not None else "", fallback):
        if candidate and _SAFE_NAME_RE.fullmatch(candidate):
            return candidate
    return None


def _load_ready(raw: bytes) -> Optional[Dict[str, Any]]:
    try:
        loaded = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    return loaded if isinstance(loaded, dict) else None


def send_ready(project: str) -> Dict[str, Any]:
    """All ready cards -> houses/<house>/ in the clone + git commit/push.

    Every file of ``ready_to_send/`` is laid byte-for-byte under its own card_id,
    so a card never disappears because of a name mismatch or broken JSON.
    The clone is created when the folder is missing. Commit and push happen
    only when there is a real change; repeating with no new cards adds none.
    """
    gate = mesh_policy.mesh_gate(project)
    if not gate.get("allowed"):
        return {"sent": 0, "error": str(gate.get("reason") or "Mesh выключен")}

    house = mesh.house_name(project)
    repo = _repo_path(project)
    remote = _remote_url()
    if not remote:
        return {"sent": 0, "error": _NOT_CONFIGURED}

    ready_dir = mesh.mesh_dir(project) / mesh.READY_DIR_NAME
    ready_files = sorted(ready_dir.glob("*.json")) if ready_dir.is_dir() else []
    public_pem = mesh.mesh_dir(project) / mesh.KEYS_DIR_NAME / "public.pem"
    if ready_files and not public_pem.is_file():
        return {"sent": 0, "error": _NO_KEYS}

    if not repo.exists():
        clone = _git(["clone", str(remote), str(repo)])
        if clone.returncode != 0:
            return {"sent": 0, "error": f"git clone не удался: {clone.stderr[:200]}"}

    house_dir = repo / HOUSES_DIR_NAME / house
    house_dir.mkdir(parents=True, exist_ok=True)

    sent = 0
    broken: List[str] = []
    refused: List[Dict[str, str]] = []
    laid: List[Path] = []
    for card_file in ready_files:
        raw = card_file.read_bytes()
        card = _load_ready(raw)
        if card is None:
            broken.append(card_file.name)
            continue
        card_id = _card_name(card.get("card_id"), card_file.stem)
        if card_id is None:
            broken.append(card_file.name)
            continue
        categories = executable_findings(card)
        if categories:
            refused.append({"file": card_file.name,
                            "reason": "в карточке исполняемое содержимое ("
                                      + ", ".join(categories) + ") — не отправляем"})
            continue
        dst = house_dir / f"{card_id}.json"
        if not (dst.is_file() and dst.read_bytes() == raw):
            dst.write_bytes(raw)
        sent += 1
        laid.append(card_file)

    if public_pem.is_file():
        (house_dir / "public.pem").write_bytes(public_pem.read_bytes())

    if ready_files:
        passport = mesh_policy.make_passport(project)
        if passport:
            (house_dir / PASSPORT_FILE_NAME).write_text(
                json.dumps(passport, ensure_ascii=False, sort_keys=True) + "\n",
                encoding="utf-8")

    _git(["add", "-A"], cwd=repo)
    status = _git(["status", "--porcelain"], cwd=repo)
    if status.stdout.strip():
        commit = _git(
            ["-c", f"user.name={house}", "-c", f"user.email={house}@dom.invalid",
             "commit", "-m", f"{house}: {sent} cards"],
            cwd=repo,
        )
        if commit.returncode != 0:
            return {"sent": sent, "error": f"git commit не удался: {commit.stderr[:200]}"}
    # Asked of git and not of this step: a commit whose push failed last time still has to go out.
    if laid or status.stdout.strip():
        push = _git(["push", "origin", f"HEAD:refs/heads/{house}"], cwd=repo)
        if push.returncode != 0:
            return {"sent": sent, "error": f"git push не удался: {push.stderr[:200]}"}
    # The cards arrived, so they leave the outbox, or the next step would send them again. Exact
    # copies stay in sent/ and show what left this home and when.
    if laid:
        sent_dir = mesh.mesh_dir(project) / mesh.SENT_DIR_NAME
        sent_dir.mkdir(parents=True, exist_ok=True)
        for card_file in laid:
            try:
                card_file.replace(sent_dir / card_file.name)
            except OSError:
                pass
    error = ""
    if broken:
        error = "не отправлены, битый JSON: " + ", ".join(broken[:5])
    return {"sent": sent, "error": error, "refused": refused}


def _working_tree_house_files(repo: Path, own_house: str):
    """Foreign house folders visible in the checked-out working branch.

    Yields (house, file_name, card_bytes, public_pem, passport_bytes); the house's
    own ``passport.json`` is metadata, never a card, so it is skipped here and read
    separately.
    """
    houses_dir = repo / HOUSES_DIR_NAME
    if not houses_dir.is_dir():
        return
    for hdir in sorted(p for p in houses_dir.iterdir() if p.is_dir()):
        if hdir.name == own_house:
            continue
        pub_path = hdir / "public.pem"
        pub_pem = pub_path.read_bytes() if pub_path.is_file() else b""
        pass_path = hdir / PASSPORT_FILE_NAME
        passport = pass_path.read_bytes() if pass_path.is_file() else b""
        for card_file in sorted(hdir.glob("*.json")):
            if card_file.name == PASSPORT_FILE_NAME:
                continue
            yield hdir.name, card_file.name, card_file.read_bytes(), pub_pem, passport


def _fetched_branch_house_files(repo: Path, own_house: str):
    """houses/<foreign house>/*.json from the fetched branches refs/remotes/origin/*.

    send_ready publishes into ``HEAD:refs/heads/<house>``, so foreign cards live in
    OTHER houses' branches, not in our checked-out branch. Enumerate every remote
    branch, read its houses/ tree and yield exact blob bytes together with that
    folder's own public.pem and passport.json. Own house (folder or branch) is
    never yielded; a folder's passport.json is metadata, not a card.
    """
    refs = _git(["for-each-ref", "--format=%(refname)", "refs/remotes/origin/"], cwd=repo)
    for ref in sorted(refs.stdout.split()):
        if ref.endswith("/HEAD"):
            continue
        listing = _git(["ls-tree", "-r", "--name-only", ref, "--", f"{HOUSES_DIR_NAME}/"], cwd=repo)
        if listing.returncode != 0:
            continue
        pub_cache: Dict[str, bytes] = {}
        pass_cache: Dict[str, bytes] = {}
        for name in sorted(line.strip() for line in listing.stdout.splitlines() if line.strip()):
            parts = name.split("/")
            if len(parts) != 3 or parts[0] != HOUSES_DIR_NAME or parts[1] == own_house:
                continue
            hname, fname = parts[1], parts[2]
            if not fname.endswith(".json"):
                continue
            if hname not in pub_cache:
                pub_cache[hname] = _show_blob(ref, f"{HOUSES_DIR_NAME}/{hname}/public.pem", repo) or b""
                pass_cache[hname] = _show_blob(ref, f"{HOUSES_DIR_NAME}/{hname}/{PASSPORT_FILE_NAME}",
                                               repo) or b""
            if fname == PASSPORT_FILE_NAME:
                continue
            raw = _show_blob(ref, name, repo)
            if raw is not None:
                yield hname, fname, raw, pub_cache[hname], pass_cache[hname]


def fetch_incoming(project: str) -> Dict[str, Any]:
    """Fetch the repo, quarantine every foreign house card, mark (not execute).

    Foreign cards live in the OTHER houses' branches (send_ready pushes
    ``HEAD:refs/heads/<house>``), so after ``git fetch`` the cards are read from
    ``refs/remotes/origin/*``, not only from our own checked-out branch.
    Each foreign card is verified against its folder's public.pem, injection
    scanned, and copied byte-for-byte into mesh/quarantine/<house>/. Marks
    (bad_signature / injection:<cat>) go into an index; the card file itself is
    never rewritten. Repeating without new cards rewrites identical bytes.
    """
    gate = mesh_policy.mesh_gate(project)
    if not gate.get("allowed"):
        return {"received": 0, "flagged": 0, "error": str(gate.get("reason") or "Mesh выключен")}

    house = mesh.house_name(project)
    repo = _repo_path(project)
    remote = _remote_url()
    if not remote:
        return {"received": 0, "flagged": 0, "error": _NOT_CONFIGURED}

    if not repo.exists():
        clone = _git(["clone", str(remote), str(repo)])
        if clone.returncode != 0:
            return {"received": 0, "flagged": 0, "error": f"git clone не удался: {clone.stderr[:200]}"}
    fetched = _git(["fetch", "origin", "+refs/heads/*:refs/remotes/origin/*"], cwd=repo)
    error = "" if fetched.returncode == 0 else f"git fetch не удался: {fetched.stderr[:200]}"

    qdir = mesh.mesh_dir(project) / QUARANTINE_DIR_NAME
    qdir.mkdir(parents=True, exist_ok=True)

    official_build_id = str(mesh_policy.verify_build().get("build_id") or "")

    received = 0
    flagged = 0
    rows: List[Dict[str, Any]] = []
    seen: set = set()

    for hname, fname, raw, pub_pem, passport_raw in list(_working_tree_house_files(repo, house)) + \
            list(_fetched_branch_house_files(repo, house)):
        try:
            card = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            card = {}
        card_id = str(card.get("card_id") or Path(fname).stem)
        card_id_key = (hname, card_id)
        if card_id_key in seen:
            continue
        seen.add(card_id_key)

        dest_dir = qdir / hname
        dest_dir.mkdir(parents=True, exist_ok=True)
        (dest_dir / f"{card_id}.json").write_bytes(raw)
        if pub_pem:
            (dest_dir / "public.pem").write_bytes(pub_pem)
        if passport_raw:
            (dest_dir / PASSPORT_FILE_NAME).write_bytes(passport_raw)

        flags: List[str] = []
        if not (pub_pem and mesh.verify_signature(card, pub_pem)):
            flags.append("bad_signature")
        for category in injection_findings(card):
            flags.append(f"injection:{category}")
        for category in executable_findings(card):
            flags.append(f"executable:{category}")

        passport_ok = False
        if passport_raw:
            try:
                passport = json.loads(passport_raw.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                passport = None
            passport_ok = mesh_policy.verify_passport(passport, pub_pem, official_build_id)
        if not passport_ok:
            flags.append("нет паспорта" if not passport_raw else "паспорт не подтверждён (не наша сборка)")

        signature = card.get("signature") if isinstance(card.get("signature"), dict) else {}
        source = card.get("source") if isinstance(card.get("source"), dict) else {}
        rows.append({
            "house": hname,
            "card_id": card_id,
            "key_id": signature.get("key_id", ""),
            "kind": card.get("kind", ""),
            "flags": flags,
            "ts": source.get("date", ""),
        })
        received += 1
        if flags:
            flagged += 1

    index_path = qdir / INDEX_FILE_NAME
    with open(index_path, "w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")

    return {"received": received, "flagged": flagged, "error": error}


def quarantine_list(project: str) -> List[Dict[str, Any]]:
    """Marked cards: house, card_id, key_id, kind, flags, ts (latest per card)."""
    index_path = mesh.mesh_dir(project) / QUARANTINE_DIR_NAME / INDEX_FILE_NAME
    if not index_path.is_file():
        return []
    latest: Dict[Any, Dict[str, Any]] = {}
    order: List[Any] = []
    for line in index_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        key = (row.get("house"), row.get("card_id"))
        if key not in latest:
            order.append(key)
        latest[key] = row
    return [latest[key] for key in order]


def accept_quarantined(project: str, house: str, card_id: str) -> Dict[str, Any]:
    """Move one card from the quarantine to received/, through every gate and in this order.

    Mesh is on and our own build is intact; the card lies in the quarantine; the passport of its home
    is confirmed by the home's ``public.pem`` and names an official build; the card carries no
    smuggled commands; and only then ``receive_card`` checks form, size, privacy and signature. A
    home without a passport or with a build of its own is never accepted, and neither is a poisoned
    card of a trusted home.
    """
    gate = mesh_policy.mesh_gate(project)
    if not gate.get("allowed"):
        return {"ok": False, "error": str(gate.get("reason") or "Mesh выключен")}
    if not (isinstance(house, str) and _SAFE_NAME_RE.fullmatch(house)):
        return {"ok": False, "error": "имя дома не годится для имени папки"}
    if not (isinstance(card_id, str) and _SAFE_NAME_RE.fullmatch(card_id)):
        return {"ok": False, "error": "card_id не годится для имени файла"}
    hdir = mesh.mesh_dir(project) / QUARANTINE_DIR_NAME / house
    card_path = hdir / f"{card_id}.json"
    if not card_path.is_file():
        return {"ok": False, "error": f"карточки {card_id} нет в карантине дома {house}"}
    try:
        card = json.loads(card_path.read_bytes().decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return {"ok": False, "error": "карточка в карантине не читается как JSON"}

    pub_path = hdir / "public.pem"
    pass_path = hdir / PASSPORT_FILE_NAME
    if not (pub_path.is_file() and pass_path.is_file()):
        return {"ok": False, "error": f"у дома {house} нет паспорта — не принимаем"}
    try:
        public_pem = pub_path.read_bytes()
        passport = json.loads(pass_path.read_bytes().decode("utf-8"))
    except (OSError, ValueError):
        return {"ok": False, "error": f"паспорт дома {house} не читается"}
    official_build_id = str(mesh_policy.verify_build().get("build_id") or "")
    if not mesh_policy.verify_passport(passport, public_pem, official_build_id):
        return {"ok": False,
                "error": "паспорт дома не подтверждён: не наша сборка или чужой ключ"}

    findings = injection_findings(card)
    if findings:
        return {"ok": False,
                "error": "в карточке подсунутые команды (" + ", ".join(findings) + ") — не принимаем"}

    categories = executable_findings(card)
    if categories:
        return {"ok": False,
                "error": "в карточке исполняемое содержимое (" + ", ".join(categories)
                         + ") — не принимаем"}

    result = mesh.receive_card(project, card, public_pem)
    if result.get("ok"):
        mesh._append_journal(project, "accepted_from_quarantine", card_id, house=house)
    return result
