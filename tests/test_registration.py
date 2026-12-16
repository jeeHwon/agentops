"""Registration of a team agent: the latest version seen, the changed files, an owner or approver change, no-code."""

import io
import json
from types import SimpleNamespace

import pytest

pytest.importorskip("databricks.sdk")  # the dbx extra

from aops import init, package  # noqa: E402
from aops.dbx import nocode  # noqa: E402
from aops.dbx.service import Caller, Service, ServiceError, changed_files, owner_change  # noqa: E402
from test_service import FakeSql  # noqa: E402

OWNER = "dev@x.com"


def zip_of(files):
    return package.build_entries([(rel, data, 0o644) for rel, data in sorted(files.items())]).data


def service(tmp_path, agent=None, previous=None, approvers=None, edit=None):
    """A service with one team agent folder to register; `previous`: the files of the registered 1.0.0."""
    project = init.create(tmp_path, "agent-x", edition="dbx", scope="team", project="proj-x", approvers=approvers)
    if edit:
        (project.root / edit[0]).write_text(edit[1], encoding="utf-8")
    data = package.build(project).data
    store = {"/Volumes/c/s/agent-x/1.0.0.zip": zip_of(previous)} if previous else {}
    svc = object.__new__(Service)
    svc.config = SimpleNamespace(registry="c.s", catalog="c", schema="s")
    svc.ensure_project = lambda caller, project_id: {"schema_full_name": "c.s"}
    svc.sql = FakeSql()
    svc.w = SimpleNamespace(files=SimpleNamespace(upload=lambda *a, **k: None, delete=lambda p: None,
                                                  download=lambda p: SimpleNamespace(contents=io.BytesIO(store[p]))))
    svc.agent = lambda agent_id: agent
    svc.versions = lambda agent_id: ([{"version": "1.0.0", "source_sha256": "old", "artifact_path": "/Volumes/c/s/agent-x/1.0.0.zip"}]
                                     if agent else [])
    svc.version = lambda agent_id, v: {"version": v}
    svc.version_skills = lambda agent_id, v: []
    return svc, data


AGENT = {"agent_id": "agent-x", "owner": OWNER, "owner_group": None, "build_type": "skill", "scope": "team",
         "project_id": "proj-x", "collaborators": json.dumps(["mate@x.com"]), "spec": json.dumps({})}


def test_someone_elses_registration_in_between_stops_it(tmp_path):
    svc, data = service(tmp_path, AGENT)
    with pytest.raises(ServiceError) as error:
        svc.register(Caller(OWNER), "agent-x", data, base_version="")
    assert error.value.code == "stale_base" and error.value.data == {"latest_version": "1.0.0"}
    assert svc.register(Caller(OWNER), "agent-x", data, base_version="1.0.0")["version"] == "1.1.0"


def test_the_plan_lists_the_changed_files_and_writes_nothing(tmp_path):
    first, _ = service(tmp_path / "a")
    before = package.read(service(tmp_path / "b")[1])
    svc, data = service(tmp_path / "c", AGENT, previous=before, edit=("agent/instructions.md", "다르게 답합니다\n"))
    plan = svc.register(Caller(OWNER), "agent-x", data, dry_run=True)
    assert plan["version"] == "1.1.0" and plan["latest_version"] == "1.0.0"
    assert plan["changed_files"]["modified"] == ["agent/instructions.md"] and not plan["changed_files"]["added"]
    assert svc.sql.statements == []


def test_an_approver_change_waits_for_the_owner(tmp_path):
    svc, data = service(tmp_path, AGENT, approvers=["boss@x.com"])
    with pytest.raises(ServiceError) as error:  # the owner sees it and confirms it
        svc.register(Caller(OWNER), "agent-x", data)
    assert error.value.code == "owner_change_unconfirmed"
    row = svc.register(Caller(OWNER), "agent-x", data, confirm_owner=True)
    assert row["owner_change"]["status"] == "confirmed"
    spec = next(p for s, p in svc.sql.statements if s.startswith("UPDATE c.s.agents"))["spec"]
    assert spec["approvers"] == "boss@x.com"

    svc, data = service(tmp_path / "mate", AGENT, approvers=["boss@x.com"])  # a collaborator: registered, change waits
    row = svc.register(Caller("mate@x.com"), "agent-x", data)
    assert row["owner_change"]["status"] == "pending"
    update = next(p for s, p in svc.sql.statements if s.startswith("UPDATE c.s.agents"))
    assert update["spec"]["approvers"] == [] and update["owner"] is None
    waiting = [p["d"] for s, p in svc.sql.statements if "agent_events" in s and p.get("k") == "owner_change"]
    assert waiting and waiting[0]["status"] == "pending" and waiting[0]["approvers"]["after"] == ["boss@x.com"]


def test_the_owner_takes_a_waiting_change():
    svc = object.__new__(Service)
    svc.sql = FakeSql()
    svc._agent_or_404 = lambda agent_id: AGENT
    svc.agent = lambda agent_id: AGENT
    svc.owner_change_pending = lambda agent_id: {"approvers": {"before": [], "after": ["boss@x.com"]}, "version": "1.1.0"}
    with pytest.raises(ServiceError) as error:
        svc.confirm_owner_change(Caller("mate@x.com"), "agent-x")
    assert error.value.status == 403
    svc.confirm_owner_change(Caller(OWNER), "agent-x")
    update = next(p for s, p in svc.sql.statements if s.startswith("UPDATE c.s.agents"))
    assert update["spec"]["approvers"] == ["boss@x.com"]


def test_helpers():
    assert changed_files(None, {"a": b"1"}) is None
    assert changed_files({"a": b"1", "b": b"2"}, {"a": b"9", "c": b"3"}) == {"added": ["c"], "removed": ["b"], "modified": ["a"]}
    assert owner_change(None, {"owner": "x@x.com"}) is None
    assert owner_change({"owner": OWNER, "spec": "{}"}, {"owner": OWNER}) is None
    assert owner_change({"owner": OWNER, "spec": "{}"}, {"owner": "new@x.com"}) == {"owner": {"before": OWNER, "after": "new@x.com"}}


def test_a_no_code_version_is_major_when_the_data_sources_change(tmp_path):
    spec = init.render_spec({"agent_id": "sales", "build_type": "no_code", "owner": OWNER, "scope": "team", "project": "proj-x"})
    before = nocode.bundle("sales", spec, nocode.initial_space(["main.s.orders"], "매출"))
    agent = {**AGENT, "agent_id": "sales", "build_type": "no_code", "spec": json.dumps({"owner": OWNER})}
    svc, _ = service(tmp_path, agent, previous=before)
    svc.versions = lambda agent_id: [{"version": "1.0.0", "source_sha256": "old", "artifact_path": "/Volumes/c/s/agent-x/1.0.0.zip"}]
    with pytest.raises(ServiceError) as error:  # files are never uploaded for a no-code agent
        svc.register(Caller(OWNER), "sales", zip_of(before))
    assert error.value.code == "no_code_from_genie"
    more = nocode.bundle("sales", spec, nocode.initial_space(["main.s.orders", "main.s.customers"], "매출"))
    plan = svc.register(Caller(OWNER), "sales", zip_of(more), source={"dev_space_id": "d"}, dry_run=True)
    assert plan["version"] == "2.0.0" and plan["bump"] == "major"
    text = nocode.bundle("sales", spec, {**nocode.initial_space(["main.s.orders"], "매출 질문과 답")})
    assert svc.register(Caller(OWNER), "sales", zip_of(text), source={"dev_space_id": "d"}, dry_run=True)["version"] == "1.1.0"


def test_a_taken_id_says_to_rename_and_the_plan_says_new_or_existing(tmp_path):
    svc, data = service(tmp_path / "a")
    plan = svc.register(Caller(OWNER), "agent-x", data, dry_run=True)
    assert plan["new_agent"] is True and plan["owner"] is None
    svc, data = service(tmp_path / "b", AGENT)
    plan = svc.register(Caller(OWNER), "agent-x", data, dry_run=True)
    assert plan["new_agent"] is False and plan["owner"] == OWNER
    with pytest.raises(ServiceError) as error:  # someone else's agent has this ID
        svc.register(Caller("other@x.com"), "agent-x", data, dry_run=True)
    assert error.value.code == "not_collaborator" and error.value.data["agent_id_taken"]
    assert "aops.toml의 name과 SPEC.md의 agent_id" in error.value.message
    svc, data = service(tmp_path / "c", {**AGENT, "lifecycle": "archived"})
    with pytest.raises(ServiceError) as error:
        svc.register(Caller(OWNER), "agent-x", data, dry_run=True)
    assert error.value.code == "agent_archived" and "새 이름" in error.value.message
