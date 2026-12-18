"""The dbx lifecycle for skill, code and no-code agents: register, validate, evaluate, deploy, promote, list, load.

The aops server calls these with the requester it identified; the functions act with the server's
own identity (the aops service principal in a Databricks App).

- validate: a self-check of the form, any time, on the spot. Not recorded and not a deploy condition.
- evaluate: the Gate. The form checks again plus the quality evaluation, in the evaluate Job; recorded, and a
  deploy request needs a passed one for the same content and policy.
- deploy: the deploy Job (skill, no-code) or this server (code) puts the approved version into production.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import threading
import time
import zipfile
from dataclasses import dataclass
from typing import Any

from .. import approval, package
from .. import validate
from ..validate import FORBIDDEN_FILES, SECRET_PATTERNS, SKILL_NAME, find_secrets, skill_folders  # noqa: F401 (re-exported)
from ..hashing import skills_sha256
from . import code, gate_eval, genie_rules, nocode, review
from .base import AGENT_COLUMNS, AGENT_ID, CRITICALITY, SENSITIVITY, VERSION_COLUMNS, Caller, ServiceError, clean_note, gate_open_error, now_id
from .progress import Progress
from .dispatch import DispatchMixin, run_status
from .git import GitHub, GitSettings, commit_message, proxy_transport
from .browse import BrowseMixin, effective_privileges, grant_assignments
from .clients import WorkspacesMixin
from .devapp import DevAppMixin, trace_keys
from .traces import TracesMixin
from .monitoring import MonitoringMixin
from .projects import ProjectsMixin
from .nocode import NoCodeMixin
from .userspace import UserSpaceMixin
from .sql import Sql, loads
from .. import workspaces as spaces

__all__ = ["AGENT_ID", "Caller", "Config", "Service", "ServiceError", "now_id"]

DEFAULT_POLICY = {
    "validation_mode": "mandatory",
    "approval_mode": "required",
    "approval_channel": "console",
    "approver_group": "",
    "required_approvals": 1,
    "security_levels": ["general", "important", "secret"],
    "approvers_required": False,  # true: every agent names its approvers in SPEC.md (validate ERROR without them)
    # A development exception: these people may approve any request, their own included. Each such approval is
    # recorded as an exception. Empty in a real setup; an admin sets it while testing alone.
    "dev_approvers": [],
}
# Settings: one for the whole install (where things are, which workspaces, Git, ...). Kept in the policies table as
# the reserved name "_settings"; a registry from before keeps them in the default policy and they are read from there.
SETTINGS = "_settings"
SETTINGS_TTL = 30  # seconds the settings are kept (an admin's change shows within this)
SETTINGS_KEYS = ("workspaces", "roles", "default_target", "default_prod", "workspace_credentials", "git", "project_root",
                 "project_catalog", "project_name_pattern", "security_levels", "skill_target", "package_index", "trace",
                 "finder")
DEFAULT_SETTINGS = {"security_levels": ["general", "important", "secret"], "skill_target": "auto"}
POLICY_NAME = re.compile(r"^[a-z][a-z0-9-]{1,30}[a-z0-9]$")  # a named policy ("default" is the organization's)
# Gate steps shown to the approver that do not reject a request: the content review and the quality evaluation
ADVISORY = ("review", "evaluate")
# A passed evaluation is reused for a deploy request only if it has the approver's report (runs before 0.1.0.dev18 have none)
WITH_REVIEW = "AND (checks:review IS NOT NULL OR checks:review_error IS NOT NULL)"
PRINCIPAL_TTL = 300  # seconds an approver lookup is kept (the server's Service lives as long as the app)
IDENTITY_TTL = 300  # seconds a token's account and groups are kept (a group change shows within this)
# Gates whose code deploy runs in this server process now (a restart forgets them: see _reconcile_code_deploy)
CODE_DEPLOYS: set[str] = set()
# What each step checks, shown in the Job description and in every run's output. The self-check (validate) runs
# the form steps; the Gate (evaluate) runs them again, then the review, the quality evaluation, integrity and record.
CHECK_RULES = {
    **{name: f"{info['title']}: {' · '.join(validate.rules_of(name))}" for name, info in validate.STEPS.items() if name != "definition"},
    "definition": "Genie 정의 규칙(데이터 소스·개인정보 컬럼 숨김·예제 SQL·벤치마크 등 15개)의 ERROR 위반이 없고 준수율이 정책 기준(기본 90%) 이상",
    "review": "내용 검토 (agentic): 모델이 도구로 모든 파일을 읽고 관리자 프롬프트(공통 + 종류별, 버전 관리)의 체크리스트를 판정해 "
              "승인자용 리포트를 쓴다(항목별 판정·근거·사유·의견). 부적합은 반려하지 않고 승인자가 판단한다 (자동 승인은 하지 않음)",
    "record": "볼륨의 버전 zip이 등록 때 해시와 같다",
    "evaluate": "품질 평가 (리포트의 품질 섹션). 스킬: evals/questions.yaml의 질문을 에이전트 지시·스킬을 준 모델이 답하고 "
                "판정 모델이 정답(expected)·판정 기준(guideline)과 비교, 정확도 ≥ 중요도별 기준(high 90%·medium 85%·low 80%). "
                "노코드: Genie 벤치마크 정확도 ≥ 같은 기준, 운영 버전에서 GOOD이던 문항이 BAD면 회귀(0개 허용). 코드: 다음 단계(건너뜀). "
                "기준 미달은 반려하지 않고 승인자가 판단한다 (자동 승인은 하지 않음)",
    "integrity": "(노코드) 평가가 끝날 때 개발용 Genie 정의가 요청 때 뜬 스냅샷과 같다. 다르면 stale(다시 요청)",
}


@dataclass(frozen=True)
class Config:
    registry: str  # <catalog>.<schema>
    warehouse_id: str
    dist_wheel: str | None = None  # /Volumes/.../aops_cli-<version>-py3-none-any.whl for the Jobs
    profile: str | None = None  # only when the server runs outside Databricks Apps

    @classmethod
    def from_env(cls) -> Config | None:
        registry, warehouse = os.environ.get("AOPS_REGISTRY"), os.environ.get("AOPS_WAREHOUSE_ID")
        if not registry or not warehouse:
            return None
        return cls(registry, warehouse, os.environ.get("AOPS_DIST_WHEEL"), os.environ.get("AOPS_PROFILE"))

    @property
    def catalog(self) -> str:
        return self.registry.split(".")[0]

    @property
    def schema(self) -> str:
        return self.registry.split(".")[1]


class Service(DispatchMixin, NoCodeMixin, UserSpaceMixin, ProjectsMixin, DevAppMixin, TracesMixin, MonitoringMixin, BrowseMixin, WorkspacesMixin):
    def __init__(self, config: Config, workspace: Any = None):
        from databricks.sdk import WorkspaceClient

        self.config = config
        self.w = workspace or (WorkspaceClient(profile=config.profile) if config.profile else WorkspaceClient())
        self.sql = Sql(self.w, config.warehouse_id, config.registry)
        self._jobs: dict[str, int] = {}

    # ── identity ────────────────────────────────────────────────────────────

    def identify(self, token: str | None, email: str | None, workspace_host: str | None = None) -> Caller:
        """The requester: the forwarded user from Databricks Apps, or the owner of a bearer token.

        `workspace_host` (header X-Aops-Workspace) names the workspace a bearer token belongs to: only a workspace
        of the policy is taken, and the token is checked there (users and groups are account-wide)."""
        groups: list[str] = []
        host = name = None
        if workspace_host:
            try:
                wanted = spaces.normalize_host(workspace_host)
            except ValueError as error:
                raise ServiceError(400, "bad_workspace", str(error)) from error
            if wanted != spaces.normalize_host(self.w.config.host):
                found = self.workspaces().by_host(wanted)
                if found is None:
                    raise ServiceError(400, "unknown_workspace", f"정책에 없는 워크스페이스에서 온 요청입니다: {wanted}. "
                                       "관리자가 aops admin setup --workspace로 등록합니다", "aops admin setup --workspace")
                host, name = found.host, found.name
        if token:
            known = self.__dict__.setdefault("_identities", {})  # sha256(host, token): (email, groups, when)
            key = hashlib.sha256(f"{host or ''}|{token}".encode()).hexdigest()
            hit = known.get(key)
            if hit and time.time() - hit[2] < IDENTITY_TTL:
                email, groups = hit[0] or email, list(hit[1])
            else:
                me = self._as_user(token, "GET", "/api/2.0/preview/scim/v2/Me", host=host)
                if me.get("status") == 200:
                    body = me["body"]
                    email = body.get("userName") or email  # the token's user wins over a header
                    groups = [g.get("display") for g in body.get("groups", []) if g.get("display")]
                    if len(known) > 5000:
                        known.clear()
                    known[key] = (body.get("userName"), groups, time.time())
        if not email:
            raise ServiceError(401, "unauthenticated", "요청한 사람을 확인할 수 없습니다")
        if host and not token:
            raise ServiceError(401, "unauthenticated", "다른 워크스페이스에서 온 요청은 그 워크스페이스의 토큰이 있어야 합니다")
        return Caller(email=email, token=token, groups=groups, workspace=name, host=host)

    def _as_user(self, token: str, method: str, path: str, body: dict[str, Any] | None = None,
                 host: str | None = None) -> dict[str, Any]:
        """A REST call with the requester's own token: {"status", "body", "error"} (error: the API's message).
        `host`: the workspace the token belongs to (the server's own when not given)."""
        import urllib.error
        import urllib.request

        host = (host or self.w.config.host).rstrip("/")
        headers = {"Authorization": f"Bearer {token}"}
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body).encode("utf-8")
        req = urllib.request.Request(host + path, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                raw = resp.read()
                try:
                    return {"status": resp.status, "body": json.loads(raw) if raw else {}, "error": None}
                except ValueError:
                    return {"status": resp.status, "body": raw, "error": None}
        except urllib.error.HTTPError as error:
            message = ""
            try:
                problem = json.loads(error.read() or b"{}")
                message = problem.get("message") or problem.get("error_description") or problem.get("error_code") or ""
            except Exception:
                pass
            return {"status": error.code, "body": None, "error": message or f"HTTP {error.code}"}

    def _is_owner(self, caller: Caller, agent: dict[str, Any]) -> bool:
        return caller.email == agent["owner"] or bool(agent.get("owner_group") and agent["owner_group"] in caller.groups)

    def _is_collaborator(self, caller: Caller, agent: dict[str, Any]) -> bool:
        """Register, self-check, evaluate, dev deploy, deploy and archive requests: the owner (and team) and the
        collaborators of the agent. File editing is every participant's; granting stays with the owner."""
        people = loads(agent.get("collaborators")) or []
        return self._is_owner(caller, agent) or caller.email in people

    @staticmethod
    def _not_from_notebook(caller: Caller, command: str) -> None:
        """Deploy requests, archive requests and granting are made with a button, not from Genie Code (a notebook)."""
        if caller.via == "notebook":
            raise ServiceError(403, "use_the_button", "Genie Code(노트북)에서는 배포 요청·보관 요청·권한 주기를 하지 않습니다. "
                               "console의 에이전트 화면에서 버튼으로 하세요", command)

    @staticmethod
    def _not_archived(agent: dict[str, Any] | None, command: str) -> None:
        if (agent or {}).get("lifecycle") == "archived":
            raise ServiceError(409, "agent_archived", f"보관한 에이전트입니다 ({agent['agent_id']}). 보관을 풀면 이어 씁니다", command)

    def _no_personal(self, agent: dict[str, Any] | None, spec: dict[str, Any], command: str) -> None:
        """Personal agents are evaluated on a snapshot of their folder; they are never registered nor deployed."""
        if (agent or {}).get("scope") == "personal" or (not agent and spec.get("scope") == "personal"):
            raise ServiceError(409, "personal_agent", "개인용 에이전트는 등록·배포하지 않습니다. 평가는 지금 폴더로 할 수 있고, "
                               "조직에서 쓰려면 조직용 에이전트를 새로 만들어 내용을 옮기세요", command)

    def _project_open_for(self, caller: Caller, agent: dict[str, Any], version: str | None) -> None:
        """An archived project takes no new deploy requests. Going back to a version that was in production (a
        rollback) still works, so a running agent can be brought back to a known state."""
        if not agent.get("project_id"):
            return
        project = self.project(agent["project_id"]) or {}
        if project.get("status") != "archived":
            return
        if version and self.sql.one(f"SELECT 1 AS hit FROM {self.sql.table('deployments')} WHERE agent_id = :a AND version = :v "
                                    "AND environment = 'production' AND status = 'succeeded' LIMIT 1", {"a": agent["agent_id"], "v": version}):
            return
        raise ServiceError(409, "project_archived", f"보관한 프로젝트({agent['project_id']})에는 새 배포 요청을 할 수 없습니다. "
                           "운영에 나간 적 있는 버전으로 되돌리기는 됩니다", "aops deploy")

    def version_home(self, agent: dict[str, Any] | None, spec: dict[str, Any], caller: Caller) -> str:
        """Where a version (and later its UC skills) lives: the project schema for a team agent, else the registry."""
        scope = (agent or {}).get("scope") or spec.get("scope")
        project = (agent or {}).get("project_id") or (spec.get("project") if scope == "team" else None)
        if scope == "team" and project:
            return self.ensure_project(caller, project)["schema_full_name"]
        return self.config.registry

    # ── registry reads ──────────────────────────────────────────────────────

    def _active_row(self, name: str) -> dict[str, Any] | None:
        """The active row of one policy name. A registry without the name column has one policy: the default."""
        try:
            return self.sql.one(f"SELECT policy_version, body FROM {self.sql.table('policies')} WHERE status = 'active' "
                                "AND coalesce(name, 'default') = :n ORDER BY policy_version DESC LIMIT 1", {"n": name})
        except Exception as error:
            if "name" not in str(error).lower() or name not in ("default", SETTINGS):
                raise
            row = self.sql.one(f"SELECT policy_version, body FROM {self.sql.table('policies')} WHERE status = 'active' "
                               "ORDER BY policy_version DESC LIMIT 1")
            return None if name == SETTINGS else row

    def settings(self) -> dict[str, Any]:
        """The install's settings: the `_settings` row over what an older registry kept in its default policy."""
        cached = self.__dict__.get("_settings")
        if cached and time.time() - cached[0] < SETTINGS_TTL:
            return cached[1]
        legacy = loads((self._active_row("default") or {}).get("body")) or {}
        row = self._active_row(SETTINGS)
        body = {**DEFAULT_SETTINGS, **{k: v for k, v in legacy.items() if k in SETTINGS_KEYS}, **(loads((row or {}).get("body")) or {})}
        self.__dict__["_settings"] = (time.time(), body)
        return body

    def policy(self, name: str | None = None) -> tuple[int, dict[str, Any]]:
        """(version, rules) of a named policy; the organization's default when no name is given or it is not there.
        The rules carry the settings they read (security levels) so a check gets one dict."""
        name = name or "default"
        row = self._active_row(name)
        if not row and name != "default":
            return self.policy()
        view = {k: self.settings()[k] for k in ("security_levels",) if k in self.settings()}
        if not row:
            return 0, {**DEFAULT_POLICY, **view, "name": "default"}
        body = {k: v for k, v in (loads(row["body"]) or {}).items() if k not in SETTINGS_KEYS}
        return int(row["policy_version"]), {**DEFAULT_POLICY, **body, **view, "name": name}

    def policy_at(self, version: int | None) -> dict[str, Any]:
        """The policy a request or an evaluation was made under (its version), whatever its name."""
        if version is None:
            return self.policy()[1]
        if int(version) == 0:
            return {**DEFAULT_POLICY, "name": "default", "security_levels": self.settings().get("security_levels")}
        row = self.sql.one(f"SELECT * FROM {self.sql.table('policies')} WHERE policy_version = :v", {"v": int(version)})
        if not row:
            return self.policy()[1]
        body = {k: v for k, v in (loads(row["body"]) or {}).items() if k not in SETTINGS_KEYS}
        return {**DEFAULT_POLICY, **body, "security_levels": self.settings().get("security_levels"), "name": row.get("name") or "default"}

    def policy_name_for(self, agent: dict[str, Any] | None) -> str:
        """The policy the agent was made with (one its project allows); else its project's default; personal agents
        and projects without one follow the organization's."""
        project = (agent or {}).get("project_id")
        if not project or (agent or {}).get("scope") == "personal":
            return "default"
        return (agent or {}).get("policy") or (self.project(project) or {}).get("policy") or "default"

    def policy_for(self, agent: dict[str, Any] | str | None) -> tuple[int, dict[str, Any]]:
        if isinstance(agent, str):
            agent = self.agent(agent)
        return self.policy(self.policy_name_for(agent))

    def agent(self, agent_id: str) -> dict[str, Any] | None:
        return self.sql.one(f"SELECT * FROM {self.sql.table('agents')} WHERE agent_id = :id", {"id": agent_id})

    def versions(self, agent_id: str) -> list[dict[str, Any]]:
        return self.sql.run(f"SELECT * FROM {self.sql.table('agent_versions')} WHERE agent_id = :id ORDER BY registered_at",
                            {"id": agent_id})

    def version(self, agent_id: str, version: str) -> dict[str, Any] | None:
        return self.sql.one(f"SELECT * FROM {self.sql.table('agent_versions')} WHERE agent_id = :id AND version = :v",
                            {"id": agent_id, "v": version})

    def version_skills(self, agent_id: str, version: str) -> list[dict[str, Any]]:
        return self.sql.run(f"SELECT * FROM {self.sql.table('agent_version_skills')} WHERE agent_id = :id AND version = :v",
                            {"id": agent_id, "v": version})

    def production(self, agent_id: str) -> dict[str, Any] | None:
        return self.sql.one(f"SELECT * FROM {self.sql.table('agent_production')} WHERE agent_id = :id", {"id": agent_id})

    def list_agents(self, build_type: str | None = None) -> list[dict[str, Any]]:
        # the status view, with personal or team and the project from agents (the list shows a personal agent as such)
        where, params = ("WHERE s.build_type = :t", {"t": build_type}) if build_type else ("", {})
        return self.sql.run(f"SELECT s.*, a.scope, a.project_id FROM {self.sql.table('agent_status')} s "
                            f"JOIN {self.sql.table('agents')} a ON a.agent_id = s.agent_id {where} ORDER BY s.agent_id", params)

    def events(self, agent_id: str, limit: int = 50) -> list[dict[str, Any]]:
        rows = self.sql.run(f"SELECT * FROM {self.sql.table('agent_events')} WHERE agent_id = :id ORDER BY at DESC LIMIT {int(limit)}",
                            {"id": agent_id})
        for row in rows:
            row["detail"] = loads(row.get("detail")) or {}
        return rows

    def agent_status(self, agent_id: str) -> dict[str, Any]:
        row = self.sql.one(f"SELECT * FROM {self.sql.table('agent_status')} WHERE agent_id = :id", {"id": agent_id})
        if not row:
            raise ServiceError(404, "not_found", f"등록된 에이전트가 없습니다: {agent_id}", "aops list")
        return row

    def agent_target(self, agent_id: str) -> str | None:
        """Where the agent's production goes (with more than one workspace; a skill's is a UC skill, in none)."""
        if not self.workspaces().configured:
            return None
        agent = self.agent(agent_id) or {}
        spec = loads(agent.get("spec")) or {}
        if agent.get("build_type") == "skill":
            return None
        try:
            place = self.target_of(spec, agent.get("build_type") or "code")
            return place.name if place else None
        except ServiceError:
            return spaces.spec_target(spec)  # not a production workspace of the policy: shown as written (the checks say why)

    def agent_approvers(self, agent_id: str) -> list[str]:
        """The agent's named approvers from its SPEC (the last registered one, or the one it was made with)."""
        return validate.approvers_of(loads((self.agent(agent_id) or {}).get("spec")) or {})

    def version_rows(self, agent_id: str) -> list[dict[str, Any]]:
        """Versions, newest first, with their Git copy when there is one (for the registry screen)."""
        self._agent_or_404(agent_id)
        try:
            git = self.git_records(agent_id)
        except Exception:  # no agent_version_git table yet
            git = {}
        rows = list(reversed(self.versions(agent_id)))
        for row in rows:
            record = git.get(row["version"])
            row["git_commit"] = (record or {}).get("commit_sha")
            row["git_url"] = (record or {}).get("url")
            row["git_status"] = (record or {}).get("status")
            row["created_at"] = row["registered_at"]
        return rows

    def version_detail(self, agent_id: str, version: str) -> dict[str, Any]:
        row = next((r for r in self.version_rows(agent_id) if r["version"] == version), None)
        if not row:
            raise ServiceError(404, "not_found", f"{agent_id}에 {version} 버전이 없습니다")
        record = None
        try:
            record = self.git_records(agent_id).get(version)
        except Exception:
            pass
        return {**row, "spec": loads(row.get("spec")) or {}, "skills": self.version_skills(agent_id, version), "git": record}

    def evaluation_runs(self, agent_id: str, limit: int = 50) -> list[dict[str, Any]]:
        rows = self.sql.run(f"SELECT * FROM {self.sql.table('validation_runs')} WHERE agent_id = :a "
                            f"ORDER BY started_at DESC LIMIT {int(limit)}", {"a": agent_id})
        for row in rows:
            row["steps"] = loads(row.get("steps")) or []
            row["policy_version"] = int(row["policy_version"])
        return rows

    def deployment_rows(self, agent_id: str | None = None, deployment_id: str | None = None) -> list[dict[str, Any]]:
        where, params = ("deployment_id = :d", {"d": deployment_id}) if deployment_id else ("agent_id = :a", {"a": agent_id})
        rows = self.sql.run(f"SELECT * FROM {self.sql.table('deployments')} WHERE {where} ORDER BY started_at DESC LIMIT 50", params)
        for row in rows:
            row["detail"] = loads(row.get("detail")) or {}
        return rows

    def policies(self, name: str | None = None) -> list[dict[str, Any]]:
        """Policy versions, newest first: every name but the settings (or one name)."""
        rows = self.sql.run(f"SELECT * FROM {self.sql.table('policies')} ORDER BY policy_version DESC")
        out = []
        for row in rows:
            row["name"] = row.get("name") or "default"
            if row["name"] == SETTINGS or (name and row["name"] != name):
                continue
            row["policy_version"] = int(row["policy_version"])
            row["body"] = {**DEFAULT_POLICY, **{k: v for k, v in (loads(row.get("body")) or {}).items() if k not in SETTINGS_KEYS}}
            out.append(row)
        return out

    def policy_names(self) -> list[str]:
        """The policies there are: "default" first, then the named ones that are active."""
        names = {r["name"] for r in self.policies() if r["status"] == "active"}
        return ["default"] + sorted(names - {"default"})

    # ── review prompts (the Gate's content review) ──────────────────────────

    def review_prompt_rows(self) -> list[dict[str, Any]]:
        try:
            rows = self.sql.run(f"SELECT * FROM {self.sql.table('review_prompts')} ORDER BY kind, prompt_version DESC")
        except Exception as error:  # a registry from before 0.1.0.dev18 (aops admin setup --only tables not run yet)
            if "TABLE_OR_VIEW_NOT_FOUND" in str(error) and "review_prompts" in str(error):
                return []
            raise
        for row in rows:
            row["prompt_version"] = int(row["prompt_version"])
        return rows

    def active_prompts(self, rows: list[dict[str, Any]] | None = None) -> dict[str, dict[str, Any]]:
        """{kind: {version, body, ...}} for the four kinds; a kind without rows uses aops's default (version 0)."""
        rows = self.review_prompt_rows() if rows is None else rows
        active = {r["kind"]: r for r in rows if r["status"] == "active"}
        out = {}
        for kind in review.KINDS:
            row = active.get(kind)
            out[kind] = ({"kind": kind, "version": row["prompt_version"], "body": row["body"], "note": row.get("note"),
                          "created_by": row["created_by"], "created_at": row["created_at"]} if row else
                         {"kind": kind, "version": 0, "body": review.default_prompt(kind), "note": "aops 기본 프롬프트", "created_by": "aops",
                          "created_at": None})
            out[kind]["checklist"] = review.checklist(out[kind]["body"])
        return out

    def prompt_pieces(self, policy: dict[str, Any], policy_version: int | None, spec: dict[str, Any], kind: str) -> dict[str, dict[str, Any]]:
        """The pieces the review prompt is made of: the admin's common and kind prompts, and the policy's piece."""
        pieces = dict(self.active_prompts())
        pieces["policy"] = review.policy_piece(policy, int(policy_version or 0), spec, kind)
        return pieces

    def review_prompts(self) -> dict[str, Any]:
        rows = self.review_prompt_rows()
        return {"active": self.active_prompts(rows), "history": [{k: v for k, v in r.items() if k != "body"} for r in rows]}

    def set_review_prompt(self, caller: Caller, kind: str, body: str, note: str | None = None) -> dict[str, Any]:
        """A new version of one prompt. Workspace admins only; the next evaluations use it and record its version."""
        if not is_admin(caller):
            raise ServiceError(403, "not_admin", "평가 프롬프트는 워크스페이스 관리자(admins)만 바꿉니다", "console 정책 → 평가 프롬프트")
        body = (body or "").replace("\r\n", "\n").strip() + "\n"
        rows = self.review_prompt_rows()
        current = self.active_prompts(rows)
        problems = review.prompt_problems(kind, body, {k: v["body"] for k, v in current.items()})
        if problems:
            raise ServiceError(400, "bad_prompt", "; ".join(problems), "console 정책 → 평가 프롬프트")
        if current[kind]["body"] == body:
            return current[kind]
        version = max([r["prompt_version"] for r in rows if r["kind"] == kind] or [0]) + 1
        self.sql.atomic([
            (f"UPDATE {self.sql.table('review_prompts')} SET status = 'retired' WHERE kind = :k AND status = 'active'", {"k": kind}),
            (f"INSERT INTO {self.sql.table('review_prompts')} VALUES (:k, :v, 'active', :b, :n, :by, current_timestamp())",
             {"k": kind, "v": version, "b": body, "n": (note or "").strip() or None, "by": caller.email}),
        ])
        return self.active_prompts()[kind]

    def genie_check(self, caller: Caller, space_id: str) -> dict[str, Any]:
        """No-code self-check: the Gate's definition rules on a Genie space, right now (for reference only).

        The server reads the definition with its own identity, like the Gate does, so the space has to be
        shared with the aops service principal (edit) — the same thing a deploy request needs.
        """
        import json as json_

        from . import genie_rules

        if not re.fullmatch(r"[0-9a-f]{32}", space_id or ""):
            raise ServiceError(400, "bad_space_id", "Genie 스페이스 ID는 32자리 16진수입니다 (주소의 /genie/rooms/<ID>)", "aops validate")
        try:  # the space is in the workspace the request came from; the server reads it as its service principal there
            space = self.client(self.caller_workspace(caller)).genie.get_space(space_id, include_serialized_space=True)
        except ServiceError:
            raise
        except Exception as error:
            raise ServiceError(404, "space_not_readable", f"Genie 스페이스를 읽지 못했습니다 ({type(error).__name__}). "
                               "aops 서비스 주체에 편집 권한을 주거나 aops 에이전트 폴더 안에서 만드세요", "aops validate") from error
        if not space.serialized_space:
            raise ServiceError(409, "no_definition", "정의가 비어 있는 응답입니다. aops 서비스 주체에 편집(CAN EDIT) 권한이 필요합니다", "aops validate")
        definition = json_.loads(space.serialized_space)
        _, policy = self.policy()
        no_code = policy.get("no_code") or {}
        step = genie_rules.format_step(definition, lint_min=float(no_code.get("lint_min", 0.9)), rules=no_code.get("rules"))
        tables = (definition.get("data_sources") or {}).get("tables") or []
        return {"space_id": space_id, "title": space.title, "warehouse_id": space.warehouse_id,
                "definition_sha256": genie_rules.definition_hash(definition), "tables": [t.get("identifier") for t in tables],
                "status": step["status"], "score": step["score"], "detail": step["detail"], "rules": step["rules"],
                "checked_by": caller.email}

    def me(self, caller: Caller) -> dict[str, Any]:
        _, policy = self.policy()
        group = policy.get("approver_group")
        approver = not group or group in caller.groups or self._dev_approver(caller, policy)
        roles = ["developer"] + (["approver"] if approver else []) + (["admin"] if is_admin(caller) else [])
        ws = self.caller_workspace(caller)
        return {"user": caller.email, "groups": caller.groups, "roles": roles, "workspace": ws.summary()}

    def set_policy(self, caller: Caller, changes: dict[str, Any], name: str = "default") -> dict[str, Any]:
        """A new version of one policy (the organization's "default", or a named one: a new name makes it). Admins only.
        Keys that are not changed stay; settings are not policy and are not written here."""
        if not is_admin(caller):
            raise ServiceError(403, "not_admin", "정책은 관리자만 바꿉니다", "console 관리 → 정책")
        name = (name or "default").strip()
        if name != "default" and not POLICY_NAME.match(name):
            raise ServiceError(400, "bad_policy_name", "정책 이름은 영문 소문자로 시작하고 영문 소문자·숫자·하이픈 3~32자입니다", "console 관리 → 정책")
        changes = check_policy_changes(changes)
        version, current = self.policy(name)
        exists = current.get("name") == name and bool(version)
        base = {k: v for k, v in current.items() if k not in ("name", "security_levels")} if exists else dict(DEFAULT_POLICY)
        body = {**base, **changes}
        if exists and body == base:
            return self.policies(name)[0]
        top = max([r["policy_version"] for r in self.policies()] + [version, self._settings_version()])
        insert = (f"INSERT INTO {self.sql.table('policies')} (policy_version, status, body, created_by, created_at, name) "
                  "VALUES (:v, 'active', parse_json(:b), :by, current_timestamp(), :n)")
        statements: list[tuple[str, dict[str, Any]]] = []
        if name == "default" and not self._active_row(SETTINGS):
            # a registry from before keeps its settings in the default policy: they move to their own row first
            legacy = {k: v for k, v in (loads((self._active_row("default") or {}).get("body")) or {}).items() if k in SETTINGS_KEYS}
            if legacy:
                top += 1
                statements.append((insert, {"v": top, "b": legacy, "by": caller.email, "n": SETTINGS}))
        statements += [
            (f"UPDATE {self.sql.table('policies')} SET status = 'retired' WHERE status = 'active' AND coalesce(name, 'default') = :n", {"n": name}),
            (insert, {"v": top + 1, "b": body, "by": caller.email, "n": name}),
        ]
        self.sql.atomic(statements)
        self.__dict__.pop("_settings", None)
        rows = self.policies(name)
        return rows[0] if rows else {"name": name, "policy_version": top + 1, "status": "active", "body": body,
                                     "created_by": caller.email, "created_at": None}

    def _settings_version(self) -> int:
        row = self._active_row(SETTINGS)
        return int(row["policy_version"]) if row else 0

    def event(self, agent_id: str, version: str | None, kind: str, actor: str, detail: dict[str, Any] | None = None) -> None:
        self.sql.run(*self._event_statement(agent_id, version, kind, actor, detail))

    def _event_statement(self, agent_id: str, version: str | None, kind: str, actor: str,
                         detail: dict[str, Any] | None = None) -> tuple[str, dict[str, Any]]:
        return (f"INSERT INTO {self.sql.table('agent_events')} VALUES (:e, :a, :v, :k, :actor, current_timestamp(), parse_json(:d))",
                {"e": now_id(), "a": agent_id, "v": version, "k": kind, "actor": actor, "d": detail or {}})

    # ── register ────────────────────────────────────────────────────────────

    def register(self, caller: Caller, agent_id: str, data: bytes, version: str | None = None,
                 bump: str | None = None, source: dict[str, Any] | None = None, note: str | None = None,
                 base_version: str | None = None, confirm_owner: bool = False, dry_run: bool = False) -> dict[str, Any]:
        """A new version of a team agent.

        `base_version` is the latest version the registering person saw ("" for none): when someone else registered
        after it, the registration stops so they look again. `dry_run` gives the plan only (the number it would get,
        the files changed since the last version and a change of owner or approvers) and writes nothing. An owner or
        approver change in SPEC.md is taken only when the current owner (or an admin) confirms it (`confirm_owner`);
        from anyone else the version is registered with the registry's values and the change waits for the owner."""
        note = clean_note(note)
        if not AGENT_ID.match(agent_id):
            raise ServiceError(400, "bad_agent_id", "에이전트 이름은 영문 소문자·숫자·하이픈 63자 이하입니다 (첫 글자는 영문 소문자·숫자)", "aops register")
        try:
            files = package.read(data)
        except (ValueError, zipfile.BadZipFile) as error:
            raise ServiceError(400, "bad_zip", f"버전 zip을 읽을 수 없습니다: {error}", "aops register") from error
        if "aops.toml" not in files or "SPEC.md" not in files:
            raise ServiceError(400, "not_an_agent", "버전 zip에 aops.toml과 SPEC.md가 있어야 합니다", "aops register")
        spec = package.front_matter(files["SPEC.md"].decode("utf-8"))
        if spec.get("agent_id", agent_id) != agent_id:
            raise ServiceError(400, "agent_id_mismatch", f"SPEC.md의 agent_id({spec.get('agent_id')})가 {agent_id}와 다릅니다")
        build_type = spec.get("build_type", "skill").replace("-", "_")
        if build_type not in ("skill", "code", "no_code"):
            raise ServiceError(400, "bad_build_type", f"알 수 없는 종류입니다: {build_type}", "aops register")
        if build_type == "no_code" and not (source or {}).get("dev_space_id"):
            raise ServiceError(400, "no_code_from_genie", "노코드는 파일을 올려 등록하지 않습니다. aops가 개발용 Genie의 지금 정의를 떠서 등록합니다 "
                               "(파일 없이 등록을 요청하세요)", "aops register")
        if build_type == "code" and ("agent.toml" not in files or "app.yaml" not in files):
            raise ServiceError(400, "not_agent_bricks", "코드 기반은 Agent Bricks 프로젝트입니다 (agent.toml·app.yaml이 있어야 함)", "aops register")
        sha = package.files_sha256(list(files.items()))

        agent = self.agent(agent_id)
        # the ID is the agent's in the whole organization: a folder made on a PC finds out here that it is taken
        if agent and agent.get("lifecycle") == "archived":
            raise ServiceError(409, "agent_archived", f"{agent_id}는 보관한 에이전트의 ID입니다. 그 에이전트를 이어 쓰려면 보관을 푸세요. "
                               f"새 에이전트라면 {RENAME}", "aops register", data={"agent_id_taken": True})
        if agent and not self._is_collaborator(caller, agent):
            raise ServiceError(403, "not_collaborator", f"{agent_id}는 이미 다른 에이전트가 쓰는 ID입니다 (담당자 {agent.get('owner')}). "
                               f"그 에이전트의 새 버전이면 담당자에게 협업자로 넣어 달라고 하세요. 새 에이전트라면 {RENAME}",
                               "aops register", data={"agent_id_taken": True, "owner": agent.get("owner")})
        self._no_personal(agent, spec, "aops register")
        if agent and agent.get("build_type") and agent["build_type"] != build_type:
            raise ServiceError(409, "build_type_changed", f"{agent_id}는 {agent['build_type']} 에이전트입니다 (SPEC build_type: {build_type}). "
                               "종류를 바꾸려면 새 이름으로 등록하세요", "aops register")
        existing = self.versions(agent_id)
        latest = max(existing, key=lambda v: semver(v["version"])) if existing else None
        if base_version is not None and (latest["version"] if latest else "") != base_version.strip():
            raise ServiceError(409, "stale_base", f"등록 화면을 연 뒤 다른 사람이 {latest['version'] if latest else '버전'}을 등록했습니다. "
                               "바뀐 내용을 다시 보고 등록하세요", "aops register",
                               data={"latest_version": latest["version"] if latest else None})
        same = next((v for v in existing if v["source_sha256"] == sha), None)
        if same and not dry_run:
            raise ServiceError(409, "unchanged", f"이미 등록된 버전({same['version']})과 내용이 같습니다", "aops register",
                               data={"version": same["version"]})
        previous = self._version_files(latest) if latest else None
        if build_type == "no_code" and not version and not bump and previous is not None:
            # a no-code version: major when the data sources (tables, metric views) change, else minor
            bump = "major" if nocode.upgrade(nocode.definition_of(previous), nocode.definition_of(files)) == "major" else "minor"
        new_version = version or next_version([v["version"] for v in existing], bump)
        if any(v["version"] == new_version for v in existing):
            raise ServiceError(409, "version_exists", f"{new_version}은 이미 등록된 버전입니다", "aops register")
        changed = changed_files(previous, files)
        change = owner_change(agent, spec)
        may_confirm = bool(agent) and (self._is_owner(caller, agent) or is_admin(caller))
        if dry_run:
            return {"agent_id": agent_id, "build_type": build_type, "latest_version": latest["version"] if latest else None,
                    "new_agent": not agent, "agent_name": (agent or {}).get("name"), "owner": (agent or {}).get("owner"),
                    "version": new_version, "bump": bump or ("initial" if not existing else "minor"), "unchanged": same["version"] if same else None,
                    "changed_files": changed, "owner_change": change, "may_confirm_owner": may_confirm, "source_sha256": sha}
        if change and may_confirm and not confirm_owner:
            raise ServiceError(409, "owner_change_unconfirmed", "SPEC.md의 담당자나 지정 승인자가 레지스트리와 다릅니다. 바뀐 값을 확인하고 "
                               "다시 등록하세요 (화면의 확인, CLI는 --confirm-owner)", "aops register", data={"owner_change": change})
        pending = bool(change) and not (may_confirm and confirm_owner)
        if pending:  # the registry keeps the confirmed values until the owner takes the change
            spec_registry = {**spec, "owner": agent["owner"], "approvers": validate.approvers_of(loads(agent.get("spec")) or {})}
        else:
            spec_registry = spec

        # 1. the version zip, written once into the agent's own volume (the project schema for a team agent)
        home = self.version_home(agent, spec, caller)
        self.sql.run(f"CREATE VOLUME IF NOT EXISTS {home}.`{agent_id}` "
                     f"COMMENT 'aops 에이전트 {agent_id}의 버전 zip. 쓰기는 aops 서비스 주체만'")
        path = "/Volumes/{}/{}/{}/{}.zip".format(*home.split("."), agent_id, new_version)
        self.w.files.upload(path, io.BytesIO(data), overwrite=False)

        # 2. skills: hashes and the UC skill each will be. The deploy Job creates the UC skill on the first
        #    deploy, so names that never reach production (templates, renamed skills) never appear in UC.
        skills = skill_folders(files)
        hashes = {alias: package.files_sha256(list(content.items())) for alias, content in skills.items()}
        published = {alias: f"{home}.{uc_skill_id(agent_id, alias)}" for alias in skills}

        # 3. the registry, in one transaction: an agent row whose columns follow this SPEC, the version,
        #    its skills and the audit line. If it fails, the zip written above is taken back.
        fields = {"name": spec.get("name") or agent_id, "desc": spec.get("description"),
                  "group": spec.get("owner_group") or None, "crit": pick(spec.get("service_criticality"), CRITICALITY, "medium"),
                  "sens": pick(spec.get("data_sensitivity"), SENSITIVITY, "internal"),
                  "sec": spec.get("security_level") or "general", "spec": spec_registry}
        statements: list[tuple[str, dict[str, Any]]] = []
        if not agent:
            statements.append((
                f"INSERT INTO {self.sql.table('agents')} {AGENT_COLUMNS} VALUES (:id, :name, :desc, :type, :owner, :group, :crit, :sens, :sec, "
                "'registered', parse_json(:spec), :by, current_timestamp(), current_timestamp(), :project, :scope, from_json(:collab, 'array<string>'))",
                {**fields, "id": agent_id, "type": build_type, "owner": spec.get("owner") or caller.email, "by": caller.email,
                 **self.agent_placement(spec, caller)}))
        else:
            # The owner changes only when the SPEC names one; an empty owner keeps the current owner.
            statements.append((
                f"UPDATE {self.sql.table('agents')} SET name = :name, description = :desc, owner = coalesce(:owner, owner), "
                "owner_group = :group, service_criticality = :crit, data_sensitivity = :sens, security_level = :sec, "
                "spec = parse_json(:spec), updated_at = current_timestamp() WHERE agent_id = :id",
                {**fields, "id": agent_id, "owner": None if pending else spec.get("owner") or None}))
        harness = re.search(r'harness\s*=\s*"(\w+)"', files["aops.toml"].decode("utf-8"))
        statements.append((
            f"INSERT INTO {self.sql.table('agent_versions')} {VERSION_COLUMNS} VALUES (:id, :v, 'registered', :sha, :path, :size, :skills, "
            ":harness, NULL, parse_json(:spec), :by, current_timestamp())",
            {"id": agent_id, "v": new_version, "sha": sha, "path": path, "size": len(data), "skills": skills_sha256(hashes),
             "harness": harness.group(1) if harness else None, "spec": spec, "by": caller.email}))
        for alias, uc_name in published.items():
            statements.append((f"INSERT INTO {self.sql.table('agent_version_skills')} VALUES (:id, :v, :alias, :uc, :sha, :src, 'agent')",
                               {"id": agent_id, "v": new_version, "alias": alias, "uc": uc_name, "sha": hashes[alias],
                                "src": f"agent/skills/{alias}"}))
        statements.append(self._event_statement(agent_id, new_version, "register", caller.email,
                                                {"artifact_path": path, "skills": published, "first": not existing, "note": note,
                                                 "base_version": latest["version"] if latest else None, "changed_files": changed,
                                                 **(source or {})}))
        if change:
            statements.append(self._event_statement(agent_id, new_version, "owner_change", caller.email,
                                                    {**change, "status": "pending" if pending else "confirmed"}))
        try:
            self.sql.atomic(statements)
        except Exception:
            try:
                self.w.files.delete(path)  # the zip is written once; without its rows it would block this version
            except Exception:
                pass
            raise
        self.set_version_note(agent_id, new_version, note)
        result = {**self.version(agent_id, new_version), "skills": self.version_skills(agent_id, new_version),
                  "changed_files": changed, "owner_change": {**change, "status": "pending" if pending else "confirmed"} if change else None}
        # 4. Git mirror (when the policy has one): never fails the registration
        synced = self.sync_git(agent_id, caller.email, known={new_version: files})
        if synced is not None:
            records, error = synced
            result["git"] = records.get(new_version) or {"status": "failed", "error": error}
        return result

    def register_no_code(self, caller: Caller, agent_id: str, version: str | None = None, bump: str | None = None,
                         note: str | None = None, base_version: str | None = None, confirm_owner: bool = False,
                         dry_run: bool = False) -> dict[str, Any]:
        """A no-code version: SPEC.md and the dev Genie's definition now, as JSON in a zip like the other kinds."""
        agent = self._agent_or_404(agent_id)
        if agent.get("build_type") != "no_code":
            raise ServiceError(400, "not_no_code", f"{agent_id}는 노코드 에이전트가 아닙니다. 폴더나 zip으로 등록하세요", "aops register")
        snap = self.no_code_snapshot(agent)
        data = package.build_entries([(rel, content, 0o644) for rel, content in sorted(snap["files"].items())]).data
        return self.register(caller, agent_id, data, version, bump, note=note, base_version=base_version, confirm_owner=confirm_owner,
                             dry_run=dry_run, source={"dev_space_id": snap["genie"]["dev_space_id"], "snapshot_path": snap["path"],
                                     "diff": nocode.diff(snap["previous"], snap["definition"])})

    def _version_files(self, row: dict[str, Any]) -> dict[str, bytes] | None:
        """The files of a registered version (None when its zip cannot be read)."""
        try:
            return package.read(self.w.files.download(row["artifact_path"]).contents.read())
        except Exception:
            return None

    def owner_change_pending(self, agent_id: str) -> dict[str, Any] | None:
        """The owner or approver change from a registration that waits for the current owner, if any."""
        row = self.sql.one(f"SELECT version, actor, detail FROM {self.sql.table('agent_events')} WHERE agent_id = :a "
                           "AND event_type = 'owner_change' ORDER BY at DESC LIMIT 1", {"a": agent_id})
        detail = loads(row.get("detail")) if row else None
        if not detail or detail.get("status") != "pending":
            return None
        return {**detail, "version": row.get("version"), "proposed_by": row.get("actor")}

    def confirm_owner_change(self, caller: Caller, agent_id: str, accept: bool = True) -> dict[str, Any]:
        """The current owner (or an admin when the owner has left) takes or declines the waiting change."""
        agent = self._agent_or_404(agent_id)
        if not (self._is_owner(caller, agent) or is_admin(caller)):
            raise ServiceError(403, "not_owner", "지금 담당자나 관리자만 담당자·승인자 변경을 확인합니다", "aops owner-change")
        change = self.owner_change_pending(agent_id)
        if not change:
            raise ServiceError(409, "nothing_pending", "확인을 기다리는 담당자·승인자 변경이 없습니다", "aops owner-change")
        statements: list[tuple[str, dict[str, Any]]] = []
        if accept:
            spec = loads(agent.get("spec")) or {}
            if "owner" in change:
                spec["owner"] = change["owner"]["after"]
            if "approvers" in change:
                spec["approvers"] = change["approvers"]["after"]
            statements.append((f"UPDATE {self.sql.table('agents')} SET owner = :o, spec = parse_json(:spec), updated_at = current_timestamp() "
                               "WHERE agent_id = :a", {"a": agent_id, "o": spec.get("owner") or agent["owner"], "spec": spec}))
        statements.append(self._event_statement(agent_id, change.get("version"), "owner_change", caller.email,
                                                {k: change[k] for k in ("owner", "approvers") if k in change}
                                                | {"status": "confirmed" if accept else "declined"}))
        self.sql.atomic(statements)
        return {**(self.agent(agent_id) or {}), "owner_change": {**change, "status": "confirmed" if accept else "declined"}}

    def set_version_note(self, agent_id: str, version: str, note: str | None) -> None:
        """The registration note on the version row. Apart from the registration (whose record has it too): a registry
        whose agent_versions has no note column yet (admin setup --only tables not run) still registers."""
        if not note:
            return
        try:
            self.sql.run(f"UPDATE {self.sql.table('agent_versions')} SET note = :n WHERE agent_id = :a AND version = :v",
                         {"n": note, "a": agent_id, "v": version})
        except Exception:
            pass

    # ── Git mirror (optional) ───────────────────────────────────────────────

    def _github(self) -> GitHub | None:
        settings = GitSettings.from_policy(self.settings())
        return GitHub(settings, proxy_transport(self.w, settings.connection)) if settings else None

    def git_records(self, agent_id: str) -> dict[str, dict[str, Any]]:
        rows = self.sql.run(f"SELECT * FROM {self.sql.table('agent_version_git')} WHERE agent_id = :a", {"a": agent_id})
        return {row["version"]: row for row in rows}

    def sync_git(self, agent_id: str, actor: str, known: dict[str, dict[str, bytes]] | None = None,
                 hub: GitHub | None = None) -> tuple[dict[str, dict[str, Any]], str | None] | None:
        """Put every version that is not in Git yet there, oldest first: (records by version, error).

        None when the policy has no Git. Never raises: Git is a copy, so a failure is recorded
        (`failed`) and the next register or deploy tries again from that version. A version with
        secrets is not sent (`skipped`), because Git history is hard to clean.
        """
        try:
            hub = hub or self._github()
        except Exception as error:
            return {}, f"정책을 읽지 못함: {error}"[:300]
        if hub is None:
            return None
        records: dict[str, dict[str, Any]] = {}
        current = None
        try:
            records = self.git_records(agent_id)
            repo = None
            for row in self.versions(agent_id):
                current = row["version"]
                if records.get(current, {}).get("status") in ("synced", "skipped"):
                    continue
                files = (known or {}).get(current) or package.read(self.w.files.download(row["artifact_path"]).contents.read())
                leaks = find_secrets(files)
                if leaks:
                    records[current] = self._git_record(agent_id, current, f"{hub.settings.owner}/{hub.settings.repo(agent_id)}",
                                                        None, None, "skipped", "비밀값이 있어 올리지 않음: " + ", ".join(leaks), actor)
                    continue
                repo = repo or hub.ensure_repo(agent_id, (self.agent(agent_id) or {}).get("description"))
                commit = hub.publish(repo, current, files, commit_message(agent_id, row), row.get("registered_by") or actor)
                records[current] = self._git_record(agent_id, current, repo["full_name"], f"{repo['html_url']}/tree/v{current}",
                                                    commit, "synced", None, actor)
            return records, None
        except Exception as error:
            message = f"{type(error).__name__}: {error}"[:300]
            if current:
                try:
                    records[current] = self._git_record(agent_id, current, f"{hub.settings.owner}/{hub.settings.repo(agent_id)}",
                                                        None, None, "failed", message, actor)
                except Exception:
                    pass  # e.g. no agent_version_git table yet (admin setup --only tables)
            return records, (f"{current}: {message}" if current else message)

    def _git_record(self, agent_id: str, version: str, repo: str, url: str | None, commit: str | None, status: str,
                    error: str | None, actor: str) -> dict[str, Any]:
        row = {"agent_id": agent_id, "version": version, "repo": repo, "url": url, "commit_sha": commit,
               "tag": f"v{version}" if commit else None, "status": status, "error": error}
        self.sql.atomic([
            (f"MERGE INTO {self.sql.table('agent_version_git')} t USING (SELECT :a AS agent_id, :v AS version) s "
             "ON t.agent_id = s.agent_id AND t.version = s.version "
             "WHEN MATCHED THEN UPDATE SET repo = :repo, url = :url, commit_sha = :c, tag = :tag, status = :st, error = :err, "
             "updated_at = current_timestamp() "
             "WHEN NOT MATCHED THEN INSERT (agent_id, version, repo, url, commit_sha, tag, status, error, updated_at) "
             "VALUES (:a, :v, :repo, :url, :c, :tag, :st, :err, current_timestamp())",
             {"a": agent_id, "v": version, "repo": repo, "url": url, "c": commit, "tag": row["tag"], "st": status, "err": error}),
            self._event_statement(agent_id, version, "git", actor,
                                  {"action": "publish", "status": status, "repo": repo, "commit": commit, "error": error}),
        ])
        return row

    def git_production(self, agent_id: str, version: str, actor: str) -> dict[str, Any] | None:
        """After a deploy: the `production` branch follows the production version. Never raises."""
        try:
            hub = self._github()
        except Exception as error:
            return {"status": "failed", "error": f"정책을 읽지 못함: {error}"[:300]}
        if hub is None:
            return None
        records, error = self.sync_git(agent_id, actor, hub=hub) or ({}, None)  # a version that missed Git goes there first
        record = records.get(version)
        if not record or record["status"] != "synced":
            reason = (record or {}).get("error") or error or "버전 커밋이 없습니다"
            return {"status": (record or {}).get("status") or "failed", "error": f"production을 옮기지 않음: {reason}"}
        try:
            hub.move_production(record["repo"], record["commit_sha"])
            result = {"status": "synced", "url": record["url"].rsplit("/tree/", 1)[0] + "/tree/production",
                      "commit_sha": record["commit_sha"]}
        except Exception as failure:
            result = {"status": "failed", "error": f"{type(failure).__name__}: {failure}"[:300]}
        try:
            self.event(agent_id, version, "git", actor, {"action": "production", **result})
        except Exception:
            pass
        return result

    # ── UC skills ───────────────────────────────────────────────────────────

    def _skill_exists(self, uc_name: str) -> bool:
        try:
            self.w.ai_gateway.get_skill(f"skills/{uc_name}")
            return True
        except Exception as error:
            if "NOT_FOUND" in str(error) or "does not exist" in str(error).lower() or "not found" in str(error).lower():
                return False
            raise

    def _create_skill(self, uc_name: str) -> None:
        from databricks.sdk.service.catalog import Skill

        catalog, schema, skill_id = uc_name.split(".", 2)
        self.w.ai_gateway.create_skill(Skill(comment="aops가 관리하는 운영 스킬"), f"schemas/{catalog}.{schema}", skill_id)

    def _skill_path(self, uc_name: str) -> str:
        catalog, schema, skill_id = uc_name.split(".", 2)
        return f"/Skills/{catalog}/{schema}/{skill_id}"

    def _sync_skill(self, uc_name: str, content: dict[str, bytes]) -> None:
        """Make the UC skill hold exactly `content`: changed files, SKILL.md last, stale files removed, finalize."""
        base = self._skill_path(uc_name)
        remote = set(self._remote_files(base))
        for rel in sorted(content, key=lambda r: (r == "SKILL.md", r)):
            self.w.files.upload(f"{base}/{rel}", io.BytesIO(content[rel]), overwrite=True)
        for rel in remote - set(content):
            self.w.files.delete(f"{base}/{rel}")
        self.w.ai_gateway.finalize_skill(f"skills/{uc_name}")

    def _remote_files(self, base: str, prefix: str = "") -> list[str]:
        out = []
        entries = self.w.files.list_directory_contents(f"{base}/{prefix}".rstrip("/"))
        for entry in entries:
            rel = entry.path[len(base) + 1:]
            if entry.is_directory:
                out.extend(self._remote_files(base, rel))
            else:
                out.append(rel)
        return out

    # ── validate: self-check (any time, not recorded, not a deploy condition) ─

    def self_check(self, caller: Caller, agent_id: str, data: bytes | None = None, workspace_path: str | None = None,
                   version: str | None = None) -> dict[str, Any]:
        """The Gate's form checks on what is being made, right now: an upload, a workspace folder, a registered
        version, or (no-code) the dev Genie as it is. Nothing is recorded; a deploy request does not look at it."""
        agent = self.agent(agent_id)
        if agent and agent.get("build_type") == "no_code":
            if not self._is_collaborator(caller, agent):
                raise ServiceError(403, "not_collaborator", "담당자·협업자만 개발용 Genie를 점검할 수 있습니다", "aops validate")
            genie = self.genie_agent(agent_id) or {}
            files = nocode.bundle(agent_id, self._folder_spec(genie, agent), self._dev_definition(genie))
            steps = nocode.check_steps(files, self.policy_for(agent)[1], self.principal_exists)
            source = f"개발용 Genie {genie.get('dev_space_id')} (지금 정의와 폴더의 SPEC.md)"
        else:
            if data is not None:
                try:
                    files = package.read(data)
                except (ValueError, zipfile.BadZipFile) as error:
                    raise ServiceError(400, "bad_zip", f"zip을 읽을 수 없습니다: {error}", "aops validate") from error
                source = "올린 폴더·zip"
            elif workspace_path:
                found, _ = self.read_workspace_folder(caller, workspace_path, agent_id)
                files, source = dict(found), workspace_path.rstrip("/")
            else:
                if not agent:
                    raise ServiceError(404, "not_found", f"등록된 에이전트가 아닙니다: {agent_id}. 폴더·zip을 보내 점검하세요", "aops validate")
                if not self._is_collaborator(caller, agent):
                    raise ServiceError(403, "not_collaborator", "등록된 버전은 담당자·협업자만 점검할 수 있습니다", "aops validate")
                target = self._version_or_latest(agent_id, version)
                files = package.read(self.w.files.download(target["artifact_path"]).contents.read())
                source = f"등록 버전 {target['version']}"
            steps = check_agent(files, self.policy_for(agent)[1], self.principal_exists)
        spec = package.front_matter(files.get("SPEC.md", b"").decode("utf-8", "replace"))
        return {"agent_id": agent_id, "build_type": (agent or {}).get("build_type") or str(spec.get("build_type") or "skill").replace("-", "_"),
                "source": source, "status": "passed" if all(s["status"] != "failed" for s in steps) else "failed",
                "steps": steps, "files": sorted(files), "approval": self._approval_note(agent, spec)}

    def _approval_note(self, agent: dict[str, Any] | None, spec: dict[str, Any]) -> str | None:
        """Who a deploy request of what was checked would need (a team agent): the policy's rule with these SPEC
        values, and the named approvers the registry has (as the request takes them)."""
        if not agent or agent.get("scope") == "personal":
            return None
        try:
            policy = self.policy_for(agent)[1]
            registry = loads(agent.get("spec")) or {}
            plan = approval.plan(policy, {**spec, **{k: v for k, v in registry.items() if k in ("owner", "approvers")}},
                                 validate.approvers_of(registry))
        except Exception:  # a note only: never fail the check for it
            return None
        return "자동 승인 (평가에서 사람이 봐야 할 것이 나오면 승인자가 결정)" if plan["auto"] else plan["why"]

    # ── evaluate: the Gate (recorded; a deploy request needs a passed one) ───

    def start_evaluation(self, caller: Caller, agent_id: str, version: str | None = None,
                         workspace_path: str | None = None) -> dict[str, Any]:
        agent = self._agent_or_404(agent_id)
        if not self._is_collaborator(caller, agent):
            raise ServiceError(403, "not_collaborator", "담당자·협업자만 평가를 요청할 수 있습니다", "aops evaluate")
        if agent.get("build_type") == "no_code" and not version:  # the dev definition, snapshotted now
            snap = self.no_code_snapshot(agent)
            label = snap["same"]["version"] if snap["same"] else snap["proposed"]
            return self._start_run(caller, agent_id, label, snap["sha"])
        if agent.get("scope") == "personal":  # never registered: a snapshot of the folder now, kept with its result
            return self._start_run(caller, agent_id, "snapshot", self.folder_snapshot(caller, agent, workspace_path))
        target = self._version_or_latest(agent_id, version)
        return self._start_run(caller, agent_id, target["version"], target["source_sha256"])

    def folder_snapshot(self, caller: Caller, agent: dict[str, Any], workspace_path: str | None = None) -> str:
        """The agent folder now, as a zip written once to the registry volume (checks/<sha>.zip). Its hash."""
        path = workspace_path or (self.agent_workspace(agent["agent_id"]) or {}).get("workspace_path")
        if not path:
            raise ServiceError(409, "no_folder", "개인용 에이전트의 폴더를 모릅니다. 폴더 경로를 함께 보내세요", "aops evaluate")
        found, _ = self.read_workspace_folder(caller, path, agent["agent_id"])
        data = package.build_entries([(rel, content, 0o644) for rel, content in found]).data
        sha = package.files_sha256(list(package.read(data).items()))
        self.sql.run(f"CREATE VOLUME IF NOT EXISTS {self.config.registry}.`{agent['agent_id']}` "
                     f"COMMENT 'aops 에이전트 {agent['agent_id']}의 평가 스냅샷. 쓰기는 aops 서비스 주체만'")
        try:
            self.w.files.upload(nocode.snapshot_path(self.config.registry, agent["agent_id"], sha), io.BytesIO(data), overwrite=False)
        except Exception as error:
            if "exist" not in str(error).lower():
                raise  # the same snapshot was taken before: same name, same content
        return sha

    def _start_run(self, caller: Caller, agent_id: str, version: str, sha: str, *,
                   policy_version: int | None = None, gate_id: str | None = None) -> dict[str, Any]:
        """An evaluate Job run on the content with this hash (a registered version, or a snapshot), under the agent's policy."""
        if policy_version is None:
            policy_version, _ = self.policy_for(agent_id)
        run_id = now_id()
        job_id = self._job("evaluate")
        self.ensure_collect_job()  # recover even the first evaluation before production exists
        statements = [(
            f"INSERT INTO {self.sql.table('validation_runs')} VALUES (:r, :a, :v, :sha, :p, 'job', 'queued', NULL, "
            "parse_json(:meta), NULL, NULL, :by, current_timestamp(), NULL)",
            {"r": run_id, "a": agent_id, "v": version, "sha": sha, "p": policy_version, "by": caller.email,
             "meta": {"dispatch_job_id": job_id}})]
        if gate_id:
            statements.append((f"UPDATE {self.sql.table('release_gates')} SET validation_run_id = :r, "
                               "updated_at = current_timestamp() WHERE gate_id = :g AND decision = 'validating'",
                               {"g": gate_id, "r": run_id}))
        self.sql.atomic(statements)
        self._dispatch("evaluate", job_id, run_id, run_id)
        return self.evaluation(run_id)

    def _progress_path(self, run_id: str) -> str:
        return f"/Volumes/{self.config.catalog}/{self.config.schema}/aops_runs/{run_id}.json"

    def _progress(self, run_id: str) -> Progress:
        """The evaluate Job's live document in the registry volume aops_runs (made here by the aops service principal,
        which reads it back in the server). If the volume cannot be made, the evaluation runs without it."""
        try:
            self.sql.run(f"CREATE VOLUME IF NOT EXISTS {self.config.registry}.aops_runs "
                         "COMMENT 'aops 평가 진행 상황: 평가 Job이 쓰고 aops 서버가 읽는다 (실행마다 JSON 하나)'")
        except Exception:
            return Progress(run_id)
        path = self._progress_path(run_id)

        def sink(document: dict[str, Any]) -> None:
            self.w.files.upload(path, io.BytesIO(json.dumps(document, ensure_ascii=False).encode("utf-8")), overwrite=True)

        return Progress(run_id, sink)

    def evaluation_progress(self, run_id: str) -> dict[str, Any]:
        """What the evaluate Job is doing now. Before it writes anything: the Job run's own state (queued, starting)."""
        run = self.evaluation(run_id)
        finished = run.get("status") in ("passed", "failed", "stale", "error")
        try:
            document = json.loads(self.w.files.download(self._progress_path(run_id)).contents.read())
        except Exception:
            document = None
        if document and (not finished or document.get("status") == "done"):
            return {**document, "run_status": run.get("status")}
        job = None
        if run.get("job_run_id"):
            try:
                found = self.w.jobs.get_run(int(run["job_run_id"]))
                state, _ = run_status(found)
                job = {"state": state, "url": found.run_page_url}
            except Exception:
                job = None
        waiting = {"PENDING": "평가 Job을 준비하는 중 (서버리스 시작, 보통 30초~1분)", "QUEUED": "평가 Job이 차례를 기다리는 중",
                   "RUNNING": "평가 Job이 시작됐습니다 (aops를 설치하는 중)", "BLOCKED": "평가 Job이 차례를 기다리는 중"}
        message = ("평가가 끝났습니다" if finished else waiting.get((job or {}).get("state") or "", "평가 Job을 시작하는 중"))
        started = run.get("started_at")
        return {"run_id": run_id, "status": "done" if finished else "running", "run_status": run.get("status"),
                "stage": None if finished else "queued", "percent": 100 if finished else 0, "message": message,
                "since": started, "started_at": started, "updated_at": None, "steps": [], "review": None, "quality": None,
                "events": [], "job": job}

    def evaluation(self, run_id: str, results: bool = False) -> dict[str, Any]:
        row = self.sql.one(f"SELECT * FROM {self.sql.table('validation_runs')} WHERE validation_run_id = :r", {"r": run_id})
        if not row:
            raise ServiceError(404, "not_found", "평가 실행이 없습니다")
        row["steps"] = loads(row.get("steps")) or []
        row["checks"] = loads(row.get("checks")) or {}
        row["review"] = row["checks"].get("review")
        row["policy_version"] = int(row["policy_version"])
        if results:
            row["results"] = self.eval_results(run_id)
        return row

    def eval_results(self, run_id: str) -> list[dict[str, Any]]:
        rows = self.sql.run(f"SELECT * FROM {self.sql.table('eval_results')} WHERE validation_run_id = :r ORDER BY question_id", {"r": run_id})
        for row in rows:
            row["reasons"] = loads(row.get("reasons")) or []
        return rows

    def run_evaluation(self, run_id: str) -> dict[str, Any]:
        """Inside the evaluate Job, recorded with its results and the approver's report:

        1. the self-check rules again (a failed ERROR rule rejects the request under a mandatory policy)
        2. `review`: the content review (aops.dbx.review), advisory
        3. `evaluate`: the quality evaluation (eval set or Genie benchmarks), advisory
        4. `integrity` (no-code) and `record`: the content is what was requested
        """
        run = self.evaluation(run_id)
        self.sql.run(f"UPDATE {self.sql.table('validation_runs')} SET status = 'running' WHERE validation_run_id = :r", {"r": run_id})
        progress = self._progress(run_id)
        progress.begin("load", "버전 zip을 읽는 중")
        steps: list[dict[str, Any]] = []
        results: list[dict[str, Any]] = []
        checks: dict[str, Any] = {}
        report: dict[str, Any] = {"agent_id": run["agent_id"], "version": run["version"], "artifact_path": None,
                                  "sha256": None, "files": []}
        try:
            agent = self.agent(run["agent_id"]) or {}
            version = self.version(run["agent_id"], run["version"])
            snapshot = not version or version["source_sha256"] != run["source_sha256"]  # a no-code snapshot
            path = nocode.snapshot_path(self.config.registry, run["agent_id"], run["source_sha256"]) if snapshot else version["artifact_path"]
            report.update(artifact_path=path, sha256=run["source_sha256"])
            data = self.w.files.download(path).contents.read()
            files = package.read(data)
            report["files"] = sorted(files)
            spec = package.front_matter(files.get("SPEC.md", b"").decode("utf-8", "replace"))
            policy = self.policy_at(run.get("policy_version"))  # the policy the run was started under
            stale = benchmarked = False
            kind = agent.get("build_type") or validate.kind_of(files)
            progress.kind(kind)
            progress.end("load", "done", f"파일 {len(files)}개")
            progress.begin("format", "형식 검사 (셀프 체크 규칙)")
            steps = (nocode.check_steps(files, policy, self.principal_exists) if kind == "no_code"
                     else check_agent(files, policy, self.principal_exists))
            progress.end("format", "failed" if any(s["status"] == "failed" for s in steps) else "done",
                         f"규칙 {sum(len(s.get('rules') or []) for s in steps)}개")
            if any(s["status"] == "failed" for s in steps):
                steps.append({"name": "review", "status": "skipped", "detail": "형식 검사(ERROR)가 실패해 내용 검토를 하지 않았습니다"})
                steps.append({"name": "evaluate", "status": "skipped", "detail": "앞 검사가 실패해 평가를 돌리지 않았습니다"})
            else:
                # the content review: a model reads every file against the admin's prompts (the approver's report).
                # If it cannot run, the approver is told so; the request is not rejected for it (and not auto-approved).
                progress.begin("review", "내용 검토를 시작합니다 (모델이 도구로 모든 파일을 읽음)")
                try:
                    checks["review"] = review.review(self.w, files, kind, self.prompt_pieces(policy, run.get("policy_version"), spec, kind),
                                                     policy, run["agent_id"],
                                                     on_event=progress.review_event)
                    steps.append(review.step(checks["review"]))
                    progress.end("review", {"pass": "done", "warn": "warned"}.get(checks["review"]["verdict"], "failed"),
                                 f"판정 {checks['review']['verdict']}")
                except Exception as error:  # ReviewError, or anything else on the way (prompts, a tool): still the approver's call
                    error = error if isinstance(error, review.ReviewError) else f"{type(error).__name__}: {str(error)[:300]}"
                    checks["review_error"] = str(error)
                    steps.append({"name": "review", "status": "failed", "advisory": True,
                                  "detail": f"내용 검토를 하지 못했습니다: {error}. 승인자가 파일을 직접 확인하거나 다시 평가를 요청합니다"})
                    progress.end("review", "failed", "내용 검토를 하지 못함")
                if kind == "no_code":
                    # Benchmarks run on the dev space, so they speak for this content only while the dev definition is it
                    genie = self.genie_agent(run["agent_id"]) or {}
                    live = genie_rules.definition_hash(self._dev_definition(genie))
                    if live == genie_rules.definition_hash(nocode.definition_of(files)):
                        progress.begin("evaluate", "Genie 벤치마크를 시작합니다")
                        step, results = gate_eval.evaluate_genie(self.client(genie.get("dev_workspace")), genie["dev_space_id"], spec, policy,
                                                                 self._eval_baseline(run["agent_id"]),
                                                                 on_progress=progress.quality_event)
                        steps.append(step)
                        benchmarked = True
                    elif snapshot:
                        steps.append({"name": "evaluate", "status": "skipped", "detail": "요청한 뒤 개발용 정의가 바뀌어 벤치마크를 돌리지 않았습니다"})
                    else:
                        steps.append({"name": "evaluate", "status": "skipped",
                                      "detail": "개발용 Genie가 이 버전과 달라 벤치마크를 실행하지 못했습니다. 승인자의 확인이 필요합니다"})
                elif kind == "code":
                    steps.append(self.tool_access_step(files, spec))
                    steps.append(gate_eval.skipped_for_code())
                else:
                    progress.begin("evaluate", "평가셋 채점을 시작합니다")
                    step, results = gate_eval.evaluate_skill(self.w, files, spec, policy, on_progress=progress.quality_event)
                    steps.append(step)
            for s in steps:
                if s["name"] in ADVISORY:
                    s["advisory"] = True  # shown to the approver; it does not reject the request
            evaluated = next((s for s in steps if s["name"] == "evaluate"), None)
            if evaluated:
                progress.end("evaluate", {"passed": "done", "skipped": "skipped"}.get(evaluated["status"], "failed"), evaluated.get("detail"))
            if any(s["name"] == "review" and s["status"] == "skipped" for s in steps):
                progress.end("review", "skipped", "형식 검사 실패")
            if kind == "no_code" and (snapshot or benchmarked):  # after the benchmarks: the dev definition must not have moved
                progress.begin("integrity", "개발용 정의가 그대로인지 확인하는 중")
                integrity = self.integrity_step(run["agent_id"], files)
                progress.end("integrity", "done" if integrity["status"] == "passed" else "failed")
                steps.append(integrity)
                stale = integrity["status"] == "failed"
            progress.begin("record", "결과를 레지스트리에 기록하는 중")
            same = package.files_sha256(list(files.items())) == run["source_sha256"]
            what = "스냅샷이 요청 때" if snapshot else "버전 zip이 등록 때"
            steps.append({"name": "record", "status": "passed" if same else "failed",
                          "detail": f"{what} 해시와 같습니다" if same else f"{what} 해시와 다릅니다"})
            blocking = [s for s in steps if not s.get("advisory")]
            status = "stale" if stale else "passed" if all(s["status"] != "failed" for s in blocking) else "failed"
            reason = None if status == "passed" else "; ".join(s["detail"] for s in blocking if s["status"] == "failed")
        except gate_eval.EvaluationError as error:
            status, reason = "error", str(error)
        except Exception as error:
            status, reason = "error", f"{type(error).__name__}: {error}"
        statements = [(
            f"UPDATE {self.sql.table('validation_runs')} SET status = :s, steps = parse_json(:steps), checks = parse_json(:checks), "
            "failure_reason = :why, ended_at = current_timestamp() WHERE validation_run_id = :r",
            {"s": status, "steps": steps, "checks": checks, "why": reason, "r": run_id})]
        statements += [(f"INSERT INTO {self.sql.table('eval_results')} VALUES (:r, :a, :q, :text, :as, parse_json(:why), :exp, :gen, current_timestamp())",
                        {"r": run_id, "a": run["agent_id"], "q": r["question_id"], "text": r.get("question"), "as": r["assessment"],
                         "why": r.get("reasons") or [], "exp": r.get("expected"), "gen": (r.get("generated") or "")[:20000]})
                       for r in results]
        verdict = (checks.get("review") or {}).get("verdict")
        statements.append(self._event_statement(run["agent_id"], run["version"], "evaluate", run["started_by"],
                                                {"status": status, "validation_run_id": run_id, "questions": len(results), "review": verdict}))
        self.sql.atomic(statements)
        progress.end("record", "done")
        progress.finish(status, reason)
        return {**report, "status": status, "reason": reason, "steps": steps, "results": results, "review": checks.get("review")}

    run_validation = run_evaluation  # the Job of servers before 0.1.0.dev16 calls it by this name

    def tool_access_step(self, files: dict[str, bytes], spec: dict[str, Any]) -> dict[str, Any]:
        """`tools_access` (code): each declared tool the app runs as itself (`auth = "app"`) is there in the production
        workspace, so the production deploy can grant it to the app. A deploy that cannot grant one fails; this finds it first."""
        tools = [t for t in validate.declared_tools(files) if t["auth"] == "app" and t["kind"] in ("uc_function", "genie_agent")]
        if not tools:
            return {"name": "tools_access", "status": "passed", "detail": "앱 권한으로 쓰는 선언 도구가 없습니다"}
        try:
            wc = self.client(self.target_of(spec, "code"))
        except ServiceError as error:
            return {"name": "tools_access", "status": "failed", "detail": f"운영 워크스페이스를 정하지 못했습니다: {error.message}"}
        missing = []
        for tool in tools:
            try:
                if tool["kind"] == "uc_function":
                    wc.functions.get(tool["target"])
                else:
                    wc.genie.get_space(tool["target"])
            except Exception as error:
                missing.append(f"{tool['kind']}:{tool['target']} ({type(error).__name__})")
        return {"name": "tools_access", "status": "failed" if missing else "passed",
                "detail": ("운영 반영이 앱에 줄 수 없는 도구: " + ", ".join(missing)) if missing
                else f"선언 도구 {len(tools)}개를 aops 서비스 주체가 운영 워크스페이스에서 찾았습니다 (운영 반영 때 앱에 권한을 줌)"}

    def _eval_baseline(self, agent_id: str) -> dict[str, str] | None:
        """Use the last production-content run with actual results. Skipped benchmarks have no rows."""
        production = self.production(agent_id)
        if not production:
            return None
        target = self.version(agent_id, production["current_version"]) or {}
        rows = self.sql.run(
            f"SELECT r.question_id, r.assessment FROM {self.sql.table('eval_results')} r WHERE r.validation_run_id = ("
            f"SELECT v.validation_run_id FROM {self.sql.table('validation_runs')} v "
            "WHERE v.agent_id = :a AND v.source_sha256 = :sha AND v.status = 'passed' "
            f"AND EXISTS (SELECT 1 FROM {self.sql.table('eval_results')} e WHERE e.validation_run_id = v.validation_run_id) "
            "ORDER BY v.started_at DESC, v.validation_run_id DESC LIMIT 1)",
            {"a": agent_id, "sha": target.get("source_sha256")})
        return {row["question_id"]: row["assessment"] for row in rows}

    # ── deploy ──────────────────────────────────────────────────────────────

    def request_deploy(self, caller: Caller, agent_id: str, version: str | None = None, reason: str | None = None) -> dict[str, Any]:
        self._not_from_notebook(caller, "aops deploy")
        agent = self._agent_or_404(agent_id)
        self._not_archived(agent, "aops deploy")
        if not self._is_collaborator(caller, agent):
            raise ServiceError(403, "not_collaborator", "담당자·협업자만 배포를 요청할 수 있습니다", "aops deploy")
        self._no_personal(agent, {}, "aops deploy")
        self._project_open_for(caller, agent, version)
        if agent.get("build_type") == "no_code" and not version:
            return self.request_no_code_deploy(caller, agent, reason)  # the dev definition, snapshotted now
        target = self._version_or_latest(agent_id, version)
        open_gate = self._open_gate(agent_id)
        if open_gate and open_gate.get("action") != "archive" and open_gate["version"] == target["version"]:
            return self.advance(open_gate["gate_id"])  # the same request again: keep following it
        if open_gate:
            raise gate_open_error(open_gate)
        policy_version, policy = self.policy_for(agent)
        approvers = validate.approvers_of(loads(agent.get("spec")) or loads(target.get("spec")) or {})  # the registry's, confirmed by the owner
        self.check_someone_approves(caller, approvers, policy)
        place = self.target_of(loads(target.get("spec")) or {}, agent.get("build_type") or "skill")
        self.registry_ready()  # with workspaces the deploy writes where production is (a skill too: none)
        production = self.production(agent_id)
        upgrade = upgrade_type(production["current_version"] if production else None, target["version"])
        plan = approval.plan(policy, {**(loads(target.get("spec")) or {}), **{k: v for k, v in (loads(agent.get("spec")) or {}).items()
                                                                              if k in ("owner", "approvers")}}, approvers)
        gate_id = now_id()
        self.sql.run(
            f"INSERT INTO {self.sql.table('release_gates')} (gate_id, agent_id, version, requester, reason, requested_at, upgrade_type, policy_version, validation_policy_mode, validation_run_id, approval_mode, approval_channel, required_approvals, itsm_ticket_id, itsm_ticket_url, decision, decision_reason, deployment_id, updated_at, action) VALUES (:g, :a, :v, :by, :why, current_timestamp(), :up, :p, :vm, NULL, "
            ":am, :ch, :n, NULL, NULL, 'validating', NULL, NULL, current_timestamp(), 'deploy')",
            {"g": gate_id, "a": agent_id, "v": target["version"], "by": caller.email, "why": reason, "up": upgrade,
             "p": policy_version, "vm": policy["validation_mode"], "am": "auto" if plan["auto"] else policy["approval_mode"],
             "ch": policy["approval_channel"], "n": approval.seats(plan["slots"])},
        )
        self.event(agent_id, target["version"], "gate_requested", caller.email,
                   {"gate_id": gate_id, "upgrade_type": upgrade, "approvers": approvers, "plan": plan, "policy": policy.get("name"),
                    **self.target_detail(place)})

        passed = self._passed_evaluation(agent_id, target["version"], policy_version)
        if policy["validation_mode"] == "exempt" or passed:
            self._after_gate(gate_id, passed["validation_run_id"] if passed else None)
        else:
            try:
                self._start_run(caller, agent_id, target["version"], target["source_sha256"],
                                policy_version=policy_version, gate_id=gate_id)
            except Exception:
                self.sql.update(f"UPDATE {self.sql.table('release_gates')} SET decision = 'rejected', "
                                "decision_reason = '평가 준비 실패', updated_at = current_timestamp() "
                                "WHERE gate_id = :g AND decision = 'validating' AND validation_run_id IS NULL", {"g": gate_id})
                raise
            threading.Thread(target=self._follow, args=(gate_id,), daemon=True).start()
        return self.gate(gate_id)

    def _open_gate(self, agent_id: str) -> dict[str, Any] | None:
        """The agent's request that is still moving: validating, waiting for approval, or deploying."""
        return self.sql.one(
            f"SELECT g.gate_id, g.version, g.decision, g.requester, g.action, d.status AS deployment_status FROM {self.sql.table('release_gates')} g "
            f"LEFT JOIN {self.sql.table('deployments')} d "
            "ON d.deployment_id = g.deployment_id WHERE g.agent_id = :a AND (g.decision IN ('validating', 'pending_approval') "
            "OR (coalesce(g.action, 'deploy') = 'deploy' AND g.decision = 'approved' AND (d.status IS NULL OR d.status = 'running')))", {"a": agent_id})

    def _passed_evaluation(self, agent_id: str, version: str, policy_version: int) -> dict[str, Any] | None:
        """A passed evaluation of the same content under the same policy version and the same admin prompts."""
        target = self.version(agent_id, version)
        if not target:
            return None
        # by content, not only by number
        rows = self.sql.run(f"SELECT validation_run_id, steps, to_json(checks:review:prompts) AS prompts FROM {self.sql.table('validation_runs')} "
                            "WHERE agent_id = :a AND version = :v AND source_sha256 = :sha AND policy_version = :p AND status = 'passed' "
                            f"AND mode = 'job' {WITH_REVIEW} ORDER BY started_at DESC LIMIT 5",
                            {"a": agent_id, "v": version, "sha": target["source_sha256"], "p": policy_version})
        if not rows:
            return None
        now = {k: v["version"] for k, v in self.active_prompts().items()}
        for row in rows:
            if any(s.get("name") == "evaluate" and s.get("status") == "skipped" for s in loads(row.get("steps")) or []):
                if (self.agent(agent_id) or {}).get("build_type") == "no_code":
                    continue
            used = loads(row.get("prompts")) or {}
            if all(now.get(k) == v for k, v in used.items() if k != "policy"):
                return row
        return None

    def _follow(self, gate_id: str, timeout: int = 1800) -> None:
        """Background: move the gate on when its validation ends. advance() is also called on every read."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self.advance(gate_id)["decision"] != "validating":
                return
            time.sleep(5)

    def advance(self, gate_id: str) -> dict[str, Any]:
        """Move a validating gate on once its validation has finished. Safe to call from anywhere, any time."""
        gate = self.gate(gate_id)
        if gate["decision"] == "approved" and gate.get("deployment_status") == "running":
            return self._reconcile_code_deploy(gate)
        if gate["decision"] != "validating" or not gate.get("validation_run_id"):
            return gate
        run = self.evaluation(gate["validation_run_id"])
        if run["status"] not in ("passed", "failed", "stale", "error"):
            return gate
        if gate.get("policy_version") is not None and run.get("policy_version") != int(gate["policy_version"]):
            run = {**run, "status": "stale", "failure_reason": "요청과 평가의 정책 버전이 다릅니다. 다시 요청하세요"}
        if run["status"] == "passed":
            self._after_gate(gate_id, run["validation_run_id"])
        elif run["status"] == "failed" and gate["validation_policy_mode"] == "optional":
            # optional: the failed checks stay on record and an approver decides
            self._after_gate(gate_id, run["validation_run_id"],
                             failed=f"평가 실패 (평가 방식 optional, 승인자 판단): {run.get('failure_reason') or ''}")
        elif self.sql.update(f"UPDATE {self.sql.table('release_gates')} SET decision = 'rejected', decision_reason = :why, "
                             "updated_at = current_timestamp() WHERE gate_id = :g AND decision = 'validating'",
                             {"g": gate_id, "why": f"평가 {run['status']}: {run.get('failure_reason') or ''}"}):
            self.event(gate["agent_id"], gate["version"], "gate_rejected", "policy:gate", {"gate_id": gate_id, "validation": run["status"]})
        return self.gate(gate_id)

    def _after_gate(self, gate_id: str, run_id: str | None, failed: str | None = None) -> None:
        gate = self.gate(gate_id)
        flagged = None if failed else self._flagged(run_id)
        plan = self.gate_plan(gate)
        # a failed check or a review or quality finding: a person decides; otherwise the plan (rules, named approvers)
        if failed or flagged:
            approve, why = False, failed or flagged
        else:
            approve, why = plan["auto"], plan["why"]
        moved = self.sql.update(f"UPDATE {self.sql.table('release_gates')} SET decision = 'pending_approval', validation_run_id = :r, "
                                "decision_reason = :why, updated_at = current_timestamp() WHERE gate_id = :g AND decision = 'validating'",
                                {"g": gate_id, "r": run_id, "why": None if approve else why})
        if not moved or not approve:
            return
        self.sql.run(f"INSERT INTO {self.sql.table('approvals')} (approval_id, gate_id, approver, decision, comment, channel, decided_at, slot) VALUES (:id, :g, 'policy:auto', 'approve', :c, "
                     "'policy', current_timestamp(), NULL)", {"id": now_id(), "g": gate_id, "c": why})
        self._approved(gate, "policy:auto")

    def _flagged(self, run_id: str | None) -> str | None:
        """Why the report needs a person: a content review item that fails, or quality below the minimum."""
        if not run_id:
            return None
        run = self.evaluation(run_id)
        parts = []
        for s in run["steps"]:
            if not s.get("advisory"):
                continue
            if s["name"] == "review" and s["status"] == "failed":
                parts.append("내용 검토 부적합" if s.get("verdict") == "fail" else "내용 검토를 하지 못함")
            elif s["name"] == "review" and s.get("recommendation") in ("changes", "reject"):
                parts.append(f"검토 모델 권고 {s['recommendation']}")
            elif s["name"] == "evaluate" and s["status"] == "skipped":
                if (self.agent(run["agent_id"]) or {}).get("build_type") == "no_code":
                    parts.append("Genie 벤치마크 미실행")
            elif s["status"] == "failed":
                parts.append("품질 평가 기준 미달" if s["name"] == "evaluate" else s["name"])
        return "승인자 판단 필요: " + ", ".join(parts) + " (리포트 확인)" if parts else None

    def _auto_approval(self, gate: dict[str, Any]) -> tuple[bool, str | None]:
        """Whether the request needs no person, and why (from its approval plan)."""
        plan = self.gate_plan(gate)
        return plan["auto"], plan["why"] if plan["auto"] or plan["slots"] else None

    def gate_plan(self, gate: dict[str, Any]) -> dict[str, Any]:
        """Who must approve this request: the plan made when it was requested, or (a request from before plans)
        the policy's defaults then. A request whose plan needs nobody but that waits for a person (a finding) takes
        one approver of the policy's group (or anyone allowed)."""
        record = self.gate_record(gate["gate_id"]) if "plan" not in gate else {"plan": gate["plan"]}
        plan = record.get("plan")
        if not plan:
            policy = self.policy_at(gate.get("policy_version"))
            row = self.version(gate["agent_id"], gate["version"]) or self.agent(gate["agent_id"]) or {}
            plan = approval.plan({**policy, "approval_mode": gate.get("approval_mode") or policy.get("approval_mode"),
                                  "required_approvals": gate.get("required_approvals") or 1, "approval_rules": []},
                                 loads(row.get("spec")) or {}, gate.get("approvers") or [])
        if not plan["slots"] and gate.get("decision") == "pending_approval":
            group = (self.policy_at(gate.get("policy_version")).get("approver_group") or "").strip() or None
            plan = {**plan, "slots": [{"id": "open", "open": True, "group": group, "count": 1}]}
        return plan

    def filled_seats(self, gate_id: str) -> dict[str, int]:
        """Approvals so far, per slot (an approval from before slots fills the open one; one approval can fill
        several slots, kept as "rule1,named")."""
        try:
            rows = self.sql.run(f"SELECT s AS slot, count(DISTINCT lower(approver)) AS n FROM {self.sql.table('approvals')} "
                                "LATERAL VIEW explode(split(coalesce(slot, 'open'), ',')) t AS s "
                                "WHERE gate_id = :g AND decision = 'approve' AND approver <> 'policy:auto' GROUP BY 1", {"g": gate_id})
        except Exception as error:
            if "slot" not in str(error).lower():
                raise
            rows = self.sql.run(f"SELECT 'open' AS slot, count(DISTINCT approver) AS n FROM {self.sql.table('approvals')} "
                                "WHERE gate_id = :g AND decision = 'approve'", {"g": gate_id})
        return {r["slot"]: int(r["n"]) for r in rows}

    def gates(self, caller: Caller, decision: str | None = None, mine: bool = False, to_approve: bool = False,
              agent_id: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        """Deploy requests, newest first. `to_approve`: waiting for this caller (not their own, in the approver group)."""
        clauses, params = [], {}
        if decision:
            clauses.append("g.decision = :d")
            params["d"] = decision
        if agent_id:
            clauses.append("g.agent_id = :a")
            params["a"] = agent_id
        if mine:
            clauses.append("g.requester = :me")
            params["me"] = caller.email
        if to_approve:
            clauses.append("g.decision = 'pending_approval'")
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        cut = limit
        if to_approve:  # filtered by named approvers below, so read every waiting request first
            limit = 1000
        rows = self.sql.run(
            f"SELECT g.*, d.status AS deployment_status, (SELECT count(DISTINCT lower(a.approver)) FROM {self.sql.table('approvals')} a "
            f"WHERE a.gate_id = g.gate_id AND a.decision = 'approve') AS approvals, (SELECT max(v.checks:review:verdict::string) FROM "
            f"{self.sql.table('validation_runs')} v WHERE v.validation_run_id = g.validation_run_id) AS review_verdict "
            f"FROM {self.sql.table('release_gates')} g "
            f"LEFT JOIN {self.sql.table('deployments')} d ON d.deployment_id = g.deployment_id {where} "
            f"ORDER BY g.requested_at DESC LIMIT {int(limit)}", params)
        if rows:  # each request's named approvers (from its gate_requested record)
            named = self.sql.run(f"SELECT detail:gate_id::string AS gate_id, to_json(detail:approvers) AS approvers, to_json(detail:plan) AS plan, "
                                 f"detail:target_workspace::string AS target_workspace FROM {self.sql.table('agent_events')} "
                                 "WHERE event_type = 'gate_requested' AND detail:gate_id::string IN ("
                                 + ", ".join(f":g{i}" for i in range(len(rows))) + ")", {f"g{i}": r["gate_id"] for i, r in enumerate(rows)})
            by_gate = {r["gate_id"]: r for r in named}
            for row in rows:
                record = by_gate.get(row["gate_id"]) or {}
                row["approvers"] = loads(record.get("approvers")) or []
                row["target_workspace"] = record.get("target_workspace")
                row["plan"] = loads(record.get("plan"))
        if to_approve:
            rows = [r for r in rows if self.can_approve(caller, {**r, "decision": "pending_approval"})]
        return rows[:cut]

    def _check_approver(self, caller: Caller, gate: dict[str, Any], action: str) -> None:
        if gate["decision"] != "pending_approval":
            raise ServiceError(409, "not_pending", f"승인 대기 중인 요청이 아닙니다 ({gate['decision']})", f"aops {action}")
        policy = self.policy_at(gate.get("policy_version"))
        if self._dev_approver(caller, policy):
            return  # the development exception (policy dev_approvers): recorded as such on approval
        problem = self._separation(caller, gate, policy)
        if problem == "self":
            hint = "요청자 본인은 승인할 수 없습니다 (정책의 직무 분리)" if action == "approve" else "요청자 본인은 반려 대신 aops deploy --cancel로 취소합니다"
            raise ServiceError(403, "self_approval", hint, f"aops {action}")
        if problem == "team":
            raise ServiceError(403, "same_team", "이 정책은 담당자·담당 팀·협업자의 승인을 받지 않습니다 (직무 분리: 담당 팀 승인 금지)", f"aops {action}")
        if not self._is_approver(caller, gate, policy):
            plan = self.gate_plan(gate)
            raise ServiceError(403, "not_approver", f"이 요청의 승인자가 아닙니다. 필요한 승인: {plan['why']}", f"aops {action}")

    def _separation(self, caller: Caller, gate: dict[str, Any], policy: dict[str, Any]) -> str | None:
        agent = self.agent(gate["agent_id"]) or {}
        return approval.separation_problem(policy.get("separation"), caller.email, caller.groups, gate["requester"], agent,
                                           loads(agent.get("collaborators")) or [])

    def reject(self, caller: Caller, gate_id: str, reason: str) -> dict[str, Any]:
        gate = self.gate(gate_id)
        self._check_approver(caller, gate, "reject")
        self.sql.run(f"INSERT INTO {self.sql.table('approvals')} (approval_id, gate_id, approver, decision, comment, channel, decided_at, slot) VALUES (:id, :g, :by, 'reject', :c, 'console', current_timestamp(), NULL)",
                     {"id": now_id(), "g": gate_id, "by": caller.email, "c": reason})
        if self.sql.update(f"UPDATE {self.sql.table('release_gates')} SET decision = 'rejected', decision_reason = :why, "
                           "updated_at = current_timestamp() WHERE gate_id = :g AND decision = 'pending_approval'",
                           {"g": gate_id, "why": f"반려 ({caller.email}): {reason}"}):
            self.event(gate["agent_id"], gate["version"], "gate_rejected", caller.email, {"gate_id": gate_id, "reason": reason})
        return self.gate(gate_id)

    def cancel(self, caller: Caller, gate_id: str) -> dict[str, Any]:
        gate = self.gate(gate_id)
        if caller.email != gate["requester"] and not self._is_collaborator(caller, self._agent_or_404(gate["agent_id"])):
            raise ServiceError(403, "not_collaborator", "요청자나 담당자·협업자만 취소할 수 있습니다", "aops deploy --cancel")
        if gate["decision"] not in ("validating", "pending_approval"):
            raise ServiceError(409, "not_open", f"취소할 수 없는 상태입니다 ({gate['decision']}). 운영 반영 뒤에는 이전 버전을 deploy해 되돌립니다",
                               "aops deploy --cancel")
        if self.sql.update(f"UPDATE {self.sql.table('release_gates')} SET decision = 'canceled', decision_reason = :why, "
                           "updated_at = current_timestamp() WHERE gate_id = :g AND decision IN ('validating', 'pending_approval')",
                           {"g": gate_id, "why": f"취소 ({caller.email})"}):
            self.event(gate["agent_id"], gate["version"], "gate_canceled", caller.email, {"gate_id": gate_id, "was": gate["decision"]})
        return self.gate(gate_id)

    def approve(self, caller: Caller, gate_id: str, comment: str | None = None, seen_run: str | None = None) -> dict[str, Any]:
        """Approve after reading the report: with a report on the request, the approver names the run they read."""
        gate = self.gate(gate_id)
        self._check_approver(caller, gate, "approve")
        if gate.get("validation_run_id") and seen_run != gate["validation_run_id"]:
            raise ServiceError(409, "report_not_read", "이 요청의 평가 리포트를 확인한 뒤 승인하세요 (본 리포트의 validation_run_id를 함께 보냅니다)",
                               "aops approve")
        if self.sql.one(f"SELECT 1 AS x FROM {self.sql.table('approvals')} WHERE gate_id = :g AND lower(approver) = lower(:by) AND decision = 'approve'",
                        {"g": gate_id, "by": caller.email}):
            raise ServiceError(409, "already_approved", "이미 승인했습니다. 필요한 승인 수는 서로 다른 승인자로 채웁니다", "aops approve")
        exception = self.approval_exception(caller, gate)
        plan, filled = self.gate_plan(gate), self.filled_seats(gate_id)
        seats = approval.open_seats(plan["slots"], filled, caller.email, caller.groups, gate.get("approvers") or [])
        if not seats and exception:  # the development exception fills what is left
            seats = [next((s["id"] for s in plan["slots"] if filled.get(s["id"], 0) < s["count"]), "open")]
        seat = ",".join(seats) or None
        own = caller.email.lower() == gate["requester"].lower()
        note = ((f"[개발 예외 승인: 정책 dev_approvers{', 본인 요청' if own else ', 지정 승인자 아님'}] " if exception
                 else "[본인 승인: 정책이 허용] " if own else "") + (comment or ""))
        self.sql.run(f"INSERT INTO {self.sql.table('approvals')} (approval_id, gate_id, approver, decision, comment, channel, decided_at, slot) VALUES (:id, :g, :by, 'approve', :c, 'console', current_timestamp(), :slot)",
                     {"id": now_id(), "g": gate_id, "by": caller.email, "c": note or None, "slot": seat})
        # Other approvers may have committed between our read and insert. Each writer re-reads
        # the durable counts. The conditional gate update elects only one deployment.
        if approval.complete(plan["slots"], self.filled_seats(gate_id)):
            self._approved(gate, caller.email, "dev_approver" if exception else "self_approval" if own else None)
        return self.gate(gate_id)

    def _approved(self, gate: dict[str, Any], actor: str, exception: str | None = None) -> None:
        if gate.get("action") == "archive":
            return self._archive_approved(gate, actor, exception)
        for kind in ("collect", "integrity"):  # the scheduled Jobs, made the first time; never fail an approval
            try:
                self._job(kind)
            except Exception:
                pass
        deployment_id = now_id()
        is_code = (self.agent(gate["agent_id"]) or {}).get("build_type") == "code"
        job_id = None
        setup_error = None
        if not is_code:
            try:
                job_id = self._job("deploy")
            except Exception as error:
                setup_error = f"배포 Job 준비 실패 ({type(error).__name__})"
        detail = {"gate_id": gate["gate_id"], "approval_mode": gate["approval_mode"],
                  **({"exception": exception} if exception else {})}
        if not self._claim_deployment(gate, deployment_id, actor, detail, job_id):
            return
        if setup_error:
            self._job_failure("deploy", deployment_id, setup_error)
            return
        if is_code:
            CODE_DEPLOYS.add(gate["gate_id"])
            # `agentbricks deploy` drives the databricks CLI, which only works here (inside the app), not in a Job
            threading.Thread(target=self._code_deploy_thread, args=(gate["gate_id"],), daemon=True).start()
            return
        self._dispatch("deploy", job_id, gate["gate_id"], deployment_id)

    # ── archive ─────────────────────────────────────────────────────────────

    def request_archive(self, caller: Caller, agent_id: str, reason: str | None = None) -> dict[str, Any]:
        """Archive an agent: nothing is deleted. With nothing in production it is archived now; otherwise it is a
        request under the same approval rules as a deploy, and on approval production is taken down (the app
        stopped, the consumers' access to the UC skills or the production Genie taken back)."""
        self._not_from_notebook(caller, "aops archive")
        agent = self._agent_or_404(agent_id)
        if not self._is_collaborator(caller, agent):
            raise ServiceError(403, "not_collaborator", "담당자·협업자만 보관을 요청할 수 있습니다", "aops archive")
        self._not_archived(agent, "aops archive")
        open_gate = self._open_gate(agent_id)
        if open_gate:
            raise gate_open_error(open_gate)
        production = self.production(agent_id)
        if not production:
            self._mark_archived(agent, caller.email, {"reason": reason, "production": None})
            return {"agent_id": agent_id, "status": "archived", "gate": None}
        policy_version, policy = self.policy_for(agent)
        spec = loads(agent.get("spec")) or {}
        approvers = validate.approvers_of(spec)
        plan = approval.plan(policy, spec, approvers)
        gate_id = now_id()
        self.sql.atomic([
            (f"INSERT INTO {self.sql.table('release_gates')} (gate_id, agent_id, version, requester, reason, requested_at, upgrade_type, policy_version, validation_policy_mode, validation_run_id, approval_mode, approval_channel, required_approvals, itsm_ticket_id, itsm_ticket_url, decision, decision_reason, deployment_id, updated_at, action) VALUES (:g, :a, :v, :by, :why, current_timestamp(), NULL, :p, "
             "'exempt', NULL, :am, :ch, :n, NULL, NULL, 'validating', NULL, NULL, current_timestamp(), 'archive')",
             {"g": gate_id, "a": agent_id, "v": production["current_version"], "by": caller.email, "why": reason, "p": policy_version,
              "am": "auto" if plan["auto"] else policy["approval_mode"], "ch": policy["approval_channel"], "n": approval.seats(plan["slots"])}),
            self._event_statement(agent_id, production["current_version"], "gate_requested", caller.email,
                                  {"gate_id": gate_id, "action": "archive", "approvers": approvers, "plan": plan, "policy": policy.get("name")}),
        ])
        self._after_gate(gate_id, None)  # nothing to evaluate: the plan decides
        return {"agent_id": agent_id, "status": "requested", "gate": self.gate(gate_id)}

    def _archive_approved(self, gate: dict[str, Any], actor: str, exception: str | None = None) -> None:
        agent = self._agent_or_404(gate["agent_id"])
        try:
            down = self.take_down(agent)
        except Exception as error:
            self._set_gate(gate["gate_id"], decision_reason=f"운영을 내리지 못했습니다: {type(error).__name__}: {str(error)[:300]}")
            raise ServiceError(502, "take_down_failed", f"운영을 내리지 못했습니다 ({type(error).__name__}). 다시 승인하면 다시 시도합니다",
                               "aops archive") from error
        if not self.sql.update(f"UPDATE {self.sql.table('release_gates')} SET decision = 'approved', updated_at = current_timestamp() "
                               "WHERE gate_id = :g AND decision = 'pending_approval'", {"g": gate["gate_id"]}):
            return
        self.event(gate["agent_id"], gate["version"], "gate_approved", actor,
                   {"gate_id": gate["gate_id"], "action": "archive", **({"exception": exception} if exception else {})})
        self._mark_archived(agent, actor, {"gate_id": gate["gate_id"], "reason": gate.get("reason"), "down": down})

    def _mark_archived(self, agent: dict[str, Any], actor: str, detail: dict[str, Any]) -> None:
        self.sql.atomic([
            (f"UPDATE {self.sql.table('agents')} SET lifecycle = 'archived', updated_at = current_timestamp() WHERE agent_id = :a",
             {"a": agent["agent_id"]}),
            self._event_statement(agent["agent_id"], None, "archive", actor, detail),
        ])

    def take_down(self, agent: dict[str, Any]) -> list[dict[str, Any]]:
        """Production off without deleting anything: the production app stopped; the UC skills' and the production
        Genie's direct consumer grants removed. Inherited access and ABAC grants are managed separately."""
        production = self.production(agent["agent_id"])
        if not production:
            return []
        wc = self.client(production.get("workspace"))
        kind = agent.get("build_type") or "skill"
        if kind == "code":
            wc.apps.stop(production["target"])
            return [{"app": production["target"], "action": "stopped"}]
        if kind == "no_code":
            from databricks.sdk.service.iam import AccessControlRequest, PermissionLevel

            space = production["target"]
            current = wc.permissions.get("genie", space).access_control_list or []
            keep, taken = [], []
            for a in current:
                level = next((p.permission_level.value for p in (a.all_permissions or []) if not p.inherited), None)
                who = {k: getattr(a, k) for k in ("group_name", "user_name", "service_principal_name") if getattr(a, k)}
                if not level or not who:
                    continue
                if level == "CAN_RUN":
                    taken.append(next(iter(who.values())))
                else:
                    keep.append(AccessControlRequest(**who, permission_level=PermissionLevel(level)))
            wc.permissions.set("genie", space, access_control_list=keep)
            return [{"space_id": space, "action": "can_run_taken", "from": taken}]
        from databricks.sdk.service.catalog import PermissionsChange, Privilege

        out = []
        for row in self.version_skills(agent["agent_id"], production["current_version"]):
            if not row.get("uc_name"):
                continue
            try:
                grants = grant_assignments(self.w.grants.get, "skill", row["uc_name"])
            except Exception as error:
                if "not found" in str(error).lower() or "NOT_FOUND" in str(error):
                    continue  # registry only: there is no UC skill to close
                raise
            readers = [g.principal for g in grants if any(str(getattr(p, "value", p)) == "READ_VOLUME" for p in (g.privileges or []))]
            if readers:
                self.w.grants.update("skill", row["uc_name"], changes=[
                    PermissionsChange(principal=r, remove=[Privilege.READ_VOLUME]) for r in readers])
            out.append({"skill": row["uc_name"], "action": "read_taken", "from": readers})
        return out

    def unarchive(self, caller: Caller, agent_id: str) -> dict[str, Any]:
        """The same agent again (its history and traces stay one). Production stays down until a deploy request."""
        agent = self._agent_or_404(agent_id)
        if not self._is_collaborator(caller, agent):
            raise ServiceError(403, "not_collaborator", "담당자·협업자만 보관을 풀 수 있습니다", "aops unarchive")
        if agent.get("lifecycle") != "archived":
            raise ServiceError(409, "not_archived", "보관한 에이전트가 아닙니다", "aops unarchive")
        self.sql.atomic([
            (f"UPDATE {self.sql.table('agents')} SET lifecycle = 'registered', updated_at = current_timestamp() WHERE agent_id = :a",
             {"a": agent_id}),
            self._event_statement(agent_id, None, "unarchive", caller.email, {}),
        ])
        return {"agent_id": agent_id, "status": "registered"}

    def _code_deploy_thread(self, gate_id: str) -> None:
        try:
            self.run_code_deploy(gate_id)
        finally:
            CODE_DEPLOYS.discard(gate_id)

    def _reconcile_code_deploy(self, gate: dict[str, Any]) -> dict[str, Any]:
        """A code deploy runs in this server's process; after a restart a 'running' one is not running anymore."""
        if gate["gate_id"] in CODE_DEPLOYS or (self.agent(gate["agent_id"]) or {}).get("build_type") != "code":
            return gate
        moved = self.sql.update(
            f"UPDATE {self.sql.table('deployments')} SET status = 'failed', detail = parse_json(:d), ended_at = current_timestamp() "
            "WHERE deployment_id = :id AND status = 'running' AND job_run_id IS NULL "
            "AND started_at < current_timestamp() - INTERVAL 2 MINUTES",
            {"d": {"error": "aops 서버가 다시 시작되어 배포가 끊겼습니다. 레지스트리의 운영 버전은 그대로지만 운영 앱은 "
                            "새 버전으로 바뀌었을 수 있습니다. 앱을 확인하고 aops deploy로 다시 요청하세요"},
             "id": gate["deployment_id"]})
        return self.gate(gate["gate_id"]) if moved else gate

    def run_code_deploy(self, gate_id: str) -> dict[str, Any]:
        """In this server, as its service principal: the approved Agent Bricks version to its production app."""
        import tempfile
        from pathlib import Path

        gate = self.gate(gate_id)
        deployment_id = gate["deployment_id"]
        log = ""
        try:
            if gate["decision"] != "approved":
                raise RuntimeError(f"승인되지 않은 요청입니다 ({gate['decision']})")
            agent_id, version = gate["agent_id"], gate["version"]
            target = self.version(agent_id, version)
            files = package.read(self.w.files.download(target["artifact_path"]).contents.read())
            if package.files_sha256(list(files.items())) != target["source_sha256"]:
                raise RuntimeError("버전 zip이 등록 때 해시와 다릅니다")
            place = self.workspace(gate.get("target_workspace"))
            wc = self.client(place)
            home = f"/Users/{wc.current_user.me().user_name}/aops/agents/{agent_id}"
            wc.workspace.mkdirs(f"/Workspace{home}")  # MLflow and the source sync need the parent folder
            source = Path(tempfile.mkdtemp(prefix=f"aops-{agent_id}-")) / "src"
            agent = self.agent(agent_id) or {"agent_id": agent_id, "build_type": "code"}
            experiment = self.production_experiment(agent, place, wc)
            changed = code.prepare(files, source, experiment, env=trace_keys(agent, "prod", version, self.stored(place)))
            profile, env = self.cli_env(place)
            rc, log = code.deploy(source, code.app_base(agent_id), f"/Workspace{home}/app", profile, env=env)
            if rc != 0:  # agentbricks may have changed the app before it failed
                raise RuntimeError(f"agentbricks deploy 실패 (exit {rc}). 운영 앱이 일부 바뀌었을 수 있어 확인이 필요합니다")
            name = code.app_name(agent_id)
            url = wc.apps.get(name).url
            production = self.production(agent_id)
            previous = production["current_version"] if production else None
            kind = "rollback" if gate["upgrade_type"] == "rollback" else "deploy"
            self.sql.atomic([
                (f"UPDATE {self.sql.table('agent_versions')} SET status = 'retired' WHERE agent_id = :a AND status = 'production'", {"a": agent_id}),
                (f"UPDATE {self.sql.table('agent_versions')} SET status = 'production' WHERE agent_id = :a AND version = :v",
                 {"a": agent_id, "v": version}),
                self._production_statement(agent_id, version, name, gate["requester"], place),
                (f"UPDATE {self.sql.table('agents')} SET lifecycle = 'production', updated_at = current_timestamp() WHERE agent_id = :a",
                 {"a": agent_id}),
                (f"UPDATE {self.sql.table('deployments')} SET status = 'succeeded', target = :t, app_url = :u, detail = parse_json(:d), "
                 "ended_at = current_timestamp() WHERE deployment_id = :id",
                 {"t": name, "u": url, "d": {"changed_files": changed, "log": log[-4000:], **self.target_detail(place)}, "id": deployment_id}),
                self._event_statement(agent_id, version, kind, gate["requester"],
                                      {"gate_id": gate_id, "previous": previous, "app": name, "app_url": url, **self.target_detail(place)}),
            ])
            try:
                self.set_trace_source(agent_id, "prod", self.stored(place), experiment, version)
                self.ensure_collect_job()
            except Exception:
                pass  # traces never fail a deploy
            report = {"status": "succeeded", "agent_id": agent_id, "version": version, "previous": previous, "app": name, "app_url": url}
        except Exception as error:
            self.sql.run(f"UPDATE {self.sql.table('deployments')} SET status = 'failed', detail = parse_json(:d), ended_at = current_timestamp() "
                         "WHERE deployment_id = :id", {"d": {"error": f"{type(error).__name__}: {error}", "log": log[-4000:]}, "id": deployment_id})
            return {"status": "failed", "error": str(error)}
        report["git"] = self.git_production(agent_id, version, gate["requester"])
        return report

    def run_deploy(self, gate_id: str) -> str:
        """Inside the deploy Job: check the approval again and roll the version out."""
        gate = self.gate(gate_id)
        deployment_id = gate["deployment_id"]
        if (self.agent(gate["agent_id"]) or {}).get("build_type") == "no_code":
            return self.run_no_code_deploy(gate)
        try:
            if gate["decision"] != "approved":
                raise RuntimeError(f"승인되지 않은 요청입니다 ({gate['decision']})")
            agent_id, version = gate["agent_id"], gate["version"]
            target = self.version(agent_id, version)
            files = package.read(self.w.files.download(target["artifact_path"]).contents.read())
            if package.files_sha256(list(files.items())) != target["source_sha256"]:
                raise RuntimeError("버전 zip이 등록 때 해시와 다릅니다")
            production = self.production(agent_id)
            live ={s["skill_alias"]: s["skill_sha256"] for s in self.version_skills(agent_id, production["current_version"])} if production else {}
            names, skills = [], []
            mode = self.settings().get("skill_target") or "auto"  # auto: UC skills when they can be used · registry
            registry_only = "설정: 레지스트리만" if mode == "registry" else None
            for alias, content in skill_folders(files).items():
                row = next((s for s in self.version_skills(agent_id, version) if s["skill_alias"] == alias), None)
                if not row or not row["uc_name"]:
                    continue
                if registry_only:
                    skills.append({"uc_name": None, "alias": alias, "action": "registry_only", "files": sorted(content)})
                    continue
                try:
                    if not self._skill_exists(row["uc_name"]):
                        self._create_skill(row["uc_name"])
                        self._sync_skill(row["uc_name"], content)
                        action = "created"
                    elif live.get(alias) != row["skill_sha256"] or not production:
                        self._sync_skill(row["uc_name"], content)
                        action = "updated"
                    else:
                        action = "unchanged"  # the content is already this version
                except Exception as error:
                    if not skills_unavailable(error):
                        raise
                    registry_only = f"UC 스킬을 쓸 수 없음 ({type(error).__name__}: {str(error)[:160]})"
                    skills.append({"uc_name": None, "alias": alias, "action": "registry_only", "files": sorted(content)})
                    continue
                names.append(row["uc_name"])
                skills.append({"uc_name": row["uc_name"], "action": action, "files": sorted(content)})
            # skills of the old production version that this version no longer has: kept, only reported
            kept = set(skill_folders(files))
            removed = [s["uc_name"] for s in (self.version_skills(agent_id, production["current_version"]) if production else [])
                       if s["skill_alias"] not in kept and s["uc_name"]]
            previous = production["current_version"] if production else None
            kind = "rollback" if gate["upgrade_type"] == "rollback" else "deploy"
            # Which version is in production lives in three places (versions, the pointer, the agent): they
            # change together with the deployment result and the audit line, or not at all.
            self.sql.atomic([
                (f"UPDATE {self.sql.table('agent_versions')} SET status = 'retired' WHERE agent_id = :a AND status = 'production'",
                 {"a": agent_id}),
                (f"UPDATE {self.sql.table('agent_versions')} SET status = 'production' WHERE agent_id = :a AND version = :v",
                 {"a": agent_id, "v": version}),
                self._production_statement(agent_id, version, ", ".join(names), gate["requester"]),
                (f"UPDATE {self.sql.table('agents')} SET lifecycle = 'production', updated_at = current_timestamp() WHERE agent_id = :a",
                 {"a": agent_id}),
                (f"UPDATE {self.sql.table('deployments')} SET status = 'succeeded', target = :t, ended_at = current_timestamp() "
                 "WHERE deployment_id = :d", {"t": ", ".join(names), "d": deployment_id}),
                self._event_statement(agent_id, version, kind, gate["requester"],
                                      {"gate_id": gate_id, "previous": previous, "skills": names, "not_in_version": removed,
                                       **({"registry_only": registry_only} if registry_only else {})}),
            ])
            report = {"status": "succeeded", "agent_id": agent_id, "version": version, "previous": previous,
                      "approval_mode": gate.get("approval_mode"), "requester": gate["requester"], "skills": skills,
                      "not_in_version": removed, "artifact_path": target["artifact_path"],
                      **({"notice": f"UC 스킬 없이 배포했습니다 ({registry_only}). 소비자는 aops load로 운영 버전을 받습니다"}
                         if registry_only else {})}
        except Exception as error:
            self.sql.run(f"UPDATE {self.sql.table('deployments')} SET status = 'failed', detail = parse_json(:d), ended_at = current_timestamp() "
                         "WHERE deployment_id = :id", {"d": {"error": f"{type(error).__name__}: {error}"}, "id": deployment_id})
            raise
        report["git"] = self.git_production(agent_id, version, gate["requester"])  # outside: Git never fails a deploy
        return report

    def gate(self, gate_id: str) -> dict[str, Any]:
        row = self.sql.one(f"SELECT * FROM {self.sql.table('release_gates')} WHERE gate_id = :g", {"g": gate_id})
        if not row:
            raise ServiceError(404, "not_found", "배포 요청이 없습니다")
        deployment = self.sql.one(f"SELECT status FROM {self.sql.table('deployments')} WHERE deployment_id = :d",
                                  {"d": row["deployment_id"]}) if row.get("deployment_id") else None
        row["deployment_status"] = deployment["status"] if deployment else None
        approvals = self.sql.one(f"SELECT count(DISTINCT lower(approver)) AS n, max_by(approver, decided_at) AS last FROM {self.sql.table('approvals')} "
                                 "WHERE gate_id = :g AND decision = 'approve'", {"g": gate_id})
        row["approvals"] = int(approvals["n"]) if approvals else 0
        row["approved_by"] = approvals.get("last") if approvals else None
        record = self.gate_record(gate_id)
        row["approvers"] = list(record.get("approvers") or [])
        row["target_workspace"] = record.get("target_workspace")
        row["plan"] = record.get("plan")
        return row

    def approval_history(self, gate_id: str) -> list[dict[str, Any]]:
        return self.sql.run(f"SELECT approval_id, gate_id, approver, decision, comment, channel, decided_at "
                            f"FROM {self.sql.table('approvals')} WHERE gate_id = :g ORDER BY decided_at, approval_id",
                            {"g": gate_id})

    def gate_record(self, gate_id: str) -> dict[str, Any]:
        """What the request was made with (its gate_requested record): named approvers, the production workspace."""
        row = self.sql.one(f"SELECT detail FROM {self.sql.table('agent_events')} WHERE event_type = 'gate_requested' "
                           "AND detail:gate_id::string = :g LIMIT 1", {"g": gate_id})
        return (loads(row.get("detail")) if row else None) or {}

    def gate_approvers(self, gate_id: str) -> list[str]:
        """The approvers named in SPEC.md when the request was made (kept in its gate_requested record)."""
        return list(self.gate_record(gate_id).get("approvers") or [])

    def target_of(self, spec: dict[str, Any], kind: str) -> spaces.Workspace | None:
        """Where a code or no-code agent's production goes: SPEC.md target_workspace, else the policy default.
        A skill's production is a UC skill (the metastore), in no one workspace."""
        if kind == "skill":
            return None
        name = spaces.spec_target(spec)
        try:
            return self.workspaces().target(name)
        except KeyError:
            names = ", ".join(w.name for w in self.workspaces().with_role("target"))
            raise ServiceError(409, "unknown_target", f"SPEC.md target_workspace {name!r}는 정책의 운영 워크스페이스({names})가 아닙니다",
                               "SPEC.md target_workspace") from None

    def target_detail(self, place: spaces.Workspace | None) -> dict[str, Any]:
        """The production workspace for a request record (nothing with one workspace: records stay as before)."""
        if place is None or not self.workspaces().configured:
            return {}
        self.registry_ready()
        return {"target_workspace": place.name, "target_host": place.host}

    def _production_statement(self, agent_id: str, version: str, target: str, by: str,
                              place: spaces.Workspace | None = None) -> tuple[str, dict[str, Any]]:
        """The production pointer; with more than one workspace it also keeps where production is."""
        many = self.workspaces().configured
        params = {"a": agent_id, "v": version, "t": target, "by": by, **({"w": self.stored(place) if place else None} if many else {})}
        return (f"MERGE INTO {self.sql.table('agent_production')} t USING (SELECT :a AS agent_id) s ON t.agent_id = s.agent_id "
                "WHEN MATCHED THEN UPDATE SET previous_version = t.current_version, current_version = :v, target = :t, updated_by = :by, "
                f"{'workspace = :w, ' if many else ''}updated_at = current_timestamp() WHEN NOT MATCHED THEN INSERT (agent_id, current_version, "
                f"previous_version, target, updated_by, updated_at{', workspace' if many else ''}) "
                f"VALUES (:a, :v, NULL, :t, :by, current_timestamp(){', :w' if many else ''})", params)

    def principal_exists(self, principal: str) -> bool | None:
        """Is this approver a user or group of the workspace? None when the server cannot tell (no rights to list)."""
        cache = self.__dict__.setdefault("_principals", {})  # principal: (answer, when). The server's Service lives long
        hit = cache.get(principal)
        if hit and time.time() - hit[1] < PRINCIPAL_TTL:
            return hit[0]
        try:
            if principal.lower().startswith("group:"):
                name = principal[6:].strip().replace('"', "")
                found = any(True for _ in self.w.groups.list(filter=f'displayName eq "{name}"', attributes="displayName"))
            else:
                email = principal.replace('"', "")
                found = any(True for _ in self.w.users.list(filter=f'userName eq "{email}"', attributes="userName"))
        except Exception:
            return None  # not kept: the next check asks again
        cache[principal] = (found, time.time())
        return found

    def search_directory(self, query: str, limit: int = 20) -> list[dict[str, Any]]:
        """Workspace users and groups whose name or email contains the query, to pick approvers from."""
        q = (query or "").strip().replace('"', "")
        if len(q) < 2:
            return []
        out = []
        try:
            for user in self.w.users.list(filter=f'userName co "{q}" or displayName co "{q}"', attributes="userName,displayName,active",
                                          count=limit):
                if user.user_name and user.active is not False:
                    out.append({"principal": user.user_name, "kind": "user", "name": user.display_name or user.user_name})
                if len(out) >= limit:
                    break
            for group in self.w.groups.list(filter=f'displayName co "{q}"', attributes="displayName", count=limit):
                if group.display_name:
                    out.append({"principal": f"group:{group.display_name}", "kind": "group", "name": group.display_name})
                if len(out) >= 2 * limit:
                    break
        except Exception as error:
            raise ServiceError(502, "directory_failed", f"워크스페이스 사용자·그룹을 찾지 못했습니다: {type(error).__name__}. "
                               "승인자를 이메일이나 group:<그룹>으로 직접 적으세요") from error
        return out

    def _is_approver(self, caller: Caller, gate: dict[str, Any], policy: dict[str, Any]) -> bool:
        """This person fills a seat still open in the request's plan (group seats: that group; open seats: the named
        approvers, else the policy's group or anyone)."""
        plan = self.gate_plan(gate)
        return approval.open_seat(plan["slots"], self.filled_seats(gate["gate_id"]), caller.email, caller.groups,
                                  gate.get("approvers") or []) is not None

    def check_someone_approves(self, caller: Caller, approvers: list[str], policy: dict[str, Any]) -> None:
        """Named approvers that are only the requester: nobody could approve the request (it would wait for ever)."""
        if approvers and policy.get("separation") != "self_allowed" and not self._dev_approver(caller, policy) and all(
                not a.lower().startswith("group:") and a.lower() == caller.email.lower() for a in approvers):
            raise ServiceError(409, "no_other_approver", "지정 승인자가 요청자 본인뿐이라 승인할 사람이 없습니다. SPEC.md approvers에 다른 사람을 더하세요",
                               "aops deploy")

    @staticmethod
    def _dev_approver(caller: Caller, policy: dict[str, Any]) -> bool:
        return caller.email.lower() in {a.lower() for a in policy.get("dev_approvers") or []}

    def approval_exception(self, caller: Caller, gate: dict[str, Any], policy: dict[str, Any] | None = None) -> bool:
        """Would this approval only stand on the development exception (own request, or not a named approver)?"""
        policy = policy or self.policy_at(gate.get("policy_version"))
        return self._dev_approver(caller, policy) and (self._separation(caller, gate, policy) is not None or not self._is_approver(caller, gate, policy))

    def can_approve(self, caller: Caller, gate: dict[str, Any]) -> bool:
        policy = self.policy_at(gate.get("policy_version"))
        return gate["decision"] == "pending_approval" and (
            self._dev_approver(caller, policy) or (self._separation(caller, gate, policy) is None and self._is_approver(caller, gate, policy)))

    def _set_gate(self, gate_id: str, **values: Any) -> None:
        sets = ", ".join(f"{k} = :{k}" for k in values)
        statement = f"UPDATE {self.sql.table('release_gates')} SET {sets}, updated_at = current_timestamp() WHERE gate_id = :g"
        for attempt in range(3):  # a plain write: on a concurrent-write conflict, write again
            if self.sql.update(statement, {**values, "g": gate_id}) or attempt == 2:
                return
            time.sleep(1)

    # ── promote, load ───────────────────────────────────────────────────────

    def promote(self, caller: Caller, agent_id: str, principals: list[str], revoke: bool = False) -> list[dict[str, Any]]:
        from databricks.sdk.service.catalog import PermissionsChange, Privilege

        self._not_from_notebook(caller, "aops promote")
        agent = self._agent_or_404(agent_id)
        if not self._is_owner(caller, agent):
            raise ServiceError(403, "not_owner", "담당자·담당 팀만 권한을 줄 수 있습니다", "aops promote")
        if not revoke:
            self._not_archived(agent, "aops promote")
        production = self.production(agent_id)
        if not production:
            raise ServiceError(409, "no_production", "운영 버전이 없습니다. 먼저 aops deploy 하세요", "aops promote")
        if agent.get("build_type") == "code":
            return self._promote_app(caller, agent_id, production, principals, revoke)
        if agent.get("build_type") == "no_code":
            return self.promote_genie(caller, agent_id, production, principals, revoke)
        names = [s["uc_name"] for s in self.version_skills(agent_id, production["current_version"]) if s["uc_name"]]
        grants = []
        for principal in principals:
            name = principal.split(":", 1)[1] if ":" in principal else principal
            for uc_name in names:
                read = [Privilege.READ_VOLUME]  # the SDK wants the enum, not the name
                change = PermissionsChange(principal=name, remove=read) if revoke else PermissionsChange(principal=name, add=read)
                self.w.grants.update("skill", uc_name, changes=[change])
                grants.append({"agent_id": agent_id, "securable": f"skill:{uc_name}", "principal": principal,
                               "permission": "READ_VOLUME", "granted": not revoke})
            self.event(agent_id, production["current_version"], "promote", caller.email,
                       {"principal": principal, "permission": "READ_VOLUME", "granted": not revoke, "skills": names})
        return grants

    def _promote_app(self, caller: Caller, agent_id: str, production: dict[str, Any], principals: list[str],
                     revoke: bool) -> list[dict[str, Any]]:
        """Code agents: CAN_USE on the production app (the app checks it on every request)."""
        from databricks.sdk.service.apps import AppAccessControlRequest, AppPermissionLevel

        name = production["target"]
        wc = self.client(production.get("workspace"))
        current = wc.apps.get_permissions(name).access_control_list or []
        grants = []
        for principal in principals:
            kind, _, who = principal.partition(":") if ":" in principal else ("group", "", principal)
            key = {"group": "group_name", "user": "user_name", "sp": "service_principal_name"}.get(kind, "group_name")
            if revoke:
                keep = [AppAccessControlRequest(**{k: getattr(a, k) for k in ("group_name", "user_name", "service_principal_name") if getattr(a, k)},
                                                permission_level=AppPermissionLevel(p.permission_level.value))
                        for a in current if getattr(a, key) != who for p in (a.all_permissions or [])[:1] if not p.inherited]
                wc.apps.set_permissions(name, access_control_list=keep)
                current = wc.apps.get_permissions(name).access_control_list or []
            else:
                wc.apps.update_permissions(name, access_control_list=[
                    AppAccessControlRequest(**{key: who}, permission_level=AppPermissionLevel.CAN_USE)])
            grants.append({"agent_id": agent_id, "securable": f"app:{name}", "principal": principal, "permission": "CAN_USE", "granted": not revoke})
            self.event(agent_id, production["current_version"], "promote", caller.email,
                       {"principal": principal, "permission": "CAN_USE", "granted": not revoke, "app": name})
        return grants

    def load(self, caller: Caller, agent_id: str, version: str | None = None) -> dict[str, Any]:
        agent = self._agent_or_404(agent_id)
        self._not_archived(agent, "aops load")
        if agent.get("build_type") == "code":  # the production app; the app itself checks CAN_USE
            production = self.production(agent_id)
            if not production:
                raise ServiceError(409, "no_production", "운영 버전이 없습니다", "aops load")
            url = self.client(production.get("workspace")).apps.get(production["target"]).url
            self.event(agent_id, production["current_version"], "load", caller.email, {"app": production["target"]})
            return {"agent_id": agent_id, "build_type": "code", "version": production["current_version"], "link": url,
                    "allowed": True, "archive": None}
        if agent.get("build_type") == "no_code":  # the production Genie space; Genie itself checks CAN RUN
            return self.load_genie(caller, agent_id)
        target, allowed = self._loadable(caller, agent, version)
        if allowed:
            self.event(agent_id, target["version"], "load", caller.email, {"version": target["version"]})
        return {"agent_id": agent_id, "build_type": agent["build_type"], "version": target["version"], "link": None,
                "allowed": allowed,
                "archive": {"url": f"/api/v1/agents/{agent_id}/versions/{target['version']}/archive",
                            "sha256": target["source_sha256"], "size_bytes": int(target["size_bytes"] or 0)} if allowed else None}

    def archive(self, caller: Caller, agent_id: str, version: str) -> bytes:
        agent = self._agent_or_404(agent_id)
        target, allowed = self._loadable(caller, agent, version)
        if not allowed:
            raise ServiceError(403, "no_access", "이 에이전트를 가져올 권한이 없습니다. 담당자에게 promote를 요청하세요", "aops load")
        return self.w.files.download(target["artifact_path"]).contents.read()

    def _loadable(self, caller: Caller, agent: dict[str, Any], version: str | None) -> tuple[dict[str, Any], bool]:
        owner = self._is_owner(caller, agent)
        production = self.production(agent["agent_id"])
        if version and version != (production or {}).get("current_version"):
            if not owner:
                raise ServiceError(403, "not_owner", "운영 버전이 아닌 버전은 담당자·담당 팀만 가져올 수 있습니다", "aops load")
            target = self.version(agent["agent_id"], version)
            if not target:
                raise ServiceError(404, "not_found", f"{version} 버전이 없습니다", "aops load")
            return target, True
        if not production:
            raise ServiceError(409, "no_production", "운영 버전이 없습니다", "aops load")
        target = self.version(agent["agent_id"], production["current_version"])
        if owner:
            return target, True
        skills = [s["uc_name"] for s in self.version_skills(agent["agent_id"], target["version"]) if s["uc_name"]]
        return target, bool(skills) and all(self._can_read_skill(caller, name) for name in skills)

    def _can_read_skill(self, caller: Caller, uc_name: str) -> bool:
        """Reading SKILL.md with the requester's own token: 200 means READ_VOLUME (directly or through a group)."""
        if caller.token:
            result = self._as_user(caller.token, "GET", f"/api/2.0/fs/files{self._skill_path(uc_name)}/SKILL.md", host=caller.host)
            if result["status"] in (200, 404):
                return result["status"] == 200
        privileges = effective_privileges(self.w.grants, "skill", uc_name, caller.email)
        return bool(privileges & {"READ_VOLUME", "ALL_PRIVILEGES"})

    # ── helpers ─────────────────────────────────────────────────────────────

    def _agent_or_404(self, agent_id: str) -> dict[str, Any]:
        agent = self.agent(agent_id)
        if not agent:
            raise ServiceError(404, "not_found", f"등록된 에이전트가 아닙니다: {agent_id}")
        return agent

    def _version_or_latest(self, agent_id: str, version: str | None) -> dict[str, Any]:
        target = self.version(agent_id, version) if version else (self.versions(agent_id) or [None])[-1]
        if not target:
            raise ServiceError(404, "not_found", f"등록된 버전이 없습니다: {agent_id} {version or ''}".strip(), "aops register")
        return target

    def production_experiment(self, agent: dict[str, Any], place: Any, wc: Any) -> str:
        """Where a code agent's production traces go: the agent folder when production is the project's workspace
        (the team reads it in its project), else /Workspace/aops/production/<project>/<agent> in the production
        workspace (the production app cannot write to a folder of another workspace)."""
        project = self.project(agent["project_id"]) if agent.get("project_id") else None
        if project and (project.get("workspace") or None) == self.stored(place):
            return f"{project['folder_path']}/{agent['agent_id']}/traces"
        root = f"/Workspace/aops/production/{agent.get('project_id') or '_no_project'}/{agent['agent_id']}"
        try:
            wc.workspace.mkdirs(root)
        except Exception:
            pass
        return f"{root}/traces"

    def _job_settings(self, kind: str) -> dict[str, Any]:
        from databricks.sdk.service import compute, jobs

        registry, wheel = self.config.registry, self.config.dist_wheel
        if kind == "integrity":
            description = ("aops 무결성 점검. 하루 한 번 운영 자원이 승인된 버전과 같은지 봅니다: 스킬은 UC 스킬 파일의 해시, "
                           "노코드는 운영용 Genie 정의의 해시, 코드 기반은 운영 앱 소스의 파일(agent.toml·app.yaml 빼고).\n"
                           f"실행 코드: {wheel} 의 aops-job → aops.dbx.monitoring.MonitoringMixin.check_integrity\n결과: {registry}.integrity_checks")
            return {
                "name": "aops-integrity", "description": description, "max_concurrent_runs": 1,
                "schedule": jobs.CronSchedule(quartz_cron_expression="0 0 3 * * ?", timezone_id="UTC"),
                "environments": [jobs.JobEnvironment(environment_key="aops", spec=compute.Environment(
                    environment_version="2", dependencies=[wheel, "databricks-sdk>=0.158"]))],
                "tasks": [jobs.Task(task_key="integrity", environment_key="aops", max_retries=1, description=description.split("\n")[0],
                                    python_wheel_task=jobs.PythonWheelTask(package_name="aops_cli", entry_point="aops-job", parameters=[
                                        "--kind", "integrity", "--id", "-", "--registry", registry, "--warehouse", self.config.warehouse_id]))],
            }
        if kind == "collect":
            minutes = int((self.settings().get("trace") or {}).get("interval_minutes") or 60)
            description = ("aops 트레이스 수집과 평가·배포 Job 제출 복구. 정해진 주기로 운영 에이전트의 실험(정책이 정하면 개발 실험도)에서 새 트레이스를 "
                           f"{registry}.aops_traces로 모읍니다. 빠진 aops 키는 실험과 에이전트의 짝으로 채웁니다.\n"
                           f"실행 코드: {wheel} 의 aops-job → aops.dbx.traces.TracesMixin.collect_traces")
            cron = f"0 */{minutes} * * * ?" if minutes < 60 else f"0 0 */{max(1, minutes // 60)} * * ?"
            return {
                "name": "aops-collect", "description": description, "max_concurrent_runs": 1,
                "schedule": jobs.CronSchedule(quartz_cron_expression=cron, timezone_id="UTC"),
                "environments": [jobs.JobEnvironment(environment_key="aops", spec=compute.Environment(
                    environment_version="2", dependencies=[wheel, "databricks-sdk>=0.158"]))],
                "tasks": [jobs.Task(task_key="collect", environment_key="aops", max_retries=1, description=description.split("\n")[0],
                                    python_wheel_task=jobs.PythonWheelTask(package_name="aops_cli", entry_point="aops-job", parameters=[
                                        "--kind", "collect", "--id", "-", "--registry", registry, "--warehouse", self.config.warehouse_id]))],
            }
        code = f"실행 코드: {wheel} 의 aops-job → aops.dbx.service.Service.run_{'evaluation' if kind == 'evaluate' else 'deploy'}"
        if kind == "evaluate":
            description = ("aops 배포 전 평가(Gate). 배포 요청과 aops evaluate마다 aops 서버가 실행합니다.\n"
                           + "\n".join(f"- {name}: {rule}" for name, rule in CHECK_RULES.items())
                           + f"\n{code} (형식 aops.validate, 내용 검토 aops.dbx.review, 품질 gate_eval)\n"
                           f"결과: {registry}.validation_runs.steps, 문항별 {registry}.eval_results, 실행 출력에 단계별 결과")
        else:
            description = ("aops 운영 반영. 승인된 배포 요청마다 aops 서버가 실행합니다.\n"
                           "승인 상태와 zip 해시를 다시 확인한 뒤, 스킬마다 UC Skill 내용을 이 버전으로 바꿉니다 "
                           "(바뀐 파일 올리기, SKILL.md는 마지막, 남은 파일 지우기).\n"
                           "노코드는 평가한 스냅샷을 운영용 Genie(서비스 주체 소유)에 넣고 버전을 매긴 뒤 공개 그룹에 CAN RUN을 줍니다.\n"
                           f"{code}\n결과: {registry}.agent_production · deployments · agent_events, 실행 출력에 스킬별 결과")
        params = ["--kind", kind, "--id", "{{job.parameters.id}}", "--registry", registry, "--warehouse", self.config.warehouse_id]
        return {
            "name": f"aops-{kind}",
            "description": description,
            "max_concurrent_runs": 10 if kind == "evaluate" else 1,
            "performance_target": jobs.PerformanceTarget.PERFORMANCE_OPTIMIZED,
            "parameters": [jobs.JobParameterDefinition(name="id", default="")],
            "environments": [jobs.JobEnvironment(environment_key="aops", spec=compute.Environment(
                environment_version="2", dependencies=[wheel, "databricks-sdk>=0.158"]))],
            "tasks": [jobs.Task(task_key=kind, environment_key="aops", max_retries=0, disable_auto_optimization=True,
                                description=description.split("\n")[0],
                                python_wheel_task=jobs.PythonWheelTask(package_name="aops_cli", entry_point="aops-job",
                                                                       parameters=params))],
        }

    def _job(self, kind: str) -> int:
        """The evaluate or deploy Job, created by this identity so it runs as itself, kept on this server's package."""
        if kind in self._jobs:
            return self._jobs[kind]
        from databricks.sdk.service import jobs

        if not self.config.dist_wheel:
            raise ServiceError(500, "no_wheel", "Job에 쓸 aops 패키지 경로(AOPS_DIST_WHEEL)가 없습니다. aops admin setup을 다시 실행하세요")
        settings = self._job_settings(kind)
        for found in self.w.jobs.list(name=settings["name"]):
            current = self.w.jobs.get(found.job_id).settings
            deps = [d for env in (current.environments or []) for d in ((env.spec.dependencies if env.spec else None) or [])]
            if self.config.dist_wheel not in deps or current.description != settings["description"]:
                self.w.jobs.reset(found.job_id, new_settings=jobs.JobSettings(**settings))  # new package or new description
            self._jobs[kind] = found.job_id
            return found.job_id
        created = self.w.jobs.create(**settings)
        self._jobs[kind] = created.job_id
        return created.job_id


# ── pure helpers ────────────────────────────────────────────────────────────

RENAME = "aops.toml의 name과 SPEC.md의 agent_id를 같은 새 이름으로 바꿔 다시 등록하세요"

def uc_skill_id(agent_id: str, alias: str) -> str:
    return f"{agent_id}__{alias}".lower()


def next_version(existing: list[str], bump: str | None) -> str:
    if not existing:
        return "1.0.0"
    major, minor, patch = (int(x) for x in max(existing, key=semver).split("."))
    if bump == "major":
        return f"{major + 1}.0.0"
    if bump == "fix":
        return f"{major}.{minor}.{patch + 1}"
    return f"{major}.{minor + 1}.0"


def skills_unavailable(error: Exception) -> bool:
    """UC skills cannot be used in this workspace (the Beta is off, or the API is not there)."""
    text = str(error)
    return any(mark in text for mark in ("FEATURE_DISABLED", "NOT_IMPLEMENTED", "ENDPOINT_NOT_FOUND", "not enabled", "is not supported",
                                         "Enhanced Unity AI Gateway"))


def changed_files(before: dict[str, bytes] | None, after: dict[str, bytes]) -> dict[str, list[str]] | None:
    """Files added, removed and changed against the last version (None for the first version)."""
    if before is None:
        return None
    return {"added": sorted(set(after) - set(before)), "removed": sorted(set(before) - set(after)),
            "modified": sorted(k for k in set(after) & set(before) if after[k] != before[k])}


def owner_change(agent: dict[str, Any] | None, spec: dict[str, Any]) -> dict[str, Any] | None:
    """The owner or named approvers in SPEC.md that differ from the registry: {"owner": {before, after}, "approvers": ...}."""
    if not agent:
        return None
    known = loads(agent.get("spec")) or {}
    out: dict[str, Any] = {}
    wanted = str(spec.get("owner") or "").strip()
    if wanted and wanted != agent.get("owner"):
        out["owner"] = {"before": agent.get("owner"), "after": wanted}
    before, after = validate.approvers_of(known), validate.approvers_of(spec)
    if sorted(before) != sorted(after):
        out["approvers"] = {"before": before, "after": after}
    return out or None


def semver(text: str) -> tuple[int, ...]:
    return tuple(int(x) for x in text.split("."))


def upgrade_type(current: str | None, new: str) -> str:
    if not current:
        return "initial"
    a, b = semver(current), semver(new)
    if b < a:
        return "rollback"
    return "major" if b[0] > a[0] else "minor" if b[1] > a[1] else "patch"


def pick(value: str | None, allowed: set[str], default: str) -> str:
    return value if value in allowed else default


def check_agent(files: dict[str, bytes], policy: dict[str, Any] | None = None, lookup: Any = None) -> list[dict[str, Any]]:
    """The validate checklist for the kind of agent in SPEC.md (skill or code). See aops.validate."""
    return validate.check(files, policy=policy, lookup=lookup)


def check_code_agent(files: dict[str, bytes]) -> list[dict[str, Any]]:
    return validate.check(files, "code")


def check_skill_agent(files: dict[str, bytes]) -> list[dict[str, Any]]:
    return validate.check(files, "skill")


def spec_step(files: dict[str, bytes], build_type: str | None = None) -> dict[str, Any]:
    """The `format` step (SPEC.md) on its own."""
    return validate.check_spec(files, build_type)


def dev_approver_list(value: Any) -> list[str]:
    """The development exception's people: emails, from a list or a comma-separated text."""
    items = value if isinstance(value, list) else str(value or "").split(",")
    out = [str(x).strip() for x in items if str(x).strip()]
    bad = [x for x in out if not validate.EMAIL.match(x)]
    if bad:
        raise ServiceError(400, "bad_policy", f"dev_approvers는 이메일입니다: {', '.join(bad)}")
    return list(dict.fromkeys(out))


POLICY_KEYS = {"validation_mode", "approval_mode", "approval_channel", "approver_group", "required_approvals", "approvers_required",
               "dev_approvers", "separation", "approval_rules", "spec_required", "review_checklist", "code_tools", "code_models",
               "code_only_tools", "review", "evaluate", "no_code", "dev_traces"}


def check_policy_changes(changes: dict[str, Any]) -> dict[str, Any]:
    """The rule keys of a policy change, checked; settings and unknown keys are refused."""
    unknown = sorted(set(changes) - POLICY_KEYS)
    if unknown:
        settings = [k for k in unknown if k in SETTINGS_KEYS]
        raise ServiceError(400, "bad_policy", (f"{', '.join(settings)}는 정책이 아니라 설정입니다 (aops admin setup)" if settings
                                               else f"모르는 정책 항목입니다: {', '.join(unknown)}"))
    allowed = {"validation_mode": {"mandatory", "optional", "exempt"}, "approval_mode": {"required", "optional", "auto"},
               "approval_channel": {"console", "external"}, "separation": {"self_allowed", "no_self", "no_team"},
               "code_only_tools": {"WARN", "ERROR"}}
    for key, values in allowed.items():
        if key in changes and changes[key] not in values:
            raise ServiceError(400, "bad_policy", f"{key}는 {', '.join(sorted(values))} 중 하나입니다")
    out = dict(changes)
    if "approvers_required" in out:
        out["approvers_required"] = bool(out["approvers_required"])
    if "dev_approvers" in out:
        out["dev_approvers"] = dev_approver_list(out["dev_approvers"])
    if "required_approvals" in out:
        out["required_approvals"] = max(1, int(out["required_approvals"]))
    if out.get("review_checklist"):
        text = str(out["review_checklist"]).strip()
        if not review.checklist("## 체크리스트\n" + text):
            raise ServiceError(400, "bad_policy", "내용 검토 추가 항목은 '- <id>: <통과 조건>' 줄입니다")
        out["review_checklist"] = text
    if "approval_rules" in out:
        rules = []
        for i, rule in enumerate(out["approval_rules"] or []):
            if not isinstance(rule, dict) or not isinstance(rule.get("when") or {}, dict):
                raise ServiceError(400, "bad_policy", f"승인 규칙 {i + 1}: when은 SPEC 항목 → 값 목록입니다")
            when = {str(k): [str(v) for v in (vals if isinstance(vals, list) else [vals])] for k, vals in (rule.get("when") or {}).items()}
            item: dict[str, Any] = {"when": when}
            if rule.get("auto"):
                item["auto"] = True
            else:
                if rule.get("group"):
                    item["group"] = str(rule["group"]).strip()
                item["count"] = max(1, int(rule.get("count") or 1))
            rules.append(item)
        out["approval_rules"] = rules
    return out


def is_admin(caller: Caller) -> bool:
    return "admins" in caller.groups
