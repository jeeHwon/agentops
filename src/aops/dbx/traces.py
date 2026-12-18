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


def tokens_of(meta: dict[str, str]) -> dict[str, int | None]:
    """The trace's token use (MLflow sums its LLM spans into `mlflow.trace.tokenUsage`). The total is input + output:
    the total MLflow writes does not always match them."""
    try:
        usage = json.loads(meta.get("mlflow.trace.tokenUsage") or "null") or {}
    except ValueError:
        usage = {}

    def number(key: str) -> int | None:
        value = usage.get(key)
        return int(value) if isinstance(value, (int, float)) else None

    return {"input_tokens": number("input_tokens"), "output_tokens": number("output_tokens"),
            "cache_read_tokens": number("cache_read_input_tokens")}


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
            "tags": {**tags, **{k: v for k, v in filled.items() if v}}, "start_ms": start, **tokens_of(meta)}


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
                last = self.sql.one(f"SELECT unix_millis(max(request_time)) AS ms FROM {table} "
                                    "WHERE experiment_id = :x AND workspace <=> :w",
                                    {"x": experiment_id, "w": source.get("workspace")}) or {}
                since = int(last.get("ms") or 0)
                rows = [row_of(t, {**source, "experiment_id": experiment_id}, agent) for t in self._list_traces(wc, experiment_id, since)]
                rows = list({r["trace_id"]: r for r in rows if r["trace_id"]}.values())
                for start in range(0, len(rows), 200):
                    added = self._add_traces(table, rows[start:start + 200])
                    entry["added"] += added
                    report["added"] += added
            except Exception as error:  # one source failing does not stop the others
                entry["error"] = f"{type(error).__name__}: {str(error)[:300]}"
            report["sources"].append(entry)
        try:
            report["tokens_filled"] = self._fill_tokens(table)
        except Exception as error:  # a registry without the token columns yet (aops admin setup --only tables)
            report["tokens_error"] = f"{type(error).__name__}: {str(error)[:200]}"
        return report

    def _fill_tokens(self, table: str, limit: int = 300) -> int:
        """Traces collected before the token columns: read each one's token use again (0 when it has none, so it is
        read only once)."""
        rows = self.sql.run(f"SELECT trace_id, workspace FROM {table} WHERE input_tokens IS NULL LIMIT {int(limit)}")
        filled = 0
        for row in rows:
            try:
                info = self.client(row.get("workspace")).api_client.do("GET", f"/api/2.0/mlflow/traces/{row['trace_id']}/info") or {}  # type: ignore[attr-defined]
            except Exception:
                continue
            tokens = tokens_of(pairs((info.get("trace_info") or info).get("request_metadata")))
            self.sql.run(f"UPDATE {table} SET input_tokens = :i, output_tokens = :o, cache_read_tokens = :c WHERE trace_id = :t",
                         {"i": tokens["input_tokens"] or 0, "o": tokens["output_tokens"] or 0, "c": tokens["cache_read_tokens"] or 0,
                          "t": row["trace_id"]})
            filled += 1
        return filled

    def _list_traces(self, wc: Any, experiment_id: str, since_ms: int) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        token = None
        # Replay the last millisecond. If that bucket spans the entire budget, keep paging
        # until the watermark can advance. MERGE ignores IDs from the previous collection.
        while True:
            query = {"experiment_ids": [experiment_id], "max_results": PAGE, "order_by": ["timestamp_ms ASC"]}
            if since_ms:
                query["filter"] = f"timestamp_ms > {since_ms - 1}"
            if token:
                query["page_token"] = token
            page = wc.api_client.do("GET", "/api/2.0/mlflow/traces", query=query) or {}
            out += page.get("traces") or []
            token = page.get("next_page_token")
            if not token or (len(out) >= LIMIT and int(out[-1].get("timestamp_ms") or 0) > since_ms):
                break
        return out

    def _add_traces(self, table: str, rows: list[dict[str, Any]]) -> int:
        if not rows:
            return 0
        values, params = [], {}
        for i, r in enumerate(rows):
            values.append(f"(:id{i}, :a{i}, :v{i}, :p{i}, :s{i}, :b{i}, :e{i}, :w{i}, :x{i}, :t{i}, :ms{i}, :st{i}, :se{i}, :u{i}, :tg{i}, "
                          f":in{i}, :out{i}, :cr{i})")
            params.update({f"id{i}": r["trace_id"], f"a{i}": r["agent_id"], f"v{i}": r["version"], f"p{i}": r["project_id"],
                           f"s{i}": r["scope"], f"b{i}": r["build_type"], f"e{i}": r["env"], f"w{i}": r["workspace"],
                           f"x{i}": r["experiment_id"], f"t{i}": r["request_time"], f"ms{i}": r["execution_ms"], f"st{i}": r["status"],
                           f"se{i}": r["session_id"], f"u{i}": r["user"], f"tg{i}": json.dumps(r["tags"], ensure_ascii=False),
                           f"in{i}": r.get("input_tokens"), f"out{i}": r.get("output_tokens"), f"cr{i}": r.get("cache_read_tokens")})
        result = self.sql.run(f"MERGE INTO {table} t USING (SELECT * FROM VALUES {', '.join(values)} AS s(trace_id, agent_id, version, project_id, "
                     "scope, build_type, env, workspace, experiment_id, request_time, execution_ms, status, session_id, user, tags, "
                     "input_tokens, output_tokens, cache_read_tokens)) s "
                     "ON t.trace_id = s.trace_id WHEN NOT MATCHED THEN INSERT (trace_id, agent_id, version, project_id, scope, build_type, "
                     "env, workspace, experiment_id, request_time, execution_ms, status, session_id, user, tags, input_tokens, output_tokens, "
                     "cache_read_tokens, collected_at) VALUES "
                     "(s.trace_id, s.agent_id, s.version, s.project_id, s.scope, s.build_type, s.env, s.workspace, s.experiment_id, "
                     "CAST(s.request_time AS TIMESTAMP), CAST(s.execution_ms AS BIGINT), s.status, s.session_id, s.user, parse_json(s.tags), "
                     "CAST(s.input_tokens AS BIGINT), CAST(s.output_tokens AS BIGINT), CAST(s.cache_read_tokens AS BIGINT), "
                     "current_timestamp())", params)
        return int(result[0].get("num_inserted_rows") or 0) if result else 0

    # ── reading: an agent's experiments and its token use ──────────────────

    def reads_all_usage(self, caller: Any) -> bool:
        """Admins and the trace readers' group read every agent's use (the central traces are theirs to read)."""
        from .service import is_admin

        readers = (self.settings().get("trace") or {}).get("readers")  # type: ignore[attr-defined]
        return is_admin(caller) or bool(readers and readers in (caller.groups or []))

    def my_agent_ids(self, caller: Any) -> list[str]:
        """The agents this person owns or works on (the ones whose use they see as theirs)."""
        rows = self.sql.run(f"SELECT agent_id, owner, owner_group, to_json(collaborators) AS collaborators FROM {self.sql.table('agents')}")
        mine = []
        for row in rows:
            people = json.loads(row.get("collaborators") or "null") or []
            if (row.get("owner") or "").lower() == caller.email.lower() or caller.email in people or (
                    row.get("owner_group") and row["owner_group"] in (caller.groups or [])):
                mine.append(row["agent_id"])
        return mine

    def check_usage_reader(self, caller: Any, agent_id: str) -> None:
        if self.reads_all_usage(caller) or agent_id in self.my_agent_ids(caller):
            return
        from .base import ServiceError

        raise ServiceError(403, "not_collaborator", "사용량은 담당자·협업자·관리자와 트레이스 읽기 그룹이 봅니다", "aops monitor")

    def agent_trace_links(self, agent_id: str) -> list[dict[str, Any]]:
        """The experiments this agent's traces go to (production, the dev app), with a link to their traces."""
        out = []
        for row in self.sql.run(f"SELECT * FROM {self.sql.table('trace_sources')} WHERE agent_id = :a ORDER BY env DESC", {"a": agent_id}):
            entry = {"env": row["env"], "experiment": row["experiment"], "workspace": row.get("workspace"), "experiment_id": None, "url": None}
            try:
                wc = self.client(row.get("workspace"))  # type: ignore[attr-defined]
                entry["experiment_id"] = self._experiment_id(wc, row["experiment"])
                if entry["experiment_id"]:
                    entry["url"] = f"{wc.config.host.rstrip('/')}/ml/experiments/{entry['experiment_id']}/traces"
            except Exception:  # the experiment is not reachable from here: shown without a link
                pass
            out.append(entry)
        return out

    def agent_usage(self, agent_id: str, days: int = 30) -> dict[str, Any]:
        """Token use, requests, latency and errors of one agent from the central traces, the last `days` days."""
        table, days = self.sql.table("aops_traces"), max(1, min(int(days), 365))
        where = f"agent_id = :a AND request_time >= date_sub(current_date(), {days})"
        daily = self.sql.run(
            f"SELECT CAST(request_time AS DATE) AS day, env, count(*) AS requests, sum(coalesce(input_tokens, 0)) AS input_tokens, "
            f"sum(coalesce(output_tokens, 0)) AS output_tokens, sum(coalesce(cache_read_tokens, 0)) AS cache_read_tokens, "
            f"sum(CASE WHEN status = 'ERROR' THEN 1 ELSE 0 END) AS errors FROM {table} WHERE {where} GROUP BY ALL ORDER BY day DESC, env",
            {"a": agent_id})
        totals = self.sql.one(
            f"SELECT count(*) AS requests, sum(coalesce(input_tokens, 0)) AS input_tokens, sum(coalesce(output_tokens, 0)) AS output_tokens, "
            f"sum(coalesce(cache_read_tokens, 0)) AS cache_read_tokens, count(DISTINCT user) AS users, "
            f"sum(CASE WHEN status = 'ERROR' THEN 1 ELSE 0 END) AS errors, percentile(execution_ms, 0.5) AS p50_ms, "
            f"percentile(execution_ms, 0.9) AS p90_ms, "
            f"sum(CASE WHEN coalesce(input_tokens, 0) + coalesce(output_tokens, 0) = 0 THEN 1 ELSE 0 END) AS without_tokens "
            f"FROM {table} WHERE {where}", {"a": agent_id}) or {}
        return {"agent_id": agent_id, "days": days, "totals": totals, "daily": daily}

    def usage_by_agent(self, agent_ids: list[str] | None, days: int = 30) -> list[dict[str, Any]]:
        """Token use per agent (and environment) from the central traces, the last `days` days; `agent_ids` limits it."""
        if agent_ids is not None and not agent_ids:
            return []
        table, days = self.sql.table("aops_traces"), max(1, min(int(days), 365))
        params: dict[str, Any] = {}
        only = ""
        if agent_ids is not None:
            names = [f":a{i}" for i in range(len(agent_ids))]
            params = {f"a{i}": a for i, a in enumerate(agent_ids)}
            only = f"AND agent_id IN ({', '.join(names)}) "
        return self.sql.run(
            f"SELECT agent_id, env, count(*) AS requests, sum(coalesce(input_tokens, 0)) AS input_tokens, "
            f"sum(coalesce(output_tokens, 0)) AS output_tokens, sum(coalesce(cache_read_tokens, 0)) AS cache_read_tokens, "
            f"count(DISTINCT user) AS users, sum(CASE WHEN status = 'ERROR' THEN 1 ELSE 0 END) AS errors, max(request_time) AS last_request "
            f"FROM {table} WHERE request_time >= date_sub(current_date(), {days}) {only}GROUP BY ALL "
            f"ORDER BY input_tokens + output_tokens DESC", params)

    def ensure_collect_job(self) -> int | None:
        """Prepare the scheduled collector for trace ingestion and Job recovery, starting at the first evaluation."""
        try:
            return self._job("collect")  # type: ignore[attr-defined]
        except Exception:
            return None

