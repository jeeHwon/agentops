"""Management and monitoring: the integrity check, the server and Job status, the dev apps, the usage dashboard.

- integrity (`aops-integrity`, a scheduled Job as the aops service principal): each production resource still is
  the approved version. A skill's UC skill files hash as the version's skill folder; a no-code production Genie's
  definition hashes as the version's; a code agent's production app source has the version's files (agent.toml
  and app.yaml are the deploy's own copies and are left out). Each run adds rows to `integrity_checks`.
- status: the last runs of the evaluate, deploy, collect and integrity Jobs, and requests that seem stuck.
- dev apps: every agent's dev app and its last dev deploy (dev apps are to be removed when done; aops lists them).
- dashboard: an AI/BI dashboard on the central traces (`aops_traces`), the registry and the billing system table.
"""

from __future__ import annotations

import json
from typing import Any

from .. import package
from .base import now_id

STUCK_MINUTES = 60
JOBS = ("evaluate", "deploy", "collect", "integrity")


class MonitoringMixin:
    w: Any
    sql: Any
    config: Any

    # ── integrity ───────────────────────────────────────────────────────────

    def check_integrity(self) -> dict[str, Any]:
        """Every production resource against its approved version; one row per agent in integrity_checks."""
        run_id = now_id()
        rows = self.sql.run(f"SELECT p.agent_id, p.current_version, p.target, a.build_type, a.lifecycle FROM "
                            f"{self.sql.table('agent_production')} p JOIN {self.sql.table('agents')} a ON a.agent_id = p.agent_id")
        out = []
        for row in rows:
            if row.get("lifecycle") == "archived":
                continue
            try:
                version = self.version(row["agent_id"], row["current_version"])  # type: ignore[attr-defined]
                files = package.read(self.w.files.download(version["artifact_path"]).contents.read())
                kind = row.get("build_type") or "skill"
                production = self.production(row["agent_id"]) or {}  # type: ignore[attr-defined]
                status, detail = {"skill": self._check_skill, "no_code": self._check_genie, "code": self._check_app}[kind](
                    row["agent_id"], row["current_version"], files, production)
            except Exception as error:
                status, detail = "error", {"error": f"{type(error).__name__}: {str(error)[:300]}"}
            out.append({"agent_id": row["agent_id"], "version": row["current_version"], "status": status, "detail": detail})
        if out:
            values = ", ".join(f"(:r, :a{i}, :v{i}, :s{i}, parse_json(:d{i}), current_timestamp())" for i in range(len(out)))
            params: dict[str, Any] = {"r": run_id}
            for i, r in enumerate(out):
                params.update({f"a{i}": r["agent_id"], f"v{i}": r["version"], f"s{i}": r["status"], f"d{i}": json.dumps(r["detail"], ensure_ascii=False)})
            self.sql.run(f"INSERT INTO {self.sql.table('integrity_checks')} (run_id, agent_id, version, status, detail, checked_at) "
                         f"VALUES {values}", params)
        return {"run_id": run_id, "checked": len(out), "mismatch": [r for r in out if r["status"] not in ("ok", "registry_only")]}

    def _check_skill(self, agent_id: str, version: str, files: dict[str, bytes], production: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        from ..validate import skill_folders

        wanted = {s["skill_alias"]: s for s in self.version_skills(agent_id, version) if s.get("uc_name")}  # type: ignore[attr-defined]
        from databricks.sdk.errors import NotFound

        folders = skill_folders(files)
        targets = {name.strip() for name in (production.get("target") or "").split(",") if name.strip()}
        if not targets:
            return "registry_only", {"skills": [], "different": []}
        bad = sorted(targets - {r["uc_name"] for r in wanted.values()})
        seen = []
        for alias, row in wanted.items():
            if row["uc_name"] not in targets:
                continue
            base = self._skill_path(row["uc_name"])  # type: ignore[attr-defined]
            try:
                remote = self._remote_files(base)  # type: ignore[attr-defined]
            except NotFound:
                remote = []
            if not remote:
                bad.append(row["uc_name"])
                continue
            content = [(rel, self.w.files.download(f"{base}/{rel}").contents.read()) for rel in sorted(remote)]
            seen.append(row["uc_name"])
            if package.files_sha256(content) != package.files_sha256(list(folders.get(alias, {}).items())):
                bad.append(row["uc_name"])
        return ("mismatch" if bad else "ok"), {"skills": seen, "different": bad}

    def _check_genie(self, agent_id: str, version: str, files: dict[str, bytes], production: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        from . import genie_rules, nocode

        wc = self.client(production.get("workspace"))  # type: ignore[attr-defined]
        live = wc.genie.get_space(production["target"], include_serialized_space=True).serialized_space
        same = bool(live) and genie_rules.definition_hash(json.loads(live)) == genie_rules.definition_hash(nocode.definition_of(files))
        return ("ok" if same else "mismatch"), {"space_id": production["target"]}

    def _check_app(self, agent_id: str, version: str, files: dict[str, bytes], production: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        import base64

        from databricks.sdk.service.workspace import ExportFormat

        wc = self.client(production.get("workspace"))  # type: ignore[attr-defined]
        app = wc.apps.get(production["target"])
        source = getattr(getattr(app, "active_deployment", None), "source_code_path", None)
        if not source:
            return "error", {"app": production["target"], "error": "운영 앱에 배포된 소스가 없습니다"}
        different = []
        for rel, data in sorted(files.items()):
            if rel in ("agent.toml", "app.yaml") or rel.startswith("."):
                continue  # the deploy writes its own agent.toml and app.yaml
            try:
                got = base64.b64decode(wc.workspace.export(f"{source}/{rel}", format=ExportFormat.AUTO).content or "")
            except Exception:
                got = None
            if got != data:
                different.append(rel)
        return ("mismatch" if different else "ok"), {"app": production["target"], "source": source, "different": different[:50]}

    def integrity_rows(self, limit: int = 200) -> list[dict[str, Any]]:
        """The last check of each agent."""
        from .sql import loads

        rows = self.sql.run(f"SELECT * FROM {self.sql.table('integrity_checks')} QUALIFY row_number() OVER "
                            f"(PARTITION BY agent_id ORDER BY checked_at DESC) = 1 ORDER BY status DESC, agent_id LIMIT {int(limit)}")
        return [{**r, "detail": loads(r.get("detail")) or {}} for r in rows]

    # ── status ──────────────────────────────────────────────────────────────

    def status(self) -> dict[str, Any]:
        """The Jobs' last runs and the requests that seem stuck."""
        from .. import __version__

        jobs = []
        for kind in JOBS:
            entry: dict[str, Any] = {"kind": kind, "name": f"aops-{kind}", "job_id": None, "last": None}
            try:
                found = next(iter(self.w.jobs.list(name=f"aops-{kind}")), None)
                if found and kind in ("collect", "integrity") and self.config.dist_wheel:
                    self._job(kind)  # type: ignore[attr-defined]  # scheduled Jobs follow this server's package
                if found:
                    entry["job_id"] = found.job_id
                    run = next(iter(self.w.jobs.list_runs(job_id=found.job_id, limit=1)), None)
                    if run:
                        state = run.state
                        entry["last"] = {"run_id": run.run_id, "url": run.run_page_url, "start_time": run.start_time,
                                         "state": getattr(getattr(state, "life_cycle_state", None), "value", None),
                                         "result": getattr(getattr(state, "result_state", None), "value", None)}
            except Exception as error:
                entry["error"] = f"{type(error).__name__}"
            jobs.append(entry)
        stuck = self.sql.run(
            f"SELECT g.gate_id, g.agent_id, g.version, g.decision, d.status AS deployment_status, g.updated_at FROM "
            f"{self.sql.table('release_gates')} g LEFT JOIN {self.sql.table('deployments')} d ON d.deployment_id = g.deployment_id "
            f"WHERE (g.decision = 'validating' OR (g.decision = 'approved' AND d.status = 'running')) "
            f"AND g.updated_at < current_timestamp() - INTERVAL {STUCK_MINUTES} MINUTES ORDER BY g.updated_at")
        return {"server_version": __version__, "registry": self.config.registry, "jobs": jobs, "stuck": stuck}

    def dev_apps(self) -> list[dict[str, Any]]:
        """Each agent's last dev deploy (one dev app per agent)."""
        from .sql import loads

        rows = self.sql.run(f"SELECT * FROM {self.sql.table('deployments')} WHERE environment = 'dev' QUALIFY row_number() OVER "
                            "(PARTITION BY agent_id ORDER BY started_at DESC) = 1 ORDER BY started_at DESC")
        return [{"agent_id": r["agent_id"], "app_name": r.get("target"), "status": r["status"], "app_url": r.get("app_url"),
                 "started_at": r["started_at"], "detail": loads(r.get("detail")) or {}} for r in rows]

    # ── dashboard ───────────────────────────────────────────────────────────

    def create_dashboard(self, caller: Any, parent: str | None = None) -> dict[str, Any]:
        """The usage dashboard (AI/BI) on the central traces, the registry and system.billing.usage. One per
        installation: made the first time, brought up to date after (same address), and published so the
        trace readers' group can open it."""
        from databricks.sdk.service.dashboards import Dashboard

        from .service import is_admin

        if not is_admin(caller):
            from .base import ServiceError

            raise ServiceError(403, "not_admin", "사용량 대시보드는 관리자가 만듭니다", "aops monitor dashboard")
        from databricks.sdk.errors import PermissionDenied

        # /Workspace/aops when the aops service principal may write there (a workspace admin), else its own home
        home = f"/Workspace/Users/{self.w.current_user.me().user_name}/aops"
        places = [parent] if parent else ["/Workspace/aops", home]
        spec = json.dumps(dashboard_spec(self.config.registry), ensure_ascii=False)
        found = None
        for place in places:  # the dashboard is a workspace file <place>/<name>.lvdash.json; its resource id is the dashboard id
            try:
                found = self.w.workspace.get_status(f"{place}/{DASHBOARD_NAME}.lvdash.json").resource_id
                break
            except Exception:
                continue
        if found:
            made = self.w.lakeview.update(found, Dashboard(display_name=DASHBOARD_NAME, serialized_dashboard=spec,
                                                           warehouse_id=self.config.warehouse_id))
        else:
            made = None
            for place in places:
                try:
                    self.w.workspace.mkdirs(place)
                    made = self.w.lakeview.create(Dashboard(display_name=DASHBOARD_NAME, serialized_dashboard=spec,
                                                            warehouse_id=self.config.warehouse_id, parent_path=place))
                    break
                except PermissionDenied:
                    if place == places[-1]:
                        raise
        self.w.lakeview.publish(made.dashboard_id, embed_credentials=True, warehouse_id=self.config.warehouse_id)
        readers = (self.settings().get("trace") or {}).get("readers")  # type: ignore[attr-defined]
        if readers:  # the people who read the central traces read the dashboard (as the aops service principal)
            try:
                from databricks.sdk.service.iam import AccessControlRequest, PermissionLevel

                self.w.permissions.update("dashboards", made.dashboard_id, access_control_list=[
                    AccessControlRequest(group_name=readers, permission_level=PermissionLevel.CAN_RUN)])
            except Exception:
                pass
        return {"dashboard_id": made.dashboard_id, "url": f"{self.w.config.host.rstrip('/')}/dashboardsv3/{made.dashboard_id}/published"}


DASHBOARD_NAME = "aops 사용량"


def dashboard_spec(registry: str) -> dict[str, Any]:
    """Token use first (benchmarked on the AI Gateway usage dashboard and the MLflow experiment overview: tokens in,
    out and cached, requests, tokens per request, per agent and person over time), then latency, errors and cost."""
    traces, agents = f"{registry}.aops_traces", f"{registry}.agents"
    usage = (f"SELECT t.trace_id, t.request_time, CAST(t.request_time AS DATE) AS day, t.agent_id, coalesce(a.name, t.agent_id) AS agent, "
             f"coalesce(a.owner, '-') AS owner, coalesce(t.project_id, '(개인용)') AS project, "
             f"CASE t.env WHEN 'prod' THEN '운영' WHEN 'dev' THEN '개발' ELSE t.env END AS env, "
             f"CASE coalesce(a.build_type, t.build_type) WHEN 'skill' THEN '스킬 기반' WHEN 'code' THEN '코드 기반' WHEN 'no_code' THEN '노코드' "
             f"ELSE '-' END AS kind, coalesce(t.user, '(기록 없음)') AS user, coalesce(t.input_tokens, 0) AS input_tokens, "
             f"coalesce(t.output_tokens, 0) AS output_tokens, coalesce(t.cache_read_tokens, 0) AS cache_read_tokens, "
             f"coalesce(t.input_tokens, 0) + coalesce(t.output_tokens, 0) AS total_tokens, t.execution_ms / 1000.0 AS latency_s, "
             f"CASE WHEN t.status = 'ERROR' THEN 1 ELSE 0 END AS is_error "
             f"FROM {traces} t LEFT JOIN {agents} a ON a.agent_id = t.agent_id ")
    datasets = [
        {"name": "usage", "displayName": "트레이스 (토큰·지연·오류)", "queryLines": [usage], "columns": [
            {"displayName": "요청당 토큰", "description": "입력+출력 토큰 / 요청", "expression": "SUM(`total_tokens`) / COUNT(`trace_id`)"},
            {"displayName": "캐시 비율", "description": "입력 토큰 중 캐시에서 읽은 비율", "expression": "SUM(`cache_read_tokens`) / NULLIF(SUM(`input_tokens`), 0)"},
            {"displayName": "오류율", "description": "오류로 끝난 요청의 비율", "expression": "SUM(`is_error`) / COUNT(`trace_id`)"},
        ]},
        {"name": "by_agent", "displayName": "에이전트별 (전체 기간)", "queryLines": [
            f"SELECT agent, owner, project, env, count(*) AS requests, sum(input_tokens) AS input_tokens, sum(output_tokens) AS output_tokens, "
            f"sum(cache_read_tokens) AS cache_read_tokens, sum(total_tokens) AS total_tokens, "
            f"round(sum(total_tokens) / count(*)) AS tokens_per_request, count(DISTINCT user) AS users, sum(is_error) AS errors, "
            f"round(percentile(latency_s, 0.5), 1) AS p50_s, round(percentile(latency_s, 0.9), 1) AS p90_s, max(request_time) AS last_request "
            f"FROM ({usage}) GROUP BY ALL ORDER BY total_tokens DESC "]},
        {"name": "cost", "displayName": "에이전트 앱 비용", "queryLines": [
            # the apps of aops agents only (production agent-bricks-<ID>, dev agent-bricks-<ID>-dev), not every agent-bricks-* app
            f"SELECT u.usage_date AS day, u.usage_metadata.app_name AS app, a.agent_id, sum(u.usage_quantity) AS dbus FROM system.billing.usage u "
            f"JOIN {agents} a ON u.usage_metadata.app_name IN (concat('agent-bricks-', a.agent_id), concat('agent-bricks-', a.agent_id, '-dev')) "
            "GROUP BY ALL "]},
        {"name": "evals", "displayName": "평가 결과", "queryLines": [
            f"SELECT agent_id, status, count(*) AS runs, max(ended_at) AS last FROM {registry}.validation_runs GROUP BY ALL ORDER BY last DESC "]},
        {"name": "integrity", "displayName": "무결성 점검", "queryLines": [
            f"SELECT agent_id, version, status, checked_at FROM {registry}.integrity_checks "
            "QUALIFY row_number() OVER (PARTITION BY agent_id ORDER BY checked_at DESC) = 1 "]},
    ]
    compact = {"type": "number", "abbreviation": "compact", "decimalPlaces": {"type": "max", "places": 1}}

    def field(name: str, expression: str) -> dict[str, str]:
        return {"name": name, "expression": expression}

    def widget(name: str, dataset: str, fields: list[dict[str, str]], spec: dict[str, Any], x: int, y: int, w: int, h: int,
               disaggregated: bool = False) -> dict[str, Any]:
        return {"widget": {"name": name, "queries": [{"name": "main_query", "query": {
            "datasetName": dataset, "fields": fields, "disaggregated": disaggregated}}], "spec": spec},
            "position": {"x": x, "y": y, "width": w, "height": h}}

    def counter(name: str, title: str, value: dict[str, str], x: int, fmt: dict[str, Any] | None = None, spark: bool = True) -> dict[str, Any]:
        fields = [value] + ([field("daily(day)", 'DATE_TRUNC("DAY", `day`)')] if spark else [])
        encodings: dict[str, Any] = {"value": {"fieldName": value["name"], "displayName": title, **({"format": fmt} if fmt else {})}}
        if spark:
            encodings["period"] = {"fieldName": "daily(day)"}
        return widget(name, "usage", fields, {"version": 2, "widgetType": "counter", "encodings": encodings,
                                              "frame": {"showTitle": True, "title": title}}, x % 12, 2 + (x // 12) * 3, 4, 3)

    def text(name: str, lines: list[str], y: int, h: int = 1) -> dict[str, Any]:
        return {"widget": {"name": name, "multilineTextboxSpec": {"lines": lines}}, "position": {"x": 0, "y": y, "width": 12, "height": h}}

    def table(name: str, title: str, dataset: str, columns: list[tuple[str, str]], x: int, y: int, w: int, h: int) -> dict[str, Any]:
        return widget(name, dataset, [field(c, f"`{c}`") for c, _ in columns], {
            "version": 2, "widgetType": "table", "encodings": {"columns": [{"fieldName": c, "displayName": d} for c, d in columns]},
            "frame": {"showTitle": True, "title": title}}, x, y, w, h, disaggregated=True)

    daily = field("daily(day)", 'DATE_TRUNC("DAY", `day`)')
    tokens_page = [
        text("title", ["## 에이전트 토큰 사용량\n", "\n", "중앙 트레이스(aops_traces)에서. 수집 Job의 주기만큼 늦습니다. 위의 필터로 에이전트·담당자·기간을 고릅니다."], 0, 2),
        counter("total-tokens", "총 토큰", field("sum(total_tokens)", "SUM(`total_tokens`)"), 0, compact),
        counter("input-tokens", "입력 토큰", field("sum(input_tokens)", "SUM(`input_tokens`)"), 4, compact),
        counter("output-tokens", "출력 토큰", field("sum(output_tokens)", "SUM(`output_tokens`)"), 8, compact),
        counter("requests", "요청", field("count(trace_id)", "COUNT(`trace_id`)"), 12, compact),
        counter("tokens-per-request", "요청당 토큰", field("measure(요청당 토큰)", "MEASURE(`요청당 토큰`)"), 16,
                {"type": "number-plain", "abbreviation": "compact", "decimalPlaces": {"type": "max", "places": 1}}, spark=False),
        counter("cache-ratio", "캐시 비율", field("measure(캐시 비율)", "MEASURE(`캐시 비율`)"), 20,
                {"type": "number-percent", "decimalPlaces": {"type": "max", "places": 1}}, spark=False),
        widget("daily-tokens", "usage", [daily, field("sum(input_tokens)", "SUM(`input_tokens`)"), field("sum(output_tokens)", "SUM(`output_tokens`)")], {
            "version": 3, "widgetType": "line", "encodings": {
                "x": {"fieldName": "daily(day)", "scale": {"type": "temporal"}, "displayName": "날짜"},
                "y": {"scale": {"type": "quantitative"}, "format": compact, "fields": [
                    {"fieldName": "sum(input_tokens)", "displayName": "입력 토큰"}, {"fieldName": "sum(output_tokens)", "displayName": "출력 토큰"}]}},
            "frame": {"showTitle": True, "title": "일별 토큰"}}, 0, 8, 6, 6),
        widget("tokens-by-agent", "usage", [field("agent", "`agent`"), field("sum(total_tokens)", "SUM(`total_tokens`)")], {
            "version": 3, "widgetType": "bar", "encodings": {
                "x": {"fieldName": "sum(total_tokens)", "scale": {"type": "quantitative"}, "displayName": "토큰", "format": compact},
                "y": {"fieldName": "agent", "scale": {"type": "categorical"}, "displayName": "에이전트"}},
            "frame": {"showTitle": True, "title": "에이전트별 토큰"}}, 6, 8, 6, 6),
        widget("daily-requests", "usage", [daily, field("env", "`env`"), field("count(trace_id)", "COUNT(`trace_id`)")], {
            "version": 3, "widgetType": "bar", "encodings": {
                "x": {"fieldName": "daily(day)", "scale": {"type": "temporal"}, "displayName": "날짜"},
                "y": {"fieldName": "count(trace_id)", "scale": {"type": "quantitative"}, "displayName": "요청"},
                "color": {"fieldName": "env", "scale": {"type": "categorical"}, "displayName": "환경"}},
            "frame": {"showTitle": True, "title": "일별 요청 (운영·개발)"}}, 0, 14, 6, 6),
        widget("tokens-by-user", "usage", [field("user", "`user`"), field("sum(total_tokens)", "SUM(`total_tokens`)")], {
            "version": 3, "widgetType": "bar", "encodings": {
                "x": {"fieldName": "sum(total_tokens)", "scale": {"type": "quantitative"}, "displayName": "토큰", "format": compact},
                "y": {"fieldName": "user", "scale": {"type": "categorical"}, "displayName": "사용자"}},
            "frame": {"showTitle": True, "title": "사용자별 토큰"}}, 6, 14, 6, 6),
        table("agents-table", "에이전트별 상세 (전체 기간, 에이전트·담당자·프로젝트·환경 필터)", "by_agent", [
            ("agent", "에이전트"), ("owner", "담당자"), ("project", "프로젝트"), ("env", "환경"), ("requests", "요청"),
            ("input_tokens", "입력"), ("output_tokens", "출력"), ("cache_read_tokens", "캐시 읽기"), ("total_tokens", "합계"),
            ("tokens_per_request", "요청당"), ("users", "사용자"), ("errors", "오류"), ("p50_s", "p50 (초)"), ("p90_s", "p90 (초)"),
            ("last_request", "마지막 요청")], 0, 20, 12, 7),
    ]
    ops_page = [
        widget("daily-latency", "usage", [daily, field("avg(latency_s)", "AVG(`latency_s`)"), field("max(latency_s)", "MAX(`latency_s`)")], {
            "version": 3, "widgetType": "line", "encodings": {
                "x": {"fieldName": "daily(day)", "scale": {"type": "temporal"}, "displayName": "날짜"},
                "y": {"scale": {"type": "quantitative"}, "fields": [
                    {"fieldName": "avg(latency_s)", "displayName": "평균 (초)"}, {"fieldName": "max(latency_s)", "displayName": "최대 (초)"}]}},
            "frame": {"showTitle": True, "title": "응답 시간"}}, 0, 0, 6, 6),
        widget("daily-errors", "usage", [daily, field("sum(is_error)", "SUM(`is_error`)")], {
            "version": 3, "widgetType": "bar", "encodings": {
                "x": {"fieldName": "daily(day)", "scale": {"type": "temporal"}, "displayName": "날짜"},
                "y": {"fieldName": "sum(is_error)", "scale": {"type": "quantitative"}, "displayName": "오류"}},
            "frame": {"showTitle": True, "title": "일별 오류"}}, 6, 0, 6, 6),
        widget("app-cost", "cost", [field("daily(day)", 'DATE_TRUNC("DAY", `day`)'), field("app", "`app`"), field("sum(dbus)", "SUM(`dbus`)")], {
            "version": 3, "widgetType": "bar", "encodings": {
                "x": {"fieldName": "daily(day)", "scale": {"type": "temporal"}, "displayName": "날짜"},
                "y": {"fieldName": "sum(dbus)", "scale": {"type": "quantitative"}, "displayName": "DBU"},
                "color": {"fieldName": "app", "scale": {"type": "categorical"}, "displayName": "앱"}},
            "frame": {"showTitle": True, "title": "에이전트 앱 비용 (DBU)"}}, 0, 6, 12, 6),
        table("evals", "평가 결과", "evals", [("agent_id", "에이전트"), ("status", "결과"), ("runs", "횟수"), ("last", "마지막")], 0, 12, 6, 6),
        table("integrity", "무결성 점검", "integrity", [("agent_id", "에이전트"), ("version", "버전"), ("status", "결과"), ("checked_at", "점검")], 6, 12, 6, 6),
    ]

    def pick(name: str, title: str, column: str, kind: str = "filter-multi-select") -> dict[str, Any]:
        sets = ["usage"] + ([] if column == "day" else ["by_agent"])
        return {"widget": {"name": name, "queries": [{"name": f"{d}_{column}", "query": {
            "datasetName": d, "fields": [field(column, f"`{column}`")], "disaggregated": False}} for d in sets],
            "spec": {"version": 2, "widgetType": kind, "encodings": {"fields": [
                {"fieldName": column, "displayName": title, "queryName": f"{d}_{column}"} for d in sets]},
                "frame": {"showTitle": True, "title": title}}}}

    filters = [pick("filter-day", "기간", "day", "filter-date-range-picker"), pick("filter-agent", "에이전트", "agent"),
               pick("filter-owner", "담당자", "owner"), pick("filter-project", "프로젝트", "project"), pick("filter-env", "환경", "env")]
    x = 0
    for i, f in enumerate(filters):  # one row: the date range wider, the rest two columns each
        f["position"] = {"x": x, "y": 0, "width": 4 if i == 0 else 2, "height": 2}
        x += f["position"]["width"]

    return {
        "datasets": datasets,
        "pages": [
            {"name": "tokens", "displayName": "토큰 사용량", "pageType": "PAGE_TYPE_CANVAS", "layoutVersion": "GRID_V1", "layout": tokens_page},
            {"name": "operations", "displayName": "지연·오류·비용", "pageType": "PAGE_TYPE_CANVAS", "layoutVersion": "GRID_V1", "layout": ops_page},
            {"name": "filters", "displayName": "필터", "pageType": "PAGE_TYPE_GLOBAL_FILTERS", "layoutVersion": "GRID_V1", "layout": filters},
        ],
        "uiSettings": {"theme": {
            "canvasBackgroundColor": {"light": "#F7F7F7", "dark": "#1F272D"},
            "widgetBackgroundColor": {"light": "#FFFFFF", "dark": "#11171C"},
            "widgetBorderColor": {"light": "#FFFFFF", "dark": "#11171C"},
            "fontColor": {"light": "#11171C", "dark": "#E8ECF0"},
            "selectionColor": {"light": "#2272B4", "dark": "#8ACAFF"},
            "visualizationColors": ["#2272B4", "#FF7E5C", "#4E9F8F", "#F2B93B", "#8E6CC0", "#6FA8DC", "#C96F9E"],
            "widgetHeaderAlignment": "LEFT"}},
    }
