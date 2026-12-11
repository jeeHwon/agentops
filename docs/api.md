# aops API

[README](../README.md) · [개요](overview.md) · [명령어](commands.md) · [프로젝트 폴더](project.md) · [레지스트리·승인](registry.md) · [API](api.md) · [console](console.md) · [앱 밖에 띄우기](container.md) · [여러 워크스페이스](workspaces.md)

`aops serve`가 여는 HTTP API입니다. console 화면, 조직의 외부 포털, Omnigent 탭, Genie Code 스킬, CLI가 모두 이 API를 씁니다. dbx 에디션의 명령과 1:1로 맞습니다. 서버를 띄우면 `/api/v1/docs`에서 요청·응답 형식을 보고 바로 호출해 볼 수 있습니다.

> 이 문서는 `scripts/api_docs.py`가 코드에서 만듭니다. 손으로 고치지 마세요.

## 규칙

- **경로:** 모두 `/api/v1` 아래입니다. OpenAPI 문서는 `/api/v1/openapi.json`입니다.
- **인증:** Databricks OAuth 토큰을 `Authorization: Bearer`로 보냅니다. 사람은 U2M, 서비스는 서비스 주체 M2M입니다. Databricks App 밖에 띄운 서버는 브라우저를 Databricks OAuth로 로그인시키고 세션 쿠키로 받습니다([앱 밖에 띄우기](container.md)).
- **오류:** 2xx가 아니면 본문은 `Problem`(RFC 9457)입니다. 화면은 `code`로 분기하고, `command`는 같은 일을 하는 CLI 명령입니다.
- **목록:** `Page`로 옵니다. `next_cursor`를 다음 요청의 `cursor`로 넘깁니다.
- **오래 걸리는 일:** 평가는 `202`와 상태를 돌려주고, 진행은 `GET /evaluations/{id}/progress`를 몇 초 간격으로 읽습니다. `…/events`(SSE)는 설계입니다: Databricks Apps 앞단이 오래 열린 응답·스트림을 끊을 수 있으므로, 10초 이하 간격으로 신호를 보내고 끊기면 `Last-Event-ID`로 이어 받게 합니다.
- **실행 스트림:** 턴 실행 스트림은 AG-UI 이벤트입니다(`threadId`=세션, `runId`=턴). aops만의 정보는 `CUSTOM` 이벤트(`aops.handoff`, `aops.skill`, `aops.guardrail`, `aops.usage`)로 옵니다.
- **값:** 상태·종류 같은 열거형은 영문 코드입니다. 한글 표시는 화면이 붙입니다.
- **지금 상태:** dbx 에디션의 스킬·코드·노코드 흐름은 aops 서버가 실제로 처리합니다: 프로젝트(`/projects`), 만들기(`POST /agents`, `POST /agents/template`), 셀프 체크 `validate`(`POST …/validations`, 기록 안 함), 등록 `register`, 평가 Gate `evaluate`(`POST …/evaluations`, `GET /evaluations/{id}`: 내용 검토 리포트 포함, 진행 `GET /evaluations/{id}/progress`), 배포 `deploy`(`POST …/deploy-requests`, `GET /release-gates/{id}`)와 승인(리포트 확인)·반려·취소, `promote`, `list`, `load`, 레지스트리 조회(에이전트·버전·평가·배포·운영 버전·이력), 노코드 점검·링크, 만들기 화면 목록(내 테이블·warehouse·Genie 스페이스, 승인자 찾기), 정책, 평가 프롬프트, 내 계정. 나머지(하네스 실행 경로, 세션, 모니터 등)는 요청·응답 형식만 정해져 있고 `501`을 돌려줍니다. 서버에 `AOPS_REGISTRY`·`AOPS_WAREHOUSE_ID`가 없으면 모두 `501`입니다.

## 명령 ↔ API

### 개발

| 명령 | API |
| --- | --- |
| `aops init` | `POST /api/v1/agents/template`<br>`POST /api/v1/agents` |
| `aops init --type no-code` | `GET /api/v1/genie/spaces` |
| `aops dev` | 없음: 내 PC에 개발 화면을 여는 명령이다. 그 화면이 이 API를 쓴다 |
| `aops run "<질문>"` | `POST /api/v1/sessions/{session_id}/turns/stream` |
| `aops run "<질문>" --json` | `POST /api/v1/sessions/{session_id}/turns` |
| `aops run <질문 파일>` | `POST /api/v1/agents/{agent_id}/batches` |
| `aops session list` | `GET /api/v1/agents/{agent_id}/sessions` |
| `aops session new` | `POST /api/v1/agents/{agent_id}/sessions` |
| `aops session show` | `GET /api/v1/sessions/{session_id}` |
| `aops session switch --harness` | `POST /api/v1/sessions/{session_id}/switch` |
| `aops session import` | `POST /api/v1/agents/{agent_id}/sessions/import` |
| `aops session export` | `GET /api/v1/sessions/{session_id}/export` |
| `aops memory list\|search` | `GET /api/v1/agents/{agent_id}/memory` |
| `aops memory accept` | `POST /api/v1/agents/{agent_id}/memory/{memory_id}/accept` |
| `aops memory forget` | `DELETE /api/v1/agents/{agent_id}/memory/{memory_id}` |
| `aops add` | `POST /api/v1/agents/{agent_id}/components` |
| `aops remove` | `DELETE /api/v1/agents/{agent_id}/components/{kind}/{name}` |

### 프로젝트

| 명령 | API |
| --- | --- |
| `aops project list` | `GET /api/v1/projects` |
| `aops project create` | `POST /api/v1/projects` |
| `aops project show` | `GET /api/v1/projects/{project_id}` |
| `aops project participants` | `GET /api/v1/projects/{project_id}/participants`<br>`POST /api/v1/projects/{project_id}/participants` |
| `aops project archive` | `POST /api/v1/projects/{project_id}/archive` |
| `aops project unarchive` | `POST /api/v1/projects/{project_id}/unarchive` |
| `aops project policy` | `PUT /api/v1/projects/{project_id}/policy`<br>`PUT /api/v1/agents/{agent_id}/policy` |

### 찾기·가져오기

| 명령 | API |
| --- | --- |
| `aops list` | `GET /api/v1/agents` |
| `aops load` | `POST /api/v1/agents/{agent_id}/load`<br>`GET /api/v1/agents/{agent_id}/versions/{version}/archive` |

### 등록·배포

| 명령 | API |
| --- | --- |
| `aops configure` | `POST /api/v1/agents/{agent_id}/configure` |
| `aops validate` | `POST /api/v1/agents/{agent_id}/validations`<br>`POST /api/v1/no-code/checks` |
| `aops evaluate` | `POST /api/v1/agents/{agent_id}/evaluations` |
| `aops register` | `POST /api/v1/agents/{agent_id}/registrations`<br>`POST /api/v1/agents/{agent_id}/registrations/plan` |
| `aops owner-change` | `GET /api/v1/agents/{agent_id}/owner-change`<br>`POST /api/v1/agents/{agent_id}/owner-change` |
| `aops deploy --dev` | `POST /api/v1/agents/{agent_id}/dev-deployments`<br>`GET /api/v1/agents/{agent_id}/dev-app` |
| `aops archive` | `POST /api/v1/agents/{agent_id}/archive-requests` |
| `aops unarchive` | `POST /api/v1/agents/{agent_id}/unarchive` |
| `aops deploy` | `POST /api/v1/agents/{agent_id}/deploy-requests` |
| `aops deploy --cancel` | `POST /api/v1/release-gates/{gate_id}/cancel` |
| `aops gates` | `GET /api/v1/release-gates` |
| `aops approve` | `POST /api/v1/release-gates/{gate_id}/approve` |
| `aops reject` | `POST /api/v1/release-gates/{gate_id}/reject` |
| `aops promote` | `POST /api/v1/agents/{agent_id}/promote` |

### 운영·관리

| 명령 | API |
| --- | --- |
| `aops monitor` | `GET /api/v1/agents/{agent_id}/usage`<br>`GET /api/v1/monitor/usage`<br>`GET /api/v1/monitor/budgets`<br>`GET /api/v1/monitor/costs`<br>`GET /api/v1/monitor/agents`<br>`GET /api/v1/monitor/quality`<br>`GET /api/v1/monitor/guardrails`<br>`GET /api/v1/monitor/status`<br>`GET /api/v1/monitor/integrity`<br>`GET /api/v1/monitor/dev-apps` |
| `aops monitor dashboard` | `POST /api/v1/monitor/dashboard` |
| `aops monitor --web` | 없음: console 화면을 브라우저로 여는 일이다 |
| `aops doctor` | `GET /api/v1/doctor` |
| `aops doctor --fix` | `POST /api/v1/doctor/fix` |
| `aops harness list` | `GET /api/v1/harnesses` |
| `aops harness use` | `PUT /api/v1/agents/{agent_id}/harness` |
| `aops harness install` | 없음: 실행 파일을 그 PC에 설치하는 일이다. 서버의 세션은 Sandbox 이미지로 관리한다 |
| `aops harness upgrade` | 없음: 실행 파일을 그 PC에서 올리는 일이다. 서버의 세션은 Sandbox 이미지로 관리한다 |
| `aops admin setup` | `GET /api/v1/admin/setup`<br>`GET /api/v1/admin/settings` |
| `aops admin setup --apply` | `POST /api/v1/admin/setup` |
| `aops admin policy show` | `GET /api/v1/admin/policies`<br>`GET /api/v1/admin/policies/names`<br>`GET /api/v1/admin/policies/current` |
| `aops admin policy set` | `POST /api/v1/admin/policies` |
| `aops admin policy diff` | `GET /api/v1/admin/policies/diff` |
| `aops serve` | 없음: 이 API 서버를 띄우는 명령이다 |

## 화면·API 전용

명령은 없고 화면에서 쓰는 API입니다.

| API | 하는 일 | 화면 |
| --- | --- | --- |
| `GET /api/v1/agents/{agent_id}/config` | 설정 읽기 (aops.toml) | 개발 화면 설정 |
| `PATCH /api/v1/agents/{agent_id}/config` | 설정 바꾸기 (가드레일·하네스·모델 스위치) | 개발 화면 스위치 |
| `GET /api/v1/agents/{agent_id}/components` | 스킬·도구·MCP 목록 |  |
| `GET /api/v1/me/catalogs` | 내가 쓸 수 있는 카탈로그 | 새 에이전트 (노코드: 테이블·warehouse·Genie 고르기) |
| `GET /api/v1/me/catalogs/{catalog}/schemas` | 카탈로그의 스키마 (내 권한) | 새 에이전트 (노코드: 테이블·warehouse·Genie 고르기) |
| `GET /api/v1/me/catalogs/{catalog}/schemas/{schema}/tables` | 스키마의 테이블 (내가 SELECT할 수 있는 것) | 새 에이전트 (노코드: 테이블·warehouse·Genie 고르기) |
| `GET /api/v1/me/tables/{full_name}` | 테이블 컬럼 (고르기 전에 보기) | 새 에이전트 (노코드: 테이블·warehouse·Genie 고르기) |
| `GET /api/v1/me/warehouses` | 내가 볼 수 있는 SQL warehouse | 새 에이전트 (노코드: 테이블·warehouse·Genie 고르기) |
| `POST /api/v1/no-code/table-access` | 고른 테이블을 aops 서비스 주체가 읽을 수 있는지 | 새 에이전트 (노코드: 테이블·warehouse·Genie 고르기) |
| `GET /api/v1/directory` | 승인자 고르기: 워크스페이스 사용자·그룹 찾기 | 새 에이전트 (승인자) |
| `POST /api/v1/sessions/{session_id}/turns/{turn_id}/cancel` | 실행 중인 턴 멈추기 | 개발 화면 Chat [멈춤] |
| `GET /api/v1/sessions/{session_id}/turns/{turn_id}/tools` | 턴의 도구·스킬 사용 | 개발 화면 사용 칩 |
| `GET /api/v1/sessions/{session_id}/handoffs` | 인계 기록 | 개발 화면 세션 탭 |
| `GET /api/v1/agents/{agent_id}/batches` | 비교 실행 목록 | 개발 화면 Batch |
| `GET /api/v1/batches/{batch_id}` | 비교 결과 (칸별) | 개발 화면 Batch |
| `GET /api/v1/batches/{batch_id}/events` | 비교 진행 (SSE) | 개발 화면 Batch 진행 표시 |
| `POST /api/v1/batches/{batch_id}/cancel` | 비교 실행 멈추기 | 개발 화면 Batch [멈춤] |
| `GET /api/v1/batches/{batch_id}/usage` | 질문별 스킬·도구 사용률 | 개발 화면 Batch 히트맵 |
| `GET /api/v1/agents/{agent_id}/evaluations` | 평가(Gate) 이력 | console 레지스트리 |
| `GET /api/v1/no-code/agents/{agent_id}` | 노코드 에이전트의 폴더·개발용·운영용 Genie | console 에이전트 |
| `GET /api/v1/agents/{agent_id}/workspace` | 에이전트의 워크스페이스 폴더 (스킬·코드) | console 에이전트 |
| `GET /api/v1/evaluations/{validation_run_id}` | 평가 결과 (단계별·문항별) | 평가 진행 화면 |
| `GET /api/v1/evaluations/{validation_run_id}/progress` | 평가 진행 상황 (지금 단계·읽는 파일·%·최근 활동) | 평가 진행 화면 |
| `GET /api/v1/evaluations/{validation_run_id}/events` | 평가 진행 (SSE) | 평가 진행 화면 |
| `GET /api/v1/release-gates/{gate_id}` | 배포 요청 보기 (평가·승인 진행, 리포트) | console 배포 요청·승인 |
| `POST /api/v1/approvals/external` | 외부 결재 결과 받기 (확장용) |  |
| `GET /api/v1/agents/{agent_id}` | 에이전트 보기 | console 레지스트리 |
| `GET /api/v1/agents/{agent_id}/traces` | 트레이스가 쌓이는 실험 | console 에이전트 |
| `GET /api/v1/agents/{agent_id}/versions` | 버전 목록 | console 레지스트리 |
| `GET /api/v1/agents/{agent_id}/versions/{version}` | 버전 보기 (스킬 포함) | console 레지스트리 |
| `GET /api/v1/agents/{agent_id}/deployments` | 배포 이력 | console 운영 지정 이력 |
| `GET /api/v1/deployments/{deployment_id}` | 배포 보기 |  |
| `GET /api/v1/agents/{agent_id}/production` | 운영 버전 | console 운영 지정 이력 |
| `GET /api/v1/agents/{agent_id}/events` | 수명주기 이력 (감사 로그) | console 운영 지정 이력 |
| `GET /api/v1/admin/review-prompts` | 평가 프롬프트 (내용 검토) | console 정책 → 평가 프롬프트 |
| `POST /api/v1/admin/review-prompts` | 평가 프롬프트 새 버전 | console 정책 → 평가 프롬프트 |
| `GET /api/v1/admin/rate-cards` | 모델 단가표 (설계) | (설계) console 관리자 · 단가표 |
| `PUT /api/v1/admin/rate-cards` | 모델 단가표 바꾸기 (설계) | (설계) console 관리자 · 단가표 |
| `GET /api/v1/meta/health` | 서버 상태 |  |
| `GET /api/v1/meta/version` | 버전 |  |
| `GET /api/v1/meta/me` | 내 계정·역할 | 모든 화면 (권한별 버튼 표시) |
| `GET /api/v1/meta/commands` | 명령 ↔ API 대응표 |  |
