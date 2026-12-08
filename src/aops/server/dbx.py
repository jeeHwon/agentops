"""Connects API routes to the dbx lifecycle when the server is configured for a workspace.

Without AOPS_REGISTRY and AOPS_WAREHOUSE_ID the routes keep returning 501 (contract only).
"""

from __future__ import annotations

import os
from functools import lru_cache

from fastapi import Request

from ..dbx.service import Caller, Config, Service, ServiceError
from ..workspaces import HEADER as WORKSPACE_HEADER
from .common import NotImplementedYet


@lru_cache(maxsize=1)
def _service() -> Service | None:
    config = Config.from_env()
    return Service(config) if config else None


def service_for(command: str | None) -> Service:
    svc = _service()
    if svc is None:
        raise NotImplementedYet(command)
    return svc


LOOPBACK = ("127.0.0.1", "::1", "localhost")


def _same_machine(request: Request) -> bool:
    """A browser on this PC talking to this PC's server, not another site (CSRF) or a rebound name."""
    client = getattr(getattr(request, "client", None), "host", None)
    host = (request.headers.get("host") or "").rsplit(":", 1)[0].strip("[]")
    origin = request.headers.get("origin")
    origin_host = origin.split("://", 1)[-1].rsplit(":", 1)[0].strip("[]") if origin else None
    return client in LOOPBACK and host in LOOPBACK and (origin_host is None or origin_host in LOOPBACK)


CLIENT_HEADER = "x-aops-client"  # "notebook" from the aops CLI in a notebook cell (Genie Code)


def caller_of(request: Request, svc: Service) -> Caller:
    """Databricks Apps forwards the user's email and token; elsewhere the bearer token tells who it is, or the
    browser login of a server outside Apps (server/auth.py, the session cookie's user token).

    A server started on a PC with a Databricks CLI profile and no login (`aops serve` for trying the console)
    has none of these: the browser on that PC is the profile's own user.

    A bearer token may come from another workspace of the policy (a CLI or Genie Code there): the request names
    it in X-Aops-Workspace and the server checks the token in that workspace. Inside Databricks Apps the token
    is always the app's own workspace, so the header is not read there.
    """
    in_apps = bool(os.environ.get("DATABRICKS_APP_NAME"))
    token = request.headers.get("x-forwarded-access-token") if in_apps else None
    workspace = None
    if not token:
        auth = request.headers.get("authorization", "")
        token = auth[7:] if auth.lower().startswith("bearer ") else None
        if token and not in_apps:
            workspace = request.headers.get(WORKSPACE_HEADER) or None
    if not token:
        token = getattr(getattr(request, "state", None), "session_token", None)  # set only by the login middleware
    email = request.headers.get("x-forwarded-email") if in_apps else None  # only the Apps proxy sets these
    oauth = getattr(getattr(getattr(request, "app", None), "state", None), "oauth", None)
    if not token and not email and oauth is None and svc.config.profile and not in_apps and _same_machine(request):
        auth = svc.w.config.authenticate().get("Authorization", "")
        token = auth[7:] if auth.lower().startswith("bearer ") else None
    if not token and not email and oauth is not None:
        raise ServiceError(401, "login_required", "로그인이 필요합니다", data={"login": "/auth/login"})
    caller = svc.identify(token, email, workspace) if workspace else svc.identify(token, email)
    if request.headers.get(CLIENT_HEADER, "").lower() == "notebook":
        from dataclasses import replace

        caller = replace(caller, via="notebook")
    return caller


def login_kind(request: Request) -> str:
    """How this request came in: apps (Databricks Apps), oauth (this server's login), token (bearer), local (PC profile)."""
    if os.environ.get("DATABRICKS_APP_NAME"):
        return "apps"
    if request.headers.get("authorization"):
        return "token"
    return "oauth" if getattr(getattr(request, "state", None), "session_token", None) else "local"
