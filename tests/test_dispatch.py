"""Offline Lakeflow failure injection and approval transaction tests."""
import json
import sqlite3
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

pytest.importorskip("databricks.sdk")
from databricks.sdk.errors import PermissionDenied
from databricks.sdk.service.jobs import Run

from aops.dbx.dispatch import run_status
from aops.dbx.service import Service
from test_service import FakeSql


def service():
    svc = object.__new__(Service)
    svc.sql = FakeSql()
    svc.w = SimpleNamespace(jobs=Mock())
    return svc


@pytest.mark.parametrize("kind,state", [("deploy", "failed"), ("evaluate", "error")])
def test_definite_rejection_releases_running_row(kind, state):
    svc = service()
    svc.w.jobs.run_now.side_effect = PermissionDenied("no")
    svc._dispatch(kind, 1, "target", "row")
    statement, params = svc.sql.statements[-1]
    assert f"SET status = '{state}'" in statement and "ended_at" in statement and params["id"] == "row"
    assert svc.w.jobs.run_now.call_count == 1


def test_lost_response_and_restarted_collector_use_one_key():
    svc = service()
    submit = svc.w.jobs.run_now
    submit.side_effect = [TimeoutError(), TimeoutError(), SimpleNamespace(run_id=71)]
    svc._dispatch("deploy", 13, "gate", "deployment")
    assert not svc.sql.statements
    rows = [dict(kind="deploy", id="deployment", target="gate", job_id="13", job_run_id=None)]
    svc.sql.run = Mock(side_effect=[rows, []])
    assert svc.reconcile_jobs() == 0
    assert len(submit.call_args_list) == 3
    assert all(c == submit.call_args_list[0] for c in submit.call_args_list)
    assert submit.call_args.kwargs["idempotency_token"] == "aops-deploy-deployment"
    assert svc.sql.run.call_args.args[1] == {"id": "deployment", "j": 71}


def test_status_wins_over_deprecated_state_and_only_terminated_runs_are_closed():
    svc = service()
    run = Run.from_dict({"status": {"state": "TERMINATED", "termination_details": {"code": "CANCELED"}},
                         "state": {"life_cycle_state": "RUNNING"}})
    assert run_status(run)[0] == "TERMINATED"
    svc.w.jobs.get_run.side_effect = [run, Run.from_dict({"status": {"state": "QUEUED"}})]
    svc.sql.run = Mock(side_effect=[[dict(kind="evaluate", id="a", job_run_id="1"),
                                    dict(kind="deploy", id="b", job_run_id="2")], []])
    assert svc.reconcile_jobs() == 0
    assert svc.sql.run.call_args.args[1]["id"] == "a"
    assert "status IN ('queued','running')" in svc.sql.run.call_args.args[0]


def test_two_claims_create_one_deployment_and_one_event():
    svc = service()
    db = sqlite3.connect(":memory:")
    db.create_function("parse_json", 1, lambda x: x)
    db.create_function("uuid", 0, lambda: "event")
    db.executescript("""
        CREATE TABLE release_gates(gate_id, agent_id, version, decision, deployment_id, updated_at);
        INSERT INTO release_gates VALUES ('g','a','1','pending_approval',null,null);
        CREATE TABLE deployments(deployment_id,g,a,v,env,target,url,status,job,detail,created,ended);
        CREATE TABLE agent_events(id,a,v,kind,actor,at,detail);
    """)

    def atomic(statements):
        with db:
            for sql, params in statements:
                db.execute(sql.replace("current_timestamp()", "CURRENT_TIMESTAMP"),
                           {k: json.dumps(v) if isinstance(v, dict) else v for k, v in params.items()})

    svc.sql = SimpleNamespace(table=str, atomic=atomic, one=lambda q, p: db.execute(q, p).fetchone())
    assert svc._claim_deployment({"gate_id": "g"}, "one", "first", {}, 42)
    assert not svc._claim_deployment({"gate_id": "g"}, "two", "second", {}, 42)
    assert db.execute("SELECT deployment_id FROM deployments").fetchall() == [("one",)]
    assert db.execute("SELECT actor FROM agent_events").fetchall() == [("first",)]
    db.close()
