"""The workspaces aops works across, from the settings. No Databricks calls here (validate and the server share it).

aops knows three roles, no others:
- control: the workspace the aops server runs in (registry warehouse, evaluate and deploy Jobs). Always the
  server's own workspace, so it is never configured.
- dev: where people build agents (folders, dev Genie spaces, dev apps, Genie Code). Their own tokens work only
  there. `team_agents: true` allows team (project) agents there; personal agents are allowed in every dev workspace.
- prod: where production resources go (production apps, production Genie spaces). The first one is the default.

A role not given is the server's workspace. With no settings every role is the server's workspace: one workspace,
team and personal agents both allowed. Workspace addresses are written once and roles point at their names:

    workspaces:
      team: {host: https://adb-1.azuredatabricks.net}
      mine: {host: https://adb-2.azuredatabricks.net}
    roles:
      dev:
        - {workspace: team, team_agents: true}
        - {workspace: mine}
      prod: [{workspace: team, catalogs: [project], warehouse: abc}]

The older form (roles listed per workspace, `dev` and `target`, plus `default_target`) is still read.

A request names the workspace its token belongs to (header `X-Aops-Workspace`); the server takes only hosts
listed here, so a token is never sent to a host it does not know.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from typing import Any
from urllib.parse import urlparse

HOME = "home"
ROLES = ("dev", "prod")              # the configurable roles; control is always the server's workspace
OLD_ROLES = {"dev": "dev", "target": "prod"}
NAME = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")
HEADER = "x-aops-workspace"


def _role(role: str) -> str:
    return "prod" if role == "target" else role


def normalize_host(url: str | None) -> str:
    """https://<host>[:port], lower case, without a path: how hosts are compared."""
    text = (url or "").strip()
    if not text:
        return ""
    if "://" not in text:
        text = "https://" + text
    parsed = urlparse(text)
    if parsed.scheme != "https" or not parsed.hostname:
        raise ValueError(f"워크스페이스 주소는 https://<호스트>입니다: {url}")
    port = f":{parsed.port}" if parsed.port and parsed.port != 443 else ""
    return f"https://{parsed.hostname.lower()}{port}"


@dataclass(frozen=True)
class Workspace:
    name: str
    host: str
    roles: tuple[str, ...] = ()
    catalogs: tuple[str, ...] = ()  # prod: production data may come only from these catalogs (empty: any)
    warehouse_id: str | None = None  # prod: the SQL warehouse its production Genie spaces use
    home: bool = False
    team_agents: bool = False        # dev: team (project) agents may be created here

    def has(self, role: str) -> bool:
        return _role(role) in self.roles

    def summary(self) -> dict[str, Any]:
        return {"name": self.name, "host": self.host, "roles": list(self.roles), "catalogs": list(self.catalogs),
                "warehouse_id": self.warehouse_id, "home": self.home, "team_agents": self.team_agents}


def entries(policy: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    raw = (policy or {}).get("workspaces") or {}
    return raw if isinstance(raw, dict) else {}


def _role_entries(policy: dict[str, Any] | None) -> dict[str, list[dict[str, Any]]]:
    """{role: [{workspace, team_agents?, catalogs?, warehouse?}]}, from `roles` or the older per-workspace form."""
    raw = (policy or {}).get("roles")
    out: dict[str, list[dict[str, Any]]] = {r: [] for r in ROLES}
    if isinstance(raw, dict):
        for role, items in raw.items():
            role = _role(str(role))
            if role not in ROLES:
                continue
            for item in items if isinstance(items, list) else [items]:
                out[role].append({"workspace": item} if isinstance(item, str) else dict(item or {}))
        return out
    default = (policy or {}).get("default_target")
    for name, entry in entries(policy).items():   # older form: roles per workspace
        if not isinstance(entry, dict):
            continue
        for role in entry.get("roles") or []:
            if role in OLD_ROLES:
                # the older form had no team_agents: every development workspace took team agents
                item = ({"workspace": name, "team_agents": True} if OLD_ROLES[role] == "dev" else
                        {"workspace": name, "catalogs": entry.get("catalogs"), "warehouse": entry.get("warehouse_id")})
                if OLD_ROLES[role] == "prod" and name == default:
                    out["prod"].insert(0, item)
                else:
                    out[OLD_ROLES[role]].append(item)
    return out


def check_entries(raw: dict[str, Any], roles: dict[str, Any] | None = None) -> list[str]:
    """What is wrong with `workspaces` (and `roles`) (for admin setup and the policy screen)."""
    problems = []
    hosts: dict[str, str] = {}
    for name, entry in raw.items():
        if not NAME.match(str(name)) or name == HOME:
            problems.append(f"이름 {name!r}: 영문 소문자·숫자·_·- 32자 이하 (home은 서버 워크스페이스 이름)")
        if not isinstance(entry, dict):
            problems.append(f"{name}: {{host}} 형태여야 합니다")
            continue
        try:
            host = normalize_host(entry.get("host"))
        except ValueError as error:
            problems.append(f"{name}: {error}")
            continue
        if not host:
            problems.append(f"{name}: host가 없습니다")
        elif host in hosts:
            problems.append(f"{name}: {hosts[host]}와 주소가 같습니다")
        hosts[host] = name
        if roles is None and "roles" in entry:   # older form
            bad = [r for r in entry.get("roles") or [] if r not in OLD_ROLES]
            if bad or not entry.get("roles"):
                problems.append(f"{name}: roles는 dev, target 중 하나 이상입니다")
    for role, items in (roles or {}).items():
        if _role(str(role)) not in ROLES:
            problems.append(f"역할 {role!r}: 역할은 dev, prod뿐입니다 (관리는 늘 서버의 워크스페이스)")
            continue
        for item in items if isinstance(items, list) else [items]:
            ws = item if isinstance(item, str) else (item or {}).get("workspace")
            if ws not in raw:
                problems.append(f"{role}: 워크스페이스 {ws!r}가 workspaces에 없습니다")
    return problems


@dataclass
class Workspaces:
    home_host: str
    listed: dict[str, Workspace] = field(default_factory=dict)
    default_target: str | None = None

    @classmethod
    def from_policy(cls, policy: dict[str, Any] | None, home_host: str) -> "Workspaces":
        try:
            home = normalize_host(home_host)
        except ValueError:
            home = ""
        hosts: dict[str, str] = {}
        for name, entry in entries(policy).items():
            if not isinstance(entry, dict) or not NAME.match(str(name)) or name == HOME:
                continue
            try:
                host = normalize_host(entry.get("host"))
            except ValueError:
                continue
            if host:
                hosts[name] = host
        found: dict[str, dict[str, Any]] = {}
        for role, items in _role_entries(policy).items():
            for item in items:
                name = item.get("workspace")
                if name not in hosts:
                    continue
                cur = found.setdefault(name, {"roles": [], "catalogs": (), "warehouse": None, "team_agents": False})
                if role not in cur["roles"]:
                    cur["roles"].append(role)
                if role == "dev":
                    cur["team_agents"] = cur["team_agents"] or bool(item.get("team_agents"))
                if role == "prod":
                    cur["catalogs"] = tuple(str(c).lower() for c in item.get("catalogs") or []) or cur["catalogs"]
                    cur["warehouse"] = item.get("warehouse") or item.get("warehouse_id") or cur["warehouse"]
        listed = {name: Workspace(name, hosts[name], tuple(r for r in ROLES if r in v["roles"]), v["catalogs"],
                                  v["warehouse"], home=hosts[name] == home, team_agents=v["team_agents"])
                  for name, v in found.items()}
        prods = [item.get("workspace") for item in _role_entries(policy)["prod"] if item.get("workspace") in listed]
        return cls(home, listed, prods[0] if prods else None)

    @property
    def configured(self) -> bool:
        """Some role points at a workspace other than the server's own: more than one workspace is in play."""
        return any(not w.home for w in self.listed.values())

    @property
    def home(self) -> Workspace:
        mine = next((w for w in self.listed.values() if w.home), None)
        roles = tuple(r for r in ROLES if (mine and mine.has(r)) or not any(w.has(r) for w in self.listed.values()))
        # the server's workspace takes team agents when it is listed so, or when no dev workspace is listed at all
        team = bool(mine and mine.team_agents) or not any(w.has("dev") for w in self.listed.values())
        if mine:
            return replace(mine, roles=roles, home=True, team_agents=team and "dev" in roles)
        return Workspace(HOME, self.home_host, roles, home=True, team_agents=team and "dev" in roles)

    def all(self) -> list[Workspace]:
        home = self.home
        return [home] + [w for w in self.listed.values() if w.host != home.host]

    def get(self, name: str | None) -> Workspace:
        """A workspace by name; none (or `home`) is the server's own. Unknown names raise KeyError."""
        if not name or name == HOME:
            return self.home
        for ws in self.all():
            if ws.name == name:
                return ws
        raise KeyError(name)

    def find(self, name: str | None) -> Workspace | None:
        try:
            return self.get(name)
        except KeyError:
            return None

    def by_host(self, host: str | None) -> Workspace | None:
        try:
            wanted = normalize_host(host)
        except ValueError:
            return None
        return next((w for w in self.all() if w.host == wanted), None)

    def with_role(self, role: str) -> list[Workspace]:
        return [w for w in self.all() if w.has(role)]

    def target(self, name: str | None = None) -> Workspace:
        """The production workspace: the one named (it must have the prod role), else the first prod workspace."""
        targets = self.with_role("prod")
        if name:
            found = next((w for w in targets if w.name == name), None)
            if found is None:
                raise KeyError(name)
            return found
        if self.default_target:
            found = next((w for w in targets if w.name == self.default_target), None)
            if found:
                return found
        home = self.home
        return home if home.has("prod") else targets[0]

    prod = target

    def allows_team(self, name: str | None) -> bool:
        """Team (project) agents may be created in this development workspace."""
        ws = self.find(name)
        return bool(ws and ws.has("dev") and ws.team_agents)


def outside(sources: list[str] | set[str], catalogs: tuple[str, ...] | list[str]) -> list[str]:
    """The tables whose catalog is not one of `catalogs` (none when no catalogs are given)."""
    allowed = {c.lower().strip("`") for c in catalogs}
    if not allowed:
        return []
    return sorted(s for s in sources if s and s.split(".", 1)[0].strip("`").lower() not in allowed)


def spec_target(spec: dict[str, Any] | None) -> str | None:
    value = str((spec or {}).get("target_workspace") or "").strip()
    return value or None
