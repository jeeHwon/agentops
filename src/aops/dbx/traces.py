"""Traces: where each agent's experiments are, and the collection Job that copies production traces to the center.

- `trace_sources` (registry): one row per agent and environment (`prod`, `dev`): the workspace and the experiment.
  The production deploy and the dev app write it.
- `aops_traces` (the operations catalog): the central copy. The collection Job (`aops-collect`, on a schedule, as
  the aops service principal) reads each source's traces since the last one it has and adds the new ones, with
  the aops keys (12.4) filled from the source when the trace lacks them. Monitoring and audit read this copy,
  not the experiments (participants can delete traces in an agent folder's experiment before they are collected;
  the schedule keeps that gap short).
- Development traces are collected only for agents whose project's policy says so (`dev_traces`, default off), so
  personal work is not shown to admins as it is.

The MLflow feature that sends an experiment's traces straight to a UC table is not used: one Job does the copy.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

KEYS = ("aops.agent_id", "aops.version", "aops.project", "aops.scope", "aops.build_type", "aops.env", "aops.workspace")
PAGE = 500  # traces asked per call
LIMIT = 20000  # traces taken per source per run (the next run takes the rest)


def keys_for(source: dict[str, Any], agent: dict[str, Any]) -> dict[str, str]:
    """The aops keys a trace of this source should carry."""
    return {"aops.agent_id": source["agent_id"], "aops.version": source.get("version") or ("dev" if source["env"] == "dev" else ""),
            "aops.project": agent.get("project_id") or "", "aops.scope": agent.get("scope") or "team",
            "aops.build_type": agent.get("build_type") or "", "aops.env": source["env"], "aops.workspace": source.get("workspace") or ""}


def pairs(items: list[dict[str, Any]] | None) -> dict[str, str]:
    return {str(i.get("key")): str(i.get("value")) for i in items or [] if i.get("key") is not None}


def row_of(trace: dict[str, Any], source: dict[str, Any], agent: dict[str, Any]) -> dict[str, Any]:
    """One `aops_traces` row from a trace of MLflow's list API, the missing aops keys filled from the source."""
    tags = pairs(trace.get("tags"))
    meta = pairs(trace.get("request_metadata"))
    filled = {k: tags.get(k) or meta.get(k) or v for k, v in keys_for(source, agent).items()}
    start = int(trace.get("timestamp_ms") or 0)
    return {"trace_id": trace.get("request_id") or trace.get("trace_id"), "agent_id": filled["aops.agent_id"],
            "version": filled["aops.version"] or None, "project_id": filled["aops.project"] or None, "scope": filled["aops.scope"],
            "build_type": filled["aops.build_type"] or None, "env": filled["aops.env"], "workspace": filled["aops.workspace"] or None,
            "experiment_id": str(trace.get("experiment_id") or source.get("experiment_id") or ""),
            "request_time": datetime.fromtimestamp(start / 1000, tz=timezone.utc).isoformat() if start else None,
            "execution_ms": int(trace.get("execution_time_ms") or 0), "status": trace.get("status"),
            "session_id": meta.get("mlflow.trace.session"), "user": meta.get("mlflow.trace.user"),
            "tags": {**tags, **{k: v for k, v in filled.items() if v}}, "start_ms": start}


class TracesMixin:
    w: Any
    sql: Any

    def set_trace_source(self, agent_id: str, env: str, workspace: str | None, experiment: str, version: str | None = None) -> None:
        """Where this agent's traces of this environment are (an experiment path or id)."""
        table = self.sql.table("trace_sources")
        self.sql.run(f"MERGE INTO {table} t USING (SELECT :a AS agent_id, :e AS env) s ON t.agent_id = s.agent_id AND t.env = s.env "
                     "WHEN MATCHED THEN UPDATE SET workspace = :w, experiment = :x, version = :v, updated_at = current_timestamp() "
                     "WHEN NOT MATCHED THEN INSERT (agent_id, env, workspace, experiment, version, updated_at) "
                     "VALUES (:a, :e, :w, :x, :v, current_timestamp())",
                     {"a": agent_id, "e": env, "w": workspace, "x": experiment, "v": version})

    def trace_sources(self) -> list[dict[str, Any]]:
        """The sources the collection takes: production always, development where the project's policy collects it."""
        rows = self.sql.run(f"SELECT * FROM {self.sql.table('trace_sources')}")
        out = []
        for row in rows:
            if row["env"] == "dev":
                agent = self.agent(row["agent_id"]) or {}  # type: ignore[attr-defined]
                if not self.policy_for(agent)[1].get("dev_traces"):  # type: ignore[attr-defined]
                    continue
            out.append(row)
        return out

    def _experiment_id(self, wc: Any, experiment: str) -> str | None:
        if experiment.isdigit():
            return experiment
        try:
            return wc.experiments.get_by_name(experiment).experiment.experiment_id
        except Exception:
            return None

    def collect_traces(self) -> dict[str, Any]:
        """The collection Job: new traces of each source into `aops_traces` (by trace id: taken once)."""
        table = self.sql.table("aops_traces")
        report: dict[str, Any] = {"sources": [], "added": 0}
        for source in self.trace_sources():
            agent = self.agent(source["agent_id"]) or {}  # type: ignore[attr-defined]
            entry = {"agent_id": source["agent_id"], "env": source["env"], "experiment": source["experiment"], "added": 0}
            try:
                wc = self.client(source.get("workspace"))  # type: ignore[attr-defined]
                experiment_id = self._experiment_id(wc, source["experiment"])
                if not experiment_id:
                    entry["note"] = "실험이 아직 없음"
                    report["sources"].append(entry)
                    continue
                last = self.sql.one(f"SELECT max(request_time) AS t FROM {table} WHERE experiment_id = :x", {"x": experiment_id}) or {}
                since = int(datetime.fromisoformat(str(last["t"]).replace("Z", "+00:00")).timestamp() * 1000) if last.get("t") else 0
                rows = [row_of(t, {**source, "experiment_id": experiment_id}, agent) for t in self._list_traces(wc, experiment_id, since)]
                rows = [r for r in rows if r["trace_id"]]
                for start in range(0, len(rows), 200):
                    self._add_traces(table, rows[start:start + 200])
                entry["added"] = len(rows)
                report["added"] += len(rows)
            except Exception as error:  # one source failing does not stop the others
                entry["error"] = f"{type(error).__name__}: {str(error)[:300]}"
            report["sources"].append(entry)
        return report

    def _list_traces(self, wc: Any, experiment_id: str, since_ms: int) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        token = None
        while len(out) < LIMIT:
            query = {"experiment_ids": [experiment_id], "max_results": PAGE, "order_by": ["timestamp_ms ASC"]}
            if since_ms:
                query["filter"] = f"timestamp_ms > {since_ms}"
            if token:
                query["page_token"] = token
            page = wc.api_client.do("GET", "/api/2.0/mlflow/traces", query=query) or {}
            out += page.get("traces") or []
            token = page.get("next_page_token")
            if not token:
                break
        return out

    def _add_traces(self, table: str, rows: list[dict[str, Any]]) -> None:
        if not rows:
            return
        values, params = [], {}
        for i, r in enumerate(rows):
            values.append(f"(:id{i}, :a{i}, :v{i}, :p{i}, :s{i}, :b{i}, :e{i}, :w{i}, :x{i}, :t{i}, :ms{i}, :st{i}, :se{i}, :u{i}, :tg{i})")
            params.update({f"id{i}": r["trace_id"], f"a{i}": r["agent_id"], f"v{i}": r["version"], f"p{i}": r["project_id"],
                           f"s{i}": r["scope"], f"b{i}": r["build_type"], f"e{i}": r["env"], f"w{i}": r["workspace"],
                           f"x{i}": r["experiment_id"], f"t{i}": r["request_time"], f"ms{i}": r["execution_ms"], f"st{i}": r["status"],
                           f"se{i}": r["session_id"], f"u{i}": r["user"], f"tg{i}": json.dumps(r["tags"], ensure_ascii=False)})
        self.sql.run(f"MERGE INTO {table} t USING (SELECT * FROM VALUES {', '.join(values)} AS s(trace_id, agent_id, version, project_id, "
                     "scope, build_type, env, workspace, experiment_id, request_time, execution_ms, status, session_id, user, tags)) s "
                     "ON t.trace_id = s.trace_id WHEN NOT MATCHED THEN INSERT (trace_id, agent_id, version, project_id, scope, build_type, "
                     "env, workspace, experiment_id, request_time, execution_ms, status, session_id, user, tags, collected_at) VALUES "
                     "(s.trace_id, s.agent_id, s.version, s.project_id, s.scope, s.build_type, s.env, s.workspace, s.experiment_id, "
                     "CAST(s.request_time AS TIMESTAMP), CAST(s.execution_ms AS BIGINT), s.status, s.session_id, s.user, parse_json(s.tags), "
                     "current_timestamp())", params)

    def ensure_collect_job(self) -> int | None:
        """The scheduled collection Job (made the first time something goes to production). Never fails a deploy."""
        try:
            return self._job("collect")  # type: ignore[attr-defined]
        except Exception:
            return None

