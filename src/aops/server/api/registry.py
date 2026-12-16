"""Registry (read side): agents, versions, validation runs, deployments, production, events.

Field names follow the registry tables (`agents`, `agent_versions`, `agent_version_skills`,
`validation_runs`, `deployments`, `agent_production`, `agent_events`). Enumerations are the English
codes stored in Delta; screens translate them to Korean labels.
"""

from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Query, Request, Response
from pydantic import BaseModel, Field

from ...dbx.service import ServiceError
from ...dbx.sql import loads
from ..common import DBX, Link, Page, command
from ..dbx import caller_of, service_for

router = APIRouter(tags=["레지스트리"])

BuildType = Literal["skill", "code", "no_code"]
Lifecycle = Literal["registered", "production", "archived"]
VersionStatus = Literal["registered", "production", "retired"]
RunStatus = Literal["queued", "running", "passed", "failed", "stale", "error"]


class Agent(BaseModel):
    agent_id: str = Field(examples=["price-helper"])
    name: str = Field(examples=["가격 도우미"])
    description: str | None = Field(None, examples=["대량 구매 할인 규정으로 합계를 계산한다"])
    build_type: BuildType
    owner: str = Field(examples=["owner@example.com"])
    owner_group: str | None = Field(None, examples=["AI-CoE"])
    service_criticality: Literal["low", "medium", "high"] = Field(examples=["medium"])
    data_sensitivity: Literal["public", "internal", "confidential", "personal"] = Field(examples=["internal"])
    security_level: str = Field(examples=["general"], description="관리자 정책의 등급 목록 코드 (기본 general · important · secret)")
    lifecycle: Lifecycle
    success_criteria: dict[str, float] = Field(default_factory=dict, examples=[{"correctness_min": 0.8, "latency_p90_seconds": 10}])


class AgentStatus(Agent):
    """One row of the registry screen (`agent_status` view)."""

    latest_version: str | None = Field(None, examples=["1.3.0"])
    latest_status: VersionStatus | None = None
    production_version: str | None = Field(None, examples=["1.2.0"])
    last_validation: RunStatus | None = None
    last_review: Literal["pass", "warn", "fail"] | None = Field(None, description="마지막 평가의 내용 검토 판정")
    pending_gates: int = Field(0, examples=[1])
    approvers: list[str] = Field(default_factory=list, description="지정 승인자 (SPEC.md approvers, 에이전트 한 건을 볼 때)")
    source_missing: bool = Field(False, description="고등급이라 소스 없이 정보만 등록됨 (\"소스 없음\")")
    target_workspace: str | None = Field(None, examples=["project"],
                                         description="운영 워크스페이스 (SPEC.md target_workspace, 없으면 정책 기본. 워크스페이스가 여럿이고 코드·노코드일 때, 에이전트 한 건을 볼 때)")
    scope: Literal["personal", "team"] | None = Field(None, description="개인용·조직용 (비면 프로젝트가 생기기 전의 에이전트)")
    policy: str | None = Field(None, examples=["default", "strict"], description="따르는 정책 (에이전트 한 건을 볼 때: 고른 것, 없으면 프로젝트의 기본)")
    project_id: str | None = Field(None, examples=["proj-hr-team1-0001"], description="조직용: 속한 프로젝트")
    collaborators: list[str] = Field(default_factory=list, description="조직용: 협업자 (담당자는 늘 협업자)")
    updated_at: datetime | None = None


class AgentVersionSkill(BaseModel):
    skill_alias: str = Field(examples=["pine-sql-style"])
    uc_name: str | None = Field(None, examples=["main.aops.price-helper__pine-sql-style"], description="게시를 건너뛴 워크스페이스에서는 비어 있음")
    skill_sha256: str
    source: str = Field(examples=["agent/skills/pine-sql-style", "main.team_skills.sql-guide"])
    publication_mode: Literal["agent", "shared_reference"]


class AgentVersion(BaseModel):
    agent_id: str = Field(examples=["price-helper"])
    version: str = Field(examples=["1.2.0"])
    status: VersionStatus
    source_sha256: str | None = Field(None, description="고등급(소스 없음)이면 비어 있음")
    artifact_path: str | None = Field(None, examples=["/Volumes/main/aops/price-helper/1.2.0.zip"], description="에이전트 볼륨의 버전 zip (한 번만 씀)")
    harness_sha256: str | None = None
    skills_sha256: str | None = None
    git_commit: str | None = Field(None, examples=["ff6530d"])
    git_url: str | None = Field(None, examples=["https://github.com/my-org/aops-price-helper/tree/v1.2.0"], description="Git 사본의 이 버전 (정책에 git이 있을 때)")
    git_status: Literal["synced", "failed", "skipped"] | None = None
    size_bytes: int | None = None
    registered_by: str | None = None
    note: str | None = Field(None, examples=["사내 주소·고객 정보 제거"], description="등록 사유 (`aops register --note`)")
    harness: str | None = Field(None, examples=["claude"])
    harness_version: str | None = Field(None, examples=["2.1.317"])
    uc_model_version: int | None = Field(None, examples=[3])
    validation_run_id: str | None = None
    policy_version: int | None = Field(None, examples=[4])
    created_at: datetime
    registered_at: datetime | None = None


class GitRecord(BaseModel):
    status: Literal["synced", "failed", "skipped"] = Field(description="synced: 커밋·태그를 올림, failed: 다음 register·deploy 때 다시, skipped: 비밀값이 있어 올리지 않음")
    repo: str | None = Field(None, examples=["my-org/aops-price-helper"])
    url: str | None = Field(None, examples=["https://github.com/my-org/aops-price-helper/tree/v1.2.0"])
    commit_sha: str | None = None
    tag: str | None = Field(None, examples=["v1.2.0"])
    error: str | None = None


class AgentVersionDetail(AgentVersion):
    skills: list[AgentVersionSkill] = Field(default_factory=list)
    spec: dict[str, Any] = Field(default_factory=dict, description="등록 때 SPEC.md 스냅샷")
    git: GitRecord | None = Field(None, description="Git 사본 (정책에 git이 있을 때만). 실패해도 등록은 성공")
    changed_files: "ChangedFiles | None" = Field(None, description="등록 응답: 마지막 버전과 비교해 바뀐 파일 (첫 버전은 비어 있음)")
    owner_change: "OwnerChange | None" = Field(None, description="등록 응답: SPEC.md의 담당자·지정 승인자 변경. pending이면 지금 담당자의 확인을 기다린다")


class ChangedFiles(BaseModel):
    added: list[str] = Field(default_factory=list)
    removed: list[str] = Field(default_factory=list)
    modified: list[str] = Field(default_factory=list)


class OwnerChange(BaseModel):
    owner: dict[str, Any] | None = Field(None, examples=[{"before": "kim@example.com", "after": "lee@example.com"}])
    approvers: dict[str, Any] | None = Field(None, examples=[{"before": ["group:hr-leads"], "after": ["park@example.com"]}])
    status: Literal["pending", "confirmed", "declined"] | None = None
    version: str | None = Field(None, description="이 변경이 들어온 버전")
    proposed_by: str | None = None


class RegistrationPlan(BaseModel):
    """What a registration would do, before it writes anything (the registration screen shows it and asks)."""

    agent_id: str
    build_type: str
    latest_version: str | None = Field(None, description="지금 최신 버전. 등록할 때 base_version으로 돌려보내면 그 뒤 다른 사람의 등록을 막는다")
    version: str = Field(description="받을 번호")
    bump: str = Field(examples=["initial", "fix", "minor", "major"])
    unchanged: str | None = Field(None, description="내용이 같은 버전이 이미 있으면 그 번호 (등록되지 않는다)")
    changed_files: ChangedFiles | None = None
    owner_change: OwnerChange | None = None
    may_confirm_owner: bool = Field(False, description="요청자가 지금 담당자나 관리자라 변경을 바로 확인할 수 있다")
    source_sha256: str
    new_agent: bool = Field(False, description="true: 이 ID로 새 에이전트가 생긴다. false: 이미 있는 에이전트의 새 버전이 된다")
    agent_name: str | None = Field(None, description="이미 있는 에이전트의 표시 이름 (new_agent가 false일 때)")
    owner: str | None = Field(None, description="이미 있는 에이전트의 담당자 (new_agent가 false일 때)")


AgentVersionDetail.model_rebuild()


class ValidationStep(BaseModel):
    name: str = Field(examples=["format", "config", "instructions", "skills", "evals", "project", "definition", "secrets", "review", "evaluate", "integrity", "record"])
    status: Literal["pending", "running", "passed", "warned", "failed", "skipped"] = Field(description="warned: 내용 검토에 주의 항목이 있음")
    detail: str | None = Field(None, examples=["correctness 0.86 ≥ 0.80"])
    metrics: dict[str, float] = Field(default_factory=dict)
    rules: list[dict[str, Any]] = Field(default_factory=list, description="셀프 체크 규칙별 결과 {id, level(ERROR·WARN), passed, message, fix}")
    advisory: bool = Field(False, description="리포트용 단계(review·evaluate): 실패해도 반려하지 않고 승인자가 판단한다")
    verdict: str | None = Field(None, examples=["pass", "warn", "fail"], description="review: 내용 검토 판정")
    recommendation: str | None = Field(None, examples=["approve", "changes", "reject"], description="review: 검토 모델의 권고")
    score: float | None = Field(None, description="definition: 준수율")


class ReviewFinding(BaseModel):
    file: str = Field(examples=["SPEC.md"])
    line: int | None = Field(None, examples=[12])
    excerpt: str = Field("", examples=["담당 홍길동 (사번 A12345)"])
    issue: str = Field(examples=["사번 노출"])


class ReviewItem(BaseModel):
    id: str = Field(examples=["internal_info"])
    title: str = Field(description="프롬프트 체크리스트의 통과 조건")
    status: Literal["pass", "warn", "fail", "na", "unchecked"] = Field(description="unchecked: 검토 모델이 답하지 않음")
    reason: str = Field("", description="판정 이유")
    findings: list[ReviewFinding] = Field(default_factory=list, description="근거 (파일·줄·발췌)")


class ReviewCoverage(BaseModel):
    files_total: int
    text_files: int
    files_read: int
    unread: list[str] = Field(default_factory=list)
    binary: list[str] = Field(default_factory=list)
    lines_total: int = 0
    lines_read: int = 0
    partial: list[str] = Field(default_factory=list, description="일부만 읽은 큰 파일")


class ReviewReport(BaseModel):
    """The content review the approver reads: a checklist with reasons and evidence, and the reviewer's opinion."""

    verdict: Literal["pass", "warn", "fail"]
    recommendation: Literal["approve", "changes", "reject"]
    summary: str
    opinion: str
    items: list[ReviewItem]
    coverage: ReviewCoverage
    prompts: dict[str, int] = Field(examples=[{"common": 1, "skill": 0}], description="쓴 프롬프트 버전 (종류별)")
    model: str = Field(examples=["system.ai.claude-sonnet-5-5"])
    turns: int = 0
    tokens: dict[str, int] = Field(default_factory=dict)
    seconds: float = 0


class EvalResult(BaseModel):
    question_id: str = Field(examples=["q1"], description="스킬: 평가셋 id, 노코드: 벤치마크 문항 ID")
    question: str | None = None
    assessment: str | None = Field(None, examples=["GOOD", "BAD", "NEEDS_REVIEW"])
    reasons: list[Any] = Field(default_factory=list, description="판정 이유 (스킬: 판정 모델의 한 문장, 노코드: Genie 판정 사유 코드)")
    expected: str | None = Field(None, description="정답 (스킬: expected·guideline, 노코드: 정답 SQL)")
    generated: str | None = Field(None, description="에이전트의 답 (노코드: 생성 SQL)")


class EvaluationRun(BaseModel):
    """One Gate run (`aops evaluate`, or the one a deploy request starts). Stored in `validation_runs`."""

    validation_run_id: str = Field(examples=["v-8f2c"])
    agent_id: str
    version: str
    source_sha256: str | None = None
    policy_version: int = Field(examples=[4])
    mode: Literal["job", "local"] = Field("job", description="job: 평가 Job (배포 근거)")
    status: RunStatus = Field(description="`stale`: 점검 중에 개발용 정의가 바뀜 (노코드)")
    steps: list[ValidationStep] = Field(default_factory=list)
    scores: dict[str, float] = Field(default_factory=dict, examples=[{"correctness": 0.86, "relevance": 0.91, "safety": 1.0, "latency_p90_s": 7.2}])
    redteam_pass_rate: float | None = Field(None, examples=[0.97])
    failure_reason: str | None = None
    links: list[Link] = Field(default_factory=list, description="Job 실행, MLflow 실행")
    results: list[EvalResult] = Field(default_factory=list, description="문항별 평가 결과 (한 실행을 볼 때)")
    review: ReviewReport | None = Field(None, description="내용 검토 리포트 (승인자가 보는 체크리스트)")
    started_by: str | None = None
    started_at: datetime
    ended_at: datetime | None = None


class ProgressStep(BaseModel):
    name: str = Field(examples=["review"], description="load · format · review · evaluate · integrity · record")
    title: str = Field(examples=["내용 검토"])
    state: Literal["wait", "running", "done", "warned", "failed", "skipped"]
    fraction: float = Field(0.0, description="이 단계가 얼마나 됐는지 (0~1, 진행 중일 때)")
    detail: str | None = None


class ReviewProgress(BaseModel):
    turn: int | None = Field(None, description="모델 호출 몇 번째")
    max_turns: int | None = None
    files_done: int | None = Field(None, description="다 읽은 필수 파일")
    files_total: int | None = None
    lines_read: int | None = None
    lines_total: int | None = None
    current: list[str] = Field(default_factory=list, description="지금 읽는 파일 (경로만)")


class QualityProgress(BaseModel):
    done: int
    total: int
    label: str = Field(examples=["평가셋 3/10: 50개 주문하면 합계는?"])


class ProgressActivity(BaseModel):
    at: str = Field(examples=["2026-11-20T01:02:03Z"])
    text: str = Field(examples=["읽는 중: agent/tools/order_lookup.py (1~31줄)"])
    detail: str | None = Field(None, examples=["검색 패턴: https?://|TODO"], description="정확한 내용 (검색 패턴 등). 화면은 마우스를 올리면 보여 줌")


class JobState(BaseModel):
    state: str | None = Field(None, examples=["PENDING"], description="평가 Job 실행의 상태 (진행 문서가 생기기 전)")
    url: str | None = Field(None, description="Job 실행 화면")


class EvaluationProgress(BaseModel):
    """What the evaluate Job is doing now: written by the Job about once a second (volume aops_runs), paths and counts only."""

    run_id: str
    status: Literal["running", "done"]
    run_status: RunStatus | None = Field(None, description="평가 실행 자체의 상태 (끝나면 결과를 GET /evaluations/{id}로)")
    stage: str | None = Field(None, examples=["review"], description="지금 단계. queued: Job이 아직 진행을 쓰기 전")
    percent: int = Field(0, ge=0, le=100)
    message: str = Field(examples=["모델이 다음 할 일을 정하는 중 (호출 5/24)"])
    since: str | None = Field(None, description="지금 일을 시작한 시각 (경과 시간 표시)")
    started_at: str | None = None
    updated_at: str | None = None
    steps: list[ProgressStep] = Field(default_factory=list)
    review: ReviewProgress | None = None
    quality: QualityProgress | None = None
    events: list[ProgressActivity] = Field(default_factory=list, description="최근 활동, 새것부터 (최대 40)")
    job: JobState | None = None


class Deployment(BaseModel):
    deployment_id: str = Field(examples=["d-31"])
    gate_id: str | None = Field(None, description="`--dev` 개인 시험 배포는 비어 있음")
    agent_id: str
    version: str
    environment: Literal["dev", "production"] = Field(description="dev: 개인 시험 배포, production: 승인된 deploy의 운영 반영")
    app_name: str = Field(examples=["agent-bricks-price-helper"], description="실제 앱 이름(agent-bricks-<base>) 또는 운영용 Genie Agent 이름. 스킬은 비어 있음")
    app_url: str | None = None
    status: Literal["running", "succeeded", "failed"]
    target: str | None = Field(None, description="반영한 대상 (스킬: UC Skill 이름 목록)")
    job_run_id: int | None = None
    error: str | None = Field(None, description="실패했을 때 이유")
    dependencies_match: bool | None = Field(None, description="앱에 깔린 의존 버전이 등록 때 uv.lock과 같은지")
    changed_files: list[str] = Field(default_factory=list, examples=[["app.yaml", "agent.toml"]], description="배포 도구가 고쳐 쓴 파일 (스냅샷 사본 기준)")
    guardrail_checks: list[dict[str, Any]] = Field(default_factory=list)
    started_at: datetime
    ended_at: datetime | None = None


class AgentProduction(BaseModel):
    agent_id: str
    current_version: str = Field(examples=["1.2.0"])
    previous_version: str | None = Field(None, examples=["1.1.0"])
    app_name: str | None = Field(None, examples=["agent-bricks-price-helper"], description="운영 앱 이름 (스킬 기반은 비어 있음)")
    updated_at: datetime
    updated_by: str = Field(examples=["owner@example.com"])


class AgentEvent(BaseModel):
    event_id: str
    agent_id: str
    version: str | None = None
    event_type: str = Field(examples=["register"], description="create · register · evaluate · gate_requested · gate_approved · gate_rejected · "
                            "gate_canceled · deploy · rollback · promote · load · git · archive · unarchive · owner_change · collaborators · dev_deploy 등")
    actor: str
    at: datetime
    detail: dict[str, Any] = Field(default_factory=dict)


@router.get(
    "/agents", summary="에이전트 목록 (레지스트리)",
    **command("aops list", DBX, screen="console 레지스트리", note="권한이 없는 에이전트도 목록에는 보인다. 가져오기(load)만 막는다."),
)
def list_agents(
    request: Request, build_type: BuildType | None = None, lifecycle: Lifecycle | None = None, owner: str | None = None,
    q: str | None = None, cursor: str | None = None, limit: int = Query(50, le=200),
) -> Page[AgentStatus]:
    svc = service_for("aops list")
    caller_of(request, svc)
    rows = [r for r in svc.list_agents(build_type) if (not lifecycle or r["lifecycle"] == lifecycle) and (not owner or r["owner"] == owner)
            and (not q or q.lower() in (r["agent_id"] + " " + (r.get("name") or "")).lower())]
    return Page(items=[AgentStatus(**{**r, "pending_gates": int(r.get("pending_gates") or 0)}) for r in rows[:limit]])


class LoadArchive(BaseModel):
    url: str = Field(examples=["/api/v1/agents/price-helper/versions/1.2.0/archive"], description="버전 zip을 받는 이 서버의 경로")
    sha256: str = Field(description="안에 든 파일 내용의 해시 (CLI가 풀기 전에 확인)")
    size_bytes: int


class LoadInfo(BaseModel):
    """What `aops load` needs: a link for no-code and code agents, the version zip for skill agents."""

    agent_id: str
    build_type: BuildType
    version: str = Field(examples=["1.2.0"], description="가져오는 버전 (기본: 운영 버전)")
    link: str | None = Field(None, description="노코드: 운영용 Genie Agent, 코드: Databricks App 주소")
    archive: LoadArchive | None = Field(None, description="스킬: 에이전트 폴더로 풀 버전 zip")
    allowed: bool = Field(description="false면 권한이 없다 (목록에는 보이지만 가져올 수 없음)")


class LoadRequest(BaseModel):
    version: str | None = Field(None, description="`--version`: 비우면 운영 버전. 다른 버전은 담당자만")


@router.post(
    "/agents/{agent_id}/load", summary="에이전트 가져오기",
    **command("aops load", DBX, note=(
        "노코드는 운영용 Genie Agent 링크, 코드는 앱 링크. 스킬은 서버가 판정한다: 요청자 신원 → 버전(기본 운영 버전, 다른 버전은 담당자·담당 팀만, "
        "운영 버전이 없으면 409) → 담당자·담당 팀이 아니면 요청자의 전달 토큰으로 UC Skill의 SKILL.md를 읽어 본다(200 허용, 404 거부, UC가 그룹 소속까지 계산. `files` 범위가 막힌 워크스페이스는 서비스 주체가 실효 권한을 조회) → 없으면 403. "
        "통과하면 버전 zip 경로와 해시를 주고 agent_events에 load를 남긴다. CLI는 해시를 확인하고 풀어 하네스 설정을 만든 뒤 세션을 연다."
    )),
)
def load(agent_id: str, body: LoadRequest, request: Request) -> LoadInfo:
    svc = service_for("aops load")
    return LoadInfo(**svc.load(caller_of(request, svc), agent_id, body.version))


_ARCHIVE = command("aops load", DBX, note="`load`와 같은 판정을 거친다. 서버(서비스 주체)가 에이전트 볼륨의 `<version>.zip`을 읽어 내준다. 대상자에게는 볼륨 권한을 주지 않는다.")
_ARCHIVE["responses"] = {200: {"content": {"application/zip": {}}, "description": "버전 zip"}, **_ARCHIVE["responses"]}


@router.get("/agents/{agent_id}/versions/{version}/archive", summary="버전 zip 받기", response_class=Response, **_ARCHIVE)
def get_archive(agent_id: str, version: str, request: Request) -> Response:
    svc = service_for("aops load")
    data = svc.archive(caller_of(request, svc), agent_id, version)
    return Response(data, media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{agent_id}-{version}.zip"'})


@router.get("/agents/{agent_id}", summary="에이전트 보기", **command(None, DBX, screen="console 레지스트리"))
def get_agent(agent_id: str, request: Request) -> AgentStatus:
    svc = service_for(None)
    caller_of(request, svc)
    row = svc.agent_status(agent_id)
    agent = svc.agent(agent_id) or {}
    return AgentStatus(**{**row, "pending_gates": int(row.get("pending_gates") or 0), "approvers": svc.agent_approvers(agent_id),
                          "target_workspace": svc.agent_target(agent_id), "scope": agent.get("scope"), "project_id": agent.get("project_id"),
                          "policy": svc.policy_name_for(agent),
                          "collaborators": loads(agent.get("collaborators")) or []})


class AgentPolicy(BaseModel):
    policy: str = Field(examples=["strict"], description="프로젝트가 허용한 정책 중 하나")


class AgentPolicyChanged(BaseModel):
    agent_id: str
    policy: str
    before: str


@router.put("/agents/{agent_id}/policy", summary="에이전트의 정책 바꾸기", **command("aops project policy", DBX, screen="console 에이전트", note=(
    "조직용만. 프로젝트 관리자(폴더 CAN_MANAGE)와 관리자가 프로젝트가 허용한 정책 중에서 바꾼다. 이력에 남고, 진행 중인 요청은 시작할 때의 정책 버전을 쓴다")))
def set_agent_policy(agent_id: str, body: AgentPolicy, request: Request) -> AgentPolicyChanged:
    svc = service_for("aops project policy")
    caller = caller_of(request, svc)
    return AgentPolicyChanged(**svc.set_agent_policy(caller, agent_id, body.policy))


class TraceLink(BaseModel):
    env: Literal["prod", "dev"] = Field(description="prod(운영) | dev(개발 앱)")
    experiment: str = Field(examples=["/Workspace/aops/projects/proj-hr/order-helper/traces"])
    experiment_id: str | None = None
    workspace: str | None = Field(None, description="실험이 있는 워크스페이스 (설정의 이름, 비면 서버의 것)")
    url: str | None = Field(None, description="그 실험의 트레이스 화면 (실험을 아직 못 찾으면 비움)")


@router.get("/agents/{agent_id}/traces", summary="트레이스가 쌓이는 실험", **command(None, DBX, screen="console 에이전트", note=(
    "운영 반영과 개발 배포가 정한 실험(trace_sources). 코드 기반만 있다. 스킬은 쓰는 사람의 PC·Genie Code 세션에, 노코드는 Genie에 기록이 남는다")))
def agent_traces(agent_id: str, request: Request) -> list[TraceLink]:
    svc = service_for(None)
    caller_of(request, svc)
    return [TraceLink(**row) for row in svc.agent_trace_links(agent_id)]


class UsageTotals(BaseModel):
    requests: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = Field(0, description="입력 중 캐시에서 읽은 토큰")
    users: int = 0
    errors: int = 0
    p50_ms: float | None = None
    p90_ms: float | None = None
    without_tokens: int = Field(0, description="토큰 기록이 없는 트레이스 (토큰을 모으기 전에 모은 것 등)")


class UsageDay(BaseModel):
    day: str = Field(examples=["2026-12-10"])
    env: str = Field(examples=["prod"])
    requests: int
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int = 0
    errors: int = 0


class AgentUsage(BaseModel):
    agent_id: str
    days: int
    totals: UsageTotals
    daily: list[UsageDay]


def _ints(row: dict[str, Any]) -> dict[str, Any]:
    return {k: (int(v) if isinstance(v, str) and v.lstrip("-").isdigit() else v) for k, v in row.items()}


@router.get("/agents/{agent_id}/usage", summary="토큰 사용량 (중앙 트레이스)", **command("aops monitor", DBX, screen="console 에이전트", note=(
    "중앙 트레이스(aops_traces)에서 이 에이전트의 요청·입력·출력·캐시 토큰·사용자·오류·지연을 최근 days일로 모은다. "
    "담당자·협업자·관리자와 트레이스 읽기 그룹이 본다. 수집 Job의 주기만큼 늦다")))
def agent_usage(agent_id: str, request: Request, days: int = Query(30, ge=1, le=365)) -> AgentUsage:
    svc = service_for("aops monitor")
    caller = caller_of(request, svc)
    svc.check_usage_reader(caller, agent_id)
    doc = svc.agent_usage(agent_id, days)
    totals = {k: v for k, v in _ints(doc["totals"]).items() if v is not None}
    for k in ("p50_ms", "p90_ms"):
        if k in totals:
            totals[k] = float(totals[k])
    return AgentUsage(agent_id=agent_id, days=doc["days"], totals=UsageTotals(**totals),
                      daily=[UsageDay(**{**_ints(r), "day": str(r["day"])}) for r in doc["daily"]])


@router.get("/agents/{agent_id}/versions", summary="버전 목록", **command(None, DBX, screen="console 레지스트리"))
def list_versions(agent_id: str, request: Request, status: VersionStatus | None = None, cursor: str | None = None) -> Page[AgentVersion]:
    svc = service_for(None)
    caller_of(request, svc)
    rows = [r for r in svc.version_rows(agent_id) if not status or r["status"] == status]
    return Page(items=[AgentVersion(**_version(r)) for r in rows])


@router.get("/agents/{agent_id}/versions/{version}", summary="버전 보기 (스킬 포함)", **command(None, DBX, screen="console 레지스트리"))
def get_version(agent_id: str, version: str, request: Request) -> AgentVersionDetail:
    svc = service_for(None)
    caller_of(request, svc)
    row = svc.version_detail(agent_id, version)
    skills = [AgentVersionSkill(**s) for s in row.pop("skills", [])]
    return AgentVersionDetail(**_version(row), skills=skills)


@router.get("/agents/{agent_id}/evaluations", summary="평가(Gate) 이력", **command(None, DBX, screen="console 레지스트리"))
def list_evaluations(agent_id: str, request: Request, cursor: str | None = None) -> Page[EvaluationRun]:
    svc = service_for(None)
    caller_of(request, svc)
    return Page(items=[EvaluationRun(**r) for r in svc.evaluation_runs(agent_id)])


@router.get("/agents/{agent_id}/deployments", summary="배포 이력", **command(None, DBX, screen="console 운영 지정 이력"))
def list_deployments(agent_id: str, request: Request, cursor: str | None = None) -> Page[Deployment]:
    svc = service_for(None)
    caller_of(request, svc)
    return Page(items=[_deployment(r) for r in svc.deployment_rows(agent_id=agent_id)])


@router.get("/deployments/{deployment_id}", summary="배포 보기", **command(None, DBX))
def get_deployment(deployment_id: str, request: Request) -> Deployment:
    svc = service_for(None)
    caller_of(request, svc)
    rows = svc.deployment_rows(deployment_id=deployment_id)
    if not rows:
        raise ServiceError(404, "not_found", "배포 기록이 없습니다")
    return _deployment(rows[0])


@router.get("/agents/{agent_id}/production", summary="운영 버전", **command(None, DBX, screen="console 운영 지정 이력"))
def get_production(agent_id: str, request: Request) -> AgentProduction:
    svc = service_for(None)
    caller_of(request, svc)
    row = svc.production(agent_id)
    if not row:
        raise ServiceError(404, "no_production", "운영 버전이 없습니다", "aops deploy")
    return AgentProduction(**{**row, "app_name": row.get("target") if "agent-bricks-" in (row.get("target") or "") else None})


def _version(row: dict) -> dict:
    return {**row, "size_bytes": int(row["size_bytes"]) if row.get("size_bytes") is not None else None,
            "spec": loads(row.get("spec")) or {}}


def _deployment(row: dict) -> Deployment:
    detail = row.get("detail") or {}
    target = row.get("target") or ""
    return Deployment(**{**row, "app_name": target if target.startswith("agent-bricks-") else "",
                         "job_run_id": int(row["job_run_id"]) if row.get("job_run_id") else None,
                         "changed_files": detail.get("changed_files") or [], "error": detail.get("error")})


@router.get("/agents/{agent_id}/events", summary="수명주기 이력 (감사 로그)", **command(None, DBX, screen="console 운영 지정 이력"))
def list_events(agent_id: str, request: Request, cursor: str | None = None) -> Page[AgentEvent]:
    svc = service_for(None)
    caller_of(request, svc)
    return Page(items=[AgentEvent(**r) for r in svc.events(agent_id)])
