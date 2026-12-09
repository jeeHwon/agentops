"""The dev app of a code agent: `agent-bricks-<ID>-dev`, made and deployed with the token of the person who pressed
[개발 배포], so the app is theirs.

A workspace notebook or Job cannot run `agentbricks dev` (the `databricks` CLI there is web-terminal only), so a
code agent is tried as a real app. The dev app runs like `agentbricks dev`: no Runtime Store, memory or session
store is bound, so the run state stays inside the app (local mode).

1. With the person's token: the app is made if it is not there (the aops app's user scope `apps`).
2. The aops service principal makes the dev experiment in the agent folder and lets the app write to it (an app
   user token cannot call MLflow).
3. With the person's token: the folder's files, with app.yaml pointing tracing at that experiment and carrying the
   aops trace keys, go to a staging folder in their home, and the app is deployed from there.
4. The collaborators get CAN_MANAGE on the app, so any of them can deploy it again.

When the management workspace (the aops server's) is not the development one, the person's token does not work
there: aops prepares the staging folder with its service principal and says how to make the app in that
workspace (its Apps page or the web terminal); the experiment and the collaborators' rights follow once it exists.
"""

from __future__ import annotations

import threading
import time
from typing import Any

from . import code
from .base import Caller, ServiceError, now_id

DEV_BASE_MAX = 13  # agent-bricks-<base>-dev: 30 characters in all
STARTUP_WAIT = 600  # seconds the app's compute may take to start before the deploy


def dev_app_base(agent_id: str) -> str:
    import hashlib

    if len(agent_id) <= DEV_BASE_MAX:
        return agent_id
    return f"{agent_id[:DEV_BASE_MAX - 5].rstrip('-')}-{hashlib.sha256(agent_id.encode()).hexdigest()[:4]}"


def dev_app_name(agent_id: str) -> str:
    return f"{code.APP_PREFIX}{dev_app_base(agent_id)}-dev"


def with_env(app_yaml: str, env: dict[str, str]) -> str:
    """app.yaml with these variables set (kept, or added under `env:`). Values are quoted."""
    import re

    lines = app_yaml.rstrip("\n").splitlines()
    rows = [f"  - name: {k}\n    value: \"{str(v).replace(chr(34), '')}\"" for k, v in env.items()]
    names = set(env)
    out, skip = [], False
    for line in lines:  # an earlier value of one of these names gives way
        match = re.match(r"^\s*-\s*name:\s*([A-Z0-9_]+)\s*$", line)
        if match:
            skip = match.group(1) in names
            if skip:
                continue
        elif skip and re.match(r"^\s+value:", line):
            skip = False
            continue
        else:
            skip = False
        out.append(line)
    text = "\n".join(out)
    if re.search(r"(?m)^env:\s*$", text):
        return re.sub(r"(?m)^env:\s*$", "env:\n" + "\n".join(rows), text, count=1) + "\n"
    return text + "\nenv:\n" + "\n".join(rows) + "\n"


def trace_keys(agent: dict[str, Any], env: str, version: str, workspace: str | None) -> dict[str, str]:
    """The aops trace keys the code template puts on every trace (12.4)."""
    return {"AOPS_AGENT_ID": agent["agent_id"], "AOPS_VERSION": version, "AOPS_PROJECT": agent.get("project_id") or "",
            "AOPS_SCOPE": agent.get("scope") or "team", "AOPS_BUILD_TYPE": agent.get("build_type") or "code", "AOPS_ENV": env,
            "AOPS_WORKSPACE": workspace or ""}


class DevAppMixin:
    """[개발 배포]: the dev app of a code agent."""

    w: Any
    sql: Any

    def dev_deploy(self, caller: Caller, agent_id: str, workspace_path: str | None = None) -> dict[str, Any]:
        agent = self._agent_or_404(agent_id)  # type: ignore[attr-defined]
        if agent.get("build_type") != "code":
            raise ServiceError(400, "not_code", "개발 앱은 코드 기반 에이전트만 띄웁니다", "aops deploy --dev")
        if not self._is_collaborator(caller, agent):  # type: ignore[attr-defined]
            raise ServiceError(403, "not_collaborator", "협업자(개인용은 본인)만 개발 앱을 띄웁니다", "aops deploy --dev")
        self._not_archived(agent, "aops deploy --dev")  # type: ignore[attr-defined]
        known = self.agent_workspace(agent_id) or {}  # type: ignore[attr-defined]
        folder = (workspace_path or known.get("workspace_path") or "").rstrip("/")
        if not folder:
            raise ServiceError(409, "no_folder", "에이전트 폴더를 모릅니다. 폴더 경로를 함께 보내세요", "aops deploy --dev")
        name = dev_app_name(agent_id)
        if self.workspaces().configured and caller.workspace and not self.workspace(caller.workspace).home:  # type: ignore[attr-defined]
            return self.dev_elsewhere(caller, agent, folder, name)
        if not caller.token:
            raise ServiceError(401, "no_user_token", "개발 앱은 누른 사람의 토큰으로 만듭니다. console이나 CLI 로그인으로 부르세요", "aops deploy --dev")
        found, _ = self.read_workspace_folder(caller, folder, agent_id)  # type: ignore[attr-defined]
        files = dict(found)
        missing = [f for f in code.PROJECT_FILES if f not in files]
        if missing:
            raise ServiceError(400, "not_agent_bricks", f"Agent Bricks 프로젝트 파일이 없습니다: {', '.join(missing)}", "aops deploy --dev")
        app = self._as_user(caller.token, "GET", f"/api/2.0/apps/{name}")  # type: ignore[attr-defined]
        if app["status"] == 404:
            app = self._as_user(caller.token, "POST", "/api/2.0/apps", {"name": name,  # type: ignore[attr-defined]
                                "description": f"aops 개발 앱: {agent_id} (로컬 모드, 시험용)"})
        if app["status"] in (401, 403):
            raise ServiceError(403, "no_apps_scope", f"개발 앱을 만들지 못했습니다 ({app['error']}). aops 앱의 사용자 권한 범위에 apps가 있어야 하고, "
                               "이 사람이 앱을 만들 수 있어야 합니다", "aops admin setup")
        if app["status"] >= 300:
            raise ServiceError(502, "app_failed", f"개발 앱을 만들지 못했습니다: {app['error']}", "aops deploy --dev")
        deployment_id = now_id()
        self.sql.run(f"INSERT INTO {self.sql.table('deployments')} VALUES (:d, NULL, :a, 'dev', 'dev', :t, NULL, 'running', NULL, NULL, "
                     "current_timestamp(), NULL)", {"d": deployment_id, "a": agent_id, "t": name})
        threading.Thread(target=self._dev_deploy_run, args=(caller, agent, folder, files, name, deployment_id), daemon=True).start()
        return {"deployment_id": deployment_id, "agent_id": agent_id, "app_name": name, "status": "running",
                "app_url": (app.get("body") or {}).get("url")}

    def _dev_deploy_run(self, caller: Caller, agent: dict[str, Any], folder: str, files: dict[str, bytes], name: str,
                        deployment_id: str) -> None:
        detail: dict[str, Any] = {"folder": folder}
        try:
            app = self._wait_compute(caller, name)
            experiment = self.dev_experiment(agent, folder, app)
            detail["experiment"] = experiment
            try:
                self.set_trace_source(agent["agent_id"], "dev", caller.workspace, experiment["path"], "dev")  # type: ignore[attr-defined]
            except Exception:
                pass  # traces never fail a deploy
            env = {"MLFLOW_TRACKING_URI": "databricks", "MLFLOW_EXPERIMENT_ID": experiment["id"],
                   **trace_keys(agent, "dev", "dev", caller.workspace)}
            files = {**files, "app.yaml": with_env(files["app.yaml"].decode("utf-8"), env).encode("utf-8")}
            staging = f"/Workspace/Users/{caller.email}/.aops/dev-apps/{agent['agent_id']}"
            self._upload_as_user(caller, staging, files)
            deploy = self._as_user(caller.token, "POST", f"/api/2.0/apps/{name}/deployments",  # type: ignore[attr-defined]
                                   {"source_code_path": staging, "mode": "SNAPSHOT"})
            if deploy["status"] >= 300:
                raise RuntimeError(f"apps deploy: {deploy['error']}")
            self._wait_deployment(caller, name, (deploy.get("body") or {}).get("deployment_id"))
            detail["shared"] = self._share_dev_app(caller, agent, name)
            url = (app or {}).get("url")
            self.sql.run(f"UPDATE {self.sql.table('deployments')} SET status = 'succeeded', app_url = :u, detail = parse_json(:dt), "
                         "ended_at = current_timestamp() WHERE deployment_id = :d", {"u": url, "dt": detail, "d": deployment_id})
            self.event(agent["agent_id"], "dev", "dev_deploy", caller.email, {"app": name, "deployment_id": deployment_id, **detail})  # type: ignore[attr-defined]
        except Exception as error:
            detail["error"] = f"{type(error).__name__}: {str(error)[:500]}"
            self.sql.run(f"UPDATE {self.sql.table('deployments')} SET status = 'failed', detail = parse_json(:dt), "
                         "ended_at = current_timestamp() WHERE deployment_id = :d", {"dt": detail, "d": deployment_id})

    def _wait_compute(self, caller: Caller, name: str, wait: int = STARTUP_WAIT) -> dict[str, Any]:
        """The app, once its compute is up (a new app starts it; a stopped one is started)."""
        started = time.time()
        asked = False
        while True:
            app = self._as_user(caller.token, "GET", f"/api/2.0/apps/{name}")["body"] or {}  # type: ignore[attr-defined]
            state = ((app.get("compute_status") or {}).get("state") or "").upper()
            if state == "ACTIVE":
                return app
            if state in ("STOPPED", "ERROR") and not asked:
                self._as_user(caller.token, "POST", f"/api/2.0/apps/{name}/start", {})  # type: ignore[attr-defined]
                asked = True
            if time.time() - started > wait:
                raise RuntimeError(f"개발 앱의 컴퓨트가 {wait}초 안에 켜지지 않았습니다 (상태 {state or '알 수 없음'})")
            time.sleep(5)

    def _wait_deployment(self, caller: Caller, name: str, deployment_id: str | None, wait: int = STARTUP_WAIT * 2) -> None:
        """Until the app's deployment has built and switched traffic (or failed)."""
        if not deployment_id:
            return
        started = time.time()
        while time.time() - started < wait:
            got = self._as_user(caller.token, "GET", f"/api/2.0/apps/{name}/deployments/{deployment_id}")["body"] or {}  # type: ignore[attr-defined]
            state = ((got.get("status") or {}).get("state") or "").upper()
            if state == "SUCCEEDED":
                return
            if state in ("FAILED", "CANCELLED"):
                raise RuntimeError(f"apps deploy: {(got.get('status') or {}).get('message') or state}")
            time.sleep(5)
        raise RuntimeError(f"개발 앱 배포가 {wait}초 안에 끝나지 않았습니다")

    def dev_experiment(self, agent: dict[str, Any], folder: str, app: dict[str, Any]) -> dict[str, str]:
        """The dev experiment, made by the aops service principal; the app may write to it.

        In the agent folder when the service principal can write there (a project folder, or it is a workspace admin);
        otherwise (a personal folder) in its own home, with the owner and collaborators able to read it."""
        from databricks.sdk.service.ml import ExperimentAccessControlRequest, ExperimentPermissionLevel

        from .sql import loads

        def made(path: str) -> str:
            try:
                return self.w.experiments.get_by_name(path).experiment.experiment_id
            except Exception:
                return self.w.experiments.create_experiment(name=path).experiment_id

        path = f"{folder}/dev-traces"
        readers: list[str] = []
        try:
            experiment_id = made(path)
        except Exception as error:
            if "permission" not in str(error).lower():
                raise
            home = f"/Workspace/Users/{self.w.current_user.me().user_name}/aops/dev-traces"
            self.w.workspace.mkdirs(home)
            path = f"{home}/{agent['agent_id']}"
            experiment_id = made(path)
            readers = [p for p in dict.fromkeys([agent.get("owner"), *(loads(agent.get("collaborators")) or [])]) if p]
        acl = [ExperimentAccessControlRequest(user_name=p, permission_level=ExperimentPermissionLevel.CAN_READ) for p in readers]
        principal = app.get("service_principal_client_id")
        if principal:
            acl.append(ExperimentAccessControlRequest(service_principal_name=principal, permission_level=ExperimentPermissionLevel.CAN_EDIT))
        if acl:
            self.w.experiments.update_permissions(experiment_id, access_control_list=acl)
        return {"id": str(experiment_id), "path": path}

    def _upload_as_user(self, caller: Caller, root: str, files: dict[str, bytes]) -> None:
        import base64

        self._as_user(caller.token, "POST", "/api/2.0/workspace/delete", {"path": root, "recursive": True})  # type: ignore[attr-defined]
        for rel, data in sorted(files.items()):
            parent = f"{root}/{rel}".rsplit("/", 1)[0]
            self._as_user(caller.token, "POST", "/api/2.0/workspace/mkdirs", {"path": parent})  # type: ignore[attr-defined]
            put = self._as_user(caller.token, "POST", "/api/2.0/workspace/import", {  # type: ignore[attr-defined]
                "path": f"{root}/{rel}", "format": "AUTO", "overwrite": True, "content": base64.b64encode(data).decode()})
            if put["status"] >= 300:
                raise RuntimeError(f"{rel}를 올리지 못했습니다: {put['error']}")

    def _share_dev_app(self, caller: Caller, agent: dict[str, Any], name: str) -> list[str]:
        """CAN_MANAGE on the dev app for the agent's collaborators (and the owner), so any of them can deploy it again."""
        from .sql import loads

        people = list(dict.fromkeys([agent["owner"], *(loads(agent.get("collaborators")) or [])]))
        others = [p for p in people if p and p.lower() != caller.email.lower()]
        if others:
            self._as_user(caller.token, "PATCH", f"/api/2.0/permissions/apps/{name}", {  # type: ignore[attr-defined]
                "access_control_list": [{"user_name": p, "permission_level": "CAN_MANAGE"} for p in others]})
        return others

    def dev_elsewhere(self, caller: Caller, agent: dict[str, Any], folder: str, name: str) -> dict[str, Any]:
        """Management and development apart: the person's token does not work in the dev workspace. aops says how
        to make the app there; once it exists, [개발 배포] again adds the experiment and the collaborators."""
        staging = f"/Workspace/Users/{caller.email}/.aops/dev-apps/{agent['agent_id']}"
        attached = self._attach_elsewhere(caller, agent, folder, name)
        if attached:
            return {"deployment_id": None, "agent_id": agent["agent_id"], "app_name": name, "status": "manual", "app_url": attached.get("url"),
                    "steps": [f"databricks apps deploy {name} --source-code-path {staging}"],
                    "note": f"개발 앱이 있어 aops가 추적 실험({attached['experiment']})과 협업자 CAN_MANAGE를 붙였습니다. "
                            "다시 배포하려면 그 워크스페이스의 웹 터미널에서 아래 명령을 칩니다"}
        return {"deployment_id": None, "agent_id": agent["agent_id"], "app_name": name, "status": "manual", "app_url": None,
                "steps": [f"그 워크스페이스의 웹 터미널에서: databricks apps create {name}",
                          f"databricks workspace import-dir {folder} {staging} --overwrite",
                          f"databricks apps deploy {name} --source-code-path {staging}"],
                "note": "관리 워크스페이스와 개발 워크스페이스가 달라 aops가 이 사람의 토큰으로 앱을 만들 수 없습니다. "
                        "Apps 화면이나 웹 터미널에서 위 명령으로 만든 뒤, 실험과 협업자 권한은 aops가 붙입니다"}

    def _attach_elsewhere(self, caller: Caller, agent: dict[str, Any], folder: str, name: str) -> dict[str, Any] | None:
        """Once the person made the dev app in their workspace: the experiment and the collaborators' CAN_MANAGE,
        by the aops service principal there. None while the app is not there."""
        from databricks.sdk.service.apps import AppAccessControlRequest, AppPermissionLevel
        from databricks.sdk.service.ml import ExperimentAccessControlRequest, ExperimentPermissionLevel

        from .sql import loads

        wc = self.client(caller.workspace)  # type: ignore[attr-defined]
        try:
            app = wc.apps.get(name)
        except Exception:
            return None
        path = f"{folder}/dev-traces"
        try:
            experiment_id = wc.experiments.get_by_name(path).experiment.experiment_id
        except Exception:
            experiment_id = wc.experiments.create_experiment(name=path).experiment_id
        if getattr(app, "service_principal_client_id", None):
            wc.experiments.update_permissions(experiment_id, access_control_list=[ExperimentAccessControlRequest(
                service_principal_name=app.service_principal_client_id, permission_level=ExperimentPermissionLevel.CAN_EDIT)])
        people = [p for p in dict.fromkeys([agent["owner"], *(loads(agent.get("collaborators")) or [])]) if p]
        wc.apps.update_permissions(name, access_control_list=[
            AppAccessControlRequest(user_name=p, permission_level=AppPermissionLevel.CAN_MANAGE) for p in people])
        self.event(agent["agent_id"], "dev", "dev_deploy", caller.email, {"app": name, "attached": True, "experiment": path})  # type: ignore[attr-defined]
        return {"experiment": path, "url": app.url}

    def dev_app(self, caller: Caller, agent_id: str) -> dict[str, Any]:
        """The dev app's last deploy and, when it is there, its state and address."""
        from .sql import loads

        row = self.sql.one(f"SELECT * FROM {self.sql.table('deployments')} WHERE agent_id = :a AND environment = 'dev' "
                           "ORDER BY started_at DESC LIMIT 1", {"a": agent_id})
        out = {"agent_id": agent_id, "app_name": dev_app_name(agent_id), "last": None, "app_url": None, "state": None}
        if row:
            out["last"] = {"deployment_id": row["deployment_id"], "status": row["status"], "started_at": row["started_at"],
                           "ended_at": row.get("ended_at"), "detail": loads(row.get("detail")) or {}}
            out["app_url"] = row.get("app_url")
        try:
            app = self.w.apps.get(out["app_name"])
            out["app_url"] = app.url or out["app_url"]
            out["state"] = getattr(getattr(app, "compute_status", None), "state", None)
            out["state"] = getattr(out["state"], "value", out["state"])
        except Exception:
            pass
        return out

