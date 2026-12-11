# 레지스트리 · 정책 · 승인 (dbx)

[README](../README.md) · [개요](overview.md) · [명령어](commands.md) · [에이전트 폴더](project.md) · [레지스트리·정책·승인](registry.md) · [API](api.md) · [console](console.md) · [앱 밖에 띄우기](container.md) · [여러 워크스페이스](workspaces.md)

aops의 규칙은 둘로 나뉩니다. **정책**은 프로젝트마다 다를 수 있는 평가·승인 규칙이고, **설정**은 설치 전체에 하나뿐인 값입니다. 둘 다 레지스트리의 `policies` 테이블에 버전과 함께 남습니다.

## 정책

- 관리자가 정책에 이름을 붙여 여러 개 만듭니다(예: `default`, `strict`, `auto-deploy`). 정책을 만들고 고치는 것은 관리자만 합니다(console [정책]). 고칠 때마다 새 버전이 생기고, 버전 번호는 모든 정책에 걸쳐 하나씩 늡니다.
- 프로젝트 관리자(프로젝트 폴더 `CAN_MANAGE`)와 관리자가 그중에서 **이 프로젝트의 에이전트가 고를 수 있는 정책**과 **기본 정책**을 정합니다(console [프로젝트] → 정책 설정, `PUT /projects/{id}/policy`).
- 조직용 에이전트는 만들 때 고를 수 있는 정책 중 하나를 고르고(기본이 미리 선택), 레지스트리에 기록됩니다. 바꾸는 것은 프로젝트 관리자와 관리자이고(에이전트 → 작업 → 정책 바꾸기), 이력에 남습니다.
- 에이전트가 따르는 정책: 고른 정책 → 없으면 프로젝트의 기본 정책 → 없으면 조직 기본 `default`. 개인용 에이전트는 늘 `default`입니다.
- 배포 요청과 평가는 시작할 때의 정책 버전을 끝까지 씁니다.

| 항목 | 정하는 것 |
| --- | --- |
| 평가 강제 `validation_mode` | `mandatory`(통과한 평가 필요, 기본) · `optional`(실패해도 승인자에게) · `exempt`(평가 없음) |
| 승인 규칙 `approval_rules` | 위에서부터 "조건(SPEC 값) → 필요한 승인(그룹·수, 또는 자동)". 처음 맞는 규칙을 씀 |
| 기본 승인 | 맞는 규칙이 없을 때: `approval_mode`(`required` · `optional` · `auto`), `approver_group`, `required_approvals` |
| 직무 분리 `separation` | `no_self`(본인 승인 금지, 기본) · `no_team`(담당자·담당 팀·협업자도 승인 못 함) · `self_allowed`(본인 승인 허용, 기록에 남음) |
| 지정 승인자 필수 `approvers_required` | true면 SPEC.md `approvers`가 비었을 때 ERROR |
| SPEC 필수 항목 `spec_required` | 꼭 채울 항목과 허용 값. 어기면 셀프 체크·평가 ERROR |
| 내용 검토 추가 항목 `review_checklist` | 이 정책에서만 보는 `- <id>: <통과 조건>` 줄 |
| 코드 기반 도구·모델 | `code_tools`(선언할 수 있는 `<종류>:<대상>`), `code_models`(쓸 수 있는 모델), `code_only_tools`(코드에만 있는 도구의 수준 `WARN`·`ERROR`). 비면 모두 허용 |
| 품질 · 노코드 기준 | `evaluate`(중요도별 정확도 기준 등), `review`(검토 모델과 한도), `no_code`(Genie 정의 규칙과 통과 기준) |
| 개발 트레이스 수집 `dev_traces` | true면 이 정책의 프로젝트는 개발 실험의 트레이스도 중앙으로 모음 (기본 false) |
| 개발용 예외 `dev_approvers` | 혼자 시험할 때만. 이 사람들은 본인 요청도 승인하고, 승인마다 예외로 기록 |

## 승인

요청 때 정책과 SPEC 값으로 **필요한 승인 자리**를 정하고, 요청 기록에 남깁니다.

| 자리 | 누가 채우나 |
| --- | --- |
| 그룹 자리 (규칙이 그룹을 정함) | 그 그룹 사람만. 지정 승인자로 대신할 수 없음 |
| 그룹 없는 자리 | 에이전트의 지정 승인자. 없으면 정책의 기본 승인 그룹(그룹도 없으면 요청자가 아닌 누구나) |
| 지정 승인자 자리 | 에이전트에 지정 승인자가 있는데 그룹 없는 자리가 없을 때(그룹 규칙, 자동 규칙) 그중 1명 |

- 자리가 하나도 없으면 자동 승인입니다. 평가에서 사람이 봐야 할 것(내용 검토 부적합, 품질 미달, `optional`에서 형식 실패)이 나오면 자동이어도 기본 승인 그룹 1명이 결정합니다.
- 승인은 순서 없이 모입니다(병렬). 한 사람의 승인은 그 사람이 채울 수 있는 남은 자리를 모두 채웁니다. 예를 들어 지정 승인자가 규칙의 그룹 사람이기도 하면 그 승인 하나로 그룹 자리와 지정 승인자 자리가 함께 찹니다. 모든 자리가 차면 운영 반영이 시작됩니다.
- 조직용 에이전트의 셀프 체크는 그 내용으로 배포를 요청하면 필요한 승인을 함께 알려 줍니다.
- 지정 승인자도 직무 분리를 따릅니다. 지정 승인자를 고르는 것으로 정책의 승인을 줄일 수는 없습니다.
- 담당자와 지정 승인자는 레지스트리에 기록된 값이 기준입니다. SPEC.md에서 바꿔 등록하면 지금 담당자가 확인해야 반영합니다.
- 보관 요청도 같은 규칙으로 승인합니다.

| 예 | 규칙 |
| --- | --- |
| 상위 승인 필수 | 조건 없음 → `ai-leads` 1명 |
| 자동 배포 | 조건 없음 → 자동 (지정 승인자가 있으면 그중 1명) |
| 나누기 | 민감도 `confidential`·`personal` → `ai-leads` 1명, 중요도 `low` + 민감도 `public` → 자동, 나머지 → 기본 |

## 설정

설치 전체에 하나입니다. `aops admin setup`으로 바꾸고, console [정책]에서 봅니다.

| 항목 | 정하는 것 | 옵션 |
| --- | --- | --- |
| 워크스페이스 · 역할 | 개발·운영 워크스페이스, 개발 워크스페이스의 `team_agents`, 운영 데이터 카탈로그, 다른 워크스페이스 자격 | `--workspace`, `--workspace-secret-scope` ([여러 워크스페이스](workspaces.md)) |
| 프로젝트 | Projects 루트(기본 `/Workspace/aops/projects`), 프로젝트 카탈로그(기본 운영용 카탈로그), 이름 형식(정규식) | `--project-root`, `--project-catalog`, `--project-name-pattern` |
| 보안 등급 | SPEC.md `security_level`에 쓸 수 있는 값 (기본 general · important · secret) | – |
| 스킬의 운영 반영 대상 | `auto`(UC 스킬, 쓸 수 없으면 레지스트리만) · `registry`(늘 레지스트리만) | `--skill-target` |
| 트레이스 | 수집 주기(분, 기본 60), 트레이스 읽기 그룹 | `--trace-interval`, `--trace-readers` |
| Git 사본 | 쓸지 여부와 저장소 | `--git-connection`, `--git-owner`, `--no-git` |

## aops 서버와 aops 서비스 주체

- 조직에 aops 서버(Databricks App) 하나를 관리 워크스페이스에 둡니다. API(`/api/v1`)와 console 화면을 엽니다.
- 레지스트리와 버전 파일 쓰기, 프로젝트 폴더·스키마 만들기와 참여자 권한, 평가·배포·수집·무결성 Job, 운영 자원 만들기·바꾸기·내리기, 권한 주기는 aops 서비스 주체가 합니다. 사람은 요청하고, 서버가 판정하고 기록한 뒤 실행합니다.
- 사람이 자기 권한으로 하는 일은 에이전트 폴더 고치기, 개발용 Genie 만들기, 개발 앱 만들기(서버가 그 사람의 토큰으로), 내 테이블·warehouse 고르기입니다.

## 권한과 가져오기

| 종류 | `promote`가 주는 권한 | 가져오기 (`load`) |
| --- | --- | --- |
| 스킬 기반 | UC 스킬 `READ_VOLUME` (레지스트리만이면 aops 기록) | 운영 버전을 내 PC 폴더로 |
| 코드 기반 | 운영 앱 `CAN_USE` | 앱 링크 |
| 노코드 | 운영용 Genie `CAN_RUN` (SPEC의 소비자 그룹은 운영 반영 때 바로) | Genie 링크 |

- 대상 그룹은 계정 그룹이어야 합니다. 워크스페이스 그룹에는 Unity Catalog 권한을 줄 수 없습니다.
- 버전 zip이 든 볼륨에는 운영 전 버전도 있어 소비자에게 권한을 주지 않습니다. `load`는 서버가 요청한 사람의 권한을 확인하고 운영 버전 zip만 내줍니다.
- 보관한 에이전트는 권한 주기와 가져오기를 막습니다(권한 거두기는 됨).

## 레지스트리 테이블

운영용 카탈로그의 레지스트리 스키마에 있는 Unity Catalog managed Delta 테이블입니다. 정의는 [`bundles/registry/tables.sql`](../bundles/registry/tables.sql)에 있고 `aops admin setup`이 만듭니다. 쓰기는 aops 서비스 주체만 합니다.

| 테이블 | 내용 |
| --- | --- |
| `policies` | 정책(이름마다)과 설정(`_settings`)의 버전 |
| `review_prompts` | 내용 검토 프롬프트(공통·스킬·코드·노코드)와 버전 |
| `projects` | 프로젝트: ID, 표시 이름, 폴더, 워크스페이스, 프로젝트 스키마, 지정 정책, 만든 길(`aops`·`folder`), 상태(`active`·`archived`) |
| `agents` | 에이전트: SPEC 값, 개인용·조직용, 프로젝트, 협업자, 상태(`registered`·`production`·`archived`) |
| `agent_versions` · `agent_version_skills` | 버전(zip 경로·해시·크기·SPEC 값·등록 사유)과 버전 안의 스킬 |
| `genie_agents` | 노코드: 개발용·운영용 Genie, 에이전트 폴더, 소비자 그룹 |
| `validation_runs` · `eval_results` | 평가 실행(정책 버전, 단계별 결과, 승인자용 리포트, 프롬프트 버전과 해시)과 문항별 결과 |
| `release_gates` · `approvals` | 배포 요청·보관 요청(`action`)과 판정, 승인 이력(채운 자리 `slot`) |
| `deployments` · `agent_production` | 배포 결과(운영·개발)와 에이전트별 운영 버전 |
| `trace_sources` · `aops_traces` | 트레이스가 쌓이는 실험과, 수집 Job이 모은 운영 트레이스의 중앙 사본(요청 시각·지연·상태·사용자와 입력·출력·캐시 토큰) |
| `integrity_checks` | 무결성 점검 결과 |
| `agent_version_git` | Git 사본(선택): 버전마다 커밋·태그 |
| `agent_events` | 감사 이력 (추가만): 만들기, 등록, 평가, 배포 요청, 승인·반려·취소, 운영 반영, 되돌리기, 보관·보관 풀기, 협업자 변경, 담당자·승인자 변경, 프로젝트(키 `project:<ID>`), 정책 지정, 권한 주기, 가져오기, 개발 배포 |
| `agent_status` (뷰) | 에이전트별 최신 버전·운영 버전·상태 (`aops list`) |

- 여러 테이블을 함께 바꾸는 곳은 한 트랜잭션(`BEGIN ATOMIC … END`)으로 묶습니다. 등록이 실패하면 먼저 올린 버전 zip도 지웁니다.
- 조직용 에이전트의 버전 zip과 UC 스킬은 레지스트리 스키마가 아니라 **프로젝트 스키마**에 있습니다. 개인용의 평가 스냅샷은 레지스트리 스키마의 에이전트 볼륨(`checks/<해시>.zip`)에 있습니다.
