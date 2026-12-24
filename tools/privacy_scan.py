"""Finds personal data in a text: home paths, e-mail addresses, local IP addresses and keys.

Used as a function by the cards of Mesh and as a command over any file. A key counts only when its
value really looks like a secret.

As a command:  python tools/privacy_scan.py FILE [...]
Exit code 0 when everything is clean, otherwise the findings are printed and the code is 1.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

HOME_PATH = re.compile(r"(?<![\w/])/home/[A-Za-z0-9_.-]+/")
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
LAN_IP = re.compile(r"\b(?:192\.168|10\.0|172\.(?:1[6-9]|2[0-9]|3[01]))\.\d")
TOKEN = re.compile(r"(?:api[_-]?key|token|secret)\s*[:=]\s*[\"']([^\"']{12,})[\"']", re.I)

_RULES = {"home-path": HOME_PATH, "email": EMAIL, "lan-ip": LAN_IP, "token": TOKEN}


def _looks_like_secret(value: str) -> bool:
    """A literal counts as a key only when it looks like a secret."""
    if value.startswith(("sk-", "ghp_", "xox")):
        return True
    return (len(value) >= 24 and re.search(r"[a-z]", value)
            and re.search(r"[A-Z]", value) and re.search(r"\d", value))


BLOCKLIST_FILENAME = "private_blocklist.yaml"
MESH_DIR_NAME = "mesh"


def _blocklist_counts(text: str, blocklist: dict | None) -> dict[str, int]:
    """How often the closed list of personal words occurs in the text, whatever the case.

    Returns {category: count} and NEVER the closed word itself, which would otherwise leave the home
    together with the report about it.
    """
    if not blocklist:
        return {}
    low = str(text or "").lower()
    counts: dict[str, int] = {}
    for category, values in blocklist.items():
        if not isinstance(values, (list, tuple)):
            continue
        hits = sum(1 for term in values if str(term or "").strip().lower() in low)
        if hits:
            counts[str(category)] = hits
    return counts


def load_blocklist(project: str) -> dict:
    """The closed list of a home: ``projects/<p>/mesh/private_blocklist.yaml``.

    Its sections are names/addresses/cities/emails/home_paths. A missing file (a new home has none) or
    a broken one gives an empty list, and the rules for paths, addresses and keys still work.
    core_context and yaml are imported only here, because as a plain command
    ``python tools/privacy_scan.py`` runs without the root of the program in sys.path.
    """
    import core_context

    try:
        import yaml
    except ImportError:
        return {}
    path = core_context.project_dir(project) / MESH_DIR_NAME / BLOCKLIST_FILENAME
    if not path.is_file():
        return {}
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, yaml.YAMLError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {
        str(key): (list(value) if isinstance(value, (list, tuple))
                   else ([value] if value else []))
        for key, value in data.items()
    }


def find_categories(text: str, blocklist: dict | None = None) -> list[dict]:
    """The findings of a card as [{"category": ..., "count": ...}], without the word itself.

    So the card can say "there is a name in the text" and not repeat it. The rules are those of
    scan_text, so this and the command cannot drift apart.
    """
    counts: dict[str, int] = {}
    _, raw = scan_text(text)
    for item in raw:
        category = str(item).split(":", 1)[0].strip()
        if category:
            counts[category] = counts.get(category, 0) + 1
    for category, hits in _blocklist_counts(text, blocklist).items():
        counts[category] = counts.get(category, 0) + hits
    return [{"category": c, "count": n} for c, n in sorted(counts.items())]


def scan_text(text: str, blocklist: dict | None = None) -> tuple[bool, list[str]]:
    """(True, []) when there is no personal data, otherwise (False, [findings]).

    A finding is a short line "rule: fragment" that tells a person what got into the text. An empty
    text and `$HOME/...` are clean.

    With a closed list (``load_blocklist``) there are also findings "closed list: section": the hit is
    visible, the personal word is not.
    """
    findings: list[str] = []
    for rule, rx in _RULES.items():
        for m in rx.finditer(str(text or "")):
            value = m.group(1) if (rx.groups and m.groups() and m.group(1)) else m.group(0)
            if rule == "token" and not _looks_like_secret(value):
                continue
            findings.append(f"{rule}: {m.group(0)[:60]}")
    for category, hits in _blocklist_counts(text, blocklist).items():
        findings.append(f"closed list: {category} ({hits})")
    return (not findings, findings)


def main(argv: list[str]) -> int:
    """The command over a list of files: read each one, print one verdict."""
    paths = argv[1:]
    if not paths:
        print("usage: python tools/privacy_scan.py FILE [...]")
        return 2
    findings: list[str] = []
    for raw in paths:
        try:
            text = Path(raw).read_text(encoding="utf-8", errors="ignore")
        except OSError as exc:
            findings.append(f"unreadable file ({raw}): {exc}")
            continue
        clean, found = scan_text(text)
        if not clean:
            findings.extend(f"{raw}: {item}" for item in found)
    if findings:
        for line in findings:
            print(line)
        return 1
    print(f"clean: {len(paths)} file(s) checked")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
