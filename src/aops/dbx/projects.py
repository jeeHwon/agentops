"""Projects on Databricks: the folder under the Projects root, its UC schema, its participants and its state.

- A project is made in the aops screen (the aops service principal makes the folder, gives the maker CAN_MANAGE and
  the participants CAN_EDIT, and makes the schema) or by the organisation making a folder under the root itself. A
  folder made by hand becomes a registry row (and gets its schema) the first time it is used.
- Participants are whoever can edit the folder (folder permissions, groups expanded through SCIM). The project
  manager (CAN_MANAGE on the folder) and admins change them and archive the project.
- The schema `<project catalog>.<ID with - as _>` is owned by the aops service principal; participants get
  USE CATALOG · USE SCHEMA · READ VOLUME only. Team agents keep their versions and UC skills there.
- An archived project takes no new agents and no new deploy requests; archiving and rolling back its agents still work.

Project events go to agent_events under the key `project:<ID>` (agent IDs cannot hold `:`).
"""

from __future__ import annotations

import json
from typing import Any

from .. import projects as rules
from .base import Caller, ServiceError

EDIT_LEVELS = ("CAN_EDIT", "CAN_MANAGE")


def event_key(project_id: str) -> str:
    return f"project:{project_id}"


class ProjectsMixin:
    """Service methods for projects (the registry `projects` table and the project folders)."""

    w: Any
    sql: Any
    config: Any

    # ── settings ────────────────────────────────────────────────────────────

    def project_settings(self) -> dict[str, Any]:
        """Projects root, project catalog (default: the registry's own catalog) and the name pattern, from the settings."""
        body = self.settings()
        return {"root": (body.get("project_root") or rules.DEFAULT_ROOT).rstrip("/"),
                "catalog": body.get("project_catalog") or self.config.catalog,
                "pattern": body.get("project_name_pattern") or None}

    def project_schema(self, project_id: str) -> str:
        return f"{self.project_settings()['catalog']}.{rules.schema_name(project_id)}"

    def agent_placement(self, spec: dict[str, Any], caller: Caller) -> dict[str, Any]:
        """project_id · scope · collaborators for a new agent row, from what the maker chose (kept in SPEC.md)."""
        scope = spec.get("scope") if spec.get("scope") in rules.SCOPES else None
        project = spec.get("project") if scope == "team" else None
        owner = spec.get("owner") or caller.email
        people = [owner] + [p for p in spec.get("collaborators") or [] if p and p != owner]
        return {"project": project or None, "scope": scope, "collab": json.dumps(people if scope == "team" else [owner])}

    # ── reading ─────────────────────────────────────────────────────────────

    def project(self, project_id: str) -> dict[str, Any] | None:
        return self.sql.one(f"SELECT * FROM {self.sql.table('projects')} WHERE project_id = :p", {"p": project_id})

    def project_rows(self) -> list[dict[str, Any]]:
        try:
            return self.sql.run(f"SELECT * FROM {self.sql.table('projects')} ORDER BY project_id")
        except Exception as error:
            if "TABLE_OR_VIEW_NOT_FOUND" in str(error):
                return []  # aops admin setup --only tables not run yet
            raise

    def project_folders(self) -> list[dict[str, Any]]:
        """Folders under the Projects root of every development workspace that takes team agents."""
        root = self.project_settings()["root"]
        out = []
        for ws in self.workspaces().with_role("dev"):
            if not ws.team_agents:
                continue
            try:
                items = list(self.client(ws).workspace.list(root))
            except Exception:
                continue  # no root folder yet in this workspace
            for item in items:
                name = (item.path or "").rsplit("/", 1)[-1]
                kind = getattr(getattr(item, "object_type", None), "value", getattr(item, "object_type", None))
                if kind in ("DIRECTORY", "REPO") and rules.is_project_folder(name):
                    out.append({"name": name, "path": item.path, "object_id": item.object_id, "workspace": ws.name})
        return out

    def list_projects(self) -> list[dict[str, Any]]:
        """Registered projects and folders under the root not registered yet (shown with their key and a warning)."""
        rows = self.project_rows()
        by_object = {str(r.get("folder_object_id")): r for r in rows if r.get("folder_object_id") is not None}
        by_path = {r.get("folder_path"): r for r in rows}
        out = [{**r, "known": True} for r in rows]
        many = self.workspaces().configured
        for folder in self.project_folders():
            known = by_object.get(str(folder["object_id"])) or by_path.get(folder["path"])
            if known:
                if known.get("folder_path") != folder["path"]:  # the folder was renamed or moved: the ID stays
                    next(o for o in out if o["project_id"] == known["project_id"])["folder_path"] = folder["path"]
                continue
            key = rules.key_for(folder["name"], folder["object_id"])
            out.append({"project_id": key, "display_name": folder["name"], "folder_path": folder["path"],
                        "folder_object_id": folder["object_id"], "workspace": folder["workspace"] if many else None, "origin": "folder",
                        "status": "active", "known": False,
                        "warning": None if key == folder["name"] else "이름 규칙에 맞지 않아 바꾼 키를 ID로 씁니다"})
        return out

    def project_or_404(self, project_id: str) -> dict[str, Any]:
        row = self.project(project_id)
        if row:
            return row
        found = next((p for p in self.list_projects() if p["project_id"] == project_id), None)
        if not found:
            raise ServiceError(404, "no_project", f"없는 프로젝트입니다: {project_id}", "aops project list")
        return found

    # ── making ──────────────────────────────────────────────────────────────

    def create_project(self, caller: Caller, project_id: str, display_name: str | None = None,
                       participants: list[str] | None = None) -> dict[str, Any]:
        """A new project from the aops screen: folder, permissions, schema and the registry row."""
        settings = self.project_settings()
        problems = rules.problems(project_id, settings["pattern"])
        if problems:
            raise ServiceError(400, "bad_project_id", "; ".join(problems), "aops project create",
                               data={"suggestion": rules.suggest(project_id)})
        taken = [p["project_id"] for p in self.list_projects()]
        clash = rules.clashes(project_id, taken)
        if clash:
            raise ServiceError(409, "project_exists", f"이미 있는 프로젝트와 이름이 겹칩니다: {clash} (스키마 이름이 같아지는 이름도 겹칩니다)",
                               "aops project create")
        ws = self.require_dev(caller, "aops project create")
        if not ws.team_agents:
            raise ServiceError(409, "no_team_agents", f"{ws.name} 워크스페이스에서는 조직용 에이전트를 만들 수 없습니다 (설정 team_agents)",
                               "aops project create")
        wc = self.client(ws)
        folder = f"{settings['root']}/{project_id}"
        wc.workspace.mkdirs(folder)
        object_id = wc.workspace.get_status(folder).object_id
        try:
            self._set_folder_access(wc, object_id, {caller.email: "CAN_MANAGE", **{p: "CAN_EDIT" for p in participants or [] if p != caller.email}})
            schema = self._ensure_project_schema(project_id, [caller.email] + list(participants or []))
        except Exception:
            try:  # the folder made just now is empty: take it back so the ID can be tried again
                if not list(wc.workspace.list(folder)):
                    wc.workspace.delete(folder)
            except Exception:
                pass
            raise
        row = {"p": project_id, "name": display_name or project_id, "path": folder, "obj": object_id,
               "ws": ws.name if self.workspaces().configured else None, "schema": schema, "by": caller.email}
        self.sql.atomic([
            (f"INSERT INTO {self.sql.table('projects')} (project_id, display_name, folder_path, folder_object_id, workspace, "
             "schema_full_name, policy, origin, status, created_by, created_at, updated_at) VALUES (:p, :name, :path, :obj, :ws, "
             ":schema, NULL, 'aops', 'active', :by, current_timestamp(), current_timestamp())", row),
            self._event_statement(event_key(project_id), None, "project_create", caller.email,
                                  {"folder": folder, "schema": schema, "participants": participants or []}),
        ])
        return self.project(project_id) or {**row, "project_id": project_id}

    def ensure_project(self, caller: Caller, project_id: str) -> dict[str, Any]:
        """The registry row of a project; a folder made by hand gets its row and schema the first time it is used."""
        row = self.project(project_id)
        if row:
            return row
        found = next((p for p in self.list_projects() if p["project_id"] == project_id and not p.get("known")), None)
        if not found:
            raise ServiceError(404, "no_project", f"없는 프로젝트입니다: {project_id}", "aops project list")
        schema = self._ensure_project_schema(project_id, [])
        self.sql.atomic([
            (f"INSERT INTO {self.sql.table('projects')} (project_id, display_name, folder_path, folder_object_id, workspace, "
             "schema_full_name, policy, origin, status, created_by, created_at, updated_at) VALUES (:p, :name, :path, :obj, :ws, "
             ":schema, NULL, 'folder', 'active', :by, current_timestamp(), current_timestamp())",
             {"p": project_id, "name": found["display_name"], "path": found["folder_path"], "obj": found["folder_object_id"],
              "ws": found["workspace"] if self.workspaces().configured else None, "schema": schema, "by": caller.email}),
            self._event_statement(event_key(project_id), None, "project_create", caller.email,
                                  {"folder": found["folder_path"], "schema": schema, "origin": "folder"}),
        ])
        return self.project(project_id) or found

    def _ensure_project_schema(self, project_id: str, readers: list[str]) -> str:
        """The project schema, owned by the aops service principal; readers get USE CATALOG · USE SCHEMA · READ VOLUME.
        On an organisation catalog where the schema is there already and owned by someone else, it warns (they could
        delete version files) but goes on."""
        full = self.project_schema(project_id)
        catalog = full.split(".")[0]
        self.sql.run(f"CREATE SCHEMA IF NOT EXISTS {full} COMMENT 'aops 프로젝트 {project_id}: 조직용 에이전트의 버전 파일과 UC 스킬. "
                     "쓰기는 aops 서비스 주체만'")
        self._grant_project_readers(catalog, full, readers)
        return full

    def _grant_project_readers(self, catalog: str, schema: str, readers: list[str], revoke: bool = False) -> None:
        verb, to = ("REVOKE", "FROM") if revoke else ("GRANT", "TO")
        for who in readers:
            principal = who.split(":", 1)[1] if who.startswith(("group:", "user:")) else who
            if not revoke:
                try:  # USE CATALOG is the catalog owner's to give; people usually have it already
                    self.sql.run(f"GRANT USE CATALOG ON CATALOG {catalog} TO `{principal}`")
                except Exception as error:
                    if "PERMISSION_DENIED" not in str(error) and "MANAGE" not in str(error):
                        raise
            self.sql.run(f"{verb} USE SCHEMA, READ VOLUME ON SCHEMA {schema} {to} `{principal}`")

    # ── participants ────────────────────────────────────────────────────────

    def _set_folder_access(self, wc: Any, object_id: Any, levels: dict[str, str]) -> None:
        from databricks.sdk.service.workspace import WorkspaceObjectAccessControlRequest, WorkspaceObjectPermissionLevel

        acl = []
        for who, level in levels.items():
            group = who.startswith("group:")
            name = who.split(":", 1)[1] if ":" in who else who
            acl.append(WorkspaceObjectAccessControlRequest(group_name=name if group else None, user_name=None if group else name,
                                                           permission_level=WorkspaceObjectPermissionLevel(level)))
        if acl:
            wc.workspace.update_permissions("directories", str(object_id), access_control_list=acl)

    def participants(self, project_id: str) -> list[dict[str, Any]]:
        """Who can edit the project folder (inherited permissions included), groups with their members."""
        project = self.project_or_404(project_id)
        wc = self.client(project.get("workspace"))
        perms = wc.workspace.get_permissions("directories", str(project["folder_object_id"]))
        out = []
        for entry in perms.access_control_list or []:
            if getattr(entry, "service_principal_name", None) and not (entry.user_name or entry.group_name):
                continue  # the aops service principal (and other services) manage the folder; they are not participants
            levels = {getattr(p.permission_level, "value", p.permission_level) for p in entry.all_permissions or []}
            if not levels & set(EDIT_LEVELS):
                continue
            level = "CAN_MANAGE" if "CAN_MANAGE" in levels else "CAN_EDIT"
            if entry.group_name:
                if entry.group_name in ("admins",):
                    continue
                members = self._group_members(wc, entry.group_name)
                out.append({"principal": f"group:{entry.group_name}", "level": level, "members": members})
            elif entry.user_name or entry.service_principal_name:
                out.append({"principal": entry.user_name or entry.service_principal_name, "level": level})
        return out

    def _group_members(self, wc: Any, group: str) -> list[str]:
        try:
            found = list(wc.groups.list(filter=f'displayName eq "{group}"', attributes="members"))
            return sorted(m.display for g in found for m in (g.members or []) if m.display)
        except Exception:
            return []

    def editors(self, project_id: str) -> set[str]:
        """Everyone who can edit the project folder (group members spelled out)."""
        out: set[str] = set()
        for p in self.participants(project_id):
            if p["principal"].startswith("group:"):
                out.update(p.get("members") or [])
            else:
                out.add(p["principal"])
        return out

    def _require_project_manager(self, caller: Caller, project_id: str, command: str) -> dict[str, Any]:
        from .service import is_admin

        project = self.project_or_404(project_id)
        if is_admin(caller):
            return project
        managers = {p["principal"] for p in self.participants(project_id) if p["level"] == "CAN_MANAGE"}
        if caller.email in managers or any(f"group:{g}" in managers for g in caller.groups):
            return project
        raise ServiceError(403, "not_project_manager", "프로젝트 폴더에 CAN_MANAGE가 있는 사람과 관리자만 할 수 있습니다", command)

    def set_participants(self, caller: Caller, project_id: str, add: list[str] | None = None,
                         remove: list[str] | None = None) -> list[dict[str, Any]]:
        project = self._require_project_manager(caller, project_id, "aops project participants")
        project = self.ensure_project(caller, project["project_id"])
        wc = self.client(project.get("workspace"))
        self._set_folder_access(wc, project["folder_object_id"], {p: "CAN_EDIT" for p in add or []})
        if remove:
            from databricks.sdk.service.workspace import WorkspaceObjectAccessControlRequest

            kept = [e for e in self.participants(project_id) if e["principal"] not in remove and e["principal"] not in
                    {f"user:{r}" for r in remove}]
            acl = [WorkspaceObjectAccessControlRequest(group_name=e["principal"][6:] if e["principal"].startswith("group:") else None,
                                                       user_name=None if e["principal"].startswith("group:") else e["principal"],
                                                       permission_level=e["level"]) for e in kept]
            wc.workspace.set_permissions("directories", str(project["folder_object_id"]), access_control_list=acl)
        catalog, schema = project["schema_full_name"].split(".")[0], project["schema_full_name"]
        self._grant_project_readers(catalog, schema, add or [])
        self._grant_project_readers(catalog, schema, remove or [], revoke=True)
        self.event(event_key(project_id), None, "participants", caller.email, {"add": add or [], "remove": remove or []})
        return self.participants(project_id)

    # ── archive ─────────────────────────────────────────────────────────────

    def set_project_status(self, caller: Caller, project_id: str, archived: bool) -> dict[str, Any]:
        self._require_project_manager(caller, project_id, "aops project archive")
        project = self.ensure_project(caller, project_id)
        status = "archived" if archived else "active"
        self.sql.atomic([
            (f"UPDATE {self.sql.table('projects')} SET status = :s, updated_at = current_timestamp() WHERE project_id = :p",
             {"s": status, "p": project["project_id"]}),
            self._event_statement(event_key(project_id), None, "project_archive" if archived else "project_unarchive", caller.email, {}),
        ])
        return self.project(project_id) or {**project, "status": status}

    @staticmethod
    def allowed_policies(project: dict[str, Any]) -> list[str]:
        """The policies the project's agents may be made with: its default first, then the others it allows."""
        default = project.get("policy") or "default"
        raw = project.get("allowed_policies")
        allowed = json.loads(raw) if isinstance(raw, str) else list(raw or [])
        return [default] + [p for p in allowed if p and p != default]

    def assign_policy(self, caller: Caller, project_id: str, policy: str | None, allowed: list[str] | None = None) -> dict[str, Any]:
        """The project's default policy and the others its agents may choose. Policies are made by admins; the project
        manager (CAN_MANAGE on the folder) and admins choose among them."""
        names = set(self.policy_names()) | {"default"}
        policy = (policy or "").strip() or "default"
        for name in [policy, *(allowed or [])]:  # the names first: a policy that is not there is the clearest answer
            if name and name.strip() not in names:
                raise ServiceError(404, "no_such_policy", f"그런 정책이 없습니다: {name}. 관리자가 [정책]에서 먼저 만듭니다", "aops project policy")
        self._require_project_manager(caller, project_id, "aops project policy")
        chosen = [p.strip() for p in (allowed if allowed is not None else self.allowed_policies(self.project_or_404(project_id))) if p and p.strip()]
        chosen = [policy] + [p for p in dict.fromkeys(chosen) if p != policy]
        project = self.ensure_project(caller, project_id)
        self.sql.atomic([
            (f"UPDATE {self.sql.table('projects')} SET policy = :pol, allowed_policies = from_json(:al, 'array<string>'), "
             "updated_at = current_timestamp() WHERE project_id = :p",
             {"pol": None if policy == "default" else policy, "al": json.dumps(chosen), "p": project["project_id"]}),
            self._event_statement(event_key(project_id), None, "policy_assign", caller.email, {"policy": policy, "allowed": chosen}),
        ])
        return self.project(project_id) or {**project, "policy": policy, "allowed_policies": chosen}

    def check_policy_choice(self, project_id: str | None, policy: str | None) -> str:
        """The policy a new team agent is made with: the one asked for if its project allows it, else the project's default."""
        project = self.project_or_404(project_id) if project_id else {}
        allowed = self.allowed_policies(project)
        if not policy:
            return allowed[0]
        if policy not in allowed:
            raise ServiceError(409, "policy_not_allowed", f"이 프로젝트가 허용하지 않은 정책입니다: {policy}. 고를 수 있는 것: {', '.join(allowed)}",
                               "aops init")
        return policy

    def record_agent_policy(self, agent_id: str, policy: str) -> None:
        self.sql.run(f"UPDATE {self.sql.table('agents')} SET policy = :pol WHERE agent_id = :a", {"pol": policy, "a": agent_id})

    def set_agent_policy(self, caller: Caller, agent_id: str, policy: str) -> dict[str, Any]:
        """Change a team agent's policy to another its project allows: the project manager and admins. A request in
        progress keeps the policy version it started with."""
        agent = self.agent(agent_id)  # type: ignore[attr-defined]
        if not agent:
            raise ServiceError(404, "not_found", f"등록된 에이전트가 아닙니다: {agent_id}", "aops project policy")
        if agent.get("scope") == "personal" or not agent.get("project_id"):
            raise ServiceError(409, "personal_agent", "개인용 에이전트는 조직 기본 정책을 따릅니다", "aops project policy")
        self._require_project_manager(caller, agent["project_id"], "aops project policy")
        chosen = self.check_policy_choice(agent["project_id"], policy)
        before = self.policy_name_for(agent)  # type: ignore[attr-defined]
        self.sql.atomic([
            (f"UPDATE {self.sql.table('agents')} SET policy = :pol, updated_at = current_timestamp() WHERE agent_id = :a", {"pol": chosen, "a": agent_id}),
            self._event_statement(agent_id, None, "policy_change", caller.email, {"before": before, "after": chosen}),
        ])
        return {"agent_id": agent_id, "policy": chosen, "before": before}

    # ── team agents ─────────────────────────────────────────────────────────

    def team_agent_project(self, caller: Caller, project_id: str | None, command: str) -> dict[str, Any]:
        """The project a new team agent goes into: it must exist, be active, and sit in a workspace that takes team agents."""
        if not project_id:
            raise ServiceError(400, "no_project", "조직용 에이전트는 프로젝트를 골라야 합니다", command)
        ws = self.require_dev(caller, command)
        if not ws.team_agents:
            raise ServiceError(409, "no_team_agents", f"{ws.name} 워크스페이스에서는 조직용 에이전트를 만들 수 없습니다. "
                               "개인용으로 만들거나 조직용을 받는 개발 워크스페이스에서 만드세요", command)
        project = self.ensure_project(caller, project_id)
        if project.get("status") == "archived":
            raise ServiceError(409, "project_archived", f"보관한 프로젝트에는 새 에이전트를 만들 수 없습니다: {project_id}", command)
        if self.workspaces().configured and project.get("workspace") and project["workspace"] != ws.name:
            raise ServiceError(409, "other_workspace", f"이 프로젝트는 {project['workspace']} 워크스페이스에 있습니다", command)
        return project

    def team_collaborators(self, caller: Caller, project_id: str, collaborators: list[str] | None, command: str) -> list[str]:
        """The maker first, then the other collaborators, who must be participants of the project."""
        others = [c for c in dict.fromkeys(collaborators or []) if c and c != caller.email]
        if others:
            editors = self.editors(project_id)
            outside = [c for c in others if c not in editors]
            if outside:
                raise ServiceError(400, "not_participant", f"협업자는 프로젝트 참여자 중에서 고릅니다: {', '.join(outside)}", command)
        return [caller.email] + others
