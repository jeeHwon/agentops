"""Integrity: production resources against the approved version; the usage dashboard's definition."""

import base64
import io
import json
from types import SimpleNamespace

import pytest

pytest.importorskip("databricks.sdk")  # the dbx extra

from aops import package  # noqa: E402
from aops.dbx import genie_rules, monitoring, nocode  # noqa: E402
from aops.dbx.service import Service  # noqa: E402
from test_service import FakeSql  # noqa: E402


def zipped(files):
    return package.build_entries([(r, d, 0o644) for r, d in sorted(files.items())]).data


def service(rows, files, remote):
    svc = object.__new__(Service)
    svc.sql = FakeSql()
    svc.sql.run = lambda statement, params=None: (svc.sql.statements.append((statement, params or {})) or
                                                   (rows if "agent_production" in statement else []))
    store = {"/v/1.0.0.zip": zipped(files), **remote}
    svc.w = SimpleNamespace(files=SimpleNamespace(download=lambda path: SimpleNamespace(contents=io.BytesIO(store[path])),
                                                  list_directory_contents=lambda path: []))
    svc.version = lambda agent_id, version: {"artifact_path": "/v/1.0.0.zip"}
    return svc


def test_a_skill_whose_uc_skill_was_changed_is_a_mismatch():
    files = {"SPEC.md": b"---\n---\n", "agent/skills/calc/SKILL.md": b"# calc\n"}
    svc = service([{"agent_id": "a", "current_version": "1.0.0", "target": "c.s.a__calc", "build_type": "skill", "lifecycle": "production"}],
                  files, {"/Skills/c/s/a__calc/SKILL.md": b"# calc changed by hand\n"})
    svc.production = lambda agent_id: {"target": "c.s.a__calc"}
    svc.version_skills = lambda agent_id, version: [{"skill_alias": "calc", "uc_name": "c.s.a__calc"}]
    svc._remote_files = lambda base: ["SKILL.md"]
    report = svc.check_integrity()
    assert report["checked"] == 1 and report["mismatch"][0]["detail"]["different"] == ["c.s.a__calc"]
    insert = next(p for s, p in svc.sql.statements if "integrity_checks" in s)
    assert insert["s0"] == "mismatch"


def test_a_production_genie_and_app_that_match_are_ok():
    definition = nocode.initial_space(["main.s.t"], "질문")
    files = nocode.bundle("g", "---\nagent_id: g\n---\n", definition)
    svc = service([], files, {})
    svc.client = lambda where: SimpleNamespace(genie=SimpleNamespace(get_space=lambda space, include_serialized_space: SimpleNamespace(
        serialized_space=json.dumps(definition))))
    assert svc._check_genie("g", "1.0.0", files, {"target": "sp1"})[0] == "ok"
    code_files = {"agent/agent.py": b"x = 1\n", "agent.toml": b"[agent]\n", "app.yaml": b"command: []\n"}
    exported = {"/src/agent/agent.py": b"x = 1\n"}
    wc = SimpleNamespace(apps=SimpleNamespace(get=lambda name: SimpleNamespace(active_deployment=SimpleNamespace(source_code_path="/src"))),
                         workspace=SimpleNamespace(export=lambda path, format: SimpleNamespace(content=base64.b64encode(exported[path]).decode())))
    svc.client = lambda where: wc
    assert svc._check_app("c", "1.0.0", code_files, {"target": "agent-bricks-c"}) == ("ok", {"app": "agent-bricks-c", "source": "/src", "different": []})
    exported["/src/agent/agent.py"] = b"x = 2\n"
    assert svc._check_app("c", "1.0.0", code_files, {"target": "agent-bricks-c"})[0] == "mismatch"
    assert genie_rules.definition_hash(definition)


def test_the_dashboard_reads_the_central_traces():
    spec = monitoring.dashboard_spec("c.s")
    names = [d["name"] for d in spec["datasets"]]
    assert names == ["daily", "cost", "evals", "integrity"] and "c.s.aops_traces" in spec["datasets"][0]["queryLines"][0]
    assert {w["widget"]["queries"][0]["query"]["datasetName"] for w in spec["pages"][0]["layout"]} == set(names)
