import io
import json
from types import SimpleNamespace

import pytest

from aops import package
from aops.evals import read_questions, usable

pytest.importorskip("databricks.sdk")  # the dbx extra

from aops.dbx import gate_eval, nocode  # noqa: E402
from aops.dbx.service import DEFAULT_POLICY, Caller, Config, Service, ServiceError  # noqa: E402

SPEC = "---\nagent_id: a\nname: a\nbuild_type: skill\nservice_criticality: low\ndata_sensitivity: internal\ndescription: 할인 계산\n---\n"
SKILL = "---\nname: discount\ndescription: 할인율을 물을 때 쓴다\n---\n\n10개 이상 5% 할인\n"
QUESTIONS = """# 평가셋
questions:
  - id: q1
    text: 10개면 할인율은?
    expected: 5%
  - id: q2
    text: "3개면?"
    guideline: 할인이 없다고 답한다
  - id: q3
    text: 여기에 질문을 적습니다
    expected: 이 질문의 정답으로 볼 답을 적습니다
  - id: q4
    text: 판정 기준이 없는 질문
"""


def skill_files(questions=QUESTIONS):
    files = {"SPEC.md": SPEC.encode(), "aops.toml": b'[project]\nname = "a"\n', "agent/instructions.md": "할인 도우미".encode(),
             "agent/skills/discount/SKILL.md": SKILL.encode()}
    if questions is not None:
        files["evals/questions.yaml"] = questions.encode()
    return files


def test_eval_set_reads_the_fixed_shape_and_skips_unjudgeable_questions():
    questions = read_questions(QUESTIONS)
    assert [q["id"] for q in questions] == ["q1", "q2", "q3", "q4"]
    assert questions[1]["text"] == "3개면?" and questions[1]["guideline"] == "할인이 없다고 답한다"
    assert [q["id"] for q in usable(questions)] == ["q1", "q2"]  # q3 is the template, q4 has no expected or guideline


def serving(answers, verdicts):
    """A workspace whose Unity Gateway answers chat completions (the answer model, then the judge)."""
    calls = []

    def do(method, path, body=None):
        assert method == "POST" and path == "/ai-gateway/mlflow/v1/chat/completions" and body["model"].startswith("system.ai.")
        messages = body["messages"]
        calls.append((body["model"], messages[0]["content"], messages[1]["content"]))
        text = verdicts.pop(0) if "판정만" in messages[0]["content"] else answers.pop(0)
        return {"choices": [{"message": {"role": "assistant", "content": text}}]}

    return SimpleNamespace(api_client=SimpleNamespace(do=do)), calls


def test_skill_evaluation_answers_with_the_skills_and_judges_against_the_expected_answer():
    w, calls = serving(["5% 할인입니다", "할인 없음"], ['{"verdict": "GOOD", "reason": "맞음"}', 'BAD: 틀림'])
    step, results = gate_eval.evaluate_skill(w, skill_files(), {"service_criticality": "low"}, {})
    assert "10개 이상 5% 할인" in calls[0][1] and "## 스킬 discount" in calls[0][1]  # the agent's skill is in the prompt
    assert [r["assessment"] for r in results] == ["GOOD", "BAD"]
    assert step["status"] == "failed" and step["metrics"]["accuracy"] == 0.5 and step["metrics"]["threshold"] == 0.8
    w, _ = serving(["5%", "없음"], ['{"verdict":"GOOD"}', '{"verdict":"GOOD"}'])
    assert gate_eval.evaluate_skill(w, skill_files(), {"service_criticality": "high"}, {})[0]["status"] == "passed"


def test_skill_evaluation_needs_a_real_eval_set():
    for questions in (None, "questions:\n  - id: q1\n    text: 여기에 질문을 적습니다\n    expected: x\n"):
        step, results = gate_eval.evaluate_skill(SimpleNamespace(), skill_files(questions), {}, {})
        assert step["status"] == "failed" and "평가셋이 없습니다" in step["detail"] and results == []


def test_policy_overrides_thresholds_and_models():
    config = gate_eval.settings({"evaluate": {"accuracy_min": {"low": 0.5}, "model": "m"}})
    assert config["accuracy_min"] == {"high": 0.9, "medium": 0.85, "low": 0.5} and config["model"] == "m"
    assert gate_eval.threshold(config, {"service_criticality": "nonsense"}) == (0.85, "medium")


def genie(states, results):
    from databricks.sdk.service.dashboards import EvaluationStatusType, GenieEvalAssessment

    def details(space, run, result_id):
        r = results[result_id]
        return SimpleNamespace(assessment=GenieEvalAssessment(r[1]), assessment_reasons=[],
                               expected_response=[SimpleNamespace(response="SELECT 1")], actual_response=[SimpleNamespace(response="SELECT 2")])

    return SimpleNamespace(genie=SimpleNamespace(
        genie_create_eval_run=lambda space: SimpleNamespace(eval_run_id="run1"),
        genie_get_eval_run=lambda space, run: SimpleNamespace(eval_run_status=EvaluationStatusType(states.pop(0) if len(states) > 1 else states[0])),
        genie_list_eval_results=lambda space, run, page_token=None: SimpleNamespace(next_page_token=None, eval_results=[
            SimpleNamespace(result_id=k, benchmark_question_id=v[0], question=f"질문 {v[0]}", benchmark_answer=None) for k, v in results.items()]),
        genie_get_eval_result_details=details))


def test_genie_benchmarks_count_accuracy_without_needs_review_and_catch_regressions():
    w = genie(["RUNNING", "DONE"], {"r1": ("b1", "GOOD"), "r2": ("b2", "GOOD"), "r3": ("b3", "NEEDS_REVIEW"), "r4": ("b4", "BAD")})
    step, results = gate_eval.evaluate_genie(w, "s", {"service_criticality": "low"}, {}, baseline={"b4": "GOOD"}, sleep=lambda s: None)
    assert step["metrics"]["accuracy"] == round(2 / 3, 3) and step["metrics"]["needs_review"] == 1
    assert step["metrics"]["regressions"] == 1 and "b4" in step["detail"] and step["status"] == "failed"
    assert results[0]["expected"] == "SELECT 1" and results[0]["generated"] == "SELECT 2"
    w = genie(["DONE"], {"r1": ("b1", "GOOD"), "r2": ("b2", "GOOD"), "r3": ("b3", "GOOD"), "r4": ("b4", "GOOD"), "r5": ("b5", "BAD")})
    step, _ = gate_eval.evaluate_genie(w, "s", {"service_criticality": "low"}, {}, baseline=None, sleep=lambda s: None)
    assert step["status"] == "passed" and "첫 배포" in step["detail"]  # 80% meets low


def test_genie_cancel_or_timeout_is_an_error_not_a_failure():
    with pytest.raises(gate_eval.EvaluationError):
        gate_eval.evaluate_genie(genie(["EVALUATION_CANCELLED"], {}), "s", {}, {}, sleep=lambda s: None)
    ticks = iter(range(0, 10_000, 1000))
    with pytest.raises(gate_eval.EvaluationError) as error:
        gate_eval.evaluate_genie(genie(["RUNNING"], {}), "s", {}, {"evaluate": {"timeout_sec": 2500}}, sleep=lambda s: None, clock=lambda: next(ticks))
    assert "2500초" in str(error.value)


# ── the Gate run and the self-check in the service ──────────────────────────

class Sql:
    def __init__(self):
        self.statements, self.atomics = [], []

    def table(self, name):
        return f"c.s.{name}"

    def run(self, statement, params=None):
        self.statements.append((statement, params or {}))
        return []

    def update(self, statement, params=None):
        return 1

    def one(self, statement, params=None):
        return None

    def atomic(self, statements):
        self.atomics.append(list(statements))


REVIEW = {"verdict": "pass", "recommendation": "approve", "summary": "문제 없음", "opinion": "승인해도 됩니다",
          "items": [{"id": "internal_info", "title": "사내 정보 없음", "status": "pass", "reason": "없음", "findings": []}],
          "coverage": {"files_total": 5, "text_files": 5, "files_read": 5, "unread": [], "binary": [], "lines_total": 9, "lines_read": 9, "partial": []},
          "prompts": {"common": 0, "skill": 0}, "model": "m", "turns": 2, "tokens": {"prompt": 1, "completion": 1}, "seconds": 1.0}


@pytest.fixture(autouse=True)
def canned_review(monkeypatch):
    """The content review is a model call: every Gate test gets this report unless it sets its own."""
    from aops.dbx import review

    monkeypatch.setattr(review, "review", lambda w, files, kind, prompts, policy, agent_id, **k: dict(REVIEW))


def gate_service(files, kind="skill"):
    data = package.build_entries([(r, d, 0o644) for r, d in files.items()]).data
    sha = package.files_sha256(list(files.items()))
    svc = object.__new__(Service)
    svc.config = Config("c.s", "wh")
    svc.sql = Sql()
    svc.w = SimpleNamespace(files=SimpleNamespace(download=lambda path: SimpleNamespace(contents=io.BytesIO(data))))
    svc.policy = lambda name=None: (1, dict(DEFAULT_POLICY))
    svc.settings = lambda: svc.policy()[1]  # tests keep settings and rules in one dict
    svc.agent = lambda a: {"agent_id": a, "build_type": kind, "owner": "dev@x.com", "owner_group": None, "spec": None}
    svc.version = lambda a, v: {"version": "1.0.0", "source_sha256": sha, "artifact_path": "/Volumes/c/s/a/1.0.0.zip"}
    run = {"validation_run_id": "r1", "agent_id": "a", "version": "1.0.0", "source_sha256": sha, "started_by": "dev@x.com",
           "steps": [], "checks": {}, "policy_version": 1}
    svc.evaluation = lambda run_id, results=False: dict(run)
    svc._event_statement = lambda agent_id, version, kind_, actor, detail=None: (f"EVENT {kind_}", detail)
    svc.active_prompts = lambda rows=None: {}
    return svc


def test_gate_runs_the_form_checks_then_the_evaluation_and_records_each_question(monkeypatch):
    svc = gate_service(skill_files())
    monkeypatch.setattr(gate_eval, "evaluate_skill", lambda w, files, spec, policy, **k: (
        {"name": "evaluate", "status": "passed", "detail": "정확도 100%"},
        [{"question_id": "q1", "question": "10개면?", "assessment": "GOOD", "reasons": ["맞음"], "expected": "5%", "generated": "5%"}]))
    report = svc.run_evaluation("r1")
    assert [s["name"] for s in report["steps"]] == ["format", "config", "instructions", "skills", "evals", "secrets", "review", "evaluate", "record"] and report["status"] == "passed"
    statements = [s for s, _ in svc.sql.atomics[0]]
    assert any(s.startswith("INSERT INTO c.s.eval_results") for s in statements) and "EVENT evaluate" in statements
    update = svc.sql.atomics[0][0][1]
    assert update["checks"]["review"]["verdict"] == "pass" and report["review"]["summary"] == "문제 없음"  # the approver's report is kept


def test_review_and_quality_findings_go_to_the_approver_and_stop_auto_approval(monkeypatch):
    from aops.dbx import review

    svc = gate_service(skill_files())
    failing = {**REVIEW, "verdict": "fail", "items": [{**REVIEW["items"][0], "status": "fail"}]}
    monkeypatch.setattr(review, "review", lambda *a, **k: failing)
    monkeypatch.setattr(gate_eval, "evaluate_skill", lambda w, files, spec, policy, **k: ({"name": "evaluate", "status": "failed", "detail": "정확도 50%"}, []))
    report = svc.run_evaluation("r1")
    steps = {s["name"]: s for s in report["steps"]}
    assert report["status"] == "passed"  # advisory: not rejected by the Gate itself
    assert steps["review"]["status"] == "failed" and steps["review"]["advisory"] and steps["evaluate"]["advisory"]
    svc.evaluation = lambda run_id, results=False: {"steps": report["steps"]}
    assert svc._flagged("r1") == "승인자 판단 필요: 내용 검토 부적합, 품질 평가 기준 미달 (리포트 확인)"


def test_a_review_that_cannot_run_goes_to_the_approver(monkeypatch):
    from aops.dbx import review

    def broken(*a, **k):
        raise review.ReviewError("검토 모델을 부르지 못했습니다")

    monkeypatch.setattr(review, "review", broken)
    monkeypatch.setattr(gate_eval, "evaluate_skill", lambda w, files, spec, policy, **k: ({"name": "evaluate", "status": "passed", "detail": "ok"}, []))
    svc = gate_service(skill_files())
    report = svc.run_evaluation("r1")
    step = next(s for s in report["steps"] if s["name"] == "review")
    assert report["status"] == "passed" and step["status"] == "failed" and step["advisory"] and "검토 모델" in step["detail"]
    assert svc.sql.atomics[0][0][1]["checks"]["review_error"] == "검토 모델을 부르지 못했습니다"
    svc.evaluation = lambda run_id, results=False: {"steps": report["steps"]}
    assert svc._flagged("r1") == "승인자 판단 필요: 내용 검토를 하지 못함 (리포트 확인)"  # never auto-approved


def test_any_failure_of_the_review_is_still_the_approvers_call(monkeypatch):
    from aops.dbx import review

    def odd(*a, **k):
        raise ValueError("bad tool argument")

    monkeypatch.setattr(review, "review", odd)
    monkeypatch.setattr(gate_eval, "evaluate_skill", lambda w, files, spec, policy, **k: ({"name": "evaluate", "status": "passed", "detail": "ok"}, []))
    svc = gate_service(skill_files())
    report = svc.run_evaluation("r1")
    step = next(s for s in report["steps"] if s["name"] == "review")
    assert report["status"] == "passed" and step["status"] == "failed" and step["advisory"]  # not an error that rejects
    assert svc.sql.atomics[0][0][1]["checks"]["review_error"] == "ValueError: bad tool argument"


def test_the_reviewer_asking_for_changes_also_needs_a_person():
    svc = gate_service(skill_files())
    svc.evaluation = lambda run_id, results=False: {"steps": [
        {"name": "review", "status": "passed", "advisory": True, "verdict": "pass", "recommendation": "reject"},
        {"name": "evaluate", "status": "passed", "advisory": True}]}
    assert svc._flagged("r1") == "승인자 판단 필요: 검토 모델 권고 reject (리포트 확인)"
    svc.evaluation = lambda run_id, results=False: {"steps": [{"name": "review", "status": "warned", "advisory": True, "recommendation": "approve"}]}
    assert svc._flagged("r1") is None


def test_only_evaluations_with_a_report_are_reused():
    from aops.dbx.service import WITH_REVIEW

    svc = gate_service(skill_files())
    asked = []
    svc.sql.run = lambda statement, params=None: asked.append(statement) or [
        {"validation_run_id": "old", "prompts": '{"common": 1, "skill": 1}'}, {"validation_run_id": "now", "prompts": '{"common": 2, "skill": 1, "policy": 9}'}]
    svc.active_prompts = lambda: {"common": {"version": 2}, "skill": {"version": 1}}
    assert svc._passed_evaluation("a", "1.0.0", 1)["validation_run_id"] == "now"  # the admin's prompts changed since "old"
    assert WITH_REVIEW in asked[0] and "checks:review IS NOT NULL" in WITH_REVIEW


def test_gate_does_not_spend_on_evaluation_when_the_form_fails(monkeypatch):
    files = skill_files()
    files["SPEC.md"] = SPEC.replace("service_criticality: low", "service_criticality: huge").encode()
    svc = gate_service(files)
    monkeypatch.setattr(gate_eval, "evaluate_skill", lambda *a, **k: pytest.fail("evaluated a malformed agent"))
    report = svc.run_evaluation("r1")
    evaluate = next(s for s in report["steps"] if s["name"] == "evaluate")
    assert evaluate["status"] == "skipped" and report["status"] == "failed"


def test_code_agents_skip_the_quality_step_for_now():
    files = {"SPEC.md": SPEC.replace("build_type: skill", "build_type: code").encode(), "aops.toml": b'[project]\nname = "a"\ntype = "code"\n',
             "agent/agent.py": b"agent = None\n",
             "agent.toml": b'[agent]\nframework = "openai"\nserver = "agentbricks"\n', "app.yaml": b"command: []\n",
             "pyproject.toml": b"[project]\nname='a'\n", "uv.lock": b""}
    report = gate_service(files, kind="code").run_evaluation("r1")
    evaluate = next(s for s in report["steps"] if s["name"] == "evaluate")
    assert evaluate["status"] == "skipped" and "다음 단계" in evaluate["detail"]


def test_no_code_gate_runs_benchmarks_on_the_dev_space_then_integrity(monkeypatch):
    spec = SPEC.replace("build_type: skill", "build_type: no_code")
    definition = nocode.initial_space(["main.s.t"], "질문")
    files = nocode.bundle("a", spec, definition)
    svc = gate_service(files, kind="no_code")
    svc.version = lambda a, v: None  # a snapshot: no version yet
    svc.genie_agent = lambda a: {"dev_space_id": "dev1"}
    svc._eval_baseline = lambda a: None
    asked = []
    monkeypatch.setattr(gate_eval, "evaluate_genie", lambda w, space, spec_, policy, baseline, **k: (
        asked.append(space) or {"name": "evaluate", "status": "passed", "detail": "ok"}, []))
    monkeypatch.setattr(nocode, "check_steps", lambda files_, policy, lookup=None: [{"name": "format", "status": "passed", "detail": ""},
                                                                       {"name": "definition", "status": "passed", "detail": ""}])
    svc.integrity_step = lambda agent_id, files_: {"name": "integrity", "status": "passed", "detail": ""}
    svc._dev_definition = lambda genie_: definition
    report = svc.run_evaluation("r1")
    assert asked == ["dev1"] and [s["name"] for s in report["steps"]] == ["format", "definition", "review", "evaluate", "integrity", "record"]

    # a registered version whose content is still the dev definition: the benchmarks speak for it
    sha = package.files_sha256(list(files.items()))
    svc.version = lambda a, v: {"version": "1.1.0", "source_sha256": sha, "artifact_path": "/Volumes/c/s/a/1.1.0.zip"}
    asked.clear()
    assert svc.run_evaluation("r1")["status"] == "passed" and asked == ["dev1"]
    # an older version than the dev definition: not benchmarked, reported as skipped
    svc._dev_definition = lambda genie_: nocode.initial_space(["main.s.other"], "질문")
    asked.clear()
    report = svc.run_evaluation("r1")
    evaluate = next(s for s in report["steps"] if s["name"] == "evaluate")
    assert asked == [] and evaluate["status"] == "skipped" and "integrity" not in [s["name"] for s in report["steps"]]


def test_self_check_reads_an_upload_and_records_nothing():
    files = skill_files()
    svc = gate_service(files)
    svc.agent = lambda a: None  # not registered yet: an upload still works
    data = package.build_entries([(r, d, 0o644) for r, d in files.items()]).data
    result = svc.self_check(Caller("dev@x.com"), "a", data=data)
    assert result["status"] == "passed" and [s["name"] for s in result["steps"]] == ["format", "config", "instructions", "skills", "evals", "secrets"]
    assert svc.sql.statements == [] and svc.sql.atomics == []
    with pytest.raises(ServiceError) as error:
        svc.self_check(Caller("dev@x.com"), "a")  # nothing to check and nothing registered
    assert error.value.status == 404


def test_self_check_of_a_registered_version_is_for_owners():
    svc = gate_service(skill_files())
    with pytest.raises(ServiceError) as error:
        svc.self_check(Caller("other@x.com"), "a", version="1.0.0")
    assert error.value.status == 403
    assert svc.self_check(Caller("dev@x.com"), "a", version="1.0.0")["source"] == "등록 버전 1.0.0"


def test_cli_validate_checks_the_folder_without_a_server(tmp_path, monkeypatch, capsys):
    from aops import init
    from aops.cli import main

    init.create(tmp_path, "fresh", edition="dbx")
    monkeypatch.chdir(tmp_path / "fresh")
    monkeypatch.delenv("AOPS_SERVER", raising=False)
    assert main(["validate"]) == 1  # the untouched template
    out = capsys.readouterr().out
    assert "기록하지 않음" in out and "✗ skills" in out


def test_old_jobs_still_run_the_gate(monkeypatch):
    from aops.dbx import jobs

    ran = []
    monkeypatch.setattr(jobs, "Service", lambda config: SimpleNamespace(run_evaluation=lambda run_id: ran.append(run_id) or {
        "agent_id": "a", "version": "1", "status": "passed", "steps": [], "files": [], "results": []}))
    assert jobs.main(["--kind", "validate", "--id", "r9", "--registry", "c.s", "--warehouse", "w"]) == 0
    assert ran == ["r9"]
    assert json.loads(json.dumps(gate_eval.DEFAULTS))["max_regressions"] == 0


def test_model_names_are_unity_gateway_model_services():
    from aops.dbx.models import service_name

    assert service_name("databricks-claude-sonnet-4-6") == "system.ai.claude-sonnet-4-6"  # a policy from before
    assert service_name("claude-sonnet-5-5") == "system.ai.claude-sonnet-5-5"
    assert service_name("system.ai.claude-opus-5-5") == "system.ai.claude-opus-5-5"
    assert service_name("main.models.my-service") == "main.models.my-service"


def test_pinned_policy_is_used_even_when_the_active_one_changes():
    svc = gate_service(skill_files())
    svc.policy_for = lambda agent: pytest.fail("must use the request's policy")
    svc._job = lambda kind: 42
    svc._dispatch = lambda *args: None
    svc._start_run(Caller("dev@x.com"), "a", "1.0.0", "sha", policy_version=3)
    assert svc.sql.atomics[0][0][1]["p"] == 3


def test_policy_mismatch_rejects_even_an_otherwise_passing_evaluation():
    svc = gate_service(skill_files())
    svc.gate = lambda g: dict(gate_id=g, agent_id="a", version="1.0.0", validation_run_id="r1",
                              decision="validating", policy_version="3", validation_policy_mode="optional")
    svc.evaluation = lambda r: dict(status="passed", validation_run_id=r, policy_version=4)
    svc._after_gate = lambda *args: pytest.fail("policy changed")
    events = []
    svc.event = lambda *args: events.append(args)
    svc.advance("g")
    assert events[0][2] == "gate_rejected" and events[0][-1]["validation"] == "stale"


def test_skipped_genie_benchmark_needs_review_and_cannot_be_reused():
    svc = gate_service(skill_files(), "no_code")
    steps = [{"name": "evaluate", "status": "skipped", "advisory": True}]
    svc.evaluation = lambda r: {"agent_id": "a", "steps": steps}
    assert "벤치마크 미실행" in svc._flagged("r1")
    svc.sql.run = lambda *a: [{"validation_run_id": "r1", "steps": json.dumps(steps)}]
    assert svc._passed_evaluation("a", "1.0.0", 1) is None


def test_skipped_run_does_not_erase_the_production_regression_baseline():
    import sqlite3

    svc = gate_service(skill_files(), "no_code")
    svc.production = lambda agent_id: {"current_version": "1.0.0"}
    svc.version = lambda *args: {"source_sha256": "prod"}
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.executescript("""
        CREATE TABLE validation_runs(validation_run_id, agent_id, source_sha256, status, started_at);
        CREATE TABLE eval_results(validation_run_id, question_id, assessment);
        INSERT INTO validation_runs VALUES
          ('first', 'a', 'prod', 'passed', 1), ('real', 'a', 'prod', 'passed', 2),
          ('skipped', 'a', 'prod', 'passed', 3), ('other', 'a', 'dev', 'passed', 4);
        INSERT INTO eval_results VALUES ('first', 'q', 'BAD'), ('real', 'q', 'GOOD'), ('other', 'q', 'BAD');
    """)
    svc.sql.table = lambda name: name
    svc.sql.run = db.execute
    try:
        assert svc._eval_baseline("a") == {"q": "GOOD"}
    finally:
        db.close()
