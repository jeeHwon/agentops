"""Policies per project, apart from the install's settings."""

import json

import pytest

pytest.importorskip("databricks.sdk")  # the dbx extra

from aops.dbx.service import Caller, Service, ServiceError, check_policy_changes  # noqa: E402

ADMIN = Caller("admin@x.com", groups=["admins"])


class Rows:
    """The policies table: rows {policy_version, status, body, name}."""

    def __init__(self, rows):
        self.rows = rows
        self.written = []

    def table(self, name):
        return f"c.s.{name}"

    def run(self, statement, params=None):
        return [dict(r, body=json.dumps(r["body"])) for r in self.rows]

    def one(self, statement, params=None):
        params = params or {}
        if "policy_version = :v" in statement:
            hit = [r for r in self.rows if r["policy_version"] == params["v"]]
        else:
            hit = [r for r in self.rows if r["status"] == "active" and (r.get("name") or "default") == params.get("n", "default")]
        hit.sort(key=lambda r: -r["policy_version"])
        return dict(hit[0], body=json.dumps(hit[0]["body"])) if hit else None

    def atomic(self, statements):
        self.written.append(statements)


def service(rows, projects=None):
    svc = object.__new__(Service)
    svc.sql = Rows(rows)
    svc.project = lambda project_id: (projects or {}).get(project_id)
    svc.agent = lambda agent_id: None
    return svc


ROWS = [
    {"policy_version": 1, "status": "active", "name": None,
     "body": {"approval_mode": "required", "git": {"connection": "c", "owner": "o"}, "project_root": "/Workspace/Projects"}},
    {"policy_version": 2, "status": "active", "name": "auto-deploy", "body": {"approval_mode": "auto"}},
]


def test_settings_of_an_older_registry_are_read_from_its_one_policy():
    svc = service(ROWS)
    assert svc.settings()["git"] == {"connection": "c", "owner": "o"} and svc.settings()["project_root"] == "/Workspace/Projects"
    version, rules = svc.policy()
    assert version == 1 and rules["approval_mode"] == "required" and "git" not in rules and "project_root" not in rules


def test_a_project_follows_its_policy_and_personal_agents_the_default():
    svc = service(ROWS, {"proj-a": {"policy": "auto-deploy"}, "proj-b": {"policy": None}})
    assert svc.policy_for({"scope": "team", "project_id": "proj-a"}) [1]["approval_mode"] == "auto"
    assert svc.policy_for({"scope": "team", "project_id": "proj-b"})[1]["approval_mode"] == "required"
    assert svc.policy_for({"scope": "personal", "project_id": "proj-a"})[1]["approval_mode"] == "required"
    assert svc.policy("gone")[0] == 1  # a name that is not there falls back to the default
    assert svc.policy_at(2)["approval_mode"] == "auto" and svc.policy_at(2)["name"] == "auto-deploy"


def test_a_new_named_policy_starts_from_the_defaults():
    svc = service(ROWS)
    svc.set_policy(ADMIN, {"approval_mode": "optional", "separation": "no_team"}, "strict")
    (retire, insert), = svc.sql.written
    assert insert[1]["n"] == "strict" and insert[1]["v"] == 3
    assert insert[1]["b"]["approval_mode"] == "optional" and insert[1]["b"]["validation_mode"] == "mandatory"
    with pytest.raises(ServiceError):
        svc.set_policy(ADMIN, {"approval_mode": "auto"}, "Bad Name")
    with pytest.raises(ServiceError) as error:
        svc.set_policy(Caller("dev@x.com"), {"approval_mode": "auto"}, "strict")
    assert error.value.status == 403


def test_settings_are_not_policy():
    with pytest.raises(ServiceError) as error:
        check_policy_changes({"git": {}})
    assert "설정" in error.value.message
    with pytest.raises(ServiceError):
        check_policy_changes({"separation": "anyone"})
    assert check_policy_changes({"required_approvals": 0})["required_approvals"] == 1


def test_only_policies_that_exist_are_assigned():
    svc = service(ROWS)
    with pytest.raises(ServiceError) as error:
        svc.assign_policy(ADMIN, "proj-a", "strict")
    assert error.value.code == "no_such_policy"
    assert svc.policy_names() == ["default", "auto-deploy"]


def test_the_policy_piece_of_the_review_prompt():
    from aops.dbx import review

    policy = {"name": "strict", "spec_required": {"owner_group": None}, "code_tools": ["uc_function:main.*"],
              "review_checklist": "- hr_terms: 인사 용어집의 표현을 쓴다\n아무 말"}
    piece = review.policy_piece(policy, 7, {"data_sensitivity": "personal", "owner": "a@x.com"}, "code")
    ids = [i["id"] for i in review.checklist(piece["body"])]
    assert piece["version"] == 7 and ids == ["spec_matches_content", "policy_tools_models", "hr_terms"]
    assert "data_sensitivity: personal" in piece["body"] and "owner_group: 값이 있어야 함" in piece["body"]
    assert "policy_tools_models" not in review.policy_piece(policy, 7, {}, "skill")["body"]
    with pytest.raises(ServiceError):
        check_policy_changes({"review_checklist": "항목 없음"})


def test_declared_tools_must_be_there_for_the_production_deploy():
    from types import SimpleNamespace

    toml = (b'[[tools]]\nid = "f"\nsource = { kind = "uc_function", function = "main.hr.lookup" }\n'
            b'[[tools]]\nid = "u"\nauth = "user"\nsource = { kind = "uc_function", function = "main.hr.mine" }\n')

    def get(name):
        if name != "main.hr.ok":
            raise LookupError(name)

    svc = object.__new__(Service)
    svc.target_of = lambda spec, kind: None
    svc.client = lambda place: SimpleNamespace(functions=SimpleNamespace(get=get), genie=SimpleNamespace(get_space=get))
    step = svc.tool_access_step({"agent.toml": toml}, {})
    assert step["status"] == "failed" and "main.hr.lookup" in step["detail"] and "main.hr.mine" not in step["detail"]  # user auth: not granted
    assert svc.tool_access_step({"agent.toml": toml.replace(b"main.hr.lookup", b"main.hr.ok")}, {})["status"] == "passed"


def test_a_personal_agent_is_evaluated_on_a_snapshot_of_its_folder():
    from types import SimpleNamespace

    svc = object.__new__(Service)
    svc.config = SimpleNamespace(registry="c.s")
    svc.sql = Rows([])
    svc.sql.run = lambda statement, params=None: []
    uploaded = []
    svc.w = SimpleNamespace(files=SimpleNamespace(upload=lambda path, data, overwrite: uploaded.append(path)))
    svc._agent_or_404 = lambda agent_id: {"agent_id": "mine", "owner": "me@x.com", "scope": "personal"}
    svc.agent_workspace = lambda agent_id: {"workspace_path": "/Workspace/Users/me@x.com/aops/mine"}
    svc.read_workspace_folder = lambda caller, path, agent_id: ([("SPEC.md", b"---\nagent_id: mine\n---\n")], [])
    started = []
    svc._start_run = lambda caller, agent_id, version, sha: started.append((version, sha)) or {}
    svc.start_evaluation(Caller("me@x.com"), "mine")
    assert started[0][0] == "snapshot" and uploaded == [f"/Volumes/c/s/mine/checks/{started[0][1]}.zip"]


def test_a_team_agent_follows_the_policy_it_was_made_with_else_its_projects_default():
    projects = {"proj-a": {"project_id": "proj-a", "policy": "auto-deploy", "allowed_policies": '["auto-deploy", "default"]'}}
    svc = service(ROWS, projects)
    assert svc.allowed_policies(projects["proj-a"]) == ["auto-deploy", "default"]
    assert svc.allowed_policies({"policy": None, "allowed_policies": None}) == ["default"]
    assert svc.policy_name_for({"project_id": "proj-a", "scope": "team", "policy": "default"}) == "default"
    assert svc.policy_name_for({"project_id": "proj-a", "scope": "team", "policy": None}) == "auto-deploy"
    assert svc.policy_name_for({"project_id": "proj-a", "scope": "personal", "policy": "auto-deploy"}) == "default"


def test_a_new_agent_chooses_among_the_policies_its_project_allows():
    projects = {"proj-a": {"project_id": "proj-a", "policy": "auto-deploy", "allowed_policies": '["auto-deploy", "default"]'}}
    svc = service(ROWS, projects)
    svc.project_or_404 = lambda project_id: projects[project_id]
    assert svc.check_policy_choice("proj-a", None) == "auto-deploy"  # the project's default, chosen beforehand
    assert svc.check_policy_choice("proj-a", "default") == "default"
    with pytest.raises(ServiceError) as error:
        svc.check_policy_choice("proj-a", "strict")
    assert error.value.code == "policy_not_allowed"
