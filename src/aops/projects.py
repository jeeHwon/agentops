"""Projects: the top unit that groups team agents. No Databricks calls here (the server and the CLI share it).

A project is one folder under the Projects root (default `/Workspace/aops/projects`) and one UC schema. Its ID is
the folder name when it is first found; it never changes afterwards (a renamed folder is recognised by its
object ID and only the display name follows).

Name rules:
1. lower-case letters, digits, `-` and `_`; starts with a letter, ends with a letter or a digit; 3 to 63 characters
2. the settings may narrow it further with a regular expression (recommended form `proj-<org>-<team>-<id>`)
3. one in the whole organisation; names whose schema names would be the same (only `-` and `_` differ) clash too
4. folders, API paths, trace keys and Git repositories use the ID; the schema name turns `-` into `_`
7. a folder made by hand that breaks the rules is still a project, under a converted key
8. folders starting with `_` or `.` are not projects
"""

from __future__ import annotations

import re

DEFAULT_ROOT = "/Workspace/aops/projects"
RECOMMENDED = "proj-<조직>-<팀>-<식별자>"
ID = re.compile(r"^[a-z][a-z0-9_-]{1,61}[a-z0-9]$")
STATUSES = ("active", "archived")
SCOPES = ("personal", "team")


def problems(project_id: str, pattern: str | None = None) -> list[str]:
    """What is wrong with a name for a new project (rules 1 and 2). Empty when it is fine."""
    out = []
    if not ID.match(project_id or ""):
        out.append("프로젝트 이름은 영문 소문자로 시작하고 영문 소문자·숫자로 끝나는 3~63자입니다 (영문 소문자·숫자·-·_)")
    if pattern and not re.fullmatch(pattern, project_id or ""):
        out.append(f"이 조직의 프로젝트 이름 형식에 맞지 않습니다 ({pattern}). 권장 형식: {RECOMMENDED}")
    return out


def schema_name(project_id: str) -> str:
    """The project's UC schema name: the ID with `-` turned into `_`."""
    return project_id.replace("-", "_")


def is_project_folder(name: str) -> bool:
    """Rule 8: folders starting with `_` or `.` are aops's or the organisation's own, not projects."""
    return bool(name) and not name.startswith(("_", "."))


def key_for(folder_name: str, object_id: str | int | None = None) -> str:
    """The ID of a folder made by hand (rule 7): the name itself when it follows rule 1, else lower case with every
    other character turned into `-`; when that still breaks rule 1, `proj-<last 8 of the folder object ID>`."""
    if ID.match(folder_name):
        return folder_name
    key = re.sub(r"[^a-z0-9_-]", "-", folder_name.lower())
    key = re.sub(r"-{2,}", "-", key).strip("-_")
    if ID.match(key):
        return key
    tail = re.sub(r"\D", "", str(object_id or ""))[-8:] or "00000000"
    return f"proj-{tail}"


def suggest(project_id: str) -> str:
    """A name that follows rule 1, made from what was typed (shown when a name is refused)."""
    key = key_for(project_id)
    return key if key.startswith("proj-") else f"proj-{key}"[:63].rstrip("-_")


def clashes(project_id: str, taken: list[str]) -> str | None:
    """Rule 3: the existing project this one clashes with (same ID or the same schema name), if any."""
    mine = schema_name(project_id)
    return next((other for other in taken if other == project_id or schema_name(other) == mine), None)
