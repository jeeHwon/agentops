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
        return {"run_id": run_id, "checked": len(out), "mismatch": [r for r in out if r["status"] != "ok"]}

    def _check_skill(self, agent_id: str, version: str, files: dict[str, bytes], production: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        from ..validate import skill_folders

        wanted = {s["skill_alias"]: s for s in self.version_skills(agent_id, version) if s.get("uc_name")}  # type: ignore[attr-defined]
        folders = skill_folders(files)
        bad, seen = [], []
        for alias, row in wanted.items():
            base = self._skill_path(row["uc_name"])  # type: ignore[attr-defined]
            remote = self._remote_files(base)  # type: ignore[attr-defined]
            if not remote:
                continue  # registry only: no UC skill to compare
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
        """The usage dashboard (AI/BI) on the central traces, the registry and system.billing.usage."""
        from databricks.sdk.service.dashboards import Dashboard

        from .service import is_admin

        if not is_admin(caller):
            from .base import ServiceError

            raise ServiceError(403, "not_admin", "사용량 대시보드는 관리자가 만듭니다", "aops monitor dashboard")
        spec = dashboard_spec(self.config.registry)
        made = self.w.lakeview.create(Dashboard(display_name="aops 운영 현황", serialized_dashboard=json.dumps(spec, ensure_ascii=False),
                                                warehouse_id=self.config.warehouse_id, parent_path=parent or "/Workspace/aops"))
        return {"dashboard_id": made.dashboard_id, "url": f"{self.w.config.host.rstrip('/')}/dashboardsv3/{made.dashboard_id}"}


def dashboard_spec(registry: str) -> dict[str, Any]:
    """Datasets and one page: use, latency and errors per project and agent; cost of the agent apps; evaluations."""
    traces = f"{registry}.aops_traces"
    datasets = [
        ("daily", "일별 사용", f"SELECT date_trunc('DAY', request_time) AS day, coalesce(project_id, '(개인)') AS project, agent_id, "
                             f"count(*) AS traces, sum(CASE WHEN status = 'ERROR' THEN 1 ELSE 0 END) AS errors, "
                             f"percentile(execution_ms, 0.5) AS p50_ms, percentile(execution_ms, 0.9) AS p90_ms, count(DISTINCT user) AS users "
                             f"FROM {traces} WHERE env = 'prod' GROUP BY ALL"),
        ("cost", "에이전트 앱 비용", "SELECT date_trunc('DAY', usage_date) AS day, usage_metadata.app_name AS app, sum(usage_quantity) AS dbus "
                                  "FROM system.billing.usage WHERE usage_metadata.app_name LIKE 'agent-bricks-%' GROUP BY ALL"),
        ("evals", "평가 결과", f"SELECT agent_id, status, count(*) AS runs, max(ended_at) AS last FROM {registry}.validation_runs GROUP BY ALL"),
        ("integrity", "무결성 점검", f"SELECT agent_id, version, status, checked_at FROM {registry}.integrity_checks "
                                  "QUALIFY row_number() OVER (PARTITION BY agent_id ORDER BY checked_at DESC) = 1"),
    ]

    def table(name: str, dataset: str, columns: list[str], x: int, y: int, w: int = 6, h: int = 6) -> dict[str, Any]:
        return {"widget": {"name": name, "queries": [{"name": "main_query", "query": {
            "datasetName": dataset, "fields": [{"name": c, "expression": f"`{c}`"} for c in columns], "disaggregated": True}}],
            "spec": {"version": 1, "widgetType": "table", "encodings": {"columns": [{"fieldName": c, "displayName": c} for c in columns]}}},
            "position": {"x": x, "y": y, "width": w, "height": h}}

    return {
        "datasets": [{"name": n, "displayName": d, "queryLines": [q]} for n, d, q in datasets],
        "pages": [{"name": "overview", "displayName": "운영 현황", "layout": [
            table("use", "daily", ["day", "project", "agent_id", "traces", "errors", "p50_ms", "p90_ms", "users"], 0, 0, 12, 8),
            table("cost", "cost", ["day", "app", "dbus"], 0, 8),
            table("evals", "evals", ["agent_id", "status", "runs", "last"], 6, 8),
            table("integrity", "integrity", ["agent_id", "version", "status", "checked_at"], 0, 14, 12, 6),
        ]}],
    }

