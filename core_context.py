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

def within_files(path: str) -> str:
    """A path said in full, as a model reads it in an answer, the way it is called inside the `files` of its project; any
    other path as it was said."""
    said = str(path or "").strip().replace("\\", "/")
    begin = PROJECTS_ROOT.as_posix().strip("/") + "/"
    if not said.lstrip("/").casefold().startswith(begin.casefold()):
        return path
    project, _, rest = said.lstrip("/")[len(begin):].partition("/")
    return rest[len("files/"):] or "." if project and (rest + "/").startswith("files/") else path


def project_db_path(project: str) -> pathlib.Path:
    return (project_dir(project) / "memory.sqlite").resolve()

