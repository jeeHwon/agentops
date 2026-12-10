"""Approval rules: the first matching rule, group seats only that group fills, named approvers never lower the bar."""

from aops import approval

RULES = {"approver_group": "approvers", "approval_mode": "required", "required_approvals": 1, "approval_rules": [
    {"when": {"data_sensitivity": ["confidential", "personal"]}, "group": "ai-leads", "count": 1},
    {"when": {"service_criticality": ["low"], "data_sensitivity": ["public"]}, "auto": True},
]}


def test_the_first_matching_rule_applies():
    strict = approval.plan(RULES, {"data_sensitivity": "confidential", "service_criticality": "low"}, [])
    assert strict["rule"] == 0 and [s["group"] for s in strict["slots"]] == ["ai-leads"]
    easy = approval.plan(RULES, {"data_sensitivity": "public", "service_criticality": "LOW"}, [])
    assert easy["rule"] == 1 and easy["auto"]
    default = approval.plan(RULES, {"data_sensitivity": "internal"}, [])
    assert default["rule"] is None and default["slots"] == [{"id": "open", "open": True, "group": "approvers", "count": 1}]


def test_named_approvers_take_the_open_seat_and_never_replace_a_group_seat():
    named = ["boss@x.com"]
    default = approval.plan(RULES, {"data_sensitivity": "internal"}, named)
    assert len(default["slots"]) == 1  # the open seat is theirs
    assert approval.eligible(default["slots"][0], "boss@x.com", [], named)
    assert not approval.eligible(default["slots"][0], "lee@x.com", ["approvers"], named)

    strict = approval.plan(RULES, {"data_sensitivity": "personal"}, named)
    assert [s["id"] for s in strict["slots"]] == ["rule1", "named"]  # the leads' seat and one named approver
    filled = {}
    assert approval.open_seat(strict["slots"], filled, "boss@x.com", [], named) == "named"
    filled["named"] = 1
    assert approval.open_seat(strict["slots"], filled, "boss@x.com", [], named) is None  # cannot take the leads' seat
    assert not approval.complete(strict["slots"], filled)
    assert approval.open_seat(strict["slots"], filled, "kim@x.com", ["ai-leads"], named) == "rule1"
    assert approval.complete(strict["slots"], {"named": 1, "rule1": 1})

    # a named approver who is also in the rule's group: one approval fills both seats
    assert approval.open_seats(strict["slots"], {}, "boss@x.com", ["ai-leads"], named) == ["rule1", "named"]
    assert approval.complete(strict["slots"], {"rule1": 1, "named": 1})
    assert approval.open_seats(strict["slots"], {"rule1": 1}, "boss@x.com", ["ai-leads"], named) == ["named"]

    auto = approval.plan(RULES, {"data_sensitivity": "public", "service_criticality": "low"}, named)
    assert not auto["auto"] and auto["slots"] == [{"id": "named", "named": True, "count": 1}]


def test_separation_of_duties():
    agent = {"owner": "own@x.com", "owner_group": "hr"}
    assert approval.separation_problem(None, "dev@x.com", [], "dev@x.com", agent, []) == "self"
    assert approval.separation_problem("self_allowed", "dev@x.com", [], "dev@x.com", agent, []) is None
    assert approval.separation_problem("no_self", "mate@x.com", [], "dev@x.com", agent, ["mate@x.com"]) is None
    assert approval.separation_problem("no_team", "mate@x.com", [], "dev@x.com", agent, ["mate@x.com"]) == "team"
    assert approval.separation_problem("no_team", "lee@x.com", ["hr"], "dev@x.com", agent, []) == "team"
    assert approval.separation_problem("no_team", "boss@x.com", ["leads"], "dev@x.com", agent, []) is None
