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
