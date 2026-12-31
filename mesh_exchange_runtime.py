#!/usr/bin/env python3
"""The calm hourly exchange of cards with other homes.

One step is ``send_ready``, ``fetch_incoming`` and the acceptance of the clean cards. The rest
(git, the quarantine, the filter for smuggled commands, the owner's yes and the check of the
build) lives in ``mesh_transport_runtime`` and ``mesh_policy_runtime``; here are only the order
of a step, how often it runs and the honest reason why there was none.

  * Quiet, not a race: a home takes at most one step within MESH_EXCHANGE_INTERVAL_SECONDS,
    counted from its last step, whatever that brought. A new choice of the owner ends the hour.
    Before its time not even git is called.
  * Two ways: friends with a repository of their own (``mesh.remote``) stay among themselves, everybody
    else meets at the public board (``mesh_board_runtime``).
  * Mesh never starts by itself: without the owner's choice, without either way or with a changed build
    there is no step, and ``skipped`` says why.
  * A home is trusted while none of its cards is marked. When one card of this step carries a
    mark (a smuggled command, a wrong signature, another build), nothing of that home is
    accepted by itself: the owner decides about those cards.

An accepted card is then tried at home (``mesh_proof_runtime.check_unproven_cards``); one the model
could not be asked about waits for a later step. The step is started in the
background by ``memory_maintenance_trigger_runtime.maintenance_tick``.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import mesh_board_runtime as board
import mesh_card_runtime as mesh
import mesh_policy_runtime as mesh_policy
import mesh_proof_runtime
import mesh_transport_runtime as transport

# A weak computer asks its model about a few foreign cards in one step, not about fifty in a row.
CHECKS_PER_STEP = 5
# At most one step of a home within an hour.
MESH_EXCHANGE_INTERVAL_SECONDS = 3600
STATE_FILE_NAME = "exchange_state.json"

_REASON_NOT_CONFIGURED = ("Mesh не настроен: в настройках нет адреса mesh.remote — "
                          "нужна настройка, сам я репозиторий не выдумываю")


def reachable() -> bool:
    """Whether there is any way to another home: the repository of friends or the board."""
    return transport.configured() or board.used()


def _state_path(project: str) -> Path:
    return mesh.mesh_dir(project) / STATE_FILE_NAME


def _all_last_steps(project: str) -> Dict[str, int]:
    """The time of the last step by home, ``{house: ts}``; empty without a file."""
    path = _state_path(project)
    if not path.is_file():
        return {}
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    raw = loaded.get("last_step") if isinstance(loaded, dict) else None
    if not isinstance(raw, dict):
        return {}
    steps: Dict[str, int] = {}
    for house, when in raw.items():
        try:
            steps[str(house)] = int(when)
        except (TypeError, ValueError):
            continue
    return steps


def _last_step(project: str, house: str) -> int:
    """When this very home took its last step; 0 means never."""
    return _all_last_steps(project).get(str(house), 0)


def _mark_step(project: str, house: str, when: int) -> None:
    """Every home has a mark of its own: two homes in one project do not slow each other down."""
    path = _state_path(project)
    steps = _all_last_steps(project)
    steps[str(house)] = int(when)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"last_step": steps}, ensure_ascii=False,
                                   sort_keys=True) + "\n", encoding="utf-8")
    except OSError:
        # The step is done; a mark that could not be written must not break the exchange.
        pass


def clear_step_marks(project: str) -> None:
    """The owner chose anew, so the running hour no longer counts: drop the marks of all homes."""
    path = _state_path(project)
    if path.is_file():
        try:
            path.unlink()
        except OSError:
            pass


def _quiet(skipped: str) -> Dict[str, Any]:
    return {"sent": 0, "received": 0, "accepted": 0, "skipped": skipped}


def _silent_reason(project: str) -> str:
    """Why there is no exchange, in human words; empty when a step may be taken.

    First the word of the owner, then the intact build, then the settings.
    """
    choice = mesh_policy.mesh_choice(project)
    if choice == "no":
        return "Mesh выключен: такой выбор хозяина («Нет»)"
    if choice == "unset":
        return "Mesh выключен: хозяин ещё не сделал выбор"
    build = mesh_policy.verify_build()
    if not build.get("ok"):
        return "Mesh выключен: " + str(build.get("reason") or "самопроверка сборки не пройдена")
    if not reachable():
        return _REASON_NOT_CONFIGURED
    return ""


def _this_round_rows(project: str) -> List[Dict[str, Any]]:
    """The rows of the quarantine of this step (``fetch_incoming`` writes the index anew)."""
    try:
        rows = transport.quarantine_list(project)
    except Exception:
        return []
    return [row for row in rows if isinstance(row, dict)]


def _trusted_houses(rows: List[Dict[str, Any]]) -> Tuple[set, set]:
    """The homes of this step: those whose cards are all clean, and those with a marked one.

    A home that sent one smuggled command or a card of another build is not accepted by itself at
    all: today the owner decides about its clean cards too.
    """
    flagged: set = set()
    clean: set = set()
    for row in rows:
        house = str(row.get("house") or "")
        if not house:
            continue
        (flagged if row.get("flags") else clean).add(house)
    return clean - flagged, flagged


def _already_received(project: str, card_id: str) -> bool:
    return (mesh.mesh_dir(project) / mesh.RECEIVED_DIR_NAME / f"{card_id}.json").is_file()


def _accept_round(project: str) -> int:
    """Accept the clean cards of the clean homes of this step; how many were accepted."""
    rows = _this_round_rows(project)
    trusted, _flagged = _trusted_houses(rows)
    accepted = 0
    for row in rows:
        house = str(row.get("house") or "")
        card_id = str(row.get("card_id") or "")
        if row.get("flags") or house not in trusted or not card_id:
            continue
        if _already_received(project, card_id):
            continue  # accepted in an earlier step: not counted again
        outcome = transport.accept_quarantined(project, house, card_id)
        if outcome.get("ok"):
            accepted += 1
    return accepted


def run_mesh_exchange(project: str, now: Optional[int] = None) -> Dict[str, Any]:
    """One calm step of the exchange for the home ``project``; git runs only when it is due.

    Returns ``{"sent", "received", "accepted", "skipped"}`` and ``error`` when the transport reported
    one. ``skipped`` is the reason in human words why there was no step.
    """
    when = int(time.time() if now is None else now)
    reason = _silent_reason(project)
    if reason:
        return _quiet(reason)
    house = mesh.house_name(project)
    last = _last_step(project, house)
    if last and when - last < MESH_EXCHANGE_INTERVAL_SECONDS:
        return _quiet("рано")

    if board.used():
        sent = fetched = board.exchange(project)
        accepted = int(sent["accepted"])
    else:
        sent = transport.send_ready(project)
        fetched = transport.fetch_incoming(project)
        accepted = _accept_round(project)
    mesh_proof_runtime.check_unproven_cards(project, CHECKS_PER_STEP)
    if board.used():
        board.after_the_check(project)
    _mark_step(project, house, when)

    errors = list(dict.fromkeys(str(e) for e in (sent.get("error"), fetched.get("error")) if str(e or "").strip()))
    result: Dict[str, Any] = {
        "sent": int(sent.get("sent") or 0),
        "received": int(fetched.get("received") or 0),
        "accepted": accepted,
        "skipped": "",
    }
    if errors:
        result["error"] = "; ".join(errors)
    mesh._append_journal(project, "mesh_exchange", "",
                         sent=result["sent"], received=result["received"],
                         accepted=accepted, error=result.get("error", ""))
    return result
