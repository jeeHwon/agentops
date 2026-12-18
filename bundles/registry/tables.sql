-- aops 레지스트리·승인 테이블 (확정 구성)
-- 세 종류 에이전트(스킬·코드·노코드)의 버전, 검사, 배포 심사·승인, 배포, 운영 포인터, 권한·가져오기 이력, 관리자 정책.
-- 값 규약: 열거형은 영문 소문자 코드(한글 라벨은 화면·뷰), 고정 구조는 STRUCT, 가변 구조는 VARIANT,
--          ID는 uuid4().hex, 해시는 sha256 16진수 64자리, 사람은 계정 이메일(서비스 주체는 application ID), 시각은 UTC.
-- 쓰기는 aops 서비스 주체(aops 서버, validate·배포 Job)만 한다. 사람에게는 조회 권한만 준다.
-- __SCHEMA__ 는 실행할 때 <catalog>.<schema> 로 바뀐다. 다시 실행해도 된다 (IF NOT EXISTS).
-- 모든 테이블은 catalog commits를 켠다. 여러 테이블을 BEGIN ATOMIC 한 트랜잭션으로 바꾸려면 필요하다.
-- PRIMARY KEY는 Unity Catalog 정보용 제약이라 강제되지 않는다. 허용 값은 CHECK로 강제한다.
-- 카탈로그는 미리 있어야 한다(저장 위치는 조직이 정함). 스키마는 없으면 만든다.

CREATE SCHEMA IF NOT EXISTS __SCHEMA__ COMMENT 'aops 레지스트리: 에이전트 버전·평가·배포 심사·승인·배포·정책. 쓰기는 aops 서비스 주체만';

CREATE TABLE IF NOT EXISTS __SCHEMA__.policies (
  policy_version INT NOT NULL COMMENT '정책 버전. 1부터 1씩 늘어난다',
  status STRING NOT NULL COMMENT '정책 상태. active(지금 적용, 하나만) | retired(이전 정책)',
  body VARIANT NOT NULL COMMENT '정책 내용. 검증 방식(validation_mode), 승인 방식(approval_mode), 승인 그룹, 보안 등급 등',
  created_by STRING NOT NULL COMMENT '정책을 올린 관리자',
  created_at TIMESTAMP NOT NULL COMMENT '정책을 올린 시각 (UTC)',
  CONSTRAINT policies_pk PRIMARY KEY (policy_version)
)
COMMENT '정책과 설정. 정책은 이름마다(default·관리자가 만든 이름) 버전이 쌓이고 프로젝트에 지정한다. _settings 행은 설치 전체의 설정. 버전 번호는 모든 이름에 걸쳐 하나씩 는다'
TBLPROPERTIES ('delta.feature.catalogManaged' = 'supported');

CREATE TABLE IF NOT EXISTS __SCHEMA__.review_prompts (
  kind STRING NOT NULL COMMENT '프롬프트 종류. common(모든 에이전트) | skill | code | no_code',
  prompt_version INT NOT NULL COMMENT '종류별 버전. 1부터 1씩 늘어난다 (행이 없으면 aops에 든 기본 프롬프트가 버전 0)',
  status STRING NOT NULL COMMENT 'active(지금 씀, 종류마다 하나) | retired(이전 버전)',
  body STRING NOT NULL COMMENT '프롬프트 본문 (Markdown). ## 체크리스트 아래 - <id>: <통과 조건> 줄이 리포트 항목이 된다',
  note STRING COMMENT '바꾼 이유',
  created_by STRING NOT NULL COMMENT '올린 관리자',
  created_at TIMESTAMP NOT NULL COMMENT '올린 시각 (UTC)',
  CONSTRAINT review_prompts_pk PRIMARY KEY (kind, prompt_version)
)
COMMENT '배포 전 평가(Gate)의 내용 검토 프롬프트. 관리자가 console 정책 화면에서 고치면 새 버전이 생기고, 평가 기록에 쓴 버전이 남는다'
TBLPROPERTIES ('delta.feature.catalogManaged' = 'supported');

CREATE TABLE IF NOT EXISTS __SCHEMA__.agents (
  agent_id STRING NOT NULL COMMENT '에이전트 ID. 소문자·숫자·하이픈 (SPEC agent_id)',
  name STRING NOT NULL COMMENT '표시 이름',
  description STRING COMMENT '한 줄 설명',
  build_type STRING NOT NULL COMMENT '종류. skill | code | no_code',
  owner STRING NOT NULL COMMENT '담당자. 비어 있으면 처음 등록한 사람',
  owner_group STRING COMMENT '담당 팀 (계정 그룹)',
  service_criticality STRING NOT NULL COMMENT '서비스 중요도. low | medium | high',
  data_sensitivity STRING NOT NULL COMMENT '데이터 민감도. public | internal | confidential | personal',
  security_level STRING NOT NULL COMMENT '보안 등급. 관리자 정책의 등급 목록 코드 (기본 general | important | secret)',
  lifecycle STRING NOT NULL COMMENT '수명 단계. registered(등록됨) | production(운영 중) | archived(보관)',
  spec VARIANT COMMENT '마지막 등록 때의 SPEC.md 항목',
  created_by STRING NOT NULL COMMENT '처음 등록한 사람',
  created_at TIMESTAMP NOT NULL COMMENT '처음 등록한 시각 (UTC)',
  updated_at TIMESTAMP NOT NULL COMMENT '마지막으로 바뀐 시각 (UTC)',
  CONSTRAINT agents_pk PRIMARY KEY (agent_id)
)
COMMENT '에이전트 마스터. 첫 register(노코드는 첫 배포)가 만들고 deploy가 운영 상태를 바꾼다'
TBLPROPERTIES ('delta.feature.catalogManaged' = 'supported');

CREATE TABLE IF NOT EXISTS __SCHEMA__.genie_agents (
  agent_id STRING NOT NULL COMMENT '에이전트 ID',
  dev_space_id STRING COMMENT '개발용 Genie Agent의 space ID',
  prod_space_id STRING COMMENT '운영용 Genie Agent의 space ID (첫 배포 때 채운다)',
  folder_path STRING COMMENT 'aops가 만든 에이전트 폴더 (서비스 주체 권한이 이 폴더에서 상속된다)',
  consumer_group STRING COMMENT '공개 그룹 (배포 때 CAN RUN을 준다)',
  warehouse_id STRING COMMENT 'Genie Agent가 쓰는 SQL warehouse',
  updated_at TIMESTAMP NOT NULL COMMENT '마지막으로 바뀐 시각 (UTC)',
  CONSTRAINT genie_agents_pk PRIMARY KEY (agent_id)
)
COMMENT '노코드(Genie Agent) 에이전트의 개발용·운영용 스페이스와 공개 그룹'
TBLPROPERTIES ('delta.feature.catalogManaged' = 'supported');

CREATE TABLE IF NOT EXISTS __SCHEMA__.agent_versions (
  agent_id STRING NOT NULL COMMENT '에이전트 ID',
  version STRING NOT NULL COMMENT '버전 (최초 1.0.0)',
  status STRING NOT NULL COMMENT '버전 상태. registered | production(지금 운영) | retired(이전 운영)',
  source_sha256 STRING COMMENT '버전 zip 안 파일 내용의 해시 (고등급은 NULL)',
  artifact_path STRING COMMENT '에이전트 볼륨의 버전 zip 경로 (/Volumes/.../<agent_id>/<version>.zip)',
  size_bytes BIGINT COMMENT '버전 zip 크기',
  skills_sha256 STRING COMMENT '스킬 통합 해시 (별칭:해시 줄을 별칭 순으로)',
  harness STRING COMMENT '기본 하네스 (claude | codex)',
  uc_model_version INT COMMENT 'UC registered model 버전 (코드 에이전트)',
  spec VARIANT COMMENT '이 버전의 SPEC.md 항목',
  registered_by STRING NOT NULL COMMENT '등록한 사람',
  registered_at TIMESTAMP NOT NULL COMMENT '등록한 시각 (UTC)',
  note STRING COMMENT '등록 사유 (선택, 등록할 때 적음). Git 커밋 메시지의 제목에도 들어간다',
  CONSTRAINT agent_versions_pk PRIMARY KEY (agent_id, version)
)
COMMENT '저장된 버전. 등록된 버전의 내용은 바꾸지 않는다 (zip은 한 번만 쓴다)'
TBLPROPERTIES ('delta.feature.catalogManaged' = 'supported');

CREATE TABLE IF NOT EXISTS __SCHEMA__.agent_version_skills (
  agent_id STRING NOT NULL COMMENT '에이전트 ID',
  version STRING NOT NULL COMMENT '버전',
  skill_alias STRING NOT NULL COMMENT '에이전트 안의 스킬 이름 (폴더 이름)',
  uc_name STRING COMMENT 'Unity Gateway Skills 이름 (<catalog>.<schema>.<agent_id>__<별칭>). 게시를 건너뛰면 NULL',
  skill_sha256 STRING NOT NULL COMMENT '스킬 폴더 해시',
  source STRING NOT NULL COMMENT '원천 (에이전트 안 경로 또는 공용 스킬 UC 이름)',
  publication_mode STRING NOT NULL COMMENT 'agent(에이전트 전용) | shared_reference(공용 스킬 참조)',
  CONSTRAINT agent_version_skills_pk PRIMARY KEY (agent_id, version, skill_alias)
)
COMMENT '버전별 스킬과 UC Skill 이름·해시'
TBLPROPERTIES ('delta.feature.catalogManaged' = 'supported');

CREATE TABLE IF NOT EXISTS __SCHEMA__.validation_runs (
  validation_run_id STRING NOT NULL COMMENT '검사 실행 ID',
  agent_id STRING NOT NULL COMMENT '에이전트 ID',
  version STRING COMMENT '검사한 버전 (노코드는 배포 때 정해져 NULL일 수 있다)',
  source_sha256 STRING COMMENT '검사한 내용의 해시',
  policy_version INT NOT NULL COMMENT '검사에 쓴 정책 버전',
  mode STRING NOT NULL COMMENT 'job(조직 검사, 배포 근거) | local(참고용)',
  status STRING NOT NULL COMMENT 'queued | running | passed | failed | stale(점검 중 정의가 바뀜) | error',
  steps VARIANT COMMENT '단계별 결과 [{name, status, detail}]',
  checks VARIANT COMMENT '판정 근거: review(내용 검토 리포트: 항목별 판정·근거·의견, 읽은 파일, 프롬프트 버전, 모델) 등',
  failure_reason STRING COMMENT '실패·오류 사유',
  job_run_id BIGINT COMMENT 'validate Job 실행 ID',
  started_by STRING NOT NULL COMMENT '검사를 요청한 사람',
  started_at TIMESTAMP NOT NULL COMMENT '시작 시각 (UTC)',
  ended_at TIMESTAMP COMMENT '끝난 시각 (UTC)',
  CONSTRAINT validation_runs_pk PRIMARY KEY (validation_run_id)
)
COMMENT '배포 전 평가(Gate, aops evaluate) 실행: 형식 검사(셀프 체크 규칙), 내용 검토(agentic), 품질 평가. 승인자가 보는 리포트가 checks에 남는다. 배포 요청이 같은 내용·정책의 passed 행을 요구한다. 셀프 체크(aops validate)는 남기지 않는다'
TBLPROPERTIES ('delta.feature.catalogManaged' = 'supported');

CREATE TABLE IF NOT EXISTS __SCHEMA__.eval_results (
  validation_run_id STRING NOT NULL COMMENT '검사 실행 ID',
  agent_id STRING NOT NULL COMMENT '에이전트 ID',
  question_id STRING NOT NULL COMMENT '문항 ID (노코드는 벤치마크 문항 ID)',
  question STRING COMMENT '질문',
  assessment STRING COMMENT '판정 (GOOD | BAD | NEEDS_REVIEW 등)',
  reasons VARIANT COMMENT '판정 이유',
  expected STRING COMMENT '정답 (노코드는 정답 SQL)',
  generated STRING COMMENT '생성 결과 (노코드는 생성 SQL)',
  created_at TIMESTAMP NOT NULL COMMENT '기록 시각 (UTC)',
  CONSTRAINT eval_results_pk PRIMARY KEY (validation_run_id, question_id)
)
COMMENT '평가(Gate)의 문항별 결과: 스킬은 평가셋 질문, 노코드는 Genie 벤치마크. 운영 버전의 결과가 다음 평가의 회귀 기준이 된다'
TBLPROPERTIES ('delta.feature.catalogManaged' = 'supported');

CREATE TABLE IF NOT EXISTS __SCHEMA__.release_gates (
  gate_id STRING NOT NULL COMMENT '배포 심사 요청 ID',
  agent_id STRING NOT NULL COMMENT '에이전트 ID',
  version STRING COMMENT '배포할 버전 (노코드는 배포 성공 때 정해진다)',
  requester STRING NOT NULL COMMENT '요청한 사람',
  reason STRING COMMENT '요청 사유',
  requested_at TIMESTAMP NOT NULL COMMENT '요청 시각 (UTC)',
  upgrade_type STRING COMMENT '운영 버전 대비 변경 폭. initial | major | minor | patch | rollback',
  policy_version INT NOT NULL COMMENT '심사에 쓴 정책 버전',
  validation_policy_mode STRING NOT NULL COMMENT '정책의 검증 방식. mandatory | optional | exempt',
  validation_run_id STRING COMMENT '근거 검사 실행',
  approval_mode STRING NOT NULL COMMENT '정책의 승인 방식. required | optional | auto',
  approval_channel STRING NOT NULL COMMENT '결재 채널. console | external',
  required_approvals INT NOT NULL COMMENT '필요한 승인 수',
  itsm_ticket_id STRING COMMENT '외부 결재 티켓 번호 (외부 결재 확장)',
  itsm_ticket_url STRING COMMENT '외부 결재 티켓 주소',
  decision STRING NOT NULL COMMENT '심사 상태. validating | pending_approval | approved | rejected | canceled',
  decision_reason STRING COMMENT '반려 사유 등',
  deployment_id STRING COMMENT '승인 뒤 배포 Job이 만든 배포',
  updated_at TIMESTAMP NOT NULL COMMENT '마지막으로 바뀐 시각 (UTC)',
  CONSTRAINT release_gates_pk PRIMARY KEY (gate_id)
)
COMMENT '배포 심사 요청 (aops deploy). Gate(검사)와 승인을 거쳐 배포 Job으로 이어진다'
TBLPROPERTIES ('delta.feature.catalogManaged' = 'supported');

CREATE TABLE IF NOT EXISTS __SCHEMA__.approvals (
  approval_id STRING NOT NULL COMMENT '결재 ID',
  gate_id STRING NOT NULL COMMENT '배포 심사 요청 ID',
  approver STRING NOT NULL COMMENT '결재한 사람. 정책의 자동 승인은 policy:auto',
  decision STRING NOT NULL COMMENT 'approve | reject',
  comment STRING COMMENT '의견',
  channel STRING NOT NULL COMMENT 'console | external | policy',
  decided_at TIMESTAMP NOT NULL COMMENT '결재 시각 (UTC)',
  CONSTRAINT approvals_pk PRIMARY KEY (approval_id)
)
COMMENT '결재 이력. 추가만 하고 고치지 않는다'
TBLPROPERTIES ('delta.feature.catalogManaged' = 'supported');

CREATE TABLE IF NOT EXISTS __SCHEMA__.deployments (
  deployment_id STRING NOT NULL COMMENT '배포 ID',
  gate_id STRING COMMENT '배포 심사 요청 ID (개인 시험 배포는 NULL)',
  agent_id STRING NOT NULL COMMENT '에이전트 ID',
  version STRING NOT NULL COMMENT '배포한 버전',
  environment STRING NOT NULL COMMENT 'dev(개인 시험 배포) | production(운영 반영)',
  target STRING COMMENT '반영한 대상 (앱 이름, 운영용 Genie space ID, UC Skill 이름 목록)',
  app_url STRING COMMENT '앱 주소 (코드 에이전트)',
  status STRING NOT NULL COMMENT 'running | succeeded | failed',
  job_run_id BIGINT COMMENT '배포 Job 실행 ID',
  detail VARIANT COMMENT '배포 결과 세부 (바뀐 파일, 의존 대조, 확인 결과)',
  started_at TIMESTAMP NOT NULL COMMENT '시작 시각 (UTC)',
  ended_at TIMESTAMP COMMENT '끝난 시각 (UTC)',
  CONSTRAINT deployments_pk PRIMARY KEY (deployment_id)
)
COMMENT '배포 결과. 배포 Job이 쓴다'
TBLPROPERTIES ('delta.feature.catalogManaged' = 'supported');

CREATE TABLE IF NOT EXISTS __SCHEMA__.integrity_checks (
  run_id STRING NOT NULL COMMENT '점검 실행 ID',
  agent_id STRING NOT NULL COMMENT '에이전트 ID',
  version STRING COMMENT '운영 버전',
  status STRING NOT NULL COMMENT 'ok(승인된 버전과 같음) | mismatch(다름) | error(점검하지 못함) | registry_only(레지스트리 전용)',
  detail VARIANT COMMENT '본 것과 다른 것 (UC 스킬, 운영용 Genie, 운영 앱 소스의 파일)',
  checked_at TIMESTAMP NOT NULL COMMENT '점검 시각 (UTC)'
)
COMMENT '무결성 점검 Job의 결과. 운영 자원이 승인된 버전과 같은지 하루 한 번 본다'
TBLPROPERTIES ('delta.feature.catalogManaged' = 'supported');

CREATE TABLE IF NOT EXISTS __SCHEMA__.trace_sources (
  agent_id STRING NOT NULL COMMENT '에이전트 ID',
  env STRING NOT NULL COMMENT 'prod(운영) | dev(개발 앱)',
  workspace STRING COMMENT '실험이 있는 워크스페이스 (설정의 이름, 비면 서버의 것)',
  experiment STRING NOT NULL COMMENT '실험 경로(또는 ID)',
  version STRING COMMENT '그 실험에 쓰는 버전 (개발은 dev)',
  updated_at TIMESTAMP NOT NULL COMMENT '바뀐 시각 (UTC)',
  CONSTRAINT trace_sources_pk PRIMARY KEY (agent_id, env)
)
COMMENT '트레이스가 쌓이는 실험. 운영 반영과 개발 배포가 쓰고, 수집 Job이 읽는다'
TBLPROPERTIES ('delta.feature.catalogManaged' = 'supported');

CREATE TABLE IF NOT EXISTS __SCHEMA__.aops_traces (
  trace_id STRING NOT NULL COMMENT 'MLflow 트레이스 ID',
  agent_id STRING NOT NULL COMMENT 'aops.agent_id',
  version STRING COMMENT 'aops.version (개발은 dev)',
  project_id STRING COMMENT 'aops.project (개인용은 비움)',
  scope STRING COMMENT 'aops.scope: personal | team',
  build_type STRING COMMENT 'aops.build_type: skill | code | no_code',
  env STRING NOT NULL COMMENT 'aops.env: local | dev | prod',
  workspace STRING COMMENT 'aops.workspace',
  experiment_id STRING NOT NULL COMMENT '가져온 실험',
  request_time TIMESTAMP COMMENT '트레이스 시작 시각 (UTC)',
  execution_ms BIGINT COMMENT '걸린 시간 (밀리초)',
  status STRING COMMENT 'OK | ERROR 등',
  session_id STRING COMMENT 'mlflow.trace.session',
  user STRING COMMENT 'mlflow.trace.user (요청한 사람)',
  tags VARIANT COMMENT '트레이스 태그 (빠진 aops 키는 실험과 에이전트의 짝으로 채움)',
  collected_at TIMESTAMP NOT NULL COMMENT '모은 시각 (UTC)',
  CONSTRAINT aops_traces_pk PRIMARY KEY (trace_id)
)
COMMENT '운영 트레이스의 중앙 사본. 수집 Job이 추가만 한다(사람은 지우지 못함). 전체 모니터링과 감사는 이것으로 한다. 트레이스 읽기 그룹이 조회'
TBLPROPERTIES ('delta.feature.catalogManaged' = 'supported');

CREATE TABLE IF NOT EXISTS __SCHEMA__.agent_production (
  agent_id STRING NOT NULL COMMENT '에이전트 ID',
  current_version STRING NOT NULL COMMENT '지금 운영 버전',
  previous_version STRING COMMENT '직전 운영 버전 (되돌리기 기준)',
  target STRING COMMENT '운영 대상 (앱 이름, 운영용 Genie space ID, UC Skill 이름 목록)',
  updated_by STRING NOT NULL COMMENT '배포를 요청한 사람',
  updated_at TIMESTAMP NOT NULL COMMENT '바뀐 시각 (UTC)',
  CONSTRAINT agent_production_pk PRIMARY KEY (agent_id)
)
COMMENT '운영 포인터. 에이전트당 1행. 배포 Job이 바꾼다'
TBLPROPERTIES ('delta.feature.catalogManaged' = 'supported');

CREATE TABLE IF NOT EXISTS __SCHEMA__.agent_version_git (
  agent_id STRING NOT NULL COMMENT '에이전트 ID',
  version STRING NOT NULL COMMENT '버전',
  repo STRING NOT NULL COMMENT '저장소 (<조직>/<저장소 이름>)',
  url STRING COMMENT '이 버전 태그의 웹 주소 (synced일 때)',
  commit_sha STRING COMMENT '이 버전의 커밋 (synced일 때)',
  tag STRING COMMENT '태그 (v<버전>)',
  status STRING NOT NULL COMMENT 'synced(올림) | failed(실패, 다음 register·deploy 때 다시) | skipped(비밀값이 있어 올리지 않음)',
  error STRING COMMENT '실패하거나 건너뛴 이유',
  updated_at TIMESTAMP NOT NULL COMMENT '마지막으로 바뀐 시각 (UTC)',
  CONSTRAINT agent_version_git_pk PRIMARY KEY (agent_id, version)
)
COMMENT 'Git 사본(선택): 버전마다 에이전트 저장소의 커밋·태그. 정본은 볼륨의 버전 zip이다. 정책에 git이 있을 때만 쓴다'
TBLPROPERTIES ('delta.feature.catalogManaged' = 'supported');

CREATE TABLE IF NOT EXISTS __SCHEMA__.agent_events (
  event_id STRING NOT NULL COMMENT '이벤트 ID',
  agent_id STRING NOT NULL COMMENT '에이전트 ID',
  version STRING COMMENT '관련 버전',
  event_type STRING NOT NULL COMMENT 'create(만들기) | register | validate(0.1.0.dev15까지의 검사) | evaluate(배포 전 평가 Gate) | gate_requested | gate_approved | gate_rejected | gate_canceled | deploy | rollback | promote | load | git',
  actor STRING NOT NULL COMMENT '한 사람 (정책 자동 승인은 policy:auto)',
  at TIMESTAMP NOT NULL COMMENT '시각 (UTC)',
  detail VARIANT COMMENT '세부 (권한 대상, 배포 대상 등)',
  CONSTRAINT agent_events_pk PRIMARY KEY (event_id)
)
COMMENT '수명주기 감사 로그. 단계마다 한 행을 남긴다'
TBLPROPERTIES ('delta.feature.catalogManaged' = 'supported');

CREATE TABLE IF NOT EXISTS __SCHEMA__.rate_cards (
  model STRING NOT NULL COMMENT '모델 또는 Model Service 이름',
  input_per_mtok DOUBLE NOT NULL COMMENT '입력 100만 토큰당 단가',
  output_per_mtok DOUBLE NOT NULL COMMENT '출력 100만 토큰당 단가',
  currency STRING NOT NULL COMMENT '통화 (예: USD)',
  valid_from DATE NOT NULL COMMENT '적용 시작일',
  valid_to DATE COMMENT '적용 종료일 (NULL이면 지금도 적용)',
  CONSTRAINT rate_cards_pk PRIMARY KEY (model, valid_from)
)
COMMENT '모델별 단가 이력. 추정 비용(trace 토큰 × 단가)에 쓴다'
TBLPROPERTIES ('delta.feature.catalogManaged' = 'supported');

-- 나중에 더한 칸: 이전에 만든 테이블에 붙인다. 이미 있으면 aops admin setup이 건너뛴다 (FIELD_ALREADY_EXISTS)
CREATE TABLE IF NOT EXISTS __SCHEMA__.projects (
  project_id STRING NOT NULL COMMENT '프로젝트 ID. 처음 프로젝트로 잡힐 때의 폴더 이름(규칙에 안 맞으면 바꾼 키). 바뀌지 않는다',
  display_name STRING COMMENT '화면에 보이는 이름 (한글 가능). 폴더 이름을 바꾸면 따라 바뀐다',
  folder_path STRING NOT NULL COMMENT '프로젝트 폴더 <루트>/<폴더 이름>',
  folder_object_id BIGINT COMMENT '폴더의 워크스페이스 객체 ID. 이름이 바뀌어도 같은 프로젝트임을 알아본다',
  workspace STRING COMMENT '폴더가 있는 워크스페이스 (설정의 이름, 비면 서버의 것)',
  schema_full_name STRING NOT NULL COMMENT '프로젝트 스키마 <프로젝트 카탈로그>.<ID의 -를 _로>',
  policy STRING COMMENT '기본 정책 이름 (비면 조직 기본 정책). 프로젝트 관리자·관리자가 허용한 정책 중에서 정한다',
  origin STRING NOT NULL COMMENT '만든 길. aops(aops 화면) | folder(조직이 폴더를 직접 만듦)',
  status STRING NOT NULL COMMENT 'active | archived(보관: 새 에이전트·배포 요청을 막음)',
  created_by STRING NOT NULL COMMENT '만든 사람 (폴더를 직접 만들었으면 처음 쓴 사람)',
  created_at TIMESTAMP NOT NULL COMMENT '레지스트리에 잡힌 시각 (UTC)',
  updated_at TIMESTAMP NOT NULL COMMENT '마지막으로 바뀐 시각 (UTC)',
  CONSTRAINT projects_pk PRIMARY KEY (project_id)
)
COMMENT '프로젝트: 조직용 에이전트를 묶는 가장 위 단위. 폴더 하나와 UC 스키마 하나'
TBLPROPERTIES ('delta.feature.catalogManaged' = 'supported');

ALTER TABLE __SCHEMA__.projects ADD COLUMNS (allowed_policies ARRAY<STRING> COMMENT '이 프로젝트의 에이전트가 고를 수 있는 정책 (관리자가 만든 것 중에서 프로젝트 관리자가 고름). 기본 정책(policy)은 늘 포함');
ALTER TABLE __SCHEMA__.agents ADD COLUMNS (policy STRING COMMENT '조직용: 만들 때 고른 정책 (프로젝트가 허용한 것 중). 비면 프로젝트의 기본 정책. 바꾸는 것은 프로젝트 관리자·관리자');
ALTER TABLE __SCHEMA__.aops_traces ADD COLUMNS (input_tokens BIGINT COMMENT '입력 토큰 (mlflow.trace.tokenUsage, LLM 스팬의 합)', output_tokens BIGINT COMMENT '출력 토큰', cache_read_tokens BIGINT COMMENT '입력 중 캐시에서 읽은 토큰');
ALTER TABLE __SCHEMA__.agent_versions ADD COLUMNS (note STRING COMMENT '등록 사유 (선택, 등록할 때 적음). Git 커밋 메시지의 제목에도 들어간다');
-- 워크스페이스가 여럿일 때 (정책 workspaces): 개발용·운영용이 있는 곳. 비어 있으면 aops 서버의 워크스페이스
ALTER TABLE __SCHEMA__.genie_agents ADD COLUMNS (dev_workspace STRING COMMENT '개발용 Genie·에이전트 폴더가 있는 워크스페이스 (정책의 이름, 비면 서버의 것)', prod_workspace STRING COMMENT '운영용 Genie가 있는 워크스페이스 (정책의 이름, 비면 서버의 것)');
ALTER TABLE __SCHEMA__.agent_production ADD COLUMNS (workspace STRING COMMENT '운영 대상이 있는 워크스페이스 (정책의 이름, 비면 서버의 것. 스킬은 UC Skill이라 없음)');
ALTER TABLE __SCHEMA__.release_gates ADD COLUMNS (action STRING COMMENT 'deploy(배포 요청) | archive(보관 요청: 승인되면 운영을 내림). 비면 deploy');
ALTER TABLE __SCHEMA__.approvals ADD COLUMNS (slot STRING COMMENT '이 승인이 채운 자리: 승인 규칙의 그룹 자리(rule<n>) | named(지정 승인자) | open. 비면 open');
ALTER TABLE __SCHEMA__.policies ADD COLUMNS (name STRING COMMENT '정책 이름. default(조직 기본) | 관리자가 만든 이름 | _settings(설치 전체의 설정). 비면 default');
ALTER TABLE __SCHEMA__.agents ADD COLUMNS (project_id STRING COMMENT '속한 프로젝트 (조직용). 개인용은 비움', scope STRING COMMENT 'personal(개인용) | team(조직용). 만들 때 정하고 바꾸지 않는다. 비면 프로젝트가 생기기 전의 에이전트', collaborators ARRAY<STRING> COMMENT '협업자: 등록·평가·개발 배포·배포 요청·보관 요청을 할 수 있는 사람 (담당자는 늘 포함)');

-- 허용 값 (CHECK). 테이블을 만든 뒤 붙인다 (CREATE TABLE 안에는 쓸 수 없다)
ALTER TABLE __SCHEMA__.policies DROP CONSTRAINT IF EXISTS policies_status;
ALTER TABLE __SCHEMA__.policies ADD CONSTRAINT policies_status CHECK (status IN ('active', 'retired'));
ALTER TABLE __SCHEMA__.review_prompts DROP CONSTRAINT IF EXISTS review_prompts_kind;
ALTER TABLE __SCHEMA__.review_prompts ADD CONSTRAINT review_prompts_kind CHECK (kind IN ('common', 'skill', 'code', 'no_code'));
ALTER TABLE __SCHEMA__.review_prompts DROP CONSTRAINT IF EXISTS review_prompts_status;
ALTER TABLE __SCHEMA__.review_prompts ADD CONSTRAINT review_prompts_status CHECK (status IN ('active', 'retired'));
ALTER TABLE __SCHEMA__.agents DROP CONSTRAINT IF EXISTS agents_build_type;
ALTER TABLE __SCHEMA__.agents ADD CONSTRAINT agents_build_type CHECK (build_type IN ('skill', 'code', 'no_code'));
ALTER TABLE __SCHEMA__.agents DROP CONSTRAINT IF EXISTS agents_criticality;
ALTER TABLE __SCHEMA__.agents ADD CONSTRAINT agents_criticality CHECK (service_criticality IN ('low', 'medium', 'high'));
ALTER TABLE __SCHEMA__.agents DROP CONSTRAINT IF EXISTS agents_sensitivity;
ALTER TABLE __SCHEMA__.agents ADD CONSTRAINT agents_sensitivity CHECK (data_sensitivity IN ('public', 'internal', 'confidential', 'personal'));
ALTER TABLE __SCHEMA__.agents DROP CONSTRAINT IF EXISTS agents_lifecycle;
ALTER TABLE __SCHEMA__.agents ADD CONSTRAINT agents_lifecycle CHECK (lifecycle IN ('registered', 'production', 'archived'));
ALTER TABLE __SCHEMA__.agent_versions DROP CONSTRAINT IF EXISTS agent_versions_status;
ALTER TABLE __SCHEMA__.agent_versions ADD CONSTRAINT agent_versions_status CHECK (status IN ('registered', 'production', 'retired'));
ALTER TABLE __SCHEMA__.agent_version_skills DROP CONSTRAINT IF EXISTS agent_version_skills_mode;
ALTER TABLE __SCHEMA__.agent_version_skills ADD CONSTRAINT agent_version_skills_mode CHECK (publication_mode IN ('agent', 'shared_reference'));
ALTER TABLE __SCHEMA__.validation_runs DROP CONSTRAINT IF EXISTS validation_runs_mode;
ALTER TABLE __SCHEMA__.validation_runs ADD CONSTRAINT validation_runs_mode CHECK (mode IN ('job', 'local'));
ALTER TABLE __SCHEMA__.validation_runs DROP CONSTRAINT IF EXISTS validation_runs_status;
ALTER TABLE __SCHEMA__.validation_runs ADD CONSTRAINT validation_runs_status CHECK (status IN ('queued', 'running', 'passed', 'failed', 'stale', 'error'));
ALTER TABLE __SCHEMA__.release_gates DROP CONSTRAINT IF EXISTS release_gates_validation;
ALTER TABLE __SCHEMA__.release_gates ADD CONSTRAINT release_gates_validation CHECK (validation_policy_mode IN ('mandatory', 'optional', 'exempt'));
ALTER TABLE __SCHEMA__.release_gates DROP CONSTRAINT IF EXISTS release_gates_approval;
ALTER TABLE __SCHEMA__.release_gates ADD CONSTRAINT release_gates_approval CHECK (approval_mode IN ('required', 'optional', 'auto'));
ALTER TABLE __SCHEMA__.release_gates DROP CONSTRAINT IF EXISTS release_gates_channel;
ALTER TABLE __SCHEMA__.release_gates ADD CONSTRAINT release_gates_channel CHECK (approval_channel IN ('console', 'external'));
ALTER TABLE __SCHEMA__.release_gates DROP CONSTRAINT IF EXISTS release_gates_decision;
ALTER TABLE __SCHEMA__.release_gates ADD CONSTRAINT release_gates_decision CHECK (decision IN ('validating', 'pending_approval', 'approved', 'rejected', 'canceled'));
ALTER TABLE __SCHEMA__.approvals DROP CONSTRAINT IF EXISTS approvals_decision;
ALTER TABLE __SCHEMA__.approvals ADD CONSTRAINT approvals_decision CHECK (decision IN ('approve', 'reject'));
ALTER TABLE __SCHEMA__.approvals DROP CONSTRAINT IF EXISTS approvals_channel;
ALTER TABLE __SCHEMA__.approvals ADD CONSTRAINT approvals_channel CHECK (channel IN ('console', 'external', 'policy'));
ALTER TABLE __SCHEMA__.deployments DROP CONSTRAINT IF EXISTS deployments_environment;
ALTER TABLE __SCHEMA__.deployments ADD CONSTRAINT deployments_environment CHECK (environment IN ('dev', 'production'));
ALTER TABLE __SCHEMA__.deployments DROP CONSTRAINT IF EXISTS deployments_status;
ALTER TABLE __SCHEMA__.deployments ADD CONSTRAINT deployments_status CHECK (status IN ('running', 'succeeded', 'failed'));
ALTER TABLE __SCHEMA__.projects DROP CONSTRAINT IF EXISTS projects_status;
ALTER TABLE __SCHEMA__.projects ADD CONSTRAINT projects_status CHECK (status IN ('active', 'archived'));
ALTER TABLE __SCHEMA__.projects DROP CONSTRAINT IF EXISTS projects_origin;
ALTER TABLE __SCHEMA__.projects ADD CONSTRAINT projects_origin CHECK (origin IN ('aops', 'folder'));
ALTER TABLE __SCHEMA__.agents DROP CONSTRAINT IF EXISTS agents_scope;
ALTER TABLE __SCHEMA__.agents ADD CONSTRAINT agents_scope CHECK (scope IS NULL OR scope IN ('personal', 'team'));
ALTER TABLE __SCHEMA__.agent_events DROP CONSTRAINT IF EXISTS agent_events_type;
ALTER TABLE __SCHEMA__.agent_events ADD CONSTRAINT agent_events_type CHECK (event_type IN ('create', 'register', 'validate', 'evaluate', 'gate_requested', 'gate_approved', 'gate_rejected', 'gate_canceled', 'deploy', 'rollback', 'promote', 'load', 'git', 'archive', 'unarchive', 'collaborators', 'project_create', 'project_archive', 'project_unarchive', 'participants', 'policy_assign', 'dev_deploy', 'owner_change', 'policy_change'));
ALTER TABLE __SCHEMA__.agent_version_git DROP CONSTRAINT IF EXISTS agent_version_git_status;
ALTER TABLE __SCHEMA__.agent_version_git ADD CONSTRAINT agent_version_git_status CHECK (status IN ('synced', 'failed', 'skipped'));

CREATE OR REPLACE VIEW __SCHEMA__.agent_status
COMMENT 'console 레지스트리 화면과 aops list가 쓰는 에이전트별 현황'
AS
SELECT
  a.agent_id, a.name, a.description, a.build_type, a.owner, a.owner_group,
  a.service_criticality, a.data_sensitivity, a.security_level, a.lifecycle,
  (SELECT max_by(v.version, v.registered_at) FROM __SCHEMA__.agent_versions v WHERE v.agent_id = a.agent_id) AS latest_version,
  p.current_version AS production_version,
  (SELECT max_by(r.status, r.started_at) FROM __SCHEMA__.validation_runs r WHERE r.agent_id = a.agent_id) AS last_validation,
  (SELECT max_by(r.checks:review:verdict::string, r.started_at) FROM __SCHEMA__.validation_runs r WHERE r.agent_id = a.agent_id) AS last_review,
  (SELECT count(*) FROM __SCHEMA__.release_gates g WHERE g.agent_id = a.agent_id AND g.decision IN ('validating', 'pending_approval')) AS pending_gates,
  a.updated_at
FROM __SCHEMA__.agents a
LEFT JOIN __SCHEMA__.agent_production p ON p.agent_id = a.agent_id;
