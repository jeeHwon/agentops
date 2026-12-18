"""`aops-job`: the entry point of the evaluate (Gate) and deploy Lakeflow Jobs (python wheel task).

Each run prints what it checked or changed, so the Job run page shows the whole story: target, rules,
results and where the result is recorded.
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from .. import __version__
from .service import CHECK_RULES, Config, Service


def print_validation(run_id: str, registry: str, report: dict[str, Any]) -> None:
    say = lambda text="": print(text, flush=True)  # noqa: E731
    say("aops evaluate — 배포 전 평가 (Gate)")
    say(f"  에이전트    {report['agent_id']} {report['version']}  (validation_run_id {run_id})")
    if report.get("artifact_path"):
        say(f"  검사 대상   {report['artifact_path']}  (파일 {len(report['files'])}개, sha256 {(report['sha256'] or '')[:12]})")
    say(f"  실행 코드   aops_cli {__version__} · aops.dbx.service.Service.run_evaluation "
        "(형식: aops.validate, 내용 검토: aops.dbx.review, 품질: gate_eval)")
    for i, step in enumerate(report.get("steps") or [], 1):
        mark = {"passed": "✓", "skipped": "–", "warned": "!"}.get(step["status"], "✗")
        say(f"\n  [{i}] {step['name']:<8}{mark} {step.get('detail') or ''}" + ("  (승인자 판단, 반려 조건 아님)" if step.get("advisory") else ""))
        if step["name"] in CHECK_RULES:
            say(f"      규칙: {CHECK_RULES[step['name']]}")
        for rule in step.get("rules") or []:  # the self-check rules, one line each
            say(f"      {'✓' if rule['passed'] else '✗' if rule['level'] == 'ERROR' else '!'} {rule['id']:<30} {rule['level']:<5} {rule['message']}"
                + ("" if rule["passed"] else f"  → {rule['fix']}"))
        if step["name"] == "review" and report.get("review"):
            print_review(say, report["review"])
    if report.get("results"):
        say("\n  평가 문항")
        for r in report["results"]:
            say(f"    {r['assessment']:<12} {r['question_id']}  {(r.get('question') or '')[:60]}")
            if r["assessment"] != "GOOD":
                say(f"                 이유: {'; '.join(str(x) for x in r.get('reasons') or [])[:200]}")
    if report.get("files"):
        say("\n  검사한 파일")
        for rel in report["files"]:
            say(f"    {rel}")
    if report.get("reason"):
        say(f"\n  사유: {report['reason']}")
    say(f"\n결과: {report['status']} → {registry}.validation_runs (validation_run_id = '{run_id}', 리포트는 checks:review)"
        + (f", 문항별 {registry}.eval_results" if report.get("results") else ""))


def print_review(say: Any, review: dict[str, Any]) -> None:
    """The content review in the Job output: what was read, then the checklist with its evidence."""
    cov = review.get("coverage") or {}
    say(f"      프롬프트 {review.get('prompts')} · 모델 {review.get('model')} · 호출 {review.get('turns')}번 · "
        f"토큰 {review.get('tokens')} · {review.get('seconds')}초")
    say(f"      읽은 파일 {cov.get('files_read')}/{cov.get('text_files')} (줄 {cov.get('lines_read')}/{cov.get('lines_total')})"
        + (f" · 안 읽음 {', '.join(cov.get('unread') or [])}" if cov.get("unread") else ""))
    say(f"      요약: {review.get('summary')}")
    for item in review.get("items") or []:
        say(f"      [{item['status']:<9}] {item['id']}: {item.get('reason') or ''}"[:600])
        for finding in item.get("findings") or []:
            where = f"{finding['file']}:{finding['line']}" if finding.get("line") else finding["file"]
            say(f"                  {where}  {finding.get('issue') or ''}  «{(finding.get('excerpt') or '')[:120]}»")
    say(f"      의견({review.get('recommendation')}): {review.get('opinion')}")


def print_deploy(gate_id: str, registry: str, report: dict[str, Any]) -> None:
    say = lambda text="": print(text, flush=True)  # noqa: E731
    say("aops deploy — 운영 반영")
    say(f"  에이전트    {report['agent_id']} {report['version']}  (이전 운영 버전 {report.get('previous') or '없음'}, gate_id {gate_id})")
    say(f"  승인        {report.get('approval_mode') or '-'} · 요청 {report.get('requester')}")
    say(f"  버전 zip    {report.get('artifact_path')}  (승인 상태와 해시를 다시 확인함)")
    say(f"  실행 코드   aops_cli {__version__} · aops.dbx.service.Service.run_deploy")
    words = {"created": "새로 만들고 내용을 넣음", "updated": "내용을 이 버전으로 바꿈", "unchanged": "이미 이 버전이라 그대로"}
    if report.get("space_id"):  # no-code: the production Genie space
        say(f"\n  운영용 Genie {report['space_id']}: {words.get(report.get('space_action'), report.get('space_action'))} "
            f"(정의 해시 {'일치' if report.get('definition_match') else '불일치: 확인 필요'})  {report.get('space_url') or ''}")
        for grant in report.get("grants") or []:
            say(f"    CAN RUN {grant['principal']}: {'부여' if grant['granted'] else '실패 ' + grant.get('error', '')}")
    for skill in report.get("skills") or []:
        say(f"\n  UC Skill {skill['uc_name']}: {words.get(skill['action'], skill['action'])}")
        for rel in skill["files"]:
            say(f"    {rel}")
    for name in report.get("not_in_version") or []:
        say(f"\n  UC Skill {name}: 이 버전에는 없는 스킬 (지우지 않고 그대로 둠. 쓰던 사람은 이전 내용을 계속 받음)")
    git = report.get("git")
    if git:
        line = git.get("url") if git["status"] == "synced" else git.get("error")
        say(f"\n  Git production 브랜치: {git['status']} {line or ''} (실패해도 배포는 그대로)")
    say(f"\n결과: {report['status']} → {registry}.agent_production · deployments · agent_events")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="aops-job")
    parser.add_argument("--kind", choices=["evaluate", "validate", "deploy", "collect", "integrity"], required=True,
                        help="validate: the same as evaluate (Jobs made before 0.1.0.dev16) · collect: the trace collection")
    parser.add_argument("--id", required=True, help="validation_run_id (evaluate) or gate_id (deploy)")
    parser.add_argument("--registry", required=True)
    parser.add_argument("--warehouse", required=True)
    args = parser.parse_args(argv)
    service = Service(Config(registry=args.registry, warehouse_id=args.warehouse))
    if args.kind == "integrity":
        report = service.check_integrity()
        print(f"aops integrity — 무결성 점검: 운영 에이전트 {report['checked']}개", flush=True)
        for row in report["mismatch"]:
            print(f"  ✗ {row['agent_id']} {row['version']}: {row['status']} {json.dumps(row['detail'], ensure_ascii=False)[:300]}", flush=True)
        print(f"\n결과: run_id {report['run_id']} → {args.registry}.integrity_checks", flush=True)
        return 0
    if args.kind == "collect":
        try:
            recovery_errors = service.reconcile_jobs()
        except Exception as error:
            print(f"Job 상태 확인 실패 ({type(error).__name__})", flush=True)
            recovery_errors = 1
        report = service.collect_traces()
        print("aops collect — 트레이스 수집", flush=True)
        for source in report["sources"]:
            print(f"  {source['agent_id']:<28} {source['env']:<4} {source['experiment']}  +{source['added']}"
                  + (f"  ! {source['error']}" if source.get("error") else f"  ({source['note']})" if source.get("note") else ""), flush=True)
        print(f"\n결과: {report['added']}개 → {args.registry}.aops_traces", flush=True)
        return 1 if recovery_errors or (any(s.get("error") for s in report["sources"]) and not report["added"]) else 0
    if args.kind in ("evaluate", "validate"):
        report = service.run_evaluation(args.id)
        print_validation(args.id, args.registry, report)
        return 0 if report["status"] in ("passed", "failed", "stale") else 1  # a verdict; only an error fails the run
    report = service.run_deploy(args.id)
    print_deploy(args.id, args.registry, report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
