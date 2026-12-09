"""The dev app of a code agent: made and deployed with the presser's token, local mode, shared with collaborators."""

import json
from types import SimpleNamespace

import pytest

pytest.importorskip("databricks.sdk")  # the dbx extra

from aops.dbx import devapp  # noqa: E402
from aops.dbx.service import Caller, Service, ServiceError  # noqa: E402
from test_service import FakeSql  # noqa: E402

AGENT = {"agent_id": "price-helper", "owner": "dev@x.com", "owner_group": None, "build_type": "code", "lifecycle": "registered",
         "collaborators": json.dumps(["mate@x.com"]), "scope": "team", "project_id": "proj-a"}
FILES = [("agent.toml", b"[agent]\n"), ("app.yaml", b'command: ["uv", "run", "start-server"]\n'), ("pyproject.toml", b"[project]\n")]


def test_names_fit_thirty_characters():
    assert devapp.dev_app_name("price-helper") == "agent-bricks-price-helper-dev"
    long = devapp.dev_app_name("a-very-long-agent-identifier")
    assert len(long) <= 30 and long.endswith("-dev")


def test_app_yaml_gets_the_tracing_and_aops_keys():
    text = devapp.with_env('command: ["x"]\nenv:\n  - name: AOPS_ENV\n    value: "prod"\n  - name: KEEP\n    value: "1"\n',
                           {"AOPS_ENV": "dev", "MLFLOW_EXPERIMENT_ID": "42"})
    assert text.count("AOPS_ENV") == 1 and 'value: "dev"' in text and "KEEP" in text and "MLFLOW_EXPERIMENT_ID" in text
    assert "env:\n  - name: AOPS_ENV" in devapp.with_env('command: ["x"]\n', {"AOPS_ENV": "dev"})


def service(calls):
    svc = object.__new__(Service)
    svc.sql = FakeSql()
    svc._agent_or_404 = lambda agent_id: AGENT
    svc.agent_workspace = lambda agent_id: {"workspace_path": "/Workspace/aops/projects/proj-a/price-helper"}
    svc.workspaces = lambda: SimpleNamespace(configured=False)
    svc.read_workspace_folder = lambda caller, path, agent_id: (FILES, [])

    def as_user(token, method, path, body=None, host=None):
        calls.append((method, path, body))
        if method == "GET" and "/deployments/" in path:
            return {"status": 200, "body": {"status": {"state": "SUCCEEDED"}}, "error": None}
        if method == "GET" and path.startswith("/api/2.0/apps/"):
            return {"status": 404, "body": None, "error": "not found"} if len(calls) == 1 else \
                {"status": 200, "body": {"url": "https://dev.app", "compute_status": {"state": "ACTIVE"}, "service_principal_client_id": "sp-1"},
                 "error": None}
        return {"status": 200, "body": {"url": "https://dev.app"}, "error": None}

    svc._as_user = as_user
    return svc


def test_the_presser_makes_and_deploys_it_and_collaborators_manage_it(monkeypatch):
    calls = []
    svc = service(calls)
    monkeypatch.setattr(devapp.threading, "Thread", lambda target, args, daemon: SimpleNamespace(start=lambda: target(*args)))
    svc.dev_experiment = lambda agent, folder, app: {"id": "42", "path": f"{folder}/dev-traces"}
    svc.event = lambda *a: None
    row = svc.dev_deploy(Caller("dev@x.com", token="t"), "price-helper")
    assert row["app_name"] == "agent-bricks-price-helper-dev" and row["status"] == "running"
    assert ("POST", "/api/2.0/apps", {"name": "agent-bricks-price-helper-dev", "description": "aops 개발 앱: price-helper (로컬 모드, 시험용)"}) in calls
    app_yaml = next(b for m, p, b in calls if p == "/api/2.0/workspace/import" and b["path"].endswith("/app.yaml"))
    import base64

    text = base64.b64decode(app_yaml["content"]).decode()
    assert "MLFLOW_EXPERIMENT_ID" in text and 'value: "dev"' in text and "/Users/dev@x.com/.aops/dev-apps/price-helper" in app_yaml["path"]
    deploy = next(b for m, p, b in calls if p.endswith("/deployments"))
    assert deploy["source_code_path"] == "/Workspace/Users/dev@x.com/.aops/dev-apps/price-helper"
    share = next(b for m, p, b in calls if m == "PATCH")
    assert share["access_control_list"] == [{"user_name": "mate@x.com", "permission_level": "CAN_MANAGE"}]
    assert any("status = 'succeeded'" in s for s, _ in svc.sql.statements)


def test_only_collaborators_and_only_code_agents():
    svc = service([])
    with pytest.raises(ServiceError) as error:
        svc.dev_deploy(Caller("other@x.com", token="t"), "price-helper")
    assert error.value.code == "not_collaborator"
    svc._agent_or_404 = lambda agent_id: {**AGENT, "build_type": "skill"}
    with pytest.raises(ServiceError):
        svc.dev_deploy(Caller("dev@x.com", token="t"), "price-helper")


def test_another_dev_workspace_gets_the_commands():
    svc = service([])
    svc.workspaces = lambda: SimpleNamespace(configured=True)
    svc.workspace = lambda name: SimpleNamespace(home=False)
    svc.client = lambda where: SimpleNamespace(apps=SimpleNamespace(get=lambda name: (_ for _ in ()).throw(LookupError(name))))
    row = svc.dev_deploy(Caller("dev@x.com", token="t", workspace="dev1"), "price-helper")
    assert row["status"] == "manual" and any("databricks apps deploy agent-bricks-price-helper-dev" in s for s in row["steps"])
