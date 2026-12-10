"""Who must approve a deploy request: the policy's approval rules, the named approvers, separation of duties.

A request needs *seats* filled. Each seat belongs to a slot:

- a group slot (a rule names a group): only people in that group fill it; named approvers cannot stand in.
- an open slot (no group): the named approvers fill it when the agent has them, else the policy's approver
  group (or, with no group, anyone allowed).
- the named slot: when the agent has named approvers and no open slot is there for them (a group rule, or an
  automatic one), one of them still approves. Naming approvers never lowers what the policy asks.

The first rule whose condition matches the SPEC applies; without one the policy's defaults do (approval_mode,
approver_group, required_approvals). A request needs no person only when it has no slot.
"""

from __future__ import annotations

from typing import Any

SEPARATION = ("self_allowed", "no_self", "no_team")


def matches(when: dict[str, Any] | None, spec: dict[str, Any]) -> bool:
    """Every SPEC key of the condition has one of its values (case does not matter). No condition: always."""
    for key, wanted in (when or {}).items():
        values = {str(v).strip().lower() for v in (wanted if isinstance(wanted, list) else [wanted])}
        if str(spec.get(key) or "").strip().lower() not in values:
            return False
    return True


def plan(policy: dict[str, Any], spec: dict[str, Any], named: list[str]) -> dict[str, Any]:
    """{"rule": index or None, "auto": bool, "slots": [...], "why": text} for a request with this SPEC."""
    group = (policy.get("approver_group") or "").strip() or None
    slots: list[dict[str, Any]] = []
    rule_index = None
    for i, rule in enumerate(policy.get("approval_rules") or []):
        if matches(rule.get("when"), spec):
            rule_index = i
            if rule.get("auto"):
                why = f"정책 규칙 {i + 1}: 자동"
            elif rule.get("group"):
                slots.append({"id": f"rule{i + 1}", "group": rule["group"], "count": max(1, int(rule.get("count") or 1))})
                why = f"정책 규칙 {i + 1}: {rule['group']} {slots[-1]['count']}명"
            else:
                slots.append({"id": "open", "open": True, "group": group, "count": max(1, int(rule.get("count") or 1))})
                why = f"정책 규칙 {i + 1}: 승인 {slots[-1]['count']}명"
            break
    else:
        mode = policy.get("approval_mode") or "required"
        crit = str(spec.get("service_criticality") or "medium")
        sens = str(spec.get("data_sensitivity") or "internal")
        if mode == "auto":
            why = "정책의 자동 승인"
        elif mode == "optional" and crit == "low" and sens in ("public", "internal"):
            why = f"정책의 자동 승인 (approval optional: 중요도 {crit}, 민감도 {sens})"
        else:
            slots.append({"id": "open", "open": True, "group": group, "count": max(1, int(policy.get("required_approvals") or 1))})
            why = (f"승인자 필요 (approval optional: 중요도 {crit}, 민감도 {sens}. 자동 승인은 중요도 low이고 민감도 public·internal일 때)"
                   if mode == "optional" else f"승인 {slots[-1]['count']}명")
    if named and not any(s.get("open") for s in slots):
        slots.append({"id": "named", "named": True, "count": 1})
        why += f" + 지정 승인자 {', '.join(named)} 중 1명"
    elif named:
        why += f" (지정 승인자 {', '.join(named)}가 맡음)"
    return {"rule": rule_index, "auto": not slots, "slots": slots, "why": why}


def in_named(email: str, groups: list[str], named: list[str]) -> bool:
    mine = {g.lower() for g in groups}
    return any(a.lower() == email.lower() or (a.lower().startswith("group:") and a[6:].strip().lower() in mine) for a in named)


def eligible(slot: dict[str, Any], email: str, groups: list[str], named: list[str]) -> bool:
    if slot.get("named"):
        return in_named(email, groups, named)
    if slot.get("open"):
        if named:
            return in_named(email, groups, named)
        return not slot.get("group") or slot["group"] in groups
    return slot["group"] in groups


def open_seat(slots: list[dict[str, Any]], filled: dict[str, int], email: str, groups: list[str], named: list[str]) -> str | None:
    """The slot this person's approval fills: a group slot first (the scarcer), then the named, then the open one."""
    order = sorted(slots, key=lambda s: 0 if not (s.get("open") or s.get("named")) else 1 if s.get("named") else 2)
    for slot in order:
        if filled.get(slot["id"], 0) < slot["count"] and eligible(slot, email, groups, named):
            return slot["id"]
    return None


def open_seats(slots: list[dict[str, Any]], filled: dict[str, int], email: str, groups: list[str], named: list[str]) -> list[str]:
    """Every open slot this person's one approval fills: a named approver who is also in the rule's group fills both
    (each condition is met; asking them twice would leave the request waiting for ever)."""
    return [s["id"] for s in slots if filled.get(s["id"], 0) < s["count"] and eligible(s, email, groups, named)]


def complete(slots: list[dict[str, Any]], filled: dict[str, int]) -> bool:
    return all(filled.get(s["id"], 0) >= s["count"] for s in slots)


def seats(slots: list[dict[str, Any]]) -> int:
    return sum(s["count"] for s in slots) or 1


def separation_problem(mode: str | None, email: str, groups: list[str], requester: str, agent: dict[str, Any],
                       collaborators: list[str]) -> str | None:
    """Why this person may not approve under the policy's separation of duties (None: they may)."""
    mode = mode if mode in SEPARATION else "no_self"
    own = email.lower() == (requester or "").lower()
    if own and mode != "self_allowed":
        return "self"
    if mode == "no_team":
        team = agent.get("owner_group")
        if email.lower() == str(agent.get("owner") or "").lower() or email.lower() in {c.lower() for c in collaborators} \
                or (team and team in groups):
            return "team"
    return None
