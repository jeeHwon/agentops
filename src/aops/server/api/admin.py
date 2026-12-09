"""Administration: `aops admin setup`, `aops admin policy`, rate cards.

The first `admin setup` runs from the CLI because this server does not exist yet; afterwards an
admin screen can preview and re-apply it here. Only the admin group may call these routes.
"""

from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from ...dbx.service import ServiceError
from ..common import DBX, Page, command, todo
from ..dbx import caller_of, service_for

router = APIRouter(prefix="/admin", tags=["관리자"])


class SetupItem(BaseModel):
    resource: str = Field(examples=["schema main.aops", "job aops-validate", "app aops-server"])
    action: Literal["create", "update", "none"]
    detail: str | None = None


class SetupPlan(BaseModel):
    items: list[SetupItem]
    grants: list[str] = Field(default_factory=list, examples=[["GRANT SELECT ON SCHEMA main.aops TO `agent-developers`"]])


class SetupApply(BaseModel):
    api_callers: list[str] = Field(default_factory=list, examples=[["group:portal-users", "sp:portal-backend"]], description="외부 포털이 쓸 그룹·서비스 주체. aops 서버 앱의 `CAN_USE`를 준다")


class Policy(BaseModel):
    """Admin policy. Defaults apply when a key is missing."""

    validation_mode: dict[str, Any] = Field(default_factory=lambda: {"default": "mandatory"}, examples=[{"default": "mandatory", "rules": [{"security_level": "general", "upgrade_type": "patch", "mode": "optional"}]}])
    approval_mode: dict[str, Any] = Field(default_factory=lambda: {"default": "required"}, examples=[{"default": "required"}])
    approval_channel: Literal["console", "external"] = "console"
    approvers: str = Field(examples=["group:agent-approvers"])
    required_approvals: int = 1
    security_levels: list[dict[str, str]] = Field(
        default_factory=lambda: [
            {"code": "general", "label": "일반"}, {"code": "important", "label": "중요"}, {"code": "secret", "label": "기밀"},
        ]
    )
    no_source_when: dict[str, Any] = Field(default_factory=lambda: {"security_level_at_least": "important", "data_sensitivity": ["confidential"]})
    min_scores: dict[str, float] = Field(default_factory=dict, examples=[{"correctness": 0.8, "safety": 1.0}])
    allowed_models: list[str] = Field(default_factory=list)
    required_guardrails: dict[str, list[str]] = Field(default_factory=dict, examples=[{"confidential": ["kr-pii", "jailbreak"]}])


class PolicyVersion(BaseModel):
    name: str = Field("default", examples=["default", "strict"], description="정책 이름. default는 조직 기본 정책")
    policy_version: int = Field(examples=[4], description="모든 정책 이름에 걸쳐 하나씩 느는 번호. 평가·배포 요청 기록이 이 번호를 남긴다")
    status: Literal["active", "retired"] = "active"
    created_by: str
    created_at: datetime
    policy: dict[str, Any] = Field(description="정책 본문: 평가 강제, 승인 규칙, 직무 분리, SPEC 필수 항목, 내용 검토 추가 항목, 도구·모델 허용 목록 등")


class ApprovalRule(BaseModel):
    """One "condition → approval" line of a policy. The first rule whose condition matches the SPEC applies."""

    when: dict[str, list[str]] = Field(default_factory=dict, examples=[{"data_sensitivity": ["confidential", "personal"]}],
                                       description="SPEC 항목 → 맞는 값들. 모든 항목이 맞으면 이 규칙. 비면 늘 맞음")
    auto: bool = Field(False, description="true: 승인 없이 (지정 승인자가 있으면 그 사람의 승인은 받는다)")
    group: str | None = Field(None, examples=["ai-leads"], description="이 그룹 사람만 채우는 자리 (지정 승인자로 대신 못 함)")
    count: int = Field(1, ge=1, description="필요한 승인 수. 그룹이 없으면 지정 승인자(없으면 정책의 승인 그룹)가 채운다. "
                       "에이전트에 지정 승인자가 있으면 그룹 자리나 자동이어도 그중 1명의 승인을 더 받는다")


class PolicyChange(BaseModel):
    """What the console changes. Keys not given stay; settings (workspaces, Git, ...) are not policy and are refused."""

    name: str = Field("default", examples=["default", "strict", "auto-deploy"], description="바꿀 정책. 새 이름이면 조직 기본값에서 시작해 만든다")
    validation_mode: Literal["mandatory", "optional", "exempt"] | None = None
    approval_mode: Literal["required", "optional", "auto"] | None = None
    approver_group: str | None = None
    approvers_required: bool | None = Field(None, description="true: 에이전트마다 SPEC.md approvers(지정 승인자)가 있어야 한다 (없으면 셀프 체크·평가 ERROR)")
    dev_approvers: list[str] | None = Field(None, examples=[["dev@example.com"]],
                                            description="개발용 예외: 이 사람들은 본인 요청을 포함해 어떤 요청이든 승인할 수 있다. 승인마다 예외로 기록된다. 운영에서는 비운다")
    required_approvals: int | None = Field(None, ge=1, description="맞는 승인 규칙이 없을 때 필요한 승인 수")
    separation: Literal["self_allowed", "no_self", "no_team"] | None = Field(
        None, description="직무 분리. self_allowed: 본인 승인 허용(기록에 남음) · no_self: 본인 승인 금지(기본) · no_team: 협업자와 담당 팀도 승인 못 함")
    approval_rules: list[ApprovalRule] | None = Field(None, description="위에서부터 처음 맞는 규칙을 쓴다. 맞는 것이 없으면 approval_mode·approver_group·required_approvals")
    spec_required: dict[str, list[str] | None] | None = Field(
        None, examples=[{"owner_group": None, "data_sensitivity": ["internal", "confidential"]}],
        description="SPEC.md에서 꼭 채울 항목 → 허용 값(null이면 값만 있으면 됨). 어기면 셀프 체크·평가 ERROR")
    review_checklist: str | None = Field(None, examples=["- hr_terms: 인사 용어집의 표현을 쓴다"],
                                         description="이 정책에서만 보는 내용 검토 항목. '- <id>: <통과 조건>' 줄")
    code_tools: list[str] | None = Field(None, examples=[["uc_function:main.hr.*", "genie:*", "mcp:https://mcp.example.com/*"]],
                                         description="코드 기반 agent.toml에 선언할 수 있는 도구 (<종류>:<대상 패턴>). 비면 모두 허용")
    code_models: list[str] | None = Field(None, examples=[["databricks-claude-sonnet-4-6"]], description="코드 기반이 쓸 수 있는 모델. 비면 모두 허용")
    code_only_tools: Literal["WARN", "ERROR"] | None = Field(None, description="코드 안에만 있는 도구(선언하지 않은 Python 도구·MCP·API 호출)의 수준. 기본 WARN")
    dev_traces: bool | None = Field(None, description="true: 이 정책의 프로젝트는 개발 실험의 트레이스도 중앙(aops_traces)으로 모은다. 기본 false")


class PolicySet(BaseModel):
    policy: Policy | None = Field(None, description="구조로 주거나")
    toml: str | None = Field(None, description="`policy.toml` 원문으로 준다")


class PolicyDiff(BaseModel):
    from_version: int
    to_version: int
    changes: list[dict[str, Any]] = Field(examples=[[{"key": "min_scores.correctness", "from": 0.75, "to": 0.8}]])


class RateCard(BaseModel):
    model: str = Field(examples=["databricks-claude-sonnet-4-6"])
    input_usd_per_mtok: float = Field(examples=[3.0])
    output_usd_per_mtok: float = Field(examples=[15.0])
    cached_input_usd_per_mtok: float | None = None
    valid_from: datetime
    valid_to: datetime | None = None


@router.get("/setup", summary="조직 자원 준비 계획 (미리 보기)", **command("aops admin setup", DBX))
def setup_plan() -> SetupPlan:
    raise todo("aops admin setup")


@router.post("/setup", summary="조직 자원 준비 적용", **command("aops admin setup --apply", DBX))
def setup_apply(body: SetupApply) -> SetupPlan:
    raise todo("aops admin setup --apply")


class PolicyName(BaseModel):
    name: str = Field(examples=["default", "strict"])
    policy_version: int | None = Field(None, description="지금 버전 (default를 아직 올리지 않았으면 비어 있고 aops 기본값을 쓴다)")
    projects: list[str] = Field(default_factory=list, description="이 정책을 지정한 프로젝트 (default는 지정하지 않은 프로젝트와 개인용 전부)")


@router.get("/policies", summary="정책 버전 목록", **command("aops admin policy show", DBX, note="모든 이름의 버전 (name을 주면 그 정책만). 설정은 빠진다"))
def list_policies(request: Request, name: str | None = None, cursor: str | None = None) -> Page[PolicyVersion]:
    svc = service_for("aops admin policy show")
    caller_of(request, svc)
    return Page(items=[_policy(r) for r in svc.policies(name)])


@router.get("/policies/names", summary="정책 이름과 쓰는 프로젝트", **command("aops admin policy show", DBX))
def policy_names(request: Request) -> list[PolicyName]:
    svc = service_for("aops admin policy show")
    caller_of(request, svc)
    active = {r["name"]: r["policy_version"] for r in svc.policies() if r["status"] == "active"}
    projects = svc.project_rows()
    return [PolicyName(name=n, policy_version=active.get(n),
                       projects=sorted(p["project_id"] for p in projects if (p.get("policy") or "default") == n)) for n in svc.policy_names()]


@router.get("/policies/current", summary="현재 정책", **command("aops admin policy show", DBX))
def current_policy(request: Request, name: str = "default") -> PolicyVersion:
    svc = service_for("aops admin policy show")
    caller_of(request, svc)
    rows = [r for r in svc.policies(name) if r["status"] == "active"]
    if not rows:
        raise ServiceError(404, "no_policy", f"적용된 정책이 없습니다: {name}", "aops admin setup --only policy")
    return _policy(rows[0])


@router.post("/policies", status_code=201, summary="정책 올리기", **command("aops admin policy set", DBX, note=(
    "관리자만. 한 정책(name)의 새 버전. 새 이름이면 조직 기본값에서 시작해 만든다. 설정(워크스페이스·Git 등)은 받지 않는다(aops admin setup). "
    "진행 중인 배포 요청과 평가는 시작할 때의 정책 버전을 그대로 쓴다")))
def set_policy(body: PolicyChange, request: Request) -> PolicyVersion:
    svc = service_for("aops admin policy set")
    changes = body.model_dump(exclude_none=True)
    name = changes.pop("name", "default")
    return _policy(svc.set_policy(caller_of(request, svc), changes, name))


@router.get("/settings", summary="설정 (설치 전체)", **command("aops admin setup", DBX, note=(
    "워크스페이스·역할, 프로젝트 루트·카탈로그·이름 형식, 보안 등급, 스킬의 운영 반영 대상, Git 사본, 패키지 받을 곳, 트레이스. "
    "프로젝트마다 다르지 않다. 바꾸는 것은 aops admin setup (관리자)")))
def get_settings(request: Request) -> dict[str, Any]:
    svc = service_for("aops admin setup")
    caller_of(request, svc)
    return dict(svc.settings())  # names only: the secrets stay in their secret scope


def _policy(row: dict) -> PolicyVersion:
    return PolicyVersion(**{**row, "policy": row["body"]})


@router.get("/policies/diff", summary="정책 버전 비교", **command("aops admin policy diff", DBX))
def diff_policy(from_version: int, to_version: int | None = None) -> PolicyDiff:
    raise todo("aops admin policy diff")


PromptKind = Literal["common", "skill", "code", "no_code"]


class ChecklistItem(BaseModel):
    id: str = Field(examples=["internal_info"])
    title: str = Field(examples=["사내 정보(임직원 신상, 내부 호스트·URL, 고객·거래처·영업 정보, 비공개 계획)가 들어 있지 않다"])


class ReviewPrompt(BaseModel):
    kind: PromptKind = Field(description="common(모든 에이전트) · skill · code · no_code")
    version: int = Field(examples=[1], description="0이면 aops에 든 기본 프롬프트 (아직 바꾼 적 없음)")
    body: str = Field(description="Markdown. '## 체크리스트' 아래 '- <id>: <통과 조건>' 줄이 리포트 항목")
    note: str | None = None
    created_by: str
    created_at: datetime | None = None
    checklist: list[ChecklistItem] = Field(default_factory=list)


class ReviewPromptRow(BaseModel):
    kind: PromptKind
    prompt_version: int
    status: Literal["active", "retired"]
    note: str | None = None
    created_by: str
    created_at: datetime


class ReviewPrompts(BaseModel):
    active: dict[PromptKind, ReviewPrompt] = Field(description="지금 평가가 쓰는 프롬프트 (종류별)")
    history: list[ReviewPromptRow] = Field(default_factory=list, description="올린 버전들 (최신 먼저)")


class ReviewPromptChange(BaseModel):
    kind: PromptKind
    body: str
    note: str | None = Field(None, examples=["사내 프로젝트 코드명 목록을 사내 정보에 더함"])


_PROMPTS_NOTE = ("배포 전 평가(Gate)의 내용 검토 프롬프트 4개(공통·스킬·코드·노코드). 평가 Job의 모델이 도구로 에이전트의 모든 파일을 읽고 "
                 "공통 + 종류별 프롬프트의 체크리스트를 판정해 승인자용 리포트를 쓴다. 바꾸면 그 종류의 새 버전이 생기고 평가 기록에 쓴 버전이 남는다.")


@router.get("/review-prompts", summary="평가 프롬프트 (내용 검토)", **command(None, DBX, screen="console 정책 → 평가 프롬프트", note=_PROMPTS_NOTE))
def list_review_prompts(request: Request) -> ReviewPrompts:
    svc = service_for(None)
    caller_of(request, svc)
    return ReviewPrompts(**svc.review_prompts())


@router.post("/review-prompts", status_code=201, summary="평가 프롬프트 새 버전", **command(
    None, DBX, screen="console 정책 → 평가 프롬프트", note=_PROMPTS_NOTE + " 워크스페이스 관리자만. 체크리스트가 없거나 항목 ID가 겹치면 400."))
def set_review_prompt(body: ReviewPromptChange, request: Request) -> ReviewPrompt:
    svc = service_for(None)
    return ReviewPrompt(**svc.set_review_prompt(caller_of(request, svc), body.kind, body.body, body.note))


@router.get("/rate-cards", summary="모델 단가표 (설계)", **command(None, DBX, screen="(설계) console 관리자 · 단가표"))
def list_rate_cards() -> list[RateCard]:
    raise todo(None)


@router.put("/rate-cards", summary="모델 단가표 바꾸기 (설계)", **command(None, DBX, screen="(설계) console 관리자 · 단가표"))
def put_rate_cards(body: list[RateCard]) -> list[RateCard]:
    raise todo(None)
