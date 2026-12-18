"""The console (web UI) and the API it adds: folder upload, template, policy change, reads."""

import io
import zipfile
from types import SimpleNamespace

import pytest

pytest.importorskip("databricks.sdk")  # the dbx extra
pytest.importorskip("fastapi")

from fastapi.testclient import TestClient  # noqa: E402

from aops import init, package  # noqa: E402
from aops.dbx.service import Caller, Service, ServiceError  # noqa: E402
from aops.server.api.lifecycle import folder_zip  # noqa: E402
from aops.server.app import create_app  # noqa: E402


def test_root_serves_the_console_with_versioned_assets():
    client = TestClient(create_app(edition="dbx"))
    page = client.get("/")
    assert page.status_code == 200 and "<title>aops</title>" in page.text and 'id="root"' in page.text
    assert "/web/app.js?v=" in page.text and "/web/style.css?v=" in page.text
    assert client.get("/web/app.js").status_code == 200 and client.get("/web/style.css").status_code == 200


def test_folder_upload_makes_the_same_zip_as_the_cli(tmp_path):
    project = init.create(tmp_path, "agent-x", edition="dbx")
    cli = package.build(project)
    # what a browser sends for a picked folder: every file, paths under the folder name (harness settings too)
    files = [(f"agent-x/{p.relative_to(project.root).as_posix()}", p.read_bytes()) for p in sorted(project.root.rglob("*")) if p.is_file()]
    assert any("/.claude/" in name for name, _ in files)
    assert folder_zip(files) == cli.data


def test_template_is_the_init_folder_with_this_server(tmp_path):
    client = TestClient(create_app(edition="dbx"))
    resp = client.post("/api/v1/agents/template", json={"name": "price-helper", "type": "skill"},
                       headers={"x-forwarded-host": "aops-server-1.aws.databricksapps.com"})
    assert resp.status_code == 200 and resp.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
        names = zf.namelist()
        toml = zf.read("price-helper/aops.toml").decode()
    assert "price-helper/SPEC.md" in names and "price-helper/agent/skills/my-skill/SKILL.md" in names
    assert 'server = "https://aops-server-1.aws.databricksapps.com"' in toml
    assert client.post("/api/v1/agents/template", json={"name": "Bad Name"}).status_code == 400
    assert client.post("/api/v1/agents/template", json={"name": "x", "type": "no_code"}).status_code == 400  # POST /projects
    resp = client.post("/api/v1/agents/template", json={"name": "price-helper", "type": "skill", "description": "할인 합계를 계산한다",
                                                          "service_criticality": "low", "owner_group": "pricing"})
    with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
        spec = zf.read("price-helper/SPEC.md").decode()
    assert "description: 할인 합계를 계산한다" in spec and "service_criticality: low" in spec and "owner_group: pricing" in spec


class PolicySql:
    def __init__(self):
        self.written = []

    def table(self, name):
        return f"c.s.{name}"

    def run(self, statement, params=None):
        return [{"policy_version": 3, "status": "active", "body": '{"validation_mode": "mandatory", "approval_mode": "auto", '
                 '"git": {"connection": "c", "owner": "o"}}', "created_by": "admin@x.com", "created_at": "2026-11-13T00:00:00Z"}]

    def one(self, statement, params=None):
        if (params or {}).get("n") == "_settings":
            return None  # a registry from before: one policy row with the settings in it
        return {"policy_version": 3, "body": '{"validation_mode": "mandatory", "approval_mode": "auto", "git": {"connection": "c", "owner": "o"}}'}

    def atomic(self, statements):
        self.written.append(statements)


def policy_service():
    svc = object.__new__(Service)
    svc.sql = PolicySql()
    return svc


def test_only_workspace_admins_change_the_policy():
    svc = policy_service()
    with pytest.raises(ServiceError) as denied:
        svc.set_policy(Caller("dev@x.com", groups=["users"]), {"approval_mode": "required"})
    assert denied.value.status == 403 and svc.sql.written == []
    with pytest.raises(ServiceError):
        svc.set_policy(Caller("admin@x.com", groups=["admins"]), {"approval_mode": "sometimes"})
    svc.set_policy(Caller("admin@x.com", groups=["admins"]), {"approval_mode": "required"})
    (settings, retire, insert), = svc.sql.written
    assert "status = 'retired'" in retire[0]
    body = insert[1]["b"]
    assert insert[1]["v"] == 5 and insert[1]["n"] == "default" and body["approval_mode"] == "required"
    # a registry from before kept its settings (Git) in the one policy: they move to their own row, the policy has none
    assert settings[1]["n"] == "_settings" and settings[1]["b"] == {"git": {"connection": "c", "owner": "o"}} and "git" not in body


def test_me_tells_the_roles_the_screens_use():
    svc = policy_service()
    assert svc.me(Caller("a@x.com", groups=["admins"]))["roles"] == ["developer", "approver", "admin"]
    svc.policy = lambda name=None: (1, {"approver_group": "approvers"})
    svc.settings = lambda: svc.policy()[1]  # tests keep settings and rules in one dict
    assert svc.me(Caller("d@x.com", groups=["users"]))["roles"] == ["developer"]
    assert svc.me(Caller("p@x.com", groups=["approvers"]))["roles"] == ["developer", "approver"]


def test_versions_carry_their_git_copy_newest_first():
    svc = object.__new__(Service)
    svc._agent_or_404 = lambda agent_id: {}
    svc.versions = lambda agent_id: [{"version": "1.0.0", "registered_at": "t0"}, {"version": "1.0.1", "registered_at": "t1"}]
    svc.git_records = lambda agent_id: {"1.0.1": {"commit_sha": "c1", "url": "https://g/tree/v1.0.1", "status": "synced"}}
    rows = svc.version_rows("a")
    assert [r["version"] for r in rows] == ["1.0.1", "1.0.0"]
    assert rows[0]["git_url"] == "https://g/tree/v1.0.1" and rows[1]["git_url"] is None and rows[0]["created_at"] == "t1"


def test_a_local_console_is_the_profile_user(monkeypatch):
    from aops.server import dbx

    seen = []
    svc = SimpleNamespace(config=SimpleNamespace(profile="my-profile"),
                          w=SimpleNamespace(config=SimpleNamespace(authenticate=lambda: {"Authorization": "Bearer pc-token"})),
                          identify=lambda token, email: seen.append((token, email)) or Caller(email or "me@x.com"))
    monkeypatch.delenv("DATABRICKS_APP_NAME", raising=False)

    def req(headers, client="127.0.0.1"):
        return SimpleNamespace(headers=headers, client=SimpleNamespace(host=client))

    local = {"host": "127.0.0.1:8000"}
    dbx.caller_of(req(local), svc)
    assert seen == [("pc-token", None)]
    seen.clear()  # never the profile login for: another machine, another site (CSRF), a rebound name, Databricks Apps
    dbx.caller_of(req(local, client="10.0.0.5"), svc)
    dbx.caller_of(req({**local, "origin": "https://evil.example"}), svc)
    dbx.caller_of(req({"host": "rebound.example:8000"}), svc)
    monkeypatch.setenv("DATABRICKS_APP_NAME", "aops-server")
    dbx.caller_of(req(local), svc)
    assert seen == [(None, None)] * 4
    seen.clear()  # inside Apps the proxy's headers name the user
    dbx.caller_of(req({"x-forwarded-email": "u@x.com", "x-forwarded-access-token": "t"}), svc)
    assert seen == [("t", "u@x.com")]
    monkeypatch.delenv("DATABRICKS_APP_NAME")
    seen.clear()  # outside Apps nobody may claim to be someone with a header
    dbx.caller_of(req({"x-forwarded-email": "boss@x.com", "host": "aops.example"}), svc)
    assert seen == [(None, None)]


def test_registration_route_takes_a_zip_or_folder_files(tmp_path, monkeypatch):
    from aops.server.api import lifecycle as routes

    project = init.create(tmp_path, "agent-x", edition="dbx")
    archive = package.build(project).data
    got, notes = [], []

    def register(caller, agent_id, data, version, bump, source=None, note=None, **options):
        got.append(package.read(data))
        notes.append(note)
        return {"agent_id": agent_id, "version": "1.0.0", "status": "registered", "source_sha256": "x", "artifact_path": "/v",
                "size_bytes": len(data), "registered_at": "2026-11-13T00:00:00Z", "spec": "{}", "skills": [], "note": note}

    monkeypatch.setattr(routes, "service_for", lambda command: SimpleNamespace(register=register, agent=lambda agent_id: None))
    monkeypatch.setattr(routes, "caller_of", lambda request, svc: Caller("dev@x.com"))
    client = TestClient(create_app(edition="dbx"))
    url = "/api/v1/agents/agent-x/registrations"
    assert client.post(url, files={"archive": ("agent-x.zip", archive, "application/zip")}).status_code == 201
    folder = [("files", (f"agent-x/{p.relative_to(project.root).as_posix()}", p.read_bytes())) for p in sorted(project.root.rglob("*")) if p.is_file()]
    answer = client.post(url, files=folder, data={"note": "사내 주소 제거"})
    assert answer.status_code == 201 and answer.json()["note"] == "사내 주소 제거"
    assert got[0] == got[1] and "SPEC.md" in got[0] and notes == [None, "사내 주소 제거"]
    assert client.post(url, data={"bump": "minor"}).status_code == 400
    monkeypatch.setattr(routes, "MAX_UPLOAD", 10)
    assert client.post(url, files={"archive": ("agent-x.zip", archive, "application/zip")}).status_code == 413


def test_gate_detail_includes_ordered_approval_comments_and_policy_decisions(monkeypatch):
    from types import SimpleNamespace
    from aops.server.api import lifecycle
    from aops.dbx.service import Service

    svc = object.__new__(Service)
    gate = dict(gate_id="g", agent_id="a", version="1.0.0", requester="dev", requested_at="2026-12-01T00:00:00Z",
                validation_policy_mode="exempt", approval_mode="auto", approval_channel="console",
                decision="approved", approvals=1, required_approvals=1, approved_by="policy:auto")
    svc.advance = lambda g: gate
    svc.can_approve = svc.approval_exception = lambda *args: False

    def fetch(sql, params):
        assert params == {"g": "g"} and "ORDER BY decided_at, approval_id" in sql
        return [dict(approval_id="1", gate_id="g", approver="policy:auto", decision="approve", comment="자동",
                     channel="policy", decided_at="2026-12-01T00:01:00Z")]

    svc.sql = SimpleNamespace(table=str, run=fetch)
    monkeypatch.setattr(lifecycle, "service_for", lambda cmd: svc)
    monkeypatch.setattr(lifecycle, "caller_of", lambda *args: None)
    detail = lifecycle.get_gate("g", None)
    assert detail.history[0].comment == "자동" and detail.history[0].channel == "policy"
