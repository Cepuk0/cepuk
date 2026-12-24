"""Where the data of a project lives on this computer."""

import os
import pathlib

APP_ROOT = pathlib.Path(__file__).resolve().parent

_PROJECTS_ROOT_OVERRIDE = os.environ.get("AGENT_CORE_PROJECTS_ROOT")
PROJECTS_ROOT = (
    pathlib.Path(_PROJECTS_ROOT_OVERRIDE).expanduser().resolve()
    if _PROJECTS_ROOT_OVERRIDE
    else (APP_ROOT / "projects").resolve()
)

def project_dir(project: str) -> pathlib.Path:
    safe = "".join(c for c in project if c.isalnum() or c in ("-", "_")).strip()
    if not safe:
        raise ValueError("Invalid project name")
    return (PROJECTS_ROOT / safe).resolve()

def project_db_path(project: str) -> pathlib.Path:
    return (project_dir(project) / "memory.sqlite").resolve()

