"""Projects: the top unit that groups team agents (a folder under the Projects root and a UC schema)."""

from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from ..common import DBX, command

router = APIRouter(tags=["프로젝트"])


class ProjectRow(BaseModel):
    project_id: str = Field(examples=["proj-hr-team1-0001"], description="처음 프로젝트로 잡힐 때의 폴더 이름(규칙에 안 맞으면 바꾼 키). 바뀌지 않는다")
    display_name: str | None = Field(None, examples=["인사팀 에이전트"])
    folder_path: str = Field(examples=["/Workspace/aops/projects/proj-hr-team1-0001"])
    workspace: str | None = Field(None, description="폴더가 있는 워크스페이스 (설정의 이름, 비면 서버의 것)")
    schema_full_name: str | None = Field(None, examples=["aops.proj_hr_team1_0001"], description="프로젝트 스키마 (버전 파일·UC 스킬)")
    policy: str | None = Field(None, description="지정된 정책 (비면 조직 기본 정책)")
    origin: Literal["aops", "folder"] = Field(description="aops(aops 화면에서 만듦) · folder(조직이 폴더를 직접 만듦)")
    status: Literal["active", "archived"]
    known: bool = Field(True, description="레지스트리에 있다. false면 루트 아래에서 찾았고 처음 쓸 때 등록된다")
    warning: str | None = Field(None, description="폴더 이름이 규칙에 맞지 않아 바꾼 키를 쓴다 등")


class ProjectNew(BaseModel):
    project_id: str = Field(examples=["proj-hr-team1-0001"], description="영문 소문자로 시작·영문 소문자나 숫자로 끝, 3~63자 (영문 소문자·숫자·-·_). "
                                                                          "권장 형식 proj-<조직>-<팀>-<식별자>")
    display_name: str | None = Field(None, examples=["인사팀 에이전트"])
    participants: list[str] = Field(default_factory=list, examples=[["kim@example.com", "group:hr-agents"]],
                                    description="편집 권한(CAN_EDIT)을 줄 사용자·group:<그룹>. 만든 사람은 CAN_MANAGE")


class Participant(BaseModel):
    principal: str = Field(examples=["kim@example.com", "group:hr-agents"])
    level: Literal["CAN_EDIT", "CAN_MANAGE"]
    members: list[str] = Field(default_factory=list, description="그룹이면 구성원")


class ParticipantsChange(BaseModel):
    add: list[str] = Field(default_factory=list)
    remove: list[str] = Field(default_factory=list)


class PolicyAssign(BaseModel):
    policy: str | None = Field(None, description="정책 이름. 비우면 조직 기본 정책")


def _svc(command_name: str, request: Request):
    from ..dbx import caller_of, service_for

    svc = service_for(command_name)
    return svc, caller_of(request, svc)


@router.get("/projects", summary="프로젝트 목록", **command("aops project list", DBX, screen="프로젝트",
            note="레지스트리의 프로젝트와, Projects 루트 아래에서 찾은 폴더(조직이 직접 만든 것). 찾은 폴더는 처음 쓸 때 등록된다"))
def list_projects(request: Request) -> list[ProjectRow]:
    svc, _ = _svc("aops project list", request)
    return [ProjectRow(**{k: p.get(k) for k in ProjectRow.model_fields if k in p}) for p in svc.list_projects()]


@router.post("/projects", status_code=201, summary="새 프로젝트", **command("aops project create", DBX, screen="프로젝트",
             note="이름 규칙과 겹침(스키마 이름이 같아지는 이름 포함)을 검사한 뒤, aops 서비스 주체가 <루트>/<ID> 폴더를 만들고 만든 사람에게 "
                  "CAN_MANAGE, 참여자에게 CAN_EDIT를 준다. 프로젝트 스키마를 만들고 참여자에게 USE CATALOG·USE SCHEMA·READ VOLUME을 준다. "
                  "team_agents가 켜진 개발 워크스페이스에서만 만든다"))
def create_project(body: ProjectNew, request: Request) -> ProjectRow:
    svc, caller = _svc("aops project create", request)
    row = svc.create_project(caller, body.project_id, body.display_name, body.participants)
    return ProjectRow(**{k: row.get(k) for k in ProjectRow.model_fields if k in row})


@router.get("/projects/{project_id}", summary="프로젝트 보기", **command("aops project show", DBX, screen="프로젝트"))
def get_project(project_id: str, request: Request) -> ProjectRow:
    svc, _ = _svc("aops project show", request)
    row = svc.project_or_404(project_id)
    return ProjectRow(**{k: row.get(k) for k in ProjectRow.model_fields if k in row})


@router.get("/projects/{project_id}/participants", summary="참여자", **command("aops project participants", DBX, screen="프로젝트",
            note="프로젝트 폴더에 편집 권한이 있는 사람(물려받은 권한 포함). 그룹은 구성원을 펼쳐 보여 준다"))
def get_participants(project_id: str, request: Request) -> list[Participant]:
    svc, _ = _svc("aops project participants", request)
    return [Participant(**p) for p in svc.participants(project_id)]


@router.post("/projects/{project_id}/participants", summary="참여자 더하기·빼기", **command("aops project participants", DBX, screen="프로젝트",
             note="프로젝트 관리자(폴더 CAN_MANAGE)와 관리자만. 폴더 권한과 프로젝트 스키마 읽기 권한을 함께 바꾼다"))
def change_participants(project_id: str, body: ParticipantsChange, request: Request) -> list[Participant]:
    svc, caller = _svc("aops project participants", request)
    return [Participant(**p) for p in svc.set_participants(caller, project_id, body.add, body.remove)]


@router.post("/projects/{project_id}/archive", summary="프로젝트 보관", **command("aops project archive", DBX, screen="프로젝트",
             note="새 에이전트 만들기와 새 배포 요청을 막는다. 아무것도 지우지 않고, 운영 중인 에이전트는 계속 돈다. 에이전트 보관과 되돌리기는 된다"))
def archive_project(project_id: str, request: Request) -> ProjectRow:
    svc, caller = _svc("aops project archive", request)
    row = svc.set_project_status(caller, project_id, archived=True)
    return ProjectRow(**{k: row.get(k) for k in ProjectRow.model_fields if k in row})


@router.post("/projects/{project_id}/unarchive", summary="프로젝트 보관 풀기", **command("aops project unarchive", DBX, screen="프로젝트"))
def unarchive_project(project_id: str, request: Request) -> ProjectRow:
    svc, caller = _svc("aops project unarchive", request)
    row = svc.set_project_status(caller, project_id, archived=False)
    return ProjectRow(**{k: row.get(k) for k in ProjectRow.model_fields if k in row})


@router.put("/projects/{project_id}/policy", summary="프로젝트 정책 지정", **command("aops project policy", DBX, screen="관리",
            note="관리자만. 비우면 조직 기본 정책"))
def assign_policy(project_id: str, body: PolicyAssign, request: Request) -> ProjectRow:
    svc, caller = _svc("aops project policy", request)
    row = svc.assign_policy(caller, project_id, body.policy)
    return ProjectRow(**{k: row.get(k) for k in ProjectRow.model_fields if k in row})
