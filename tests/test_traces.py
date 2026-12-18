"""Traces: the aops keys, the production experiment's place, the collection into aops_traces."""

import json
from types import SimpleNamespace

import pytest

pytest.importorskip("databricks.sdk")  # the dbx extra

from aops.dbx import traces  # noqa: E402
from aops.dbx.service import Service  # noqa: E402
from test_service import FakeSql  # noqa: E402

AGENT = {"agent_id": "price-helper", "project_id": "proj-a", "scope": "team", "build_type": "code"}


def test_missing_keys_are_filled_from_the_source():
    trace = {"request_id": "tr-1", "experiment_id": "42", "timestamp_ms": 1765238400000, "execution_time_ms": 1500, "status": "OK",
             "tags": [{"key": "aops.version", "value": "1.2.0"}],
             "request_metadata": [{"key": "mlflow.trace.session", "value": "s1"}, {"key": "mlflow.trace.user", "value": "kim@x.com"}]}
    row = traces.row_of(trace, {"agent_id": "price-helper", "env": "prod", "workspace": "prod", "version": "1.1.0"}, AGENT)
    assert row["trace_id"] == "tr-1" and row["version"] == "1.2.0"  # the trace's own key wins
    assert row["project_id"] == "proj-a" and row["env"] == "prod" and row["workspace"] == "prod" and row["user"] == "kim@x.com"
    assert row["tags"]["aops.build_type"] == "code" and row["request_time"].startswith("2025-12-09")


def test_collection_takes_new_traces_once_and_dev_only_by_policy():
    svc = object.__new__(Service)
    svc.sql = FakeSql()
    sources = [{"agent_id": "price-helper", "env": "prod", "workspace": None, "experiment": "/Workspace/x/traces", "version": "1.0.0"},
               {"agent_id": "price-helper", "env": "dev", "workspace": None, "experiment": "/Workspace/x/dev-traces", "version": "dev"}]
    svc.sql.run = lambda statement, params=None: (svc.sql.statements.append((statement, params or {})) or
                                                   (sources if "trace_sources" in statement else [{"num_inserted_rows": "3"}] if "MERGE INTO" in statement else []))
    svc.agent = lambda agent_id: AGENT
    svc.policy_for = lambda agent: (1, {"dev_traces": False})
    pages = [{"traces": [{"request_id": "a", "timestamp_ms": 1}, {"request_id": "b", "timestamp_ms": 2}], "next_page_token": "p2"},
             {"traces": [{"request_id": "c", "timestamp_ms": 3}]}]
    asked = []
    wc = SimpleNamespace(experiments=SimpleNamespace(get_by_name=lambda name: SimpleNamespace(experiment=SimpleNamespace(experiment_id="42"))),
                         api_client=SimpleNamespace(do=lambda method, path, query: asked.append(query) or pages[len(asked) - 1]))
    svc.client = lambda where: wc
    report = svc.collect_traces()
    assert report["added"] == 3 and [s["env"] for s in report["sources"]] == ["prod"]  # dev traces are not collected by default
    merge = next(p for s, p in svc.sql.statements if "MERGE INTO c.s.aops_traces" in s)
    assert {merge["id0"], merge["id1"], merge["id2"]} == {"a", "b", "c"} and json.loads(merge["tg0"])["aops.env"] == "prod"
    assert asked[1]["page_token"] == "p2"


def test_the_production_experiment_is_in_the_agent_folder_when_it_can_be():
    svc = object.__new__(Service)
    svc.project = lambda project_id: {"folder_path": "/Workspace/aops/projects/proj-a", "workspace": None}
    svc.stored = lambda place: place
    made = []
    wc = SimpleNamespace(workspace=SimpleNamespace(mkdirs=made.append))
    assert svc.production_experiment(AGENT, None, wc) == "/Workspace/aops/projects/proj-a/price-helper/traces"
    assert svc.production_experiment(AGENT, "prod", wc) == "/Workspace/aops/production/proj-a/price-helper/traces"
    assert made == ["/Workspace/aops/production/proj-a/price-helper"]


def test_aops_run_traces_carry_the_keys(tmp_path):
    from aops import init, trace

    project = init.create(tmp_path, "helper", edition="dbx", scope="team", project="proj-a")
    keys = trace.aops_keys(project)
    assert keys["aops.agent_id"] == "helper" and keys["aops.project"] == "proj-a" and keys["aops.scope"] == "team"
    assert keys["aops.env"] == "dev" and keys["aops.version"] == "dev" and keys["aops.build_type"] == "skill"


def test_a_code_deploy_copy_carries_the_keys(tmp_path):
    from aops.dbx import code

    files = {"agent.toml": b"[agent]\n", "app.yaml": b'command: ["x"]\n'}
    changed = code.prepare(files, tmp_path / "src", "/Workspace/x/traces", env={"AOPS_ENV": "prod", "AOPS_AGENT_ID": "a"})
    assert changed == ["agent.toml", "app.yaml"] and "AOPS_ENV" in (tmp_path / "src" / "app.yaml").read_text()


def test_ensure_progress_when_boundary_bucket_spans_more_than_one_run(monkeypatch):
    monkeypatch.setattr(traces, "LIMIT", 2)
    monkeypatch.setattr(traces, "PAGE", 2)
    svc = object.__new__(Service)
    rows = [{"request_id": i, "timestamp_ms": ms} for i, ms in enumerate([9, 10, 10, 10, 10, 10, 11], 1)]

    def page(method, path, query):
        after = int(query.get("filter", "> 0").split()[-1])
        available = [t for t in rows if t["timestamp_ms"] > after]
        start = int(query.get("page_token", 0))
        end = start + query["max_results"]
        return {"traces": available[start:end], "next_page_token": str(end) if end < len(available) else None}

    wc = SimpleNamespace(api_client=SimpleNamespace(do=page))
    first = svc._list_traces(wc, "42", 0)
    second = svc._list_traces(wc, "42", first[-1]["timestamp_ms"])
    assert len(first) == 2 and second[-1]["timestamp_ms"] == 11
    assert {r["request_id"] for r in first + second} == set(range(1, 8))


def test_collection_uses_workspace_cursor_and_real_merge_count():
    svc = object.__new__(Service)
    svc.sql = FakeSql()
    svc.trace_sources = lambda: [dict(agent_id="a", workspace="prod", env="prod", experiment="42")]
    svc.agent = lambda _: AGENT
    svc.client = lambda _: None
    def cursor(statement, params):
        assert "workspace <=> :w" in statement and params == {"x": "42", "w": "prod"}
        return {"ms": "10"}
    svc.sql.one = cursor
    svc._list_traces = lambda wc, exp, since: [dict(request_id="old", timestamp_ms=since)]
    svc.sql.run = lambda *args: [{"num_inserted_rows": "0"}]
    svc._fill_tokens = lambda t: 0
    assert svc.collect_traces()["added"] == 0
