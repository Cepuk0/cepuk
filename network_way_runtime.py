#!/usr/bin/env python3
"""By which way a device reaches this Cepuk: only what this computer can know for sure, for the map of the devices."""
from __future__ import annotations

import ipaddress
import socket
from pathlib import Path
from typing import Dict

ARP, ROUTES = Path("/proc/net/arp"), Path("/proc/net/route")


def _neighbours() -> Dict[str, str]:
    """Address -> card of the devices this computer has met in its network (Linux tells it to everybody, others do not)."""
    try:
        rows = [line.split() for line in ARP.read_text(encoding="ascii").splitlines()[1:]]
    except (OSError, ValueError):
        return {}
    return {row[0]: row[3].lower() for row in rows if len(row) >= 6 and row[3] != "00:00:00:00:00:00"}


def _router() -> str:
    try:
        for line in ROUTES.read_text(encoding="ascii").splitlines()[1:]:
            row = line.split()
            if len(row) > 3 and row[1] == "00000000" and int(row[3], 16) & 2:
                return socket.inet_ntoa(int(row[2], 16).to_bytes(4, "little"))
    except (OSError, ValueError):
        pass
    return ""


def of(address: str, own: str = "") -> str:
    """"here" at this computer itself, "home" straight in the home network, "tunnel" from outside through the router,
    "" when nobody can say. A router answers for the devices of its tunnel with its own card."""
    try:
        at = ipaddress.ip_address(str(address or "").strip())
    except ValueError:
        return ""
    if at.is_loopback or own and str(at) == own:
        return "here"
    if at.version == 4 and at in ipaddress.ip_network("100.64.0.0/10"):  # Tailscale and its kind
        return "tunnel"
    met, router = _neighbours(), _router()
    card = met.get(str(at))
    if not card or not router or str(at) == router:
        return ""
    return "tunnel" if card == met.get(router) else "home"
