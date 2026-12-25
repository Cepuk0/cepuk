#!/usr/bin/env python3
"""A card of experience: what a home gives to its friends of its own free will.

Homes exchange CHECKS and not instructions: an instruction grows old, while "this input, this
right behaviour" stays. Cepuk sends NOTHING by itself: it writes down an approach that worked,
shows the whole card to its owner and waits for a yes. A card with that yes lies in
projects/<project>/mesh/ready_to_send/.

  * The format carries a version number, ``SCHEMA_VERSION``.
  * Every home has its own pair of ed25519 keys, and every card is signed.
  * The fingerprint of the content, sha256 of its canonical JSON, is the address of the card.

The origin (``env``) is required: without it, what looks confirmed may only be the same mistake in
the same environment. Serial numbers and names of machines (``serial``, ``hostname``) never leave
the home, at any depth of a card.
"""
from __future__ import annotations

import base64
import binascii
import datetime
import hashlib
import json
import os
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import cepuk_settings_runtime as cepuk_settings
import core_context
from tools import privacy_scan

# The number of the format; it changes only together with the fields.
SCHEMA_VERSION = 1

MESH_DIR_NAME = "mesh"
KEYS_DIR_NAME = "keys"
PROPOSED_DIR_NAME = "proposed"
READY_DIR_NAME = "ready_to_send"
SENT_DIR_NAME = "sent"
REJECTED_DIR_NAME = "rejected"
RECEIVED_DIR_NAME = "received"
VERDICTS_FILE_NAME = "verdicts.jsonl"
JOURNAL_FILE_NAME = "journal.jsonl"

KIND_EXPERIENCE = "experience"
SOURCE_KINDS = ("mission", "live_case")

# The size limit of a card that comes in: a foreign file must not eat up the home.
MAX_CARD_BYTES = 20000

# The receiver's own verdict: the words of the sender and our decision are separate files.
VERDICTS = ("confirmed", "not_transferable", "rejected")

# The origin is required: without it a confirmation may only mirror the same environment.
ENV_FIELDS = ("model", "quant", "ram_gb", "vram_gb", "cepuk")
TEXT_FIELDS = ("symptom_signature", "what_failed", "what_worked", "limitations")

# A machine is described by the class of its hardware, never by serial number or name.
FORBIDDEN_KEYS = frozenset({"serial", "serial_number", "hostname"})

_CARD_ID_RE = re.compile(r"[0-9a-zA-Z._-]{1,128}")


def mesh_dir(project: str) -> Path:
    """The folder mesh of a home: keys, offered cards, the outbox, the journal."""
    return core_context.project_dir(project) / MESH_DIR_NAME


def _sub_dir(project: str, name: str, create: bool = True) -> Path:
    path = mesh_dir(project) / name
    if create:
        path.mkdir(parents=True, exist_ok=True)
    return path


# ---------------------------------------------------------------- the fields


def _is_text(value: Any) -> bool:
    return isinstance(value, str) and value.strip() != ""


def _is_whole(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _forbidden_key_errors(card: Dict[str, Any]) -> List[str]:
    """Serial numbers and names of machines never go out, at any depth."""
    hits: List[str] = []

    def walk(node: Any, trail: str) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                name = str(key)
                here = f"{trail}{name}"
                if name.lower() in FORBIDDEN_KEYS:
                    hits.append(here)
                walk(value, f"{here}.")
        elif isinstance(node, (list, tuple)):
            for index, value in enumerate(node):
                walk(value, f"{trail}{index}.")

    walk(card, "")
    return [f"{hit}: серийные номера и имена машин в карточку нельзя" for hit in hits]


def _schema_version_errors(card: Dict[str, Any]) -> List[str]:
    version = card.get("schema_version")
    if version is None:
        return ["schema_version: номер формата карточки отсутствует"]
    if not _is_whole(version) or version < 1:
        return [f"schema_version: номер формата должен быть целым, а не {version!r}"]
    if version > SCHEMA_VERSION:
        return [f"schema_version: формат {version} новее дома принятых {SCHEMA_VERSION}"]
    return []


def _trust_meta_errors(card: Dict[str, Any]) -> List[str]:
    errors: List[str] = []
    meta = card.get("trust_meta")
    if meta is None:
        return ["trust_meta: счётчики подтверждений/откатов отсутствуют"]
    if not isinstance(meta, dict):
        return ["trust_meta: должно быть объектом с confirmed_by и rejected_by"]
    for field in ("confirmed_by", "rejected_by"):
        if not _is_whole(meta.get(field)) or meta[field] < 0:
            errors.append(f"trust_meta.{field}: нужно целое число не меньше нуля")
    return errors


def _source_errors(card: Dict[str, Any]) -> List[str]:
    errors: List[str] = []
    source = card.get("source")
    if source is None:
        return ["source: откуда карточка (миссия/живой случай) не указана"]
    if not isinstance(source, dict):
        return ["source: должно быть объектом kind/ref/date"]
    if source.get("kind") not in SOURCE_KINDS:
        errors.append("source.kind: ожидается один из " + ", ".join(SOURCE_KINDS))
    if not _is_text(source.get("ref")):
        errors.append("source.ref: ссылка на миссию или живой случай пуста")
    date = source.get("date")
    if not _is_text(date):
        errors.append("source.date: дата в формате ГГГГ-ММ-ДД отсутствует")
    else:
        try:
            datetime.datetime.strptime(date, "%Y-%m-%d")
        except ValueError:
            errors.append(f"source.date: не читается как ГГГГ-ММ-ДД: {date!r}")
    return errors


def _experience_errors(card: Dict[str, Any]) -> List[str]:
    errors: List[str] = []
    errors += _source_errors(card)
    env = card.get("env")
    if env is None:
        errors.append("env: происхождение (модель, quant, RAM, VRAM, версия Cepuk) обязательно")
    elif not isinstance(env, dict):
        errors.append("env: должно быть объектом с model/quant/ram_gb/vram_gb/cepuk")
    else:
        for field in ENV_FIELDS:
            if field not in env or env[field] in (None, ""):
                errors.append(f"env.{field}: среда происхождения не полная")
    for field in TEXT_FIELDS:
        if not _is_text(card.get(field)):
            errors.append(f"{field}: поле карточки опыта пустое")
    probe = card.get("verification_probe")
    if probe is None:
        errors.append("verification_probe: проверки «вход -> ожидаемое» нет — карточка не проверка")
    elif not isinstance(probe, dict):
        errors.append("verification_probe: должно быть объектом input/expected")
    else:
        for field in ("input", "expected"):
            if not _is_text(probe.get(field)):
                errors.append(f"verification_probe.{field}: нужно непустое текстовое поле")
    errors += _trust_meta_errors(card)
    return errors


def validate_card(card: Any) -> List[str]:
    """What is wrong with a card, each line with the name of the field; [] for a valid one."""
    if not isinstance(card, dict):
        return ["card: карточка должна быть объектом"]
    errors = _forbidden_key_errors(card)
    errors += _schema_version_errors(card)
    kind = card.get("kind")
    if kind != KIND_EXPERIENCE:
        errors.append(f"kind: неизвестный тип карточки {kind!r} (пока только {KIND_EXPERIENCE})")
    # There is only one kind of card, so the check always runs against it: an empty {} or an unknown
    # kind then names the fields it lacks.
    errors += _experience_errors(card)
    return errors


# ------------------------------------------------------- the fingerprint of the content


def canonical_json(card: Dict[str, Any]) -> str:
    """The canonical JSON of the content: without the signature and without card_id itself."""
    body = {key: value for key, value in card.items() if key not in ("signature", "card_id")}
    return json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def content_hash(card: Dict[str, Any]) -> str:
    """The address of a card (card_id): sha256 of its canonical content.

    card_id is not part of the hash, or it would depend on itself: any changed word in what_worked
    gives a new address.
    """
    return hashlib.sha256(canonical_json(card).encode("utf-8")).hexdigest()


# ------------------------------------------------------------- the keys of a home


def _key_paths(project: str) -> Dict[str, Path]:
    keys_dir = _sub_dir(project, KEYS_DIR_NAME)
    return {"private": keys_dir / "private.pem", "public": keys_dir / "public.pem"}


def _key_id(public_pem: bytes) -> str:
    return hashlib.sha256(public_pem).hexdigest()[:16]


def load_or_create_keys(project: str) -> Dict[str, Any]:
    """The pair of ed25519 keys of a home: made once and used again."""
    paths = _key_paths(project)
    public_pem: Optional[bytes] = None
    if paths["private"].exists() and paths["public"].exists():
        private_pem = paths["private"].read_bytes()
        public_pem = paths["public"].read_bytes()
        private = serialization.load_pem_private_key(private_pem, password=None)
        public = private.public_key()
    else:
        private = Ed25519PrivateKey.generate()
        public = private.public_key()
        private_pem = private.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )
        public_pem = public.public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        paths["private"].write_bytes(private_pem)
        os.chmod(paths["private"], 0o600)
        paths["public"].write_bytes(public_pem)
    return {
        "key_id": _key_id(public_pem),
        "private": private,
        "public": public,
        "private_pem": private_pem,
        "public_pem": public_pem,
        "key_dir": str(paths["private"].parent),
    }


def house_name(project: str) -> str:
    """The name other homes see: ``mesh.house``, or one made from the key of this home.

    Two friends who set nothing must not share a name, and the name is also the branch in the shared
    repository, so only letters, digits, dot, dash and underscore stay in it.
    """
    chosen = re.sub(r"[^\w.-]+", "-", str(cepuk_settings.get("mesh.house") or "")).strip(".-")
    chosen = re.sub(r"\.{2,}", ".", chosen)
    return chosen or "house-" + load_or_create_keys(project)["key_id"][:8]


def _as_public_key(source: Any):
    """A public key from a PEM (bytes or str) or from a ready object of cryptography."""
    if isinstance(source, (bytes, bytearray)):
        return serialization.load_pem_public_key(bytes(source))
    if isinstance(source, str):
        return serialization.load_pem_public_key(source.encode("utf-8"))
    return source


def sign_card(card: Dict[str, Any], keys: Dict[str, Any]) -> Dict[str, Any]:
    """A copy of the card with the signature of the home: card_id and signature{key_id, value}."""
    signed = dict(card)
    card_id = content_hash(signed)
    signed["card_id"] = card_id
    value = base64.b64encode(keys["private"].sign(card_id.encode("utf-8"))).decode("ascii")
    signed["signature"] = {"key_id": keys.get("key_id") or "", "value": value}
    return signed


def _known_public_keys(key_id: Any) -> List[bytes]:
    """The public keys a home knows: its own and those of all homes under its projects folder."""
    found: List[bytes] = []
    root = core_context.PROJECTS_ROOT
    try:
        homes = sorted(root.glob(f"*/{MESH_DIR_NAME}/{KEYS_DIR_NAME}/public.pem"))
    except OSError:
        homes = []
    for path in homes:
        try:
            pem = path.read_bytes()
        except OSError:
            continue
        if not key_id or _key_id(pem) == str(key_id):
            found.append(pem)
    return found


def verify_signature(card: Any, public_key: Any = None) -> bool:
    """Is the signature of a card genuine, by our key with its key_id or by the given PEM?

    Both have to hold: the fingerprint of the content equals card_id, and the signature stands under
    that fingerprint. One rewritten word makes it False.
    """
    if not isinstance(card, dict):
        return False
    signature = card.get("signature")
    if not isinstance(signature, dict):
        return False
    value = signature.get("value")
    if not isinstance(value, str) or not value:
        return False
    try:
        payload = base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError):
        return False
    card_id = content_hash(card)
    declared = card.get("card_id")
    if declared is not None and declared != card_id:
        return False
    if public_key is not None:
        candidates = [_as_public_key(public_key)]
    else:
        candidates = [_as_public_key(pem) for pem in _known_public_keys(signature.get("key_id"))]
    for key in candidates:
        try:
            key.verify(payload, card_id.encode("utf-8"))
            return True
        except (InvalidSignature, ValueError, TypeError):
            continue
    return False


# ----------------------------------------------------------------- the journal


def journal_path(project: str) -> Path:
    return mesh_dir(project) / JOURNAL_FILE_NAME


def _append_journal(project: str, event: str, card_id: str, **extra: Any) -> Dict[str, Any]:
    """One line in the journal of decisions: what was offered, approved or refused."""
    row: Dict[str, Any] = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "event": event,
        "card_id": card_id,
    }
    row.update({key: value for key, value in extra.items() if value not in (None, "")})
    path = journal_path(project)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    return row


# ------------------------------------------------------ privacy of a card


def _card_strings(node: Any) -> List[str]:
    """Every text in a card, at any depth."""
    found: List[str] = []
    if isinstance(node, str):
        found.append(node)
    elif isinstance(node, dict):
        for value in node.values():
            found += _card_strings(value)
    elif isinstance(node, (list, tuple)):
        for value in node:
            found += _card_strings(value)
    return found


def card_findings(card: Dict[str, Any], blocklist: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """The kinds of personal data found in any text of a card, source.ref and symptom_signature too.

    The journal and the acceptance need the kind and never the personal word itself, which is what
    ``privacy_scan.find_categories`` gives. ``privacy_scan.scan_text`` returns a tuple, and a tuple is
    always true: it would hold back a clean card.
    """
    return privacy_scan.find_categories("\n".join(_card_strings(card)), blocklist)


# ------------------------------------------------------- the folders and decisions of a home


def _card_file(project: str, folder: str, card_id: Any) -> Optional[Path]:
    """The path of the file of a card; a foreign or cunning card_id is refused."""
    if not isinstance(card_id, str) or not _CARD_ID_RE.fullmatch(card_id):
        return None
    return _sub_dir(project, folder) / f"{card_id}.json"


def _read_cards(project: str, folder: str) -> List[Dict[str, Any]]:
    path = _sub_dir(project, folder)
    cards: List[Dict[str, Any]] = []
    for file in sorted(path.glob("*.json")):
        try:
            loaded = json.loads(file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(loaded, dict):
            cards.append(loaded)
    return cards


def _serialized_size(card: Any) -> int:
    """The size of a card in bytes, of the very text that arrived."""
    try:
        text = json.dumps(card, ensure_ascii=False)
    except (TypeError, ValueError):
        text = canonical_json(card) if isinstance(card, dict) else str(card)
    return len(text.encode("utf-8"))


def receive_card(project: str, card: Any, public_key: Any) -> Dict[str, Any]:
    """Take a card from a friend: {"ok": bool, "error": str}.

    The gates stand in this order: OUR fields, the size, privacy, and only then the signature, so
    that no time is spent on the signature of rubbish. What arrives is data only: nothing of it is
    run. Our own verdict is a separate file; the words of the sender are not touched.
    """
    errors = validate_card(card)
    if errors:
        return {"ok": False, "error": "карточка не проходит схему дома: " + "; ".join(errors[:4])}
    size = _serialized_size(card)
    if size > MAX_CARD_BYTES:
        return {"ok": False,
                "error": f"карточка слишком большая: {size} > {MAX_CARD_BYTES} байт (too big)"}
    findings = card_findings(card, privacy_scan.load_blocklist(project))
    if findings:
        categories = sorted({str(item.get("category")) for item in findings})
        return {"ok": False, "error": "в присланной карточке есть личное ("
                                      + ", ".join(categories) + ") — не принимаем"}
    if not verify_signature(card, public_key):
        return {"ok": False, "error": "подпись не подтвердилась: карточка не от этого ключа"}
    card_id = card.get("card_id") or content_hash(card)
    path = _card_file(project, RECEIVED_DIR_NAME, card_id)
    if path is None:
        return {"ok": False, "error": "card_id не годится для имени файла"}
    path.write_text(json.dumps(card, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                    encoding="utf-8")
    signature = card.get("signature") if isinstance(card.get("signature"), dict) else {}
    _append_journal(project, "received", str(card_id), key_id=signature.get("key_id", ""))
    return {"ok": True, "error": ""}


def verdicts_path(project: str) -> Path:
    return mesh_dir(project) / VERDICTS_FILE_NAME


def record_verdict(project: str, card_id: str, verdict: str, note: str = "") -> Dict[str, Any]:
    """Our verdict about a card, SEPARATE from what the card says.

    received/<card_id>.json stays as it came, byte for byte, with the trust_meta of its sender. The
    verdict does not go into the memory: "does not work under these conditions" is data about where
    a thing applies and no knowledge about the world.
    """
    if verdict not in VERDICTS:
        raise ValueError("verdict: ожидается один из " + ", ".join(VERDICTS))
    if not isinstance(card_id, str) or not _CARD_ID_RE.fullmatch(card_id):
        raise ValueError("card_id: не читается как имя карточки")
    row = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "card_id": card_id,
        "verdict": verdict,
        "note": str(note or ""),
    }
    path = verdicts_path(project)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    _append_journal(project, "verdict", card_id, verdict=verdict)
    return row


def propose_card(project: str, card: Any) -> bool:
    """Cepuk OFFERS a card: signed, checked for privacy and put into proposed/."""
    if not isinstance(card, dict):
        return False
    errors = validate_card(card)
    if errors:
        _append_journal(project, "rejected_invalid", content_hash(card),
                        errors=errors[:4])
        return False
    prepared = dict(card)
    prepared.setdefault("schema_version", SCHEMA_VERSION)
    keys = load_or_create_keys(project)
    signed = sign_card(prepared, keys)
    card_id = signed["card_id"]
    findings = card_findings(signed, privacy_scan.load_blocklist(project))
    if findings:
        # One personal word, and the card does not leave the home.
        _append_journal(project, "rejected_privacy", card_id,
                        categories=sorted({str(item["category"]) for item in findings}))
        return False
    path = _card_file(project, PROPOSED_DIR_NAME, card_id)
    if path is None:
        return False
    path.write_text(json.dumps(signed, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                    encoding="utf-8")
    _append_journal(project, "proposed", card_id)
    return True


def pending_proposals(project: str) -> List[Dict[str, Any]]:
    """What waits for the owner's answer and has not left yet."""
    return _read_cards(project, PROPOSED_DIR_NAME)


def latest_pending_card(project: str) -> Optional[Dict[str, Any]]:
    """The card offered last, which is the one the question is about.

    The time of the file decides: the owner answers the offer Cepuk showed last.
    """
    newest: Optional[tuple] = None
    for file in _sub_dir(project, PROPOSED_DIR_NAME).glob("*.json"):
        try:
            loaded = json.loads(file.read_text(encoding="utf-8"))
            stamp = file.stat().st_mtime_ns
        except (OSError, ValueError):
            continue
        if isinstance(loaded, dict) and (newest is None or stamp > newest[0]):
            newest = (stamp, loaded)
    return newest[1] if newest else None


def ready_to_send(project: str) -> List[Dict[str, Any]]:
    """The outbox: only a card with the owner's yes gets here."""
    return _read_cards(project, READY_DIR_NAME)


def _move_card(project: str, card_id: str, src: str, dst: str, event: str, **extra: Any) -> bool:
    source = _card_file(project, src, card_id)
    if source is None or not source.exists():
        return False
    try:
        if not isinstance(json.loads(source.read_text(encoding="utf-8")), dict):
            return False
    except (OSError, ValueError):
        return False
    target = _card_file(project, dst, card_id)
    if target is None:
        return False
    source.replace(target)
    _append_journal(project, event, card_id, **extra)
    return True


def approve_card(project: str, card_id: str) -> bool:
    """The owner's yes: the card moves to ready_to_send/."""
    return _move_card(project, card_id, PROPOSED_DIR_NAME, READY_DIR_NAME, "approved")


def reject_card(project: str, card_id: str, reason: str = "") -> bool:
    """The owner's no: the card stays at home in rejected/, the reason goes into the journal.

    An approved card can be taken back too, as long as it has not really left. It is removed from ALL
    queues at once: the same case (card_id is the hash of the content) may have been offered again
    while its earlier copy waits in the outbox, and after a no not one copy may be left to send.
    """
    moved = [_move_card(project, card_id, source, REJECTED_DIR_NAME, "rejected", reason=reason)
             for source in (PROPOSED_DIR_NAME, READY_DIR_NAME)]
    return any(moved)


# ----------------------------------------------------- the text for the owner


def _line(label: str, value: Any) -> str:
    return f"{label}: {value}"


# The words around a card; the card itself stays in the language it was dictated in.
CARD_WORDS: Dict[str, Dict[str, str]] = {
    "ru": {
        "title": "Вот карточка опыта целиком, такой её увидят другие дома:",
        "symptom_signature": "Ситуация / симптом",
        "what_failed": "Что не работало (тупики, ложные предпосылки)",
        "what_worked": "Что верно",
        "limitations": "Границы применимости",
        "probe": "Проверка (вход -> ожидаемое поведение)",
        "input": "вход", "expected": "ожидаемое",
        "source": "Откуда", "mission": "принятая миссия", "live_case": "живой случай",
        "from": "{kind} «{ref}» от {date}",
        "env": "Среда происхождения: модель {model}, квант {quant}, ОЗУ {ram_gb} ГБ, "
               "видеокарта {vram_gb} ГБ, Cepuk {cepuk}",
        "trust": "Доверие", "counts": "подтвердили {yes}, откатили {no}",
        "signature": "Подпись: ключ этого дома {key}, без имени",
        "ask": "Отправить? да/нет",
    },
    "de": {
        "title": "Das ist die ganze Erfahrungskarte, so sehen sie die anderen Häuser:",
        "symptom_signature": "Situation / Symptom",
        "what_failed": "Was nicht ging (Sackgassen, falsche Vermutungen)",
        "what_worked": "Was richtig ist",
        "limitations": "Wo es gilt und wo nicht",
        "probe": "Prüfung (Eingabe -> erwartetes Verhalten)",
        "input": "Eingabe", "expected": "erwartet",
        "source": "Woher", "mission": "abgenommene Aufgabe", "live_case": "echter Fall",
        "from": "{kind} «{ref}» vom {date}",
        "env": "Entstanden mit: Modell {model}, Quantisierung {quant}, Arbeitsspeicher {ram_gb} GB, "
               "Grafikkarte {vram_gb} GB, Cepuk {cepuk}",
        "trust": "Vertrauen", "counts": "bestätigt {yes}, zurückgenommen {no}",
        "signature": "Unterschrift: Schlüssel dieses Hauses {key}, ohne Namen",
        "ask": "Senden? ja/nein",
    },
    "en": {
        "title": "This is the whole experience card, as the other houses will see it:",
        "symptom_signature": "Situation / symptom",
        "what_failed": "What did not work (dead ends, wrong assumptions)",
        "what_worked": "What is right",
        "limitations": "Where it applies and where not",
        "probe": "Check (input -> expected behaviour)",
        "input": "input", "expected": "expected",
        "source": "Where from", "mission": "an accepted task", "live_case": "a real case",
        "from": "{kind} «{ref}» of {date}",
        "env": "Made with: model {model}, quantisation {quant}, memory {ram_gb} GB, "
               "graphics card {vram_gb} GB, Cepuk {cepuk}",
        "trust": "Trust", "counts": "confirmed {yes}, rolled back {no}",
        "signature": "Signature: the key of this house {key}, without a name",
        "ask": "Send it? yes/no",
    },
}


def format_proposal_for_owner(card: Any, language: str = "ru") -> str:
    """The whole card and the question whether to send it, in the language of the talk."""
    card = card if isinstance(card, dict) else {}
    words = CARD_WORDS.get(language) or CARD_WORDS["en"]

    def part(name: str) -> Dict[str, Any]:
        return card[name] if isinstance(card.get(name), dict) else {}

    lines = [words["title"]]
    for field in ("symptom_signature", "what_failed", "what_worked", "limitations"):
        lines.append(_line(words[field], card.get(field, "—")))
    probe = part("verification_probe")
    lines.append(words["probe"] + ":")
    for field in ("input", "expected"):
        lines.append(f"    {words[field]}: {probe.get(field, '—')}")
    source = part("source")
    kind = str(source.get("kind", "?"))
    lines.append(_line(words["source"], words["from"].format(
        kind=words[kind] if kind in SOURCE_KINDS else kind,
        ref=source.get("ref", "?"), date=source.get("date", "?"))))
    env = part("env")
    if env:
        known = {field: value for field, value in env.items() if value != "unknown"}
        lines.append(words["env"].format(**{field: known.get(field, "?") for field in (
            "model", "quant", "ram_gb", "vram_gb", "cepuk")}))
    trust = part("trust_meta")
    if any(trust.get(count) for count in ("confirmed_by", "rejected_by")):
        lines.append(_line(words["trust"], words["counts"].format(
            yes=trust.get("confirmed_by", 0), no=trust.get("rejected_by", 0))))
    signature = part("signature")
    if signature:
        lines.append(words["signature"].format(key=signature.get("key_id", "?")))
    lines += ["", words["ask"]]
    return "\n".join(lines)
