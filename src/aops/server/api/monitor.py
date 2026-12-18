"""Monitoring: `aops monitor` (usage, budgets, costs, running agents and MCP, quality, guardrails).

Every response carries `as_of`, the time of the newest source row, because the sources lag
(usage up to 1 hour, billing up to 12 hours).
"""

from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field

from ..common import ALL, DBX, Link, command, todo
from ..dbx import caller_of, service_for

router = APIRouter(tags=["모니터링"])

Scope = Literal["me", "all"]


class UsageRow(BaseModel):
    key: str = Field(examples=["price-helper", "system.ai.claude-sonnet-4-6", "dev@example.com"])
    env: str | None = Field(None, examples=["prod"], description="group_by agent: prod(운영) | dev(개발 앱)")
    requests: int = Field(examples=[312])
    input_tokens: int = Field(examples=[1_204_000])
    output_tokens: int = Field(examples=[98_000])
    cache_read_tokens: int = Field(0, description="입력 중 캐시에서 읽은 토큰")
    users: int = 0
    errors: int = 0
    last_request: datetime | None = None
    mcp_calls: int = Field(0, examples=[41])


class UsageReport(BaseModel):
    scope: Scope
    group_by: Literal["user", "agent", "model", "harness"]
    since: datetime
    as_of: datetime
    rows: list[UsageRow]


class BudgetStatus(BaseModel):
    budget: str = Field(examples=["team-ai-monthly"])
    spent_usd: float = Field(examples=[412.5])
    limit_usd: float = Field(examples=[1000.0])
    ratio: float = Field(examples=[0.41])
    blocking: bool = Field(description="차단 기준이 걸린 Gateway 예산인지")
    as_of: datetime


class CostRow(BaseModel):
    key: str = Field(examples=["agent-bricks-price-helper"])
    basis: Literal["actual", "estimated"] = Field(description="actual: 청구 기록, estimated: 토큰 × 단가표")
    usd: float = Field(examples=[37.2])


class CostReport(BaseModel):
    scope: Scope
    since: datetime
    as_of: datetime
    rows: list[CostRow]


class RunningAgent(BaseModel):
    agent_id: str = Field(examples=["price-helper"])
    version: str = Field(examples=["1.2.0"])
    app_name: str = Field(examples=["agent-bricks-price-helper"])
    app_state: str = Field(examples=["RUNNING"])
    active_runs: int | None = Field(None, description="aops 상태 경로(/aops/status)가 있는 에이전트만")
    recent_mcp: list[str] = Field(default_factory=list, examples=[["system.ai.dbsql", "databricks.genie"]])
    links: list[Link] = Field(default_factory=list)


class QualityRow(BaseModel):
    agent_id: str
    version: str
    scorer: str = Field(examples=["correctness"])
    value: float = Field(examples=[0.88])
    samples: int = Field(examples=[120])


class GuardrailRow(BaseModel):
    agent_id: str | None = None
    rule: str = Field(examples=["kr-pii"])
    layer: Literal["instructions", "rules", "gateway", "judge"]
    blocked: int = Field(examples=[3])
    logged: int = Field(examples=[11])


class DashboardCreate(BaseModel):
    name: str = Field("aops 운영 현황", examples=["aops 운영 현황"])


@router.get("/monitor/usage", summary="토큰 사용량", **command("aops monitor", DBX, screen="console 운영 현황", note=(
    "지금은 group_by=agent만: 중앙 트레이스(aops_traces)에서 에이전트·환경별 요청·토큰·사용자·오류를 최근 days일로 모은다. "
    "scope=me는 내가 담당·협업하는 에이전트, all은 관리자와 트레이스 읽기 그룹")))
def usage(request: Request, scope: Scope = "me", group_by: Literal["user", "agent", "model", "harness"] = "agent",
          days: int = Query(30, ge=1, le=365)) -> UsageReport:
    if group_by != "agent":
        raise todo("aops monitor")
    svc = service_for("aops monitor")
    caller = caller_of(request, svc)
    if scope == "all" and not svc.reads_all_usage(caller):
        from ...dbx.service import ServiceError

        raise ServiceError(403, "not_admin", "모든 에이전트의 사용량은 관리자와 트레이스 읽기 그룹이 봅니다", "aops monitor")
    rows = svc.usage_by_agent(None if scope == "all" else svc.my_agent_ids(caller), days)
    since = datetime.now(timezone.utc) - timedelta(days=days)
    return UsageReport(scope=scope, group_by="agent", since=since, as_of=datetime.now(timezone.utc),
                       rows=[UsageRow(key=r["agent_id"], env=r.get("env"), requests=int(r["requests"]), input_tokens=int(r["input_tokens"] or 0),
                                      output_tokens=int(r["output_tokens"] or 0), cache_read_tokens=int(r["cache_read_tokens"] or 0),
                                      users=int(r["users"] or 0), errors=int(r["errors"] or 0), last_request=r.get("last_request"))
                             for r in rows])


@router.get("/monitor/budgets", summary="예산 소진율", **command("aops monitor", DBX, screen="console Monitor"))
def budgets(scope: Scope = "me") -> list[BudgetStatus]:
    raise todo("aops monitor")


@router.get("/monitor/costs", summary="비용 (실제·추정)", **command("aops monitor", DBX, screen="console Monitor"))
def costs(scope: Scope = "me", basis: Literal["actual", "estimated", "both"] = "both", since: datetime | None = None) -> CostReport:
    raise todo("aops monitor")


@router.get("/monitor/agents", summary="운영 중인 에이전트와 MCP", **command("aops monitor", DBX, screen="console Monitor"))
def running_agents(scope: Scope = "all") -> list[RunningAgent]:
    raise todo("aops monitor")


@router.get("/monitor/quality", summary="품질 점수 (배포된 에이전트)", **command("aops monitor", DBX, screen="console Monitor"))
def quality(agent_id: str | None = None) -> list[QualityRow]:
    raise todo("aops monitor")


@router.get("/monitor/guardrails", summary="가드레일 차단 집계", **command("aops monitor", ALL, screen="console Monitor"))
def guardrails(scope: Scope = "me", since: datetime | None = None) -> list[GuardrailRow]:
    raise todo("aops monitor")


@router.post("/monitor/dashboard", status_code=201, summary="사용량 대시보드 만들기 (AI/BI)", **command("aops monitor dashboard", DBX, note=(
    "관리자. 중앙 트레이스(aops_traces)·레지스트리·system.billing.usage로 프로젝트·에이전트별 사용·지연·오류·비용·평가·무결성을 보여 주는 "
    "AI/BI 대시보드를 /Workspace/aops 아래에 만든다")))
def create_dashboard(body: DashboardCreate, request: Request) -> Link:
    svc = service_for("aops monitor dashboard")
    made = svc.create_dashboard(caller_of(request, svc))
    return Link(url=made["url"], label="aops 사용량")


class MonitorStatus(BaseModel):
    server_version: str
    registry: str
    jobs: list[dict[str, Any]] = Field(description="평가·배포·수집·무결성 Job의 마지막 실행")
    stuck: list[dict[str, Any]] = Field(default_factory=list, description="한 시간 넘게 평가 중이거나 배포 중인 요청")


@router.get("/monitor/status", summary="서버·Job 상태", **command("aops monitor", DBX, screen="console 운영 현황"))
def monitor_status(request: Request) -> MonitorStatus:
    svc = service_for("aops monitor")
    caller_of(request, svc)
    return MonitorStatus(**svc.status())


@router.get("/monitor/integrity", summary="무결성 점검 결과", **command("aops monitor", DBX, screen="console 운영 현황",
            note="에이전트마다 마지막 점검: ok · mismatch(운영 자원이 승인된 버전과 다름) · error · registry_only"))
def integrity(request: Request) -> list[dict[str, Any]]:
    svc = service_for("aops monitor")
    caller_of(request, svc)
    return svc.integrity_rows()


@router.get("/monitor/dev-apps", summary="개발 앱 목록", **command("aops monitor", DBX, screen="console 운영 현황",
            note="에이전트마다 개발 앱과 마지막 개발 배포. 개발이 끝난 개발 앱은 지울 대상이다 (aops는 지우지 않음)"))
def dev_apps(request: Request) -> list[dict[str, Any]]:
    svc = service_for("aops monitor")
    caller_of(request, svc)
    return svc.dev_apps()
