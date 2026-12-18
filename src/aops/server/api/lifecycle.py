"""Lifecycle commands: `aops validate` (self-check), `aops register`, `aops evaluate` (Gate), `aops deploy`, `aops promote`, approvals.

Approval happens only through these routes. The server checks the approver group and blocks
self-approval, so the console screen, Omnigent UI and any Custom Front follow the same rules. An external
approval extension (ITSM) posts its result to `/approvals/external`.
"""

from collections.abc import AsyncIterable
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, File, Form, Header, Request, UploadFile
from fastapi.sse import EventSourceResponse
from pydantic import BaseModel, Field

from ..common import ALL, DBX, Page, command, pending, todo
from ... import package
from ...dbx.service import ServiceError
from ...dbx.sql import loads
from ..dbx import caller_of, service_for
from ..events import ProgressEvent
from .registry import (AgentVersionDetail, AgentVersionSkill, Deployment, EvalResult, EvaluationProgress, EvaluationRun,
                       OwnerChange, RegistrationPlan, ValidationStep)

router = APIRouter(tags=["검증·등록·배포"])

GateDecision = Literal["validating", "pending_approval", "approved", "rejected", "canceled"]


class EvaluationCreate(BaseModel):
    version: str | None = Field(None, examples=["1.2.0"], description="`--version`: 비우면 마지막 등록 버전. 노코드는 비우면 지금 개발용 정의를 스냅샷으로 뜬다")
    workspace_path: str | None = Field(None, examples=["/Workspace/Users/me@example.com/aops/price-helper"],
                                       description="개인용: 평가할 폴더 (비우면 만든 곳). 개인용은 등록하지 않으니 지금 폴더를 스냅샷으로 떠서 평가한다")


class SelfCheck(BaseModel):
    """`aops validate`: the form checks on what is being made, right now. Not recorded; deploy does not need it."""

    agent_id: str
    build_type: str
    source: str = Field(examples=["/Workspace/Users/me@example.com/aops/price-helper", "등록 버전 1.2.0", "개발용 Genie …"], description="점검한 것")
    status: Literal["passed", "failed"]
    steps: list[ValidationStep] = Field(default_factory=list)
    files: list[str] = Field(default_factory=list)
    approval: str | None = Field(None, examples=["정책 규칙 1: ai-leads 1명 + 지정 승인자 boss@example.com 중 1명"],
                                 description="조직용: 이 내용으로 배포를 요청하면 필요한 승인 (정책과 레지스트리의 지정 승인자로)")


class RegisterRequest(BaseModel):
    version: str | None = Field(None, examples=["1.2.0"], description="`--version`. 비우면 register가 매긴다 (최초 1.0.0)")
    bump: Literal["fix", "minor", "major"] | None = Field(None, description="버전을 올리는 폭. 비우면 register 규칙을 따른다")


class DeployRequest(BaseModel):
    version: str | None = Field(None, examples=["1.2.0"], description="배포할 등록 버전. 노코드는 비운다(개발용 정의를 스냅샷으로 뜬다). 되돌리기는 이전 버전")
    reason: str | None = Field(None, examples=["벤치마크 문항 보강"], description="요청 사유")
    target_workspace: str | None = Field(None, description="`--target`. 비우면 현재 워크스페이스")
    dev: bool = Field(False, description="`--dev`: 승인 없는 개발 배포 (코드 기반, 개발 앱 agent-bricks-<ID>-dev). POST /agents/{agent_id}/dev-deployments와 같다")
    workspace_path: str | None = Field(None, description="`--dev`: 띄울 에이전트 폴더 (비우면 만든 곳)")


class DevDeployment(BaseModel):
    deployment_id: str | None = Field(None, description="개발 배포 기록 (manual이면 비어 있음)")
    agent_id: str
    app_name: str = Field(examples=["agent-bricks-price-helper-dev"])
    status: Literal["running", "succeeded", "failed", "manual"] = Field(
        description="running: 앱을 켜고 올리는 중 · manual: 관리와 개발 워크스페이스가 달라 사람이 그 워크스페이스에서 만든다(steps)")
    app_url: str | None = None
    steps: list[str] = Field(default_factory=list, description="manual: 그 워크스페이스의 웹 터미널에서 칠 명령")
    note: str | None = None


class DevApp(BaseModel):
    agent_id: str
    app_name: str
    app_url: str | None = None
    state: str | None = Field(None, examples=["ACTIVE", "STOPPED"], description="개발 앱 컴퓨트 상태 (aops 서비스 주체가 볼 수 있을 때)")
    last: dict | None = Field(None, description="마지막 개발 배포: deployment_id, status, started_at, ended_at, detail(폴더·실험·공유·오류)")


class PromoteRequest(BaseModel):
    principals: list[str] = Field(
        examples=[["group:finance-analysts", "user:user@example.com", "sp:1b2c3d4e-0000-0000-0000-000000000000"]],
        description="`--to`: `group:<그룹 이름>`·`user:<이메일>`·`sp:<application ID>`",
    )
    revoke: bool = Field(False, description="`--revoke`: 권한 회수")


class Grant(BaseModel):
    agent_id: str
    securable: str = Field(examples=["skill:main.aops.price-helper__pine-sql-style"], description="권한을 건 플랫폼 객체 (스킬, 운영용 Genie, 앱)")
    principal: str = Field(examples=["group:finance-analysts"])
    permission: str = Field(examples=["CAN_RUN", "CAN_USE", "READ_VOLUME"], description="노코드 CAN RUN, 코드 앱 CAN USE, 스킬 UC Skill 읽기")
    granted: bool = Field(description="false면 회수된 것")
    at: datetime


class Approval(BaseModel):
    approval_id: str
    gate_id: str
    approver: str = Field(examples=["approver@example.com"])
    decision: Literal["approve", "reject"]
    comment: str | None = None
    channel: Literal["console", "external", "policy"] = "console"
    decided_at: datetime


class ReleaseGate(BaseModel):
    gate_id: str = Field(examples=["g-207"])
    agent_id: str = Field(examples=["price-helper"])
    version: str = Field(examples=["1.2.0"])
    target_workspace: str | None = None
    app_name: str | None = Field(None, examples=["agent-bricks-price-helper"])
    requester: str = Field(examples=["dev@example.com"])
    requested_at: datetime
    action: Literal["deploy", "archive"] = Field("deploy", description="deploy(배포 요청) · archive(보관 요청: 승인되면 운영을 내림)")
    upgrade_type: Literal["initial", "major", "minor", "patch", "rollback"] | None = Field(None, description="요청 시점 운영 버전 대비 (보관 요청은 비어 있음)")
    validation_policy_mode: Literal["mandatory", "optional", "exempt"]
    approval_mode: Literal["required", "optional", "auto"]
    approval_channel: Literal["console", "external"]
    itsm_ticket_id: str | None = None
    itsm_ticket_url: str | None = None
    decision: GateDecision = Field(description="심사 상태 (`release_gates.decision`)")
    required_approvals: int = Field(examples=[1])
    approvals: int = Field(examples=[0])
    approved_by: str | None = Field(None, examples=["policy:auto"], description="마지막으로 승인한 사람. 정책의 자동 승인은 policy:auto")
    deployment_id: str | None = Field(None, description="승인 뒤 배포 Job이 만든 배포")
    deployment_status: Literal["running", "succeeded", "failed"] | None = Field(None, description="배포 Job의 진행 상태")
    decision_reason: str | None = Field(None, description="반려 사유 등")
    validation_run_id: str | None = Field(None, description="근거 검사 실행")
    approvers: list[str] = Field(default_factory=list, examples=[["lead@example.com"]],
                                 description="지정 승인자 (요청 때 레지스트리의 값). 그룹을 정하지 않은 자리를 맡고, 그룹 자리나 자동이어도 그중 1명의 승인을 더 받는다")
    plan: dict | None = Field(None, examples=[{"rule": 0, "auto": False, "why": "정책 규칙 1: ai-leads 1명 + 지정 승인자 lead@example.com 중 1명",
                                               "slots": [{"id": "rule1", "group": "ai-leads", "count": 1}, {"id": "named", "named": True, "count": 1}]}],
                              description="필요한 승인: 요청 때 정책의 승인 규칙·지정 승인자로 정한 자리들 (rule·auto·why·slots)")
    reason: str | None = Field(None, description="요청 사유")
    review_verdict: Literal["pass", "warn", "fail"] | None = Field(None, description="근거 평가의 내용 검토 판정 (목록)")
    target_workspace: str | None = Field(None, examples=["project"],
                                         description="운영 워크스페이스 (요청 때 고정, 워크스페이스가 여럿일 때). 비면 서버의 워크스페이스")


class ReleaseGateDetail(ReleaseGate):
    evaluation: EvaluationRun | None = Field(None, description="근거 평가(Gate) 실행과 문항별 결과, 내용 검토 리포트")
    can_approve: bool = Field(False, description="이 요청을 지금 부른 사람이 승인·반려할 수 있는지")
    approve_as_exception: bool = Field(False, description="그 승인이 개발용 예외(정책 dev_approvers)로만 되는지: 본인 요청이거나 지정 승인자가 아님")
    history: list[Approval] = Field(default_factory=list)


class DecisionBody(BaseModel):
    comment: str | None = Field(None, examples=["평가·가드레일 확인함"])
    validation_run_id: str | None = Field(None, description="승인자가 본 리포트(평가 실행). 요청에 리포트가 있으면 이 값이 같아야 승인된다")


class RejectBody(BaseModel):
    reason: str = Field(examples=["민감도 confidential인데 kr-pii 정책이 없음"])


class ExternalDecision(BaseModel):
    gate_id: str
    decision: Literal["approve", "reject"]
    approver: str = Field(description="외부 결재자의 Databricks 계정 (같은 승인 규칙으로 검사)")
    itsm_ticket_id: str = Field(examples=["CHG0031337"])
    itsm_ticket_url: str | None = None
    comment: str | None = None
    decided_at: datetime


@router.post("/projects/{agent_id}/validations", include_in_schema=False)  # the path before projects existed
@router.post(
    "/agents/{agent_id}/validations", summary="셀프 체크 (형식, 기록하지 않음)",
    **command("aops validate", ALL, note=(
        "강제가 없는 점검. Gate의 형식 검사(SPEC.md·스킬·Agent Bricks 프로젝트·노코드 정의 규칙·비밀값)를 지금 바로 돌린다. "
        "기록하지 않고 배포 요청의 조건도 아니다. 대상: 올린 zip(`archive`)이나 폴더 파일(`files`), 워크스페이스 폴더(`workspace_path`, 요청자 토큰으로 읽음), "
        "등록 버전(`version`, 비우면 마지막), 노코드는 지금 개발용 Genie와 폴더의 SPEC.md. PC의 `aops validate`는 서버 없이 같은 규칙을 폴더에 돌린다."
    )),
)
def self_check(
    agent_id: str, request: Request,
    archive: UploadFile | None = File(None, description="버전 zip"),
    files: list[UploadFile] | None = File(None, description="폴더의 파일들 (filename = 폴더 안 상대 경로)"),
    workspace_path: str | None = Form(None, description="워크스페이스 폴더 (/Workspace/...)"),
    version: str | None = Form(None, description="등록 버전. 아무것도 없으면 마지막 등록 버전(노코드는 개발용 Genie)"),
) -> SelfCheck:
    svc = service_for("aops validate")
    data = None
    if archive is not None:
        data = archive.file.read(MAX_UPLOAD + 1)
    elif files:
        data = folder_zip([(f.filename or "", f.file.read(MAX_UPLOAD + 1)) for f in files])
    if data is not None and len(data) > MAX_UPLOAD:
        raise ServiceError(413, "too_large", f"{MAX_UPLOAD // 2**20}MB까지입니다", "aops validate")
    return SelfCheck(**svc.self_check(caller_of(request, svc), agent_id, data, workspace_path, version))


@router.post("/projects/{agent_id}/evaluations", include_in_schema=False, status_code=202)  # the path before projects existed
@router.post(
    "/agents/{agent_id}/evaluations", status_code=202, summary="평가 시작 (Gate)",
    **command("aops evaluate", DBX, note=(
        "배포 전에 강제되는 평가. evaluate Job(서비스 주체)이 형식 검사를 다시 하고 품질을 평가한다: 스킬은 평가셋(evals/questions.yaml)을 모델로 답하고 "
        "판정 모델로 채점, 노코드는 Genie 벤치마크 정확도와 운영 버전 대비 회귀, 코드는 다음 단계. 결과는 validation_runs·eval_results에 남고, "
        "배포 요청은 같은 내용·같은 정책으로 통과한 평가를 다시 쓴다(없으면 배포 요청이 돌린다)."
    )),
)
def create_evaluation(agent_id: str, body: EvaluationCreate, request: Request) -> EvaluationRun:
    svc = service_for("aops evaluate")
    return EvaluationRun(**svc.start_evaluation(caller_of(request, svc), agent_id, body.version, body.workspace_path))


class GenieCheckRequest(BaseModel):
    space_id: str = Field(examples=["01f1d68538081bcfb0dec6f1a97f0cd7"], description="개발용 Genie 스페이스 ID")


@router.post(
    "/no-code/checks", summary="노코드 셀프 체크 (Genie 정의 규칙)",
    **command("aops validate", DBX, note="노코드: Gate의 정의 규칙(준수율)을 지금 바로 돌린다. 참고용이며 기록하지 않는다. 서버가 서비스 주체로 정의를 읽으므로 스페이스를 aops 서비스 주체와 공유(편집)해야 한다. 벤치마크는 배포 요청 때."),
)
def genie_check(body: GenieCheckRequest, request: Request) -> dict:
    svc = service_for("aops validate")
    return svc.genie_check(caller_of(request, svc), body.space_id.strip())


class NoCodeAgent(BaseModel):
    agent_id: str
    folder_path: str | None = Field(None, examples=["/Workspace/aops/no-code/sales-genie"], description="에이전트 폴더 (SPEC.md, 개발용 Genie)")
    folder_url: str | None = None
    dev_space_id: str | None = None
    dev_url: str | None = Field(None, description="개발용 Genie (작성자가 고치는 곳)")
    prod_space_id: str | None = None
    prod_url: str | None = Field(None, description="운영용 Genie (서비스 주체 소유, 공개 그룹 CAN RUN)")
    consumer_group: str | None = None
    warehouse_id: str | None = None
    dev_workspace: str | None = Field(None, description="개발용 Genie·폴더가 있는 워크스페이스 (정책의 이름)")
    prod_workspace: str | None = Field(None, description="운영용 Genie가 있는 워크스페이스")


@router.get("/no-code/agents/{agent_id}", summary="노코드 에이전트의 폴더·개발용·운영용 Genie", **command(None, DBX, screen="console 에이전트"))
def no_code_agent(agent_id: str, request: Request) -> NoCodeAgent:
    svc = service_for(None)
    caller_of(request, svc)
    return NoCodeAgent(**svc.no_code_links(agent_id))


class AgentWorkspace(BaseModel):
    workspace_path: str = Field(examples=["/Workspace/Users/me@example.com/aops/price-helper"], description="에이전트를 고치는 워크스페이스 폴더")
    folder_url: str | None = None
    open_url: str | None = Field(None, description="처음 열 파일의 편집기 주소 (Genie Code 패널과 함께 열림)")
    open_file: str | None = Field(None, examples=["agent/agent.py"])
    workspace: str | None = Field(None, description="그 폴더가 있는 워크스페이스 (워크스페이스가 여럿일 때). 그 워크스페이스의 토큰으로만 읽는다")


@router.get("/agents/{agent_id}/workspace", summary="에이전트의 워크스페이스 폴더 (스킬·코드)", **command(None, DBX, screen="console 에이전트"))
def agent_workspace(agent_id: str, request: Request) -> AgentWorkspace:
    svc = service_for(None)
    caller_of(request, svc)
    row = svc.agent_workspace(agent_id)
    if not row or not row.get("workspace_path"):
        raise ServiceError(404, "no_workspace", "워크스페이스에서 만들거나 등록한 기록이 없습니다")
    return AgentWorkspace(**row)


@router.get("/evaluations/{validation_run_id}", summary="평가 결과 (단계별·문항별)", **command(None, DBX, screen="평가 진행 화면"))
def get_evaluation(validation_run_id: str, request: Request) -> EvaluationRun:
    svc = service_for(None)
    caller_of(request, svc)
    row = svc.evaluation(validation_run_id, results=True)
    return EvaluationRun(**{**row, "results": [EvalResult(**r) for r in row.pop("results", [])]})


@router.get(
    "/evaluations/{validation_run_id}/progress", summary="평가 진행 상황 (지금 단계·읽는 파일·%·최근 활동)",
    **command(None, DBX, screen="평가 진행 화면",
              note="평가 Job이 1초 남짓마다 쓰는 진행 문서(레지스트리 볼륨 aops_runs)를 돌려준다. 경로와 개수만, 파일 내용은 없다. "
                   "Job이 쓰기 전에는 Job 실행 상태(준비 중 등). 끝나면 status=done이고 결과는 GET /evaluations/{id}"),
)
def get_evaluation_progress(validation_run_id: str, request: Request) -> EvaluationProgress:
    svc = service_for(None)
    caller_of(request, svc)
    return EvaluationProgress(**svc.evaluation_progress(validation_run_id))


@router.get(
    "/evaluations/{validation_run_id}/events", response_class=EventSourceResponse, dependencies=[pending(None)], summary="평가 진행 (SSE)",
    **command(None, DBX, screen="평가 진행 화면"),
)
async def stream_evaluation(validation_run_id: str) -> AsyncIterable[ProgressEvent]:
    raise todo(None)
    yield  # pragma: no cover


def _registration(agent_id: str, request: Request, archive: UploadFile | None, files: list[UploadFile] | None,
                  workspace_path: str | None, version: str | None, bump: str | None, note: str | None,
                  base_version: str | None, confirm_owner: bool, dry_run: bool) -> dict:
    command_name = "aops register"
    svc = service_for(command_name)
    caller = caller_of(request, svc)
    options = {"note": note, "base_version": base_version, "confirm_owner": confirm_owner, "dry_run": dry_run}
    if workspace_path and archive is None and not files:
        found, skipped = svc.read_workspace_folder(caller, workspace_path, agent_id)
        data = package.build_entries([(rel, content, 0o644) for rel, content in found]).data
        source = {**svc.workspace_links(caller, workspace_path, dict(found)), "skipped": skipped}
        return svc.register(caller, agent_id, data, version, bump, source=source, **options)
    if archive is not None:
        data = archive.file.read(MAX_UPLOAD + 1)
    elif files:
        data = folder_zip([(f.filename or "", f.file.read(MAX_UPLOAD + 1)) for f in files])
    elif (svc.agent(agent_id) or {}).get("build_type") == "no_code":
        return svc.register_no_code(caller, agent_id, version, bump, **options)  # the dev Genie's definition now
    else:
        raise ServiceError(400, "no_files", "버전 zip(archive), 폴더의 파일(files), 워크스페이스 폴더(workspace_path) 중 하나를 보내세요 "
                           "(노코드는 아무것도 보내지 않음)", "aops register")
    if len(data) > MAX_UPLOAD:
        raise ServiceError(413, "too_large", f"버전은 {MAX_UPLOAD // 2**20}MB까지입니다 (데이터는 UC 테이블·볼륨에 두세요)", "aops register")
    return svc.register(caller, agent_id, data, version, bump, **options)


_ARCHIVE = File(None, description="버전 zip (aops.toml, SPEC.md, agent/…)")
_FILES = File(None, description="zip 대신 폴더의 파일들 (filename = 폴더 안 상대 경로). 서버가 `aops register`와 같은 규칙으로 묶는다")
_WORKSPACE = Form(None, description="zip·파일 대신 워크스페이스 폴더 (/Workspace/...). 서버가 요청자의 토큰으로 읽어 같은 규칙으로 묶는다 (앱의 workspace.workspace 사용자 권한 범위). "
                  "노코드는 셋 다 보내지 않는다: 개발용 Genie의 지금 정의를 뜬다")
_VERSION = Form(None, description="`--version`. 비우면 register가 매긴다 (최초 1.0.0)")
_BUMP = Form(None, description="버전을 올리는 폭. 비우면 minor (노코드는 데이터 소스가 바뀌면 major)")
_NOTE = Form(None, description="`--note`: 등록 사유 (선택, 500자). 버전에 남고 Git 커밋 메시지의 제목이 된다")
_BASE = Form(None, description="등록 화면을 열 때 본 최신 버전 (없었으면 빈 값). 그 뒤 다른 사람이 등록했으면 409 stale_base")
_CONFIRM = Form(False, description="`--confirm-owner`: 지금 담당자(또는 관리자)가 SPEC.md의 담당자·지정 승인자 변경을 확인한다")


@router.post("/projects/{agent_id}/registrations", include_in_schema=False, status_code=201)  # the path before projects existed
@router.post(
    "/agents/{agent_id}/registrations", status_code=201, summary="버전 저장 (최초 1.0.0)",
    **command("aops register", DBX, note=(
        "조직용 에이전트만. 검증을 요구하지 않는다(강제는 배포 요청의 평가). 버전 zip을 프로젝트 스키마의 볼륨에 한 번만 쓴다. "
        "같은 내용(해시)이나 있는 번호는 받지 않는다. 노코드는 개발용 Genie의 지금 정의를 JSON으로 떠서 등록한다. "
        "base_version을 보내면 그 뒤에 다른 사람이 등록했을 때 막는다. SPEC.md의 담당자·지정 승인자가 레지스트리와 다르면 "
        "지금 담당자가 확인해야(confirm_owner) 반영하고, 다른 사람이 등록하면 이전 값으로 등록한 뒤 담당자의 확인을 기다린다. "
        "스킬의 UC 스킬은 첫 배포 때 배포 Job이 만든다.")),
)
def register(
    agent_id: str, request: Request,
    archive: UploadFile | None = _ARCHIVE, files: list[UploadFile] | None = _FILES, workspace_path: str | None = _WORKSPACE,
    version: str | None = _VERSION, bump: Literal["fix", "minor", "major"] | None = _BUMP, note: str | None = _NOTE,
    base_version: str | None = _BASE, confirm_owner: bool = _CONFIRM,
) -> AgentVersionDetail:
    row = _registration(agent_id, request, archive, files, workspace_path, version, bump, note, base_version, confirm_owner, False)
    skills = [AgentVersionSkill(**s) for s in row.pop("skills", [])]
    return AgentVersionDetail(**{**row, "created_at": row["registered_at"], "spec": loads(row.get("spec")) or {}}, skills=skills)


@router.post(
    "/agents/{agent_id}/registrations/plan", summary="등록 미리 보기 (쓰지 않음)",
    **command("aops register", DBX, screen="등록", note=(
        "등록과 같은 입력으로, 받을 번호·마지막 버전과 비교해 바뀐 파일·담당자와 지정 승인자 변경을 돌려준다. 아무것도 쓰지 않는다. "
        "화면은 이것을 보여 주고 확인을 받은 뒤 latest_version을 base_version으로 보내 등록한다")),
)
def registration_plan(
    agent_id: str, request: Request,
    archive: UploadFile | None = _ARCHIVE, files: list[UploadFile] | None = _FILES, workspace_path: str | None = _WORKSPACE,
    version: str | None = _VERSION, bump: Literal["fix", "minor", "major"] | None = _BUMP,
) -> RegistrationPlan:
    return RegistrationPlan(**_registration(agent_id, request, archive, files, workspace_path, version, bump, None, None, False, True))


class OwnerChangeDecision(BaseModel):
    accept: bool = Field(True, description="true: 반영, false: 받지 않음 (레지스트리 값을 그대로 둔다)")


@router.get("/agents/{agent_id}/owner-change", summary="확인을 기다리는 담당자·승인자 변경",
            **command("aops owner-change", DBX, note="담당자가 아닌 협업자가 SPEC.md의 담당자·지정 승인자를 바꿔 등록했을 때. 없으면 null"))
def get_owner_change(agent_id: str, request: Request) -> OwnerChange | None:
    svc = service_for("aops owner-change")
    caller_of(request, svc)
    change = svc.owner_change_pending(agent_id)
    return OwnerChange(**change) if change else None


@router.post("/agents/{agent_id}/owner-change", summary="담당자·승인자 변경 확인",
             **command("aops owner-change", DBX, note="지금 담당자나 관리자만(담당자가 떠났을 때). 확인하면 레지스트리의 담당자·지정 승인자를 바꾼다. "
                       "배포 요청의 지정 승인자는 레지스트리 값을 쓴다"))
def decide_owner_change(agent_id: str, body: OwnerChangeDecision, request: Request) -> OwnerChange:
    svc = service_for("aops owner-change")
    row = svc.confirm_owner_change(caller_of(request, svc), agent_id, body.accept)
    return OwnerChange(**row["owner_change"])


@router.post("/projects/{agent_id}/deploy-requests", include_in_schema=False, status_code=201)  # the path before projects existed
@router.post(
    "/agents/{agent_id}/deploy-requests", status_code=201, summary="운영 반영 요청 (Gate → 승인 → 배포 Job)",
    **command("aops deploy", DBX, note="Gate(검증·평가 결과)를 확인하고 승인을 받으면 배포 Job이 운영 버전을 내보낸다: 노코드 운영용 Genie Agent 복제, 코드 운영 앱 배포, 스킬 레지스트리 상태 운영과 UC Skill 내용. 노코드는 `version` 없이 요청하고 Gate가 개발용 정의를 스냅샷으로 뜬다. 같은 에이전트에 진행 중인 요청이 있으면 409. 되돌리기는 이전 버전을 deploy한다. `dev=true`면 승인 없이 개인 시험 배포를 시작하고 배포를 돌려준다."),
)
def deploy(agent_id: str, body: DeployRequest, request: Request) -> ReleaseGate | Deployment | DevDeployment:
    svc = service_for("aops deploy")
    if body.dev:
        return DevDeployment(**svc.dev_deploy(caller_of(request, svc), agent_id, body.workspace_path))
    return _gate(svc.request_deploy(caller_of(request, svc), agent_id, body.version, body.reason))


@router.post("/agents/{agent_id}/dev-deployments", status_code=202, summary="개발 배포 (코드 기반 개발 앱)", **command("aops deploy --dev", DBX, note=(
    "[개발 배포] 버튼. 협업자(개인용은 본인). 승인 없이, 누른 사람의 토큰으로 개발 앱 agent-bricks-<ID>-dev를 만들고(없으면) 폴더 파일을 "
    "그 사람 홈의 준비 폴더에 올려 배포한다(앱의 사용자 권한 범위 apps). Runtime Store·메모리·세션 저장소 없이 로컬 모드로 돈다. "
    "추적 실험은 aops 서비스 주체가 에이전트 폴더에 만들고 개발 앱에 쓰기 권한을 준다. 협업자에게 앱 CAN_MANAGE. "
    "관리와 개발 워크스페이스가 다르면 그 워크스페이스에서 칠 명령을 돌려준다(manual)")))
def dev_deploy(agent_id: str, body: DeployRequest, request: Request) -> DevDeployment:
    svc = service_for("aops deploy --dev")
    return DevDeployment(**svc.dev_deploy(caller_of(request, svc), agent_id, body.workspace_path))


@router.get("/agents/{agent_id}/dev-app", summary="개발 앱 상태", **command("aops deploy --dev", DBX, screen="console 에이전트"))
def dev_app(agent_id: str, request: Request) -> DevApp:
    svc = service_for("aops deploy --dev")
    return DevApp(**svc.dev_app(caller_of(request, svc), agent_id))


@router.post(
    "/agents/{agent_id}/promote", summary="대상자 권한 부여",
    **command("aops promote", DBX, note=(
        "노코드는 deploy 때 자동으로 공개 그룹에 CAN RUN, 코드는 운영 앱 CAN USE, 스킬은 UC Skill READ_VOLUME(있어야 load 가능). "
        "요청자는 담당자·담당 팀, 운영 버전이 있어야 하고, 대상과 보안 등급별 공개 범위를 서버가 검사한다. "
        "권한의 정본은 플랫폼 권한(UC grants 등)이고, 이력은 agent_events에 남는다."
    )),
)
def promote(agent_id: str, body: PromoteRequest, request: Request) -> list[Grant]:
    from datetime import datetime, timezone
    svc = service_for("aops promote")
    at = datetime.now(timezone.utc)
    return [Grant(**g, at=at) for g in svc.promote(caller_of(request, svc), agent_id, body.principals, body.revoke)]


@router.get(
    "/release-gates", summary="배포 심사 목록",
    **command("aops gates", DBX, screen="console 배포 요청·승인",
              note="`to_approve`: 이 사람이 승인할 차례인 요청(본인 요청 제외, 승인 그룹일 때). `mine`: 내가 낸 요청. 최신 100개"),
)
def list_gates(
    request: Request, decision: GateDecision | None = None, mine: bool = False, to_approve: bool = False,
    agent_id: str | None = None, cursor: str | None = None,
) -> Page[ReleaseGate]:
    svc = service_for("aops gates")
    rows = svc.gates(caller_of(request, svc), decision, mine, to_approve, agent_id)
    return Page[ReleaseGate](items=[_gate(r) for r in rows], next_cursor=None)


@router.get("/release-gates/{gate_id}", summary="배포 요청 보기 (평가·승인 진행, 리포트)", **command(None, DBX, screen="console 배포 요청·승인"))
def get_gate(gate_id: str, request: Request) -> ReleaseGateDetail:
    svc = service_for(None)
    caller = caller_of(request, svc)
    gate = svc.advance(gate_id)
    run = svc.evaluation(gate["validation_run_id"], results=True) if gate.get("validation_run_id") else None
    evaluation = EvaluationRun(**{**run, "results": [EvalResult(**r) for r in run.pop("results", [])]}) if run else None
    return ReleaseGateDetail(**_gate(gate).model_dump(), evaluation=evaluation, can_approve=svc.can_approve(caller, gate),
                             approve_as_exception=svc.approval_exception(caller, gate), history=svc.approval_history(gate_id))


@router.post(
    "/release-gates/{gate_id}/approve", summary="승인",
    **command("aops approve", DBX, screen="console [승인]", note="승인 그룹만, 요청자 본인은 불가. 필요한 승인 수가 차면 배포 Job이 시작된다."),
)
def approve(gate_id: str, body: DecisionBody, request: Request) -> ReleaseGate:
    svc = service_for("aops approve")
    return _gate(svc.approve(caller_of(request, svc), gate_id, body.comment, body.validation_run_id))


@router.post(
    "/release-gates/{gate_id}/reject", summary="반려",
    **command("aops reject", DBX, screen="console [반려]", note="승인과 같은 규칙(승인 그룹, 요청자 본인 불가). 요청자는 취소를 쓴다."),
)
def reject(gate_id: str, body: RejectBody, request: Request) -> ReleaseGate:
    svc = service_for("aops reject")
    return _gate(svc.reject(caller_of(request, svc), gate_id, body.reason))


@router.post(
    "/release-gates/{gate_id}/cancel", summary="요청 취소 (요청자)",
    **command("aops deploy --cancel", DBX, screen="console 배포 요청", note="요청자나 담당자·담당 팀이 검사 중·승인 대기인 요청을 취소한다."),
)
def cancel_gate(gate_id: str, request: Request) -> ReleaseGate:
    svc = service_for("aops deploy --cancel")
    return _gate(svc.cancel(caller_of(request, svc), gate_id))


@router.post(
    "/approvals/external", summary="외부 결재 결과 받기 (확장용)",
    **command(None, DBX, note="정책의 결재 채널이 `external`일 때 외부 결재 확장이 부른다. `X-Aops-Signature`로 서명을 검사한다."),
)
def external_decision(body: ExternalDecision, x_aops_signature: str = Header()) -> Approval:
    raise todo(None)


MAX_UPLOAD = 100 * 2**20


def folder_zip(files: list[tuple[str, bytes]]) -> bytes:
    """A browser folder upload as the version zip: one top folder is dropped, `aops register` rules apply."""
    paths = [name.replace("\\", "/").lstrip("/") for name, _ in files]
    tops = {p.split("/", 1)[0] for p in paths if "/" in p}
    strip = len(tops) == 1 and all("/" in p for p in paths)
    entries = []
    for path, (_, data) in zip(paths, files):
        rel = path.split("/", 1)[1] if strip else path
        if package.included(rel):
            entries.append((rel, data, 0o644))
    return package.build_entries(entries).data


def _gate(row: dict) -> ReleaseGate:
    return ReleaseGate(**{**row, "action": row.get("action") or "deploy", "required_approvals": int(row.get("required_approvals") or 1),
                          "approvals": int(row.get("approvals") or 0)})


class ArchiveRequest(BaseModel):
    reason: str | None = Field(None, examples=["서비스 종료"], description="보관 사유")


class ArchiveResult(BaseModel):
    agent_id: str
    status: Literal["archived", "requested", "registered"] = Field(description="archived: 운영 버전이 없어 바로 보관 · requested: 승인을 기다림 · registered: 보관을 풂")
    gate: ReleaseGate | None = Field(None, description="보관 요청 (운영 중일 때)")


@router.post("/agents/{agent_id}/archive-requests", status_code=201, summary="에이전트 보관 요청", **command("aops archive", DBX, note=(
    "협업자. 아무것도 지우지 않는다. 운영 버전이 없으면 바로 보관한다. 운영 중이면 배포 요청과 같은 승인 규칙으로 요청하고, 승인되면 "
    "aops 서비스 주체가 운영을 내린다(운영 앱 멈춤, UC 스킬·운영용 Genie의 소비자 권한 회수). 보관하면 새 등록·배포 요청·권한 주기·가져오기를 막는다. "
    "Genie Code(노트북)에서 온 요청은 받지 않는다")))
def archive(agent_id: str, body: ArchiveRequest, request: Request) -> ArchiveResult:
    svc = service_for("aops archive")
    row = svc.request_archive(caller_of(request, svc), agent_id, body.reason)
    return ArchiveResult(**{**row, "gate": _gate(row["gate"]) if row.get("gate") else None})


@router.post("/agents/{agent_id}/unarchive", summary="에이전트 보관 풀기", **command("aops unarchive", DBX, note=(
    "협업자. 같은 에이전트로 이어 쓴다(이력과 트레이스가 하나로 이어짐). 운영은 다시 배포를 요청할 때까지 내려간 채로 둔다")))
def unarchive(agent_id: str, request: Request) -> ArchiveResult:
    svc = service_for("aops unarchive")
    return ArchiveResult(**svc.unarchive(caller_of(request, svc), agent_id))
