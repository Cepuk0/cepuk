#!/usr/bin/env python3
"""Which steps of a plan wait for a yes, which never run, and which folders the chat may see.

The owner's points (desktop:, documents:) are configured by the owner in
projects/<project>/sandbox_mounts.json — this module never invents them. Reading
inside any point and copying a file from a point into the sandbox happen without a
confirmation; anything that could change or copy out of the owner's files asks for
one «да» per plan or is refused outright.

The «needs a card» question is answered by ``trust_policy_runtime`` (the
class of the action × the owner's control mode, dangerous classes always ask); this
module keeps the stricter floor ``action_denied``: an owner's point stays read and
copy-from only, and no card unlocks it.
"""

from typing import Any, Dict, List, Optional

import trust_policy_runtime
from infra.tool_runtime import _mounts

# Steps that only look: they run the moment the plan is made.
READ_ONLY_ACTIONS = frozenset({"list_dir", "read_file", "home_state", "computer_state"})

# Steps that change the file system; each of them needs the owner's «да».
MUTATING_ACTIONS = frozenset({
    "write_file", "make_table", "delete_file", "delete_dir", "mkdir", "move_file", "copy_file",
})

# Sandbox mounts the owner's settings can never rename or replace.
SANDBOX_MOUNTS = ("files", "project", "app")

# The mission's owner points. They are denied to changes by name, even before the
# owner configures their roots — a policy must not depend on a config file existing.
OWNER_POINT_NAMES = frozenset({"desktop", "documents"})


def _action_parts(action: Any):
    act = action if isinstance(action, dict) else {}
    name = str(act.get("name") or act.get("tool") or "").strip().lower()
    args = act.get("args")
    if not isinstance(args, dict):
        args = {}
    return name, args


def owner_mount_names(project: str = "agent_core") -> List[str]:
    """The owner's points: the mission's desktop/documents plus any further point
    the owner added to the mounts in sandbox_mounts.json."""
    try:
        roots = _mounts(project)
        configured = {k for k in roots if k not in SANDBOX_MOUNTS}
    except Exception:
        configured = set()
    return sorted(OWNER_POINT_NAMES | configured)


def only_looks(action: Any) -> bool:
    """A step after which everything is as before: it can run at once, and the model goes on from what it found."""
    name, _args = _action_parts(action)
    return name in READ_ONLY_ACTIONS or (name == "workshop" and trust_policy_runtime.action_class(action) == trust_policy_runtime.READ_CLASS)


def plan_needs_approval(actions: Optional[List[Dict[str, Any]]],
                       project: str = "agent_core") -> bool:
    """One «да» per plan: it is needed when at least one step of the plan needs the
    card; a plan of only reads (and copies into the sandbox) runs by itself."""
    return trust_policy_runtime.plan_needs_card(actions, project)


def action_denied(action: Any, project: str = "agent_core") -> bool:
    """A step that must never run: any change of the owner's point, or copying out
    of the sandbox into it. The owner's point is read and copy-from only."""
    name, args = _action_parts(action)
    if name in READ_ONLY_ACTIONS:
        return False
    owner = set(owner_mount_names(project))
    if name == "copy_file":
        return str(args.get("dst_mount") or "").strip().lower() in owner
    if name in MUTATING_ACTIONS:
        for field in ("mount", "src_mount", "dst_mount"):
            if str(args.get(field) or "").strip().lower() in owner:
                return True
    return False
