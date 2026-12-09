"""Archiving an agent: nothing deleted, production taken down after approval; requests from Genie Code refused."""

import json
from types import SimpleNamespace

import pytest

pytest.importorskip("databricks.sdk")  # the dbx extra

from aops.dbx.service import DEFAULT_POLICY, Caller, Service, ServiceError, skills_unavailable  # noqa: E402
from test_service import FakeSql  # noqa: E402

AGENT = {"agent_id": "a", "owner": "dev@x.com", "owner_group": None, "build_type": "code", "lifecycle": "production",
         "collaborators": json.dumps(["mate@x.com"]), "spec": json.dumps({}), "scope": "team", "project_id": "p"}


def service(agent=None, production=None):
    svc = object.__new__(Service)
    svc.sql = FakeSql()
    svc.sql.update = lambda statement, params=None: svc.sql.statements.append((statement, params or {})) or 1
    row = dict(agent or AGENT)
    svc._agent_or_404 = lambda agent_id: row
    svc.agent = lambda agent_id: row
    svc.production = lambda agent_id: production
    svc._open_gate = lambda agent_id: None
    svc.policy_for = lambda agent: (3, {**DEFAULT_POLICY, "name": "default"})
    svc.gate = lambda gate_id: {"gate_id": gate_id, "agent_id": "a", "version": "1.0.0", "requester": "dev@x.com", "action": "archive",
                                "decision": "pending_approval", "reason": None}
    return svc


def test_nothing_in_production_is_archived_at_once():
    svc = service(production=None)
    row = svc.request_archive(Caller("mate@x.com"), "a", "종료")
    assert row["status"] == "archived" and row["gate"] is None
    assert any("lifecycle = 'archived'" in s for s, _ in svc.sql.statements)
    with pytest.raises(ServiceError) as error:
        svc.request_archive(Caller("other@x.com"), "a")
    assert error.value.code == "not_collaborator"


def test_in_production_it_is_a_request_and_approval_stops_the_app():
    svc = service(production={"current_version": "1.0.0", "target": "agent-bricks-a", "workspace": None})
    after = []
    svc._after_gate = lambda gate_id, run_id: after.append(gate_id)
    row = svc.request_archive(Caller("dev@x.com"), "a", "종료")
    assert row["status"] == "requested" and after
    insert = next(p for s, p in svc.sql.statements if "INSERT INTO c.s.release_gates" in s)
    assert "'archive')" in next(s for s, _ in svc.sql.statements if "INSERT INTO c.s.release_gates" in s) and insert["v"] == "1.0.0"
    stopped = []
    svc.client = lambda where: SimpleNamespace(apps=SimpleNamespace(stop=stopped.append))
    svc.event = lambda *a: None
    svc._approved(svc.gate("g"), "boss@x.com")
    assert stopped == ["agent-bricks-a"] and any("lifecycle = 'archived'" in s for s, _ in svc.sql.statements)


def test_an_archived_agent_takes_no_new_work_and_unarchives():
    svc = service({**AGENT, "lifecycle": "archived"})
    with pytest.raises(ServiceError) as error:
        svc.request_deploy(Caller("dev@x.com"), "a", "1.0.0")
    assert error.value.code == "agent_archived"
    with pytest.raises(ServiceError):
        svc.load(Caller("dev@x.com"), "a")
    assert svc.unarchive(Caller("mate@x.com"), "a")["status"] == "registered"
    assert any("lifecycle = 'registered'" in s for s, _ in svc.sql.statements)


def test_genie_code_does_not_request_deploys_or_grant():
    svc = service()
    notebook = Caller("dev@x.com", via="notebook")
    for call in (lambda: svc.request_deploy(notebook, "a"), lambda: svc.promote(notebook, "a", ["group:g"]),
                 lambda: svc.request_archive(notebook, "a")):
        with pytest.raises(ServiceError) as error:
            call()
        assert error.value.code == "use_the_button"


def test_uc_skills_that_cannot_be_used_mean_registry_only():
    assert skills_unavailable(RuntimeError("FEATURE_DISABLED: Enhanced Unity AI Gateway is not enabled"))
    assert not skills_unavailable(RuntimeError("PERMISSION_DENIED"))
