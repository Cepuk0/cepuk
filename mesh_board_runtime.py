#!/usr/bin/env python3
"""Mesh through the public board: the way of a card between homes that have never met.

The board (mesh.cepuk.de, or ``mesh.board`` in the settings) only stores. It decides nothing for a home
and a home trusts it in nothing: what comes from there passes the same gates as a card from a friend's
repository (``mesh_transport_runtime``), is tried by the model of this home and carries no commands.
Only this home calls the board, so it works behind every router.

What leaves this home, and only after the owner's yes to Mesh: cards the owner has approved one by one,
whether a card of somebody else held here, and once a day the word that this home takes part. All of it
is signed with the random key of the home; no name, no address, nothing about the people.
"""
from __future__ import annotations

import base64
import datetime
import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List

import requests
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

import cepuk_settings_runtime as cepuk_settings
import mesh_card_runtime as mesh
import mesh_policy_runtime as mesh_policy
import mesh_proof_runtime
import mesh_transport_runtime as transport

BOARD_URL = "https://mesh.cepuk.de"
SECONDS = 20
CARDS_PER_STEP = 50
STATE_FILE_NAME = "board_state.json"


def url() -> str:
    """The address of the board; empty when the settings switch it off (``mesh.board: "off"``)."""
    raw = cepuk_settings.get("mesh.board")
    said = str(raw or "").strip().rstrip("/")
    if raw is False or said.lower() in ("off", "no", "none", "false"):
        return ""
    return said or BOARD_URL


def used() -> bool:
    """Friends with a repository of their own stay among themselves; everybody else meets at the board."""
    return not transport.configured() and bool(url())


def _state_path(project: str) -> Path:
    return mesh.mesh_dir(project) / STATE_FILE_NAME


def state(project: str) -> Dict[str, Any]:
    try:
        loaded = json.loads(_state_path(project).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return loaded if isinstance(loaded, dict) else {}


def _keep(project: str, **news: Any) -> None:
    path = _state_path(project)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({**state(project), **news}, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")


def build_sha() -> str:
    """How the board knows an official build: the sha256 of its signed list of files."""
    return hashlib.sha256(mesh_policy._manifest_path(mesh_policy._app_root()).read_bytes()).hexdigest()


def _signed(project: str, body: Dict[str, Any], said: Dict[str, Any]) -> Dict[str, Any]:
    """``body`` with the build, the key of the home and its signature under ``said``."""
    private = mesh.load_or_create_keys(project)["private"]
    build = build_sha()
    text = json.dumps({"build": build, **said}, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    raw = private.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return {**body, "build": build, "home_key": base64.b64encode(raw).decode("ascii"),
            "sig": base64.b64encode(private.sign(text.encode("utf-8"))).decode("ascii")}


class Refused(Exception):
    """The board answered, and the answer was no."""


def _call(path: str, body: Any = None, **asked: Any) -> Dict[str, Any]:
    if body is None:
        got = requests.get(url() + path, params=asked, timeout=SECONDS)
    else:
        got = requests.post(url() + path, data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                            headers={"Content-Type": "application/json"}, timeout=SECONDS)
    try:
        said = got.json()
    except ValueError:
        said = {}
    said = said if isinstance(said, dict) else {}
    if not 200 <= got.status_code < 300:
        why = f"{got.status_code} {str(said.get('error') or '')[:120]}".strip()
        raise Refused(why) if 400 <= got.status_code < 500 and got.status_code != 429 else OSError(why)
    return said


def _pem(home_key: Any) -> bytes:
    try:
        return Ed25519PublicKey.from_public_bytes(base64.b64decode(str(home_key), validate=True)).public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    except ValueError:
        return b""


def _send(project: str) -> tuple:
    """The approved cards go out. One the board refuses stays in the outbox and says why."""
    sent, refused = 0, {}
    for card in mesh.ready_to_send(project):
        card_id = str(card.get("card_id") or "")
        if transport.executable_findings(card) or transport.injection_findings(card):
            refused[card_id] = "it carries something like a command"
            continue
        try:
            _call("/v1/cards", _signed(project, {"card": card}, {"card": card}))
        except Refused as no:
            refused[card_id] = str(no)
            continue
        if mesh._move_card(project, card_id, mesh.READY_DIR_NAME, mesh.SENT_DIR_NAME, "sent_to_board"):
            sent += 1
    return sent, refused


def _marks(card: Dict[str, Any], pem: bytes) -> List[str]:
    marks = [] if pem and mesh.verify_signature(card, pem) else ["bad_signature"]
    marks += [f"injection:{one}" for one in transport.injection_findings(card)]
    return marks + [f"executable:{one}" for one in transport.executable_findings(card)]


def _drop_withdrawn(project: str, ids: Any) -> None:
    """A card taken back by its home or by the project is no longer used here either."""
    for card_id in ids if isinstance(ids, list) else []:
        path = mesh._card_file(project, mesh.RECEIVED_DIR_NAME, str(card_id))
        if path is not None and path.is_file():
            path.unlink()
            mesh._append_journal(project, "withdrawn", str(card_id))


def _fetch(project: str) -> tuple:
    """The new cards of other homes. Clean ones are kept to be tried; a marked one is only counted, never kept."""
    got = _call("/v1/cards", since=int(state(project).get("since") or 0), limit=CARDS_PER_STEP)
    own = mesh.load_or_create_keys(project)["public_pem"]
    received = accepted = marked = 0
    for row in got.get("cards") if isinstance(got.get("cards"), list) else []:
        card = row.get("card") if isinstance(row, dict) else None
        pem = _pem(row.get("home_key")) if isinstance(row, dict) else b""
        if not isinstance(card, dict) or pem == own:
            continue
        received += 1
        marks = _marks(card, pem)
        taken = {"ok": False, "error": ", ".join(marks)} if marks else mesh.receive_card(project, card, pem)
        if taken.get("ok"):
            accepted += 1
        else:
            marked += 1
            mesh._append_journal(project, "refused_from_board", str(row.get("id") or "")[:64], reason=str(taken.get("error"))[:200])
    _drop_withdrawn(project, got.get("withdrawn"))
    _keep(project, since=int(got.get("next") or 0))
    return received, accepted, marked


def _tell_what_held(project: str) -> None:
    """The board hears once of every card tried here whether it held; that is how a good card is told from a bad one."""
    told = state(project).get("told")
    told = dict(told) if isinstance(told, dict) else {}
    for card in mesh._read_cards(project, mesh.RECEIVED_DIR_NAME):
        card_id = str(card.get("card_id") or "")
        proof = mesh_proof_runtime.latest_proof(project, mesh.content_hash(card)) if card_id else None
        if not proof or card_id in told:
            continue
        held = proof.get("verdict") == "confirmed"
        try:
            _call("/v1/feedback", _signed(project, {"card_id": card_id, "worked": held}, {"card_id": card_id, "worked": held}))
        except Refused:
            pass  # withdrawn meanwhile: nothing left to say about it
        told[card_id] = held
        _keep(project, told=told)


def _hello(project: str) -> None:
    today = datetime.datetime.now(datetime.timezone.utc).date().isoformat()
    if state(project).get("hello") == today:
        return
    _call("/v1/hello", _signed(project, {"day": today}, {"hello": today}))
    _keep(project, hello=today)


def exchange(project: str) -> Dict[str, Any]:
    """One step with the board. Whoever calls it has asked the gate of Mesh before."""
    gate = mesh_policy.mesh_gate(project)
    if not gate.get("allowed"):
        return {"sent": 0, "received": 0, "accepted": 0, "error": str(gate.get("reason") or "")}
    done: Dict[str, Any] = {"sent": 0, "received": 0, "accepted": 0, "error": ""}
    try:
        try:
            _hello(project)
        except Refused as no:  # a build the board does not know: reading is still open to it
            done["error"] = str(no)
        done["sent"], refused = _send(project)
        _keep(project, refused=refused)
        done["received"], done["accepted"], _marked = _fetch(project)
        _keep(project, homes=_call("/v1/homes").get("homes_7d"))
    except (OSError, Refused) as trouble:  # every error of requests is an OSError
        done["error"] = done["error"] or str(trouble)[:200]
    return done


def after_the_check(project: str) -> None:
    """The cards were tried in this step: say what held."""
    try:
        _tell_what_held(project)
    except OSError:
        pass  # the next step says it


def homes_seen(project: str) -> int:
    """How many homes took part within seven days, this one included, as the board said at the last step."""
    try:
        return max(0, int(state(project).get("homes") or 0))
    except (TypeError, ValueError):
        return 0
