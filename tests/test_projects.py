from aops import projects


def test_name_rules():
    assert projects.problems("proj-hr-team1-0001") == []
    assert projects.problems("hr_team") == []
    for bad in ("ab", "1proj", "Proj-hr", "proj-hr-", "proj hr", "프로젝트", "a" * 64):
        assert projects.problems(bad), bad
    assert projects.problems("hr-team", pattern=r"proj-[a-z]+-[a-z0-9]+-\d{4}")
    assert not projects.problems("proj-hr-team1-0001", pattern=r"proj-[a-z]+-[a-z0-9]+-\d{4}")


def test_schema_name_and_clashes():
    assert projects.schema_name("proj-hr-team1-0001") == "proj_hr_team1_0001"
    assert projects.clashes("proj_hr", ["proj-hr", "other"]) == "proj-hr"     # same schema name
    assert projects.clashes("proj-hr", ["proj-hr"]) == "proj-hr"
    assert projects.clashes("proj-sales", ["proj-hr"]) is None


def test_folders_made_by_hand_get_a_key():
    assert projects.key_for("proj-hr") == "proj-hr"
    assert projects.key_for("HR Team 1") == "hr-team-1"
    assert projects.key_for("인사팀", object_id=123456789012) == "proj-56789012"
    assert projects.key_for("ab", object_id="9") == "proj-9"
    assert not projects.is_project_folder("_aops") and not projects.is_project_folder(".trash")
    assert projects.is_project_folder("proj-hr")
    assert projects.suggest("HR Team") == "proj-hr-team"


# ── the service side (fakes, no Databricks) ─────────────────────────────────

import json  # noqa: E402
from types import SimpleNamespace  # noqa: E402

import pytest  # noqa: E402

pytest.importorskip("databricks.sdk")

from aops.dbx.base import Caller, ServiceError  # noqa: E402
from aops.dbx.service import Service  # noqa: E402
from aops.workspaces import Workspaces  # noqa: E402

HOME = "https://home.example.com"


class Sql:
    def __init__(self, rows=None):
        self.rows = rows or {}
        self.statements = []

    def table(self, name):
        return f"c.s.{name}"

    def one(self, statement, params=None):
        if "FROM c.s.projects" in statement:
            return self.rows.get((params or {}).get("p"))
        return None

    def run(self, statement, params=None):
        self.statements.append(statement)
        return list(self.rows.values()) if "FROM c.s.projects" in statement else []

    def atomic(self, statements):
        self.statements.extend(f"{s} {p}" for s, p in statements)


def service(policy=None, rows=None, folders=()):
    svc = object.__new__(Service)
    svc.config = SimpleNamespace(catalog="c", schema="s", registry="c.s")
    svc.sql = Sql(rows)
    svc.policy = lambda name=None: (1, dict(policy or {}))
    svc.settings = lambda: svc.policy()[1]  # tests keep settings and rules in one dict
    spaces = Workspaces.from_policy(policy, HOME)
    svc.workspaces = lambda: spaces
    svc.w = SimpleNamespace(config=SimpleNamespace(host=HOME))
    svc.project_folders = lambda: list(folders)
    return svc


ME = Caller("me@x.com", "tok", [])


def test_new_project_names_are_checked_before_anything_is_made():
    svc = service(rows={"proj-hr": {"project_id": "proj-hr", "status": "active"}})
    with pytest.raises(ServiceError) as bad:
        svc.create_project(ME, "HR Team")
    assert bad.value.status == 400 and bad.value.data["suggestion"] == "proj-hr-team"
    with pytest.raises(ServiceError) as clash:
        svc.create_project(ME, "proj_hr")          # same schema name as proj-hr
    assert clash.value.status == 409


def test_team_agents_only_where_the_workspace_takes_them():
    policy = {"workspaces": {"mine": {"host": HOME}}, "roles": {"dev": [{"workspace": "mine"}]}}
    svc = service(policy, rows={"proj-hr": {"project_id": "proj-hr", "status": "active"}})
    with pytest.raises(ServiceError) as no:
        svc.team_agent_project(ME, "proj-hr", "aops init")
    assert no.value.code == "no_team_agents"
    archived = service(rows={"proj-hr": {"project_id": "proj-hr", "status": "archived"}})
    with pytest.raises(ServiceError) as closed:
        archived.team_agent_project(ME, "proj-hr", "aops init")
    assert closed.value.code == "project_archived"
    assert service(rows={"proj-hr": {"project_id": "proj-hr", "status": "active"}}).team_agent_project(ME, "proj-hr", "x")["project_id"] == "proj-hr"


def test_folders_made_by_hand_are_listed_with_a_key():
    svc = service(folders=[{"name": "HR Team", "path": "/Workspace/aops/projects/HR Team", "object_id": 77, "workspace": "home"},
                           {"name": "proj-ok", "path": "/Workspace/aops/projects/proj-ok", "object_id": 78, "workspace": "home"}])
    listed = {p["project_id"]: p for p in svc.list_projects()}
    assert listed["hr-team"]["warning"] and not listed["hr-team"]["known"]
    assert listed["proj-ok"]["warning"] is None


def test_placement_of_a_new_agent_row():
    svc = service()
    team = svc.agent_placement({"scope": "team", "project": "proj-hr", "collaborators": ["kim@x.com"]}, ME)
    assert team["project"] == "proj-hr" and team["scope"] == "team" and json.loads(team["collab"]) == ["me@x.com", "kim@x.com"]
    personal = svc.agent_placement({"scope": "personal", "project": "proj-hr"}, ME)
    assert personal["project"] is None and json.loads(personal["collab"]) == ["me@x.com"]
    assert svc.agent_placement({}, ME)["scope"] is None      # an agent from before projects


def test_team_agent_goes_into_the_project_folder_and_collaborators_are_participants(monkeypatch):
    svc = service(rows={"proj-hr": {"project_id": "proj-hr", "status": "active", "folder_path": "/Workspace/aops/projects/proj-hr"}})
    svc.agent = lambda name: None
    svc.editors = lambda project_id: {"me@x.com", "kim@x.com"}
    made = []
    svc._status = lambda caller, path: None
    svc._user_api = lambda caller, method, path, body, what, **kw: made.append((path, body)) or {}
    svc.workspace_links = lambda caller, target, kept: {"workspace_path": target}
    svc._event_statement = lambda *a: ("event", {})
    with pytest.raises(ServiceError) as outside:
        svc.create_in_workspace(ME, "skill", "hr-bot", {"SPEC.md": b"x"}, {}, scope="team", project_id="proj-hr", collaborators=["lee@x.com"])
    assert outside.value.code == "not_participant"
    row = svc.create_in_workspace(ME, "skill", "hr-bot", {"SPEC.md": b"x"}, {}, scope="team", project_id="proj-hr", collaborators=["kim@x.com"])
    assert row["workspace_path"] == "/Workspace/aops/projects/proj-hr/hr-bot" and row["scope"] == "team" and row["project"] == "proj-hr"


def _zip(spec_lines):
    import io
    import zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("aops.toml", 'name = "hr-bot"\nharness = "claude"\n')
        z.writestr("SPEC.md", "---\n" + "\n".join(spec_lines) + "\n---\n")
        z.writestr("agent/instructions.md", "hi")
        z.writestr("agent/skills/faq/SKILL.md", "---\nname: faq\ndescription: x\n---\n")
    return buf.getvalue()


def registering(agent):
    svc = service(rows={"proj-hr": {"project_id": "proj-hr", "status": "active", "schema_full_name": "pc.proj_hr"}})
    svc.agent = lambda agent_id: agent
    svc.versions = lambda agent_id: []
    uploads = []
    svc.w.files = SimpleNamespace(upload=lambda path, data, overwrite=False: uploads.append(path), delete=lambda path: None)
    svc._event_statement = lambda *a: ("event", {})
    svc.set_version_note = lambda *a: None
    svc.version = lambda agent_id, v: {"version": v}
    svc.version_skills = lambda agent_id, v: []
    svc.sync_git = lambda *a, **k: None
    return svc, uploads


def test_personal_agents_are_not_registered():
    svc, _ = registering({"agent_id": "hr-bot", "owner": "me@x.com", "scope": "personal", "build_type": "skill"})
    with pytest.raises(ServiceError) as personal:
        svc.register(ME, "hr-bot", _zip(["agent_id: hr-bot", "build_type: skill"]))
    assert personal.value.code == "personal_agent"


def test_team_versions_and_uc_skills_live_in_the_project_schema():
    svc, uploads = registering({"agent_id": "hr-bot", "owner": "boss@x.com", "scope": "team", "project_id": "proj-hr",
                                "build_type": "skill", "collaborators": ["me@x.com"]})
    svc.register(ME, "hr-bot", _zip(["agent_id: hr-bot", "build_type: skill"]))   # a collaborator, not the owner
    assert uploads == ["/Volumes/pc/proj_hr/hr-bot/1.0.0.zip"]
    assert any("CREATE VOLUME IF NOT EXISTS pc.proj_hr.`hr-bot`" in s for s in svc.sql.statements)
    assert any("pc.proj_hr.hr-bot__faq" in s for s in svc.sql.statements)    # the UC skill it will be, same schema
    stranger = Caller("x@x.com", "tok", [])
    with pytest.raises(ServiceError) as no:
        svc.register(stranger, "hr-bot", _zip(["agent_id: hr-bot", "build_type: skill"]))
    assert no.value.code == "not_collaborator"


def test_archived_projects_take_no_new_deploy_requests():
    svc = service(rows={"proj-hr": {"project_id": "proj-hr", "status": "archived"}})
    agent = {"agent_id": "hr-bot", "owner": "me@x.com", "scope": "team", "project_id": "proj-hr", "build_type": "skill"}
    svc._agent_or_404 = lambda agent_id: agent
    with pytest.raises(ServiceError) as closed:
        svc.request_deploy(ME, "hr-bot", "1.2.0")
    assert closed.value.code == "project_archived"
