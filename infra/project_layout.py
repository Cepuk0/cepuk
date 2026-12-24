"""Creates the folder of a project with its files, settings and database when they are missing."""

import pathlib
from typing import Any, Dict

import yaml
import infra.db as dbi


def ensure_project_layout(pdir: pathlib.Path, brief: Dict[str, Any]) -> None:
    pdir.mkdir(parents=True, exist_ok=True)
    (pdir / "files").mkdir(exist_ok=True)
    project_yaml = pdir / "project.yaml"
    working_yaml = pdir / "working.yaml"
    db_path = (pdir / "memory.sqlite").resolve()

    if not project_yaml.exists():
        data = {"project": pdir.name, "brief": brief or {"goal": "", "constraints": [], "links": []}}
        project_yaml.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")

    if not working_yaml.exists():
        data = {"task": "", "state": "", "constraints": [], "next_steps": []}
        working_yaml.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")

    dbi.init_db(db_path)
    dbi.migrate_db(db_path)
