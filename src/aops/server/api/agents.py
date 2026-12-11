"""Agents: making one (`aops init`), `aops add`·`remove`, `aops configure`, and the `aops.toml` switches."""

from typing import Any, Literal

from fastapi import APIRouter, Query, Request, Response
from pydantic import BaseModel, Field

from ..common import ALL, DBX, Link, Page, command, todo

router = APIRouter(tags=["에이전트"])

AgentType = Literal["skill", "code", "no_code"]


class AgentCreate(BaseModel):
    name: str = Field(examples=["price-helper"], description="에이전트 ID")
    scope: Literal["personal", "team"] = Field("personal", description="personal(개인용: 내 폴더, 혼자 개발·시험, 등록·배포 없음) · "
                                               "team(조직용: 프로젝트 폴더, 참여자가 함께 개발, 등록·배포)")
    project: str | None = Field(None, examples=["proj-hr-team1-0001"], description="team: 속할 프로젝트 ID")
    policy: str | None = Field(None, examples=["strict"], description="team: 따를 정책 (프로젝트가 허용한 것 중). 비우면 프로젝트의 기본 정책")
    collaborators: list[str] = Field(default_factory=list, examples=[["kim@example.com"]],
                                     description="team: 협업자(프로젝트 참여자 중에서). 만든 사람은 늘 협업자")
    type: AgentType = Field("skill", description="`--type`: skill(누구나) · code(AI 개발자) · no_code(Genie)")
    harness: str = Field("claude", examples=["claude", "codex"], description="`--harness` 기본 하네스")
    framework: Literal["langgraph", "openai"] = Field(
        "langgraph", description="`--framework`: code일 때 Agent Bricks 프레임워크. langgraph(LangGraph) · openai(OpenAI Agents SDK)")
    edition: Literal["local", "dbx", "omni"] = "dbx"
    genie_space_id: str | None = Field(None, description="`--genie`: no_code일 때 가져올 Genie Agent. 없으면 새로 만든다")
    genie_mode: Literal["new", "copy", "move"] | None = Field(
        None, description="no_code: new(테이블로 새로 만들기) · copy(genie_space_id를 에이전트 폴더로 복사) · move(genie_space_id를 에이전트 폴더로 옮기기). "
                          "비우면 genie_space_id가 있을 때 copy, 없으면 new")
    tables: list[str] = Field(default_factory=list, examples=[["main.sales.orders"]],
                              description="no_code new: 데이터 소스 <catalog>.<schema>.<table>. 메트릭 뷰와 합쳐 1~30개. 화면은 내가 SELECT할 수 있는 것에서 고른다")
    metric_views: list[str] = Field(default_factory=list, examples=[["main.sales.revenue_metrics"]],
                                    description="no_code new: 데이터 소스 중 메트릭 뷰 (Genie 정의의 metric_views)")
    warehouse_id: str | None = Field(None, description="no_code: Genie가 쓸 SQL warehouse. 비우면 복사 원본이나 aops 서버의 warehouse")
    display_name: str | None = Field(None, examples=["매출 도우미"], description="SPEC name (표시 이름). 비우면 name")
    description: str | None = Field(None, examples=["지역별 매출과 할인 효과를 답한다"], description="SPEC description (이 에이전트가 하는 일)")
    owner_group: str | None = Field(None, description="SPEC owner_group (담당 팀, 계정 그룹)")
    service_criticality: Literal["low", "medium", "high"] = "medium"
    data_sensitivity: Literal["public", "internal", "confidential", "personal"] = "internal"
    security_level: str = Field("general", description="관리자 정책의 보안 등급 코드")
    consumer_group: str | None = Field(None, description="no_code: 공개 그룹 (배포 때 운영 Genie에 CAN RUN)")
    target_workspace: str | None = Field(None, examples=["project"],
                                         description="code·no_code: 운영 워크스페이스 (정책의 이름). 비우면 정책의 기본. SPEC.md target_workspace가 된다")
    approvers: list[str] = Field(default_factory=list, examples=[["lead@example.com", "group:agent-approvers"]],
                                 description="배포 요청을 승인할 사람: 이메일이나 group:<그룹>. SPEC.md approvers가 되고, 요청은 이 승인자만 승인한다")
    location: str | None = Field(
        None,
        examples=["/Workspace/Users/me@example.com/aops/price-helper"],
        description="personal: 에이전트를 둘 폴더 (기본 /Workspace/Users/<나>/aops/<이름>). team은 늘 <프로젝트 폴더>/<이름>",
    )


class AgentSummary(BaseModel):
    agent_id: str = Field(examples=["price-helper"])
    name: str = Field(examples=["price-helper"])
    type: AgentType
    edition: str = Field(examples=["dbx"])
    harness: str = Field(examples=["claude"])
    location: str
    agent_id: str | None = Field(None, examples=["price-helper"], description="레지스트리의 에이전트 ID (SPEC.md)")


class AgentFolder(AgentSummary):
    model: str | None = Field(None, examples=["databricks-claude-sonnet-4-6"])
    release_version: str | None = Field(None, examples=["1.2.0"], description="`[release] version`")
    skills: list[str] = Field(default_factory=list, examples=[["pine-sql-style"]])
    tools: list[str] = Field(default_factory=list, examples=[["system.ai.dbsql"]])


class ProjectConfig(BaseModel):
    """`aops.toml` as JSON. Sections follow the file: agent, guardrails, session, memory, variants, release, dbx."""

    config_version: int = 1
    agent: dict[str, Any] = Field(examples=[{"harness": "claude", "model": "databricks-claude-sonnet-4-6"}])
    guardrails: dict[str, Any] = Field(default_factory=dict, examples=[{"instructions": True, "rules": "log"}])
    session: dict[str, Any] = Field(default_factory=dict, examples=[{"handoff_tokens": {"codex": 2000, "claude": 4000}}])
    memory: dict[str, Any] = Field(default_factory=dict)
    variants: list[dict[str, Any]] = Field(default_factory=list, examples=[[{"name": "codex-guard-off", "harness": "codex", "rules": "off"}]])
    release: dict[str, Any] = Field(default_factory=dict, examples=[{"spec": "SPEC.md", "evals": "evals/datasets/main"}])
    dbx: dict[str, Any] = Field(default_factory=dict)


class ConfigPatch(BaseModel):
    """Values to change. Only given keys change; the server writes `aops.toml` and regenerates harness files."""

    changes: dict[str, Any] = Field(examples=[{"guardrails.rules": "enforce", "agent.harness": "codex"}])


ComponentKind = Literal["skill", "tool", "mcp"]


class Component(BaseModel):
    kind: ComponentKind
    name: str = Field(examples=["pine-sql-style"])
    source: str = Field(examples=["agent/skills/pine-sql-style", "main.team_skills.sql-guide", "system.ai.dbsql"])
    publication_mode: Literal["agent", "shared_reference"] | None = Field(
        None, description="스킬만: agent(전용, 운영 지정 때 게시) · shared_reference(공용 스킬 참조)"
    )


class ComponentAdd(BaseModel):
    kind: ComponentKind
    target: str = Field(
        examples=["./skills/pine-sql-style", "main.team_skills.sql-guide", "system.ai.dbsql"],
        description="스킬 폴더, 공용 스킬 UC 이름, MCP·UC function·Genie 이름",
    )


class ConfigureRequest(BaseModel):
    edition: Literal["dbx", "omni"] = "dbx"
    dry_run: bool = Field(True, description="`--dry-run`: 확인과 이전 계획만 보여준다")


class Check(BaseModel):
    name: str = Field(examples=["Unity Gateway Skills 프리뷰"])
    status: Literal["ok", "warn", "fail", "off"]
    detail: str | None = None
    fix: str | None = Field(None, examples=["aops doctor --fix sync"])


class ConfigureResult(BaseModel):
    checks: list[Check]
    providers: dict[str, str] = Field(examples=[{"trace": "dbx", "memory": "local"}], description="제안하는 `[providers]`")
    migration: list[str] = Field(default_factory=list, examples=[["세션 3개 → Agent sessions", "평가 기록 → Databricks Experiment"]])


def _server_url(request: Request) -> str:
    host = request.headers.get("x-forwarded-host")
    return f"https://{host}" if host else str(request.base_url).rstrip("/")


def _spec(body: "AgentCreate", owner: str) -> dict[str, Any]:
    return {"agent_id": body.name, "name": body.display_name or body.name, "build_type": body.type, "scope": body.scope,
            "project": body.project if body.scope == "team" else None, "owner": owner,
            "owner_group": body.owner_group or "", "approvers": ", ".join(body.approvers), "service_criticality": body.service_criticality,
            "data_sensitivity": body.data_sensitivity, "security_level": body.security_level, "description": body.description or "",
            **({"target_workspace": body.target_workspace.strip()} if (body.target_workspace or "").strip() else {})}


def template_files(body: "AgentCreate", server: str, owner: str) -> dict[str, bytes]:
    """The `aops init` folder for a skill or code agent, as {relative path: content}: the server address in
    aops.toml, and SPEC.md from the screen's SPEC fields when they were given."""
    import tempfile
    from pathlib import Path

    from ... import init
    from ...dbx.service import ServiceError

    if body.type not in ("skill", "code"):
        raise ServiceError(400, "not_a_template", "폴더 템플릿은 스킬 기반·코드 기반입니다 (노코드는 POST /agents)", "aops init")
    with tempfile.TemporaryDirectory() as tmp:
        try:
            if body.type == "code":
                from ...dbx import code

                project = init.create_code(Path(tmp), body.name, framework=body.framework, agentbricks=str(code.agentbricks_cli()),
                                           approvers=body.approvers, scope=body.scope, project=body.project)
            else:
                project = init.create(Path(tmp), body.name, harness=body.harness, edition="dbx", approvers=body.approvers,
                                      scope=body.scope, project=body.project)
        except ValueError as error:
            if "project" in str(error) or "scope" in str(error):
                raise ServiceError(400, "no_project", "조직용 에이전트는 프로젝트를 골라야 합니다", "aops init") from error
            raise ServiceError(400, "bad_name", "이름은 영문 소문자·숫자·하이픈 63자 이하입니다", "aops init") from error
        toml = project.root / "aops.toml"
        toml.write_text(toml.read_text(encoding="utf-8").replace('server = ""', f'server = "{server}"', 1), encoding="utf-8")
        if body.description or body.approvers:  # the SPEC fields from the screen become SPEC.md
            (project.root / "SPEC.md").write_text(init.render_spec(_spec(body, owner)), encoding="utf-8")
        return {path.relative_to(project.root).as_posix(): path.read_bytes() for path in sorted(project.root.rglob("*")) if path.is_file()}


_TEMPLATE = command("aops init", ALL, note="`aops init <이름> --edition dbx`와 같은 폴더를 zip으로 내준다. 받은 폴더를 PC에 풀고 고친 뒤 등록한다. 서버 주소가 aops.toml에 들어 있고, SPEC 항목(description 등)을 주면 SPEC.md가 된다. 스킬 기반·코드 기반")
_TEMPLATE["responses"] = {200: {"content": {"application/zip": {}}, "description": "새 에이전트 폴더 zip"}, **_TEMPLATE["responses"]}


@router.post("/projects/template", response_class=Response, include_in_schema=False)  # the path before projects existed
@router.post("/agents/template", summary="새 에이전트 폴더 받기 (zip)", response_class=Response, **_TEMPLATE)
def project_template(body: AgentCreate, request: Request) -> Response:
    import io
    import zipfile

    from ..dbx import caller_of, service_for

    try:
        svc = service_for("aops init")
    except Exception:
        svc = None  # no registry configured (API contract only): the template needs nothing from it
    owner = caller_of(request, svc).email if svc is not None else ""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        for rel, data in template_files(body, _server_url(request), owner).items():
            zf.writestr(f"{body.name}/{rel}", data)
    return Response(buffer.getvalue(), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{body.name}.zip"'})


class AgentCreated(BaseModel):
    agent_id: str = Field(examples=["sales-genie"])
    type: AgentType
    location: str = Field(examples=["/Workspace/aops/projects/proj-hr/sales-genie"], description="에이전트 폴더 (SPEC.md가 있는 곳)")
    scope: Literal["personal", "team"] | None = None
    project: str | None = None
    dev_space_id: str | None = Field(None, description="no_code: 개발용 Genie 스페이스")
    genie_mode: str | None = None
    warehouse_id: str | None = None
    files: list[str] = Field(default_factory=list, description="skill·code: 워크스페이스에 올린 파일")
    open_file: str | None = Field(None, examples=["agent/agent.py"], description="skill·code: 처음 열 파일 (Genie Code로 고치는 곳)")
    links: list[Link] = Field(default_factory=list, description="Genie에서 열기·편집기에서 열기(Genie Code), 폴더 열기")
    warnings: list[str] = Field(default_factory=list)


@router.post(
    "/agents", status_code=201, summary="새 에이전트 만들기 (워크스페이스)",
    **command("aops init", ALL, note=(
        "먼저 개인용(`scope=personal`, 내 폴더, 모든 개발 워크스페이스)과 조직용(`scope=team`, `project`의 폴더, team_agents가 켜진 "
        "개발 워크스페이스, 협업자는 참여자 중에서)을 고른다. 에이전트 ID는 조직 전체에서 하나이고 보관한 에이전트의 ID도 다시 쓰지 않는다. "
        "skill·code: `aops init`과 같은 템플릿(SPEC 항목은 SPEC.md로)을 요청자의 토큰(앱의 workspace.workspace 사용자 권한 범위)으로 "
        "그 폴더에 올린다. 이미 있는 폴더에는 쓰지 않는다. 편집기에서 열어 Genie Code로 고치고, 그 폴더에서 바로 등록한다(registrations의 "
        "workspace_path). no_code: aops 서비스 주체가 폴더를 만들고 SPEC.md를 쓴다. 개발용 Genie는 요청자의 토큰(앱의 genie 사용자 권한 범위)으로 "
        "그 폴더에 만든다: 테이블로 새로(new), 기존 스페이스 복사(copy), 옮기기(move). 레지스트리에 agents(노코드는 genie_agents도) 행과 "
        "create 기록을 남긴다. 버전은 조직용을 등록할 때 생긴다."
    )),
)
def create_agent(body: AgentCreate, request: Request) -> AgentCreated:
    from ..dbx import caller_of, service_for

    svc = service_for("aops init")
    caller = caller_of(request, svc)
    policy = svc.check_policy_choice(body.project, body.policy) if body.scope == "team" else None
    row = _create(svc, caller, body, request)
    if policy:
        svc.record_agent_policy(row.agent_id, policy)
    return row


def _create(svc: Any, caller: Any, body: AgentCreate, request: Request) -> AgentCreated:
    if body.type != "no_code":
        files = template_files(body, _server_url(request), caller.email)
        row = svc.create_in_workspace(caller, body.type, body.name, files, _spec(body, caller.email), body.location,
                                      scope=body.scope, project_id=body.project, collaborators=body.collaborators)
        links = ([Link(label="폴더 열기", url=row["folder_url"])] if row.get("folder_url") else []) + (
            [Link(label="편집기에서 열기 (Genie Code)", url=row["open_url"])] if row.get("open_url") else [])
        return AgentCreated(agent_id=row["agent_id"], type=body.type, location=row["workspace_path"], files=row["files"],
                            scope=row.get("scope"), project=row.get("project") or None,
                              open_file=row["open_file"], links=links)
    row = svc.create_no_code(caller, body.model_dump())
    links = [Link(label="Genie에서 열기 (개발용)", url=row["dev_url"])] if row.get("dev_url") else []
    if row.get("folder_url"):
        links.append(Link(label="에이전트 폴더", url=row["folder_url"]))
    return AgentCreated(agent_id=row["agent_id"], type="no_code", location=row["folder_path"], dev_space_id=row["dev_space_id"],
                        scope=body.scope, project=body.project if body.scope == "team" else None,
                          genie_mode=row["genie_mode"], warehouse_id=row["warehouse_id"], links=links, warnings=row["warnings"])


@router.get("/agents/{agent_id}/config", summary="설정 읽기 (aops.toml)", **command(None, ALL, screen="개발 화면 설정"))
def get_config(agent_id: str) -> ProjectConfig:
    raise todo(None)


@router.patch(
    "/agents/{agent_id}/config",
    summary="설정 바꾸기 (가드레일·하네스·모델 스위치)",
    **command(None, ALL, screen="개발 화면 스위치", note="`aops.toml`을 고치면 하네스 설정 파일을 다시 만든다."),
)
def patch_config(agent_id: str, body: ConfigPatch) -> ProjectConfig:
    raise todo(None)


@router.get("/agents/{agent_id}/components", summary="스킬·도구·MCP 목록", **command(None, ALL))
def list_components(agent_id: str, kind: ComponentKind | None = None) -> list[Component]:
    raise todo(None)


@router.post("/agents/{agent_id}/components", status_code=201, summary="스킬·도구·MCP 추가", **command("aops add", ALL))
def add_component(agent_id: str, body: ComponentAdd) -> Component:
    raise todo("aops add")


@router.delete(
    "/agents/{agent_id}/components/{kind}/{name}", status_code=204, summary="스킬·도구·MCP 제거",
    response_class=Response, **command("aops remove", ALL),
)
def remove_component(agent_id: str, kind: ComponentKind, name: str) -> None:
    raise todo("aops remove")


@router.post("/agents/{agent_id}/configure", summary="Databricks 연결 확인·에디션 이전", **command("aops configure", DBX))
def configure(agent_id: str, body: ConfigureRequest) -> ConfigureResult:
    raise todo("aops configure")
