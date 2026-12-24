#!/usr/bin/env python3
"""What the connected lab is busy with, read from the status file it leaves in the project."""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

LAB_STATUS_MAX_AGE_DAYS = 2.0


def _parse_timestamp(value: Any) -> Optional[float]:
    """Unix seconds (number or numeric string) or an ISO date/datetime string."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        s = value.strip()
        if not s:
            return None
        try:
            return float(s)
        except ValueError:
            pass
        try:
            dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except ValueError:
            return None
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    return None


def _epoch(value: Any) -> float:
    if value is None:
        return time.time()
    ts = _parse_timestamp(value)
    if ts is None and isinstance(value, datetime):
        dt = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
        ts = dt.timestamp()
    return time.time() if ts is None else ts


def read_current_work_items(
    project: str,
    now: Any = None,
    max_age_days: float = LAB_STATUS_MAX_AGE_DAYS,
) -> List[Dict[str, Any]]:
    """Items of <project files>/lab_status.json when it is fresh (read-only)."""
    from core_context import project_dir

    path = project_dir(project) / "files" / "lab_status.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return []
    if not isinstance(data, dict):
        return []
    ts = _parse_timestamp(data.get("updated_at"))
    if ts is None:
        try:
            ts = path.stat().st_mtime
        except OSError:
            return []
    if _epoch(now) - ts > max_age_days * 86400.0:
        return []
    items = data.get("items")
    if not isinstance(items, list):
        return []
    return [item for item in items if isinstance(item, dict) and str(item.get("title") or "").strip()]
