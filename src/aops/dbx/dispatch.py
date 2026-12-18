"""Durable Lakeflow submissions. Only rows with a saved job ID can be replayed."""
from __future__ import annotations

import logging
from typing import Any

from .sql import CONFLICTS, SqlError

log = logging.getLogger(__name__)


def run_status(run: Any) -> tuple[str | None, str | None]:
    """Jobs 2.2 status, with a fallback for responses from older workspaces."""
    status = getattr(run, "status", None)
    state = getattr(getattr(status, "state", None), "value", None)
    if state:
        details = getattr(status, "termination_details", None)
        return state, getattr(getattr(details, "code", None), "value", None)
    legacy = getattr(run, "state", None)
    return (getattr(getattr(legacy, "life_cycle_state", None), "value", None),
            getattr(getattr(legacy, "result_state", None), "value", None))


class DispatchMixin:
    sql: Any
    w: Any

    def _claim_deployment(self, gate: dict[str, Any], deployment_id: str, actor: str, detail: dict[str, Any],
                          job_id: int | None) -> bool:
        """Commit the winning transition and its deployment and audit row together."""
        gates = self.sql.table("release_gates")
        deployments = self.sql.table("deployments")
        events = self.sql.table("agent_events")
        ids = {"g": gate["gate_id"], "d": deployment_id}
        winner = f"FROM {gates} WHERE gate_id = :g AND deployment_id = :d AND decision = 'approved'"
        try:
            self.sql.atomic([
                (f"UPDATE {gates} SET decision = 'approved', deployment_id = :d, updated_at = current_timestamp() "
                 "WHERE gate_id = :g AND decision = 'pending_approval'", ids),
                (f"INSERT INTO {deployments} SELECT :d, :g, agent_id, version, 'production', NULL, NULL, 'running', "
                 f"NULL, parse_json(:meta), current_timestamp(), NULL {winner}",
                 {**ids, "meta": {"dispatch_job_id": job_id} if job_id else {}}),
                (f"INSERT INTO {events} SELECT uuid(), agent_id, version, 'gate_approved', :actor, "
                 f"current_timestamp(), parse_json(:detail) {winner}", {**ids, "actor": actor, "detail": detail}),
            ])
        except SqlError as exc:
            if not any(code in str(exc) for code in CONFLICTS):
                raise
            if not self.sql.one(f"SELECT 1 FROM {gates} WHERE gate_id = :g AND decision <> 'pending_approval'",
                                {"g": gate["gate_id"]}):
                raise
            return False
        return bool(self.sql.one(f"SELECT 1 FROM {deployments} WHERE deployment_id = :d", {"d": deployment_id}))

    def _job_failure(self, kind: str, row_id: str, reason: str) -> None:
        if kind == "evaluate":
            self.sql.run(f"UPDATE {self.sql.table('validation_runs')} SET status = 'error', failure_reason = :msg, "
                         "ended_at = current_timestamp() WHERE validation_run_id = :id AND status IN ('queued','running')",
                         {"id": row_id, "msg": reason})
        else:
            self.sql.run(f"UPDATE {self.sql.table('deployments')} SET status = 'failed', detail = parse_json(:detail), "
                         "ended_at = current_timestamp() WHERE deployment_id = :id AND status = 'running'",
                         {"id": row_id, "detail": {"error": reason}})

    def _dispatch(self, kind: str, job_id: int, target: str, row_id: str, *, recovery=False) -> None:
        from databricks.sdk.errors import BadRequest, NotFound, PermissionDenied, Unauthenticated

        table, key = (("validation_runs", "validation_run_id") if kind == "evaluate" else ("deployments", "deployment_id"))
        for attempt in range(2):
            try:
                run = self.w.jobs.run_now(job_id, job_parameters={"id": target}, idempotency_token=f"aops-{kind}-{row_id}")
                if not run.run_id:
                    raise RuntimeError("Jobs response missing run_id")
            except (BadRequest, PermissionDenied, Unauthenticated, NotFound) as exc:
                if not recovery and not attempt:
                    self._job_failure(kind, row_id, f"Job 제출 거절 ({type(exc).__name__})")
                    return
                raise  # an earlier ambiguous attempt may already have started
            except Exception:
                if not attempt:
                    continue
                if recovery:
                    raise
                log.exception("Job submission unresolved, retry with the same token on collection: %s", row_id)
                return
            self.sql.run(f"UPDATE {self.sql.table(table)} SET job_run_id = :j WHERE {key} = :id AND job_run_id IS NULL",
                         {"id": row_id, "j": run.run_id})
            return

    def reconcile_jobs(self) -> int:
        """Scheduled collector checks abandoned submissions and runs that exited before writing a verdict."""
        rows = self.sql.run(
            f"SELECT 'deploy' AS kind, deployment_id AS id, gate_id AS target, job_run_id, detail:dispatch_job_id::bigint AS job_id "
            f"FROM {self.sql.table('deployments')} WHERE environment = 'production' AND status = 'running' "
            "AND started_at < current_timestamp() - INTERVAL 2 MINUTES AND (job_run_id IS NOT NULL OR detail:dispatch_job_id IS NOT NULL) "
            "UNION ALL SELECT 'evaluate', validation_run_id, validation_run_id, job_run_id, checks:dispatch_job_id::bigint "
            f"FROM {self.sql.table('validation_runs')} WHERE status IN ('queued','running') AND mode = 'job' "
            "AND started_at < current_timestamp() - INTERVAL 2 MINUTES AND (job_run_id IS NOT NULL OR checks:dispatch_job_id IS NOT NULL)")
        errors = 0
        for row in rows:
            try:
                if row.get("job_run_id"):
                    state, result = run_status(self.w.jobs.get_run(int(row["job_run_id"])))
                    if state in ("TERMINATED", "SKIPPED", "INTERNAL_ERROR"):
                        self._job_failure(row["kind"], row["id"], f"Job 종료 후 결과 없음 ({state}, {result}). 운영 자원을 확인하세요")
                else:
                    self._dispatch(row["kind"], int(row["job_id"]), row["target"], row["id"], recovery=True)
            except Exception:
                log.exception("Could not reconcile %s", row["id"])
                errors += 1
        return errors
