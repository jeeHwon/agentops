"""`aops register`, `validate`, `deploy`, `gates`·`approve`·`reject`, `promote`, `list` and `load` (dbx edition, through the aops server)."""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path
from typing import Any

from . import package
from .client import Server, ServerError
from .project import Project
from .sync import sync

DONE = ("passed", "failed", "stale", "error")


def _project() -> Project:
    project = Project.find()
    if not project.is_project or not project.name:
        raise ValueError("aops 프로젝트 폴더가 아닙니다 (aops.toml [project] name 필요)")
    return project


def _say(text: str) -> None:
    print(text, flush=True)


def cmd_register(args: argparse.Namespace) -> int:
    """A new version: the plan first (number, files changed since the last version, owner/approver change), then
    the registration after a yes. The latest version seen goes along, so someone else's registration in between stops it."""
    if getattr(args, "agent", None):  # a no-code agent: the server takes the dev Genie's definition now
        server, name = _target(args)
        send = lambda path, fields: server.upload(path, fields)  # noqa: E731
    else:
        project = _project()
        server, name = Server(project), project.name
        archive = package.build(project)
        _say(f"버전 zip: 파일 {len(archive.files)}개, {len(archive.data):,} bytes, 해시 {archive.sha256[:12]}")
        send = lambda path, fields: server.upload(path, fields, "archive", f"{name}.zip", archive.data)  # noqa: E731
    fields = {"version": args.version, "bump": args.bump}
    plan = send(f"/agents/{name}/registrations/plan", fields)
    if plan.get("unchanged"):
        _say(f"이미 등록된 버전({plan['unchanged']})과 내용이 같습니다. 등록하지 않습니다")
        return 1
    if plan.get("new_agent"):
        _say(f"새 에이전트로 등록합니다: {name}")
    else:
        _say(f"기존 에이전트의 새 버전으로 등록합니다: {plan.get('agent_name') or name} (담당자 {plan.get('owner') or '-'})")
    _say(f"등록할 버전: {name} {plan['version']} (지금 최신 {plan.get('latest_version') or '없음'})")
    changed = plan.get("changed_files")
    if changed:
        for mark, key in (("+", "added"), ("-", "removed"), ("~", "modified")):
            for rel in changed.get(key) or []:
                _say(f"  {mark} {rel}")
        if not any(changed.get(k) for k in ("added", "removed", "modified")):
            _say("  바뀐 파일 없음 (SPEC 값만 다름)")
    change = plan.get("owner_change")
    if change:
        for key, label in (("owner", "담당자"), ("approvers", "지정 승인자")):
            if change.get(key):
                _say(f"  ! {label}: {change[key]['before'] or '-'} → {change[key]['after'] or '-'}")
        if plan.get("may_confirm_owner") and not args.confirm_owner:
            _say("  담당자·승인자 변경을 반영하려면 --confirm-owner를 붙이세요")
            return 1
        if not plan.get("may_confirm_owner"):
            _say("  지금 담당자가 확인할 때까지 이전 값을 씁니다 (aops owner-change)")
    if not args.yes:
        if not sys.stdin.isatty():
            _say("확인 없이 등록하려면 --yes를 붙이세요")
            return 1
        if input("이대로 등록할까요? [y/N] ").strip().lower() not in ("y", "yes"):
            _say("등록하지 않았습니다")
            return 1
    row = send(f"/agents/{name}/registrations", {**fields, "note": getattr(args, "note", None),
                                                 "base_version": plan.get("latest_version") or "",
                                                 "confirm_owner": "true" if args.confirm_owner else None})
    _say(f"등록: {name} {row['version']} (상태 {row['status']})")
    _say(f"  볼륨: {row['artifact_path']}")
    for skill in row.get("skills") or []:
        _say(f"  스킬 {skill['skill_alias']} → 배포하면 UC 스킬 {skill.get('uc_name')}에 반영")
    if (row.get("owner_change") or {}).get("status") == "pending":
        _say("  담당자·승인자 변경은 지금 담당자의 확인을 기다립니다")
    git = row.get("git")
    if git and git["status"] == "synced":
        _say(f"  Git: {git['url']}")
    elif git and git["status"] == "skipped":
        _say(f"  Git: 올리지 않음 ({git.get('error')})")
    elif git:
        _say(f"  Git 반영 실패: {git.get('error')}\n    등록은 됐습니다. 다음 register나 deploy 때 다시 올립니다")
    return 0


def cmd_archive(args: argparse.Namespace) -> int:
    """`aops archive`: nothing is deleted; production comes down after approval (at once if nothing is in production)."""
    server, name = _target(args)
    row = server.request("POST", f"/agents/{name}/archive-requests", body={"reason": args.reason})
    if row["status"] == "archived":
        _say(f"보관: {name} (운영 버전이 없어 바로 보관했습니다)")
    else:
        gate = row["gate"]
        _say(f"보관 요청: {name} (요청 {gate['gate_id']}, {gate['decision']}). 승인되면 운영을 내립니다")
    return 0


def cmd_unarchive(args: argparse.Namespace) -> int:
    server, name = _target(args)
    server.request("POST", f"/agents/{name}/unarchive")
    _say(f"보관을 풀었습니다: {name}. 운영에 다시 내보내려면 aops deploy")
    return 0


def cmd_owner_change(args: argparse.Namespace) -> int:
    """`aops owner-change`: the owner or approver change waiting for the current owner; `--accept`·`--decline`."""
    server, name = _target(args)
    if not (args.accept or args.decline):
        change = server.request("GET", f"/agents/{name}/owner-change")
        if not change:
            _say("확인을 기다리는 담당자·승인자 변경이 없습니다")
            return 0
        _say(f"{name} {change.get('version') or ''}: {change.get('proposed_by') or ''}가 등록하며 바꿈")
        for key, label in (("owner", "담당자"), ("approvers", "지정 승인자")):
            if change.get(key):
                _say(f"  {label}: {change[key]['before'] or '-'} → {change[key]['after'] or '-'}")
        _say("  반영: aops owner-change --accept · 받지 않음: --decline")
        return 0
    row = server.request("POST", f"/agents/{name}/owner-change", body={"accept": bool(args.accept)})
    _say(f"{name}: {'반영했습니다' if row['status'] == 'confirmed' else '받지 않았습니다'}")
    return 0


def _target(args: argparse.Namespace) -> tuple[Server, str]:
    """The agent a command is about: `--agent` (a no-code agent has no folder), or the aops project folder here."""
    if getattr(args, "agent", None):
        here = Project.find()
        return Server(here if here.is_project else None), args.agent
    project = _project()
    return Server(project), project.name


def cmd_validate(args: argparse.Namespace) -> int:
    """Self-check: the Gate's form checks, now. Nothing is recorded and deploy does not ask for it.

    In an agent folder it runs here, without the server, on what `aops register` would send. With `--agent`
    the server checks that agent: a no-code agent's dev Genie, or a registered version (`--version`).
    """
    if not args.agent:
        from .dbx.service import check_agent

        project = _project()
        archive = package.build(project)
        files = package.read(archive.data)
        _say(f"셀프 체크: {project.name} (이 폴더, 파일 {len(archive.files)}개 · 기록하지 않음, 배포 조건 아님)")
        steps = check_agent(files)
    else:
        server, name = _target(args)
        result = server.upload(f"/agents/{name}/validations", {"version": args.version})
        _say(f"셀프 체크: {name} ({result['source']} · 기록하지 않음, 배포 조건 아님)")
        steps = result["steps"]
    _print_steps({"steps": steps}, rules=True)
    ok = all(step["status"] != "failed" for step in steps)
    rules = [r for s in steps for r in s.get("rules") or []]
    counts = f"규칙 {len(rules)}개 중 통과 {sum(r['passed'] for r in rules)}"
    _say(f"  통과 ({counts}): 배포 전 평가는 aops evaluate (배포 요청 때도 자동으로 돈다)" if ok
         else f"  고칠 곳이 있습니다 ({counts}). ERROR는 배포 전 평가가 반려합니다. 규칙 설명: docs/validate.md")
    return 0 if ok else 1


def cmd_evaluate(args: argparse.Namespace) -> int:
    """The Gate: the evaluate Job checks the form again and evaluates quality; recorded, and deploy reuses a pass."""
    server, name = _target(args)
    run = server.request("POST", f"/agents/{name}/evaluations", body={"version": args.version})
    _say(f"평가 시작: {name} {run['version']} (evaluate Job, Gate)")
    run = _wait_evaluation(server, run["validation_run_id"])
    _print_steps(run)
    print_review(run.get("review"))
    for result in run.get("results") or []:
        if result["assessment"] != "GOOD":
            _say(f"    {result['assessment']} {result['question_id']} {(result.get('question') or '')[:50]} · "
                 f"{'; '.join(str(x) for x in result.get('reasons') or [])[:120]}")
    if run.get("failure_reason") and run["status"] != "failed":
        _say(f"  {run['failure_reason']}")
    _say(f"  평가 {run['status']}" + (": 같은 내용으로 배포를 요청하면 이 결과를 씁니다. 리포트는 승인자에게 갑니다" if run["status"] == "passed" else ""))
    return 0 if run["status"] == "passed" else 1


def _poll(server: Server, path: str, tries: int = 5) -> dict[str, Any]:
    """GET while waiting on a Job. A passing server error (restart, write conflict) is asked again."""
    for attempt in range(tries):
        try:
            return server.request("GET", path)
        except ServerError as error:
            if error.status < 500 or attempt == tries - 1:
                raise
            time.sleep(3)
    raise AssertionError("unreachable")


def _wait_evaluation(server: Server, run_id: str) -> dict[str, Any]:
    """Wait for the evaluate Job, with a line each time what it does changes (`[ 42%] 읽는 중: agent/...`)."""
    last, said = None, None
    while True:
        run = _poll(server, f"/evaluations/{run_id}")
        if run["status"] != last:
            _say(f"  평가 {run['status']}")
            last = run["status"]
        if run["status"] in DONE:
            return run
        try:
            progress = server.request("GET", f"/evaluations/{run_id}/progress")
        except (ServerError, ValueError):
            progress = None  # a server from before 0.1.0.dev24 has no progress
        if progress and progress.get("message") and progress["message"] != said:
            said = progress["message"]
            _say(f"  [{int(progress.get('percent') or 0):>3}%] {said}")
        time.sleep(3)


REVIEW_MARK = {"pass": "✓", "warn": "!", "fail": "✗", "na": "–", "unchecked": "?"}


def print_review(report: dict[str, Any] | None, full: bool = False) -> None:
    """The content review: verdict, summary, the checklist (and with `full`, every finding and the opinion)."""
    if not report:
        return
    cov = report.get("coverage") or {}
    prompts = ", ".join(f"{k} v{v}" for k, v in (report.get("prompts") or {}).items())
    _say(f"  내용 검토: {report['verdict']} (권고 {report['recommendation']}) · 파일 {cov.get('files_read')}/{cov.get('text_files')} 읽음 · "
         f"프롬프트 {prompts} · 모델 {report.get('model')}")
    _say(f"    요약: {report.get('summary')}")
    for item in report.get("items") or []:
        if item["status"] in ("pass", "na") and not full:
            continue
        _say(f"    {REVIEW_MARK.get(item['status'], '?')} {item['id']}: {item.get('reason') or ''}"[:400])
        for finding in (item.get("findings") or [])[: (10 if full else 2)]:
            where = f"{finding['file']}:{finding['line']}" if finding.get("line") else finding["file"]
            _say(f"        {where} {finding.get('issue') or ''}"[:300])
    if full:
        _say(f"    의견: {report.get('opinion')}")
    passed = sum(1 for i in report.get("items") or [] if i["status"] in ("pass", "na"))
    if not full and passed:
        _say(f"    (통과 {passed}개 항목 생략 · 전체: aops gates <gate ID> 또는 console 배포 요청 화면)")


def _print_steps(run: dict[str, Any], rules: bool = False) -> None:
    """One line per step; with `rules`, the rules to fix under it (✗ ERROR, ! WARN) with where to fix them."""
    for step in run.get("steps") or []:
        mark = {"passed": "✓", "skipped": "–", "warned": "!"}.get(step["status"], "✗")
        missed = [r for r in step.get("rules") or [] if not r.get("passed")]
        _say(f"  {mark} {step['name']}: {step.get('detail') or ''}" if not (rules and missed) else f"  {mark} {step['name']}")
        if rules:
            for r in missed:
                _say(f"      {'✗' if r.get('level') == 'ERROR' else '!'} {r['id']}: {r.get('message')} → {r.get('fix')}")


def cmd_deploy(args: argparse.Namespace) -> int:
    server, name = _target(args)
    if args.cancel:
        return _cancel(server, name)
    if getattr(args, "dev", False):
        return _dev_deploy(server, name)
    gate = server.request("POST", f"/agents/{name}/deploy-requests", body={"version": args.version, "reason": args.reason})
    _say(f"배포 요청: {name} {gate['version']} (변경 폭 {gate['upgrade_type']}, 평가 {gate['validation_policy_mode']}, "
         f"승인 {gate['approval_mode']})")
    seen: set[str] = set()
    pending_since: float | None = None
    while True:
        detail = _poll(server, f"/release-gates/{gate['gate_id']}")
        state = (detail["decision"], detail.get("deployment_status"))
        if state not in seen:
            seen.add(state)
            _report_gate(detail)
        if detail["decision"] in ("rejected", "canceled") or detail.get("deployment_status") in ("succeeded", "failed"):
            return 0 if detail.get("deployment_status") == "succeeded" else 1
        waiting_for_person = person_decides(detail)
        pending_since = (pending_since or time.time()) if waiting_for_person else None
        if waiting_for_person and (detail["approval_mode"] == "required" or detail.get("decision_reason")
                                   or time.time() - pending_since > 8):
            _say(f"  승인자에게 요청됨 (gate {detail['gate_id']}). 승인자: aops approve {detail['gate_id']} · "
                 f"반려: aops reject {detail['gate_id']} --reason <이유>")
            _say("  aops deploy를 다시 치면 이어서 보여 줍니다 · 취소: aops deploy --cancel")
            return 0
        time.sleep(3)



def _dev_deploy(server: Server, name: str) -> int:
    """`aops deploy --dev`: the dev app agent-bricks-<ID>-dev, no approval, with my own token."""
    row = server.request("POST", f"/agents/{name}/dev-deployments", body={})
    if row["status"] == "manual":
        _say(row.get("note") or "이 워크스페이스에서는 직접 만듭니다")
        for step in row.get("steps") or []:
            _say(f"  {step}")
        return 0
    _say(f"개발 배포: {row['app_name']} (앱을 켜고 올리는 중)")
    while True:
        time.sleep(5)
        app = server.request("GET", f"/agents/{name}/dev-app")
        last = app.get("last") or {}
        if last.get("status") in ("succeeded", "failed"):
            if last["status"] == "succeeded":
                _say(f"  개발 앱: {app.get('app_url') or app['app_name']}")
                return 0
            _say(f"  실패: {(last.get('detail') or {}).get('error')}")
            return 1


def person_decides(gate: dict[str, Any]) -> bool:
    """A person has to act: approval required/optional without auto approval, or a failed check under optional validation."""
    return gate["decision"] == "pending_approval" and (gate["approval_mode"] != "auto" or bool(gate.get("decision_reason")))


def _cancel(server: Server, agent_id: str) -> int:
    page = server.request("GET", f"/release-gates?agent_id={agent_id}")
    open_gates = [g for g in page["items"] if g["decision"] in ("validating", "pending_approval")]
    if not open_gates:
        _say(f"{agent_id}: 취소할 배포 요청이 없습니다")
        return 0
    gate = server.request("POST", f"/release-gates/{open_gates[0]['gate_id']}/cancel")
    _say(f"취소: {agent_id} {gate['version']} (gate {gate['gate_id']}, {gate['decision']})")
    return 0


def cmd_gates(args: argparse.Namespace) -> int:
    here = Project.find()
    server = Server(here if here.is_project else None)
    if args.gate_id:
        gate = server.request("GET", f"/release-gates/{args.gate_id}")
        _say(f"배포 요청 {gate['agent_id']} {gate['version']} (gate {gate['gate_id']}) · {gate['decision']} · 요청 {gate['requester']}")
        if gate.get("evaluation"):
            _print_steps(gate["evaluation"])
            print_review(gate["evaluation"].get("review"), full=True)
        else:
            _say("  평가 리포트가 없습니다 (평가 면제이거나 아직 평가 중)")
        return 0
    if args.mine:
        query = "?mine=true"
    elif args.agent:
        query = f"?agent_id={args.agent}"
    else:
        query = "?to_approve=true"
    rows = server.request("GET", f"/release-gates{query}")["items"]
    if not rows:
        _say("승인할 배포 요청이 없습니다" if query == "?to_approve=true" else "배포 요청이 없습니다")
        return 0
    _say(f"{'gate':<34} {'에이전트':<18} {'버전':<8} {'변경 폭':<8} {'상태':<17} 요청자")
    for g in rows:
        _say(f"{g['gate_id']:<34} {g['agent_id']:<18} {g['version']:<8} {g['upgrade_type']:<8} {g['decision']:<17} {g['requester']}")
        if g.get("decision_reason"):
            _say(f"{'':<34} └ {g['decision_reason']}")
    return 0


def cmd_approve(args: argparse.Namespace) -> int:
    here = Project.find()
    server = Server(here if here.is_project else None)
    detail = server.request("GET", f"/release-gates/{args.gate_id}")
    run = detail.get("evaluation") or {}
    if run:  # what the approver approves: the report, shown before the approval is sent with its run id
        _say(f"평가 리포트: {detail['agent_id']} {detail['version']} (평가 {run.get('status')}, validation_run_id {run['validation_run_id']})")
        print_review(run.get("review"))
    gate = server.request("POST", f"/release-gates/{args.gate_id}/approve",
                          body={"comment": args.comment, "validation_run_id": run.get("validation_run_id")})
    done = "운영을 내리고 보관함" if gate.get("action") == "archive" else "배포 Job 시작"
    state = done if gate["decision"] == "approved" else f"승인 {gate['approvals']}/{gate['required_approvals']}"
    _say(f"승인: {gate['agent_id']} {gate['version']} (gate {gate['gate_id']}) → {state}")
    return 0


def cmd_reject(args: argparse.Namespace) -> int:
    here = Project.find()
    gate = Server(here if here.is_project else None).request(
        "POST", f"/release-gates/{args.gate_id}/reject", body={"reason": args.reason})
    _say(f"반려: {gate['agent_id']} {gate['version']} (gate {gate['gate_id']}) · {gate.get('decision_reason') or ''}")
    return 0


def _report_gate(gate: dict[str, Any]) -> None:
    decision, deployment = gate["decision"], gate.get("deployment_status")
    if decision == "validating":
        _say("  Gate: evaluate Job으로 평가 중…")
    elif decision == "pending_approval":
        if gate.get("evaluation"):
            _print_steps(gate["evaluation"])
            print_review(gate["evaluation"].get("review"))
        if gate.get("decision_reason"):
            _say(f"  {gate['decision_reason']}")
        else:
            _say("  Gate 통과 → " + ("정책 자동 승인 중…" if gate["approval_mode"] == "auto" else "승인 대기 (승인자가 리포트를 보고 승인)"))
    elif decision == "approved" and deployment == "running":
        if gate.get("evaluation"):
            _print_steps(gate["evaluation"])
        who = gate.get("approved_by")
        _say(f"  승인됨 ({'정책 자동 승인' if who == 'policy:auto' else f'승인자 {who}' if who else '승인'}) → 배포 Job 실행 중…")
    elif deployment == "succeeded":
        _say(f"  운영 반영 완료: {gate['agent_id']} {gate['version']} (운영 대상이 이 버전으로 바뀌었습니다: 스킬은 UC Skill, 코드는 앱, 노코드는 운영용 Genie)")
    elif deployment == "failed":
        _say("  배포 실패: 서버 기록(deployments)을 확인하세요")
    elif decision == "rejected":
        _say(f"  반려: {gate.get('decision_reason') or ''}")


def cmd_promote(args: argparse.Namespace) -> int:
    project = Project.find()
    grants = Server(project).request("POST", f"/agents/{args.agent_id}/promote", body={"principals": args.to, "revoke": args.revoke})
    for grant in grants:
        verb = "부여" if grant["granted"] else "회수"
        _say(f"{grant['principal']}: {grant['permission']} {verb} ({grant['securable']})")
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    project = Project.find()
    params = f"?build_type={args.type.replace('-', '_')}" if args.type else ""
    page = Server(project).request("GET", f"/agents{params}")
    rows = page["items"]
    if not rows:
        _say("등록된 에이전트가 없습니다")
        return 0
    _say(f"{'에이전트':<22} {'종류':<8} {'운영 버전':<10} {'최신':<8} {'상태':<11} 담당")
    for row in rows:
        _say(f"{row['agent_id']:<22} {row['build_type']:<8} {row.get('production_version') or '-':<10} "
             f"{row.get('latest_version') or '-':<8} {row['lifecycle']:<11} {row['owner']}")
    return 0


def cmd_load(args: argparse.Namespace) -> int:
    here = Project.find()
    server = Server(here if here.is_project else None)
    info = server.request("POST", f"/agents/{args.agent_id}/load", body={"version": args.version})
    if not info["allowed"]:
        _say("이 에이전트를 가져올 권한이 없습니다. 담당자에게 promote를 요청하세요")
        return 1
    if info.get("link"):
        _say(f"{args.agent_id}: {info['link']}")
        return 0
    dest = Path(args.dir or args.agent_id).resolve()
    if dest.exists() and any(dest.iterdir()):
        raise ValueError(f"{dest}가 비어 있지 않습니다. --dir로 다른 폴더를 고르세요")
    data = server.request("GET", f"/agents/{args.agent_id}/versions/{info['version']}/archive", raw=True)
    files = package.unpack(data, dest, info["archive"]["sha256"])
    project = Project.load(dest)
    sync(project)
    _say(f"가져옴: {args.agent_id} {info['version']} → {dest} (파일 {len(files)}개, 해시 확인)")
    for folder in project.skill_folders():
        _say(f"  skill {folder.name}")
    _say(f'next: cd {dest} && aops run "<질문>"')
    return 0


def cmd_project(args: argparse.Namespace) -> int:
    """`aops project list|create|show|participants|archive|unarchive|policy` (dbx, through the aops server)."""
    here = Project.find()
    server = Server(here if here.is_project else None)
    action = args.project_action
    if action == "list":
        rows = server.request("GET", "/projects")
        if not rows:
            _say("프로젝트가 없습니다")
        for row in rows:
            mark = "" if row.get("known", True) else "  (찾은 폴더, 처음 쓸 때 등록)"
            state = " [보관]" if row.get("status") == "archived" else ""
            _say(f"{row['project_id']:<28} {row.get('display_name') or '':<20} {row['folder_path']}{state}{mark}")
            if row.get("warning"):
                _say(f"  ! {row['warning']}")
        return 0
    if action == "create":
        row = server.request("POST", "/projects", body={"project_id": args.project_id, "display_name": args.name,
                                                         "participants": args.participant})
        _say(f"만듦: {row['project_id']} → {row['folder_path']} (스키마 {row.get('schema_full_name')})")
        return 0
    if action == "show":
        row = server.request("GET", f"/projects/{args.project_id}")
        for key in ("project_id", "display_name", "folder_path", "workspace", "schema_full_name", "policy", "origin", "status"):
            _say(f"{key:<17} {row.get(key) or '-'}")
        return 0
    if action == "participants":
        if args.add or args.remove:
            rows = server.request("POST", f"/projects/{args.project_id}/participants", body={"add": args.add, "remove": args.remove})
        else:
            rows = server.request("GET", f"/projects/{args.project_id}/participants")
        for row in rows:
            members = f"  ({', '.join(row['members'])})" if row.get("members") else ""
            _say(f"{row['principal']:<36} {row['level']}{members}")
        return 0
    if action in ("archive", "unarchive"):
        row = server.request("POST", f"/projects/{args.project_id}/{action}")
        _say(f"{row['project_id']}: {'보관' if row['status'] == 'archived' else '사용 중'}")
        return 0
    if action == "policy":
        row = server.request("PUT", f"/projects/{args.project_id}/policy", body={"policy": args.policy, "allowed": args.allow or None})
        _say(f"{row['project_id']}: 기본 정책 {row.get('policy') or '조직 기본'} · 고를 수 있는 정책 {', '.join(row.get('allowed_policies') or [])}")
        return 0
    raise ValueError(action)


def add_commands(sub: argparse._SubParsersAction) -> dict[str, Any]:
    p = sub.add_parser("register", help="버전 저장: 조직용만 (dbx)")
    p.add_argument("--agent", help="이 폴더 대신 이 에이전트 (노코드: 개발용 Genie의 지금 정의)")
    p.add_argument("--version")
    p.add_argument("--bump", choices=["fix", "minor", "major"])
    p.add_argument("--note", "-m", help="등록 사유 (선택): 버전에 남고 Git 커밋 메시지의 제목이 된다")
    p.add_argument("--confirm-owner", action="store_true", help="지금 담당자: SPEC.md의 담당자·지정 승인자 변경을 반영")
    p.add_argument("--yes", "-y", action="store_true", help="바뀐 파일을 보고 묻지 않고 등록")
    p = sub.add_parser("archive", help="에이전트 보관 요청: 지우지 않음, 운영 중이면 승인 뒤 운영을 내림")
    p.add_argument("--agent", help="이 폴더 대신 이 에이전트")
    p.add_argument("--reason", help="보관 사유")
    p = sub.add_parser("unarchive", help="보관 풀기: 같은 에이전트로 이어 씀 (운영은 다시 배포 요청할 때까지 내려간 채)")
    p.add_argument("--agent", help="이 폴더 대신 이 에이전트")
    p = sub.add_parser("owner-change", help="확인을 기다리는 담당자·승인자 변경 보기·반영 (지금 담당자·관리자)")
    p.add_argument("--agent", help="이 폴더 대신 이 에이전트")
    q = p.add_mutually_exclusive_group()
    q.add_argument("--accept", action="store_true")
    q.add_argument("--decline", action="store_true")
    p = sub.add_parser("validate", help="셀프 체크: 형식 검사 (언제든, 기록 안 함, 배포 조건 아님)")
    p.add_argument("--agent", help="서버가 이 에이전트를 점검 (노코드: 개발용 Genie, 그 밖: 등록 버전). 없으면 이 폴더를 바로 점검")
    p.add_argument("--version", help="--agent와 함께: 점검할 등록 버전 (비우면 마지막)")
    p = sub.add_parser("evaluate", help="배포 전 평가 Gate: 형식 + 품질 평가 (evaluate Job, 기록, 배포 조건)")
    p.add_argument("--agent", help="이 폴더 대신 이 에이전트 (노코드는 지금 개발용 정의를 평가)")
    p.add_argument("--version", help="평가할 등록 버전 (비우면 마지막)")
    p = sub.add_parser("deploy", help="배포 요청 → 평가(Gate)·승인 → 운영 반영")
    p.add_argument("--agent", help="이 폴더 대신 이 에이전트 (노코드는 버전 없이: 개발용 정의를 스냅샷으로)")
    p.add_argument("--version")
    p.add_argument("--reason")
    p.add_argument("--cancel", action="store_true", help="진행 중인 배포 요청 취소 (요청자·담당 팀)")
    p.add_argument("--dev", action="store_true", help="코드 기반: 승인 없이 개발 앱 agent-bricks-<ID>-dev에 띄움 (내 토큰, 로컬 모드)")
    p = sub.add_parser("gates", help="배포 요청 목록 (기본: 내가 승인할 차례인 것). gate ID를 주면 그 요청의 평가 리포트")
    p.add_argument("gate_id", nargs="?", help="이 배포 요청의 평가 리포트(체크리스트·근거·의견)를 본다")
    p.add_argument("--mine", action="store_true", help="내가 낸 요청")
    p.add_argument("--agent", help="이 에이전트의 요청")
    p = sub.add_parser("approve", help="배포 요청 승인 (지정 승인자·승인 그룹, 요청자 본인 불가). 평가 리포트 요약을 보여 준 뒤 승인")
    p.add_argument("gate_id")
    p.add_argument("--comment")
    p = sub.add_parser("reject", help="배포 요청 반려 (승인 그룹, 요청자 본인 불가)")
    p.add_argument("gate_id")
    p.add_argument("--reason", required=True)
    p = sub.add_parser("promote", help="대상자 권한 부여")
    p.add_argument("agent_id")
    p.add_argument("--to", action="append", required=True, help="group:<계정 그룹> | user:<이메일> | sp:<application ID>")
    p.add_argument("--revoke", action="store_true")
    p = sub.add_parser("list", help="등록된 에이전트 목록")
    p.add_argument("--type", choices=["skill", "code", "no-code"])
    p = sub.add_parser("load", help="등록된 에이전트를 가져와 쓰기")
    p.add_argument("agent_id")
    p.add_argument("--version")
    p.add_argument("--dir")
    p = sub.add_parser("project", help="프로젝트: 조직용 에이전트를 묶는 폴더와 스키마 (dbx)")
    actions = p.add_subparsers(dest="project_action", required=True)
    actions.add_parser("list", help="프로젝트 목록 (Projects 루트 아래에서 찾은 폴더 포함)")
    q = actions.add_parser("create", help="새 프로젝트 (폴더·권한·스키마)")
    q.add_argument("project_id", help="영문 소문자로 시작, 3~63자. 권장 형식 proj-<조직>-<팀>-<식별자>")
    q.add_argument("--name", help="표시 이름 (한글 가능)")
    q.add_argument("--participant", action="append", default=[], help="편집 권한을 줄 사용자 이메일이나 group:<그룹>. 여러 번")
    q = actions.add_parser("show", help="프로젝트 보기")
    q.add_argument("project_id")
    q = actions.add_parser("participants", help="참여자 보기·더하기·빼기 (프로젝트 관리자·관리자)")
    q.add_argument("project_id")
    q.add_argument("--add", action="append", default=[])
    q.add_argument("--remove", action="append", default=[])
    for name, text in (("archive", "프로젝트 보관 (새 에이전트·배포 요청을 막음, 지우지 않음)"), ("unarchive", "보관 풀기")):
        q = actions.add_parser(name, help=text)
        q.add_argument("project_id")
    q = actions.add_parser("policy", help="프로젝트의 기본 정책과 고를 수 있는 정책 (프로젝트 관리자·관리자)")
    q.add_argument("project_id")
    q.add_argument("policy", nargs="?", help="기본 정책 이름. 비우면 조직 기본 정책")
    q.add_argument("--allow", action="append", help="에이전트가 고를 수 있는 정책 (여러 번). 비우면 지금 목록 그대로")
    return {"register": cmd_register, "owner-change": cmd_owner_change, "archive": cmd_archive, "unarchive": cmd_unarchive, "validate": cmd_validate, "evaluate": cmd_evaluate, "deploy": cmd_deploy, "gates": cmd_gates,
            "approve": cmd_approve, "reject": cmd_reject, "promote": cmd_promote,
            "list": cmd_list, "load": cmd_load, "project": cmd_project}


def run(handler: Any, args: argparse.Namespace) -> int:
    try:
        return handler(args)
    except ServerError as error:
        print(f"aops: {error} (HTTP {error.status})", file=sys.stderr)
        return 2
