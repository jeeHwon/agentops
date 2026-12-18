# Databricks 호환성과 업그레이드

2026년 12월 18일 기준으로 Databricks on AWS 공개 문서와 Python SDK를 대조했습니다. 클라우드·리전별 제공 여부와 계정의 미리 보기 설정은 설치할 워크스페이스에서 확인하세요.

## dev47로 올리기 전

- 외부 서버에서 브라우저 로그인을 사용한다면 [앱 연결의 허용 범위](container.md)를 먼저 확인하세요. [12월 17일 변경](https://docs.databricks.com/aws/en/release-notes/product/2026/december)으로 새 연결 화면에서 `all-apis`가 사라졌습니다. 기존 연결에 이 범위만 등록했다면 개별 범위를 추가하거나 서버에 `AOPS_OAUTH_SCOPES="all-apis offline_access"`를 설정하세요. 노트북 토큰 교환은 기존 기본값을 유지하며 `AOPS_NOTEBOOK_OAUTH_SCOPES`로 별도 설정합니다.
- [Unity Catalog 트랜잭션](https://docs.databricks.com/aws/en/transactions/)을 지원하는 SQL 웨어하우스와 catalog-managed commits가 활성화된 관리 테이블이 필요합니다. 배포 승인, 배포 기록과 감사 이벤트를 한 트랜잭션에 저장합니다. 레지스트리 열을 추가할 필요는 없습니다.
- [Genie Agent](https://docs.databricks.com/aws/en/genie-agents/best-practices)는 테이블·뷰·메트릭 뷰를 합쳐 최대 50개까지 지원합니다. 더 낮은 조직 정책은 유지합니다. 서비스 주체와 [실제 소비자 모두](https://docs.databricks.com/aws/en/genie-agents/set-up) 원본의 SELECT와 상위 카탈로그·스키마 사용 권한을 확인하세요.
- [UC 스킬](https://docs.databricks.com/aws/en/agents/uc-skills/)은 Beta입니다. 워크스페이스에서 기능을 켜고 [스킬 읽기 권한](https://docs.databricks.com/aws/en/ai-gateway/govern-skills)을 확인하세요. MANAGE만으로 내용을 읽을 수 없습니다. [권한 조회](https://databricks-sdk-py.readthedocs.io/en/latest/workspace/catalog/grants.html)는 페이지 단위로 처리합니다. 보관 시 직접 부여한 READ VOLUME을 회수해도 상위 권한이나 ABAC 정책으로 접근이 유지될 수 있습니다.

## 배포 결과 확인

1. 기존 설치 절차로 앱과 Job용 wheel을 함께 갱신하세요. 첫 평가 후 `aops-collect` 일정과 실행 권한을 확인하세요. 기본 주기는 60분입니다. 수집 Job 생성에 실패해도 평가는 진행되므로 운영 현황에서 확인이 필요합니다.
2. 수집 Job은 시작한 지 2분이 지난 미완료 평가·배포를 확인합니다. 제출 대상 Job ID만 남은 건은 같은 [멱등성 토큰](https://docs.databricks.com/api/workspace/jobs/runNow)으로 제출하고 실행 ID가 있으면 상태를 조회합니다. 이미 종료했는데 결과가 없으면 실패로 기록합니다. 이전 버전에서 두 ID가 모두 누락된 건과 앱 내부에서 실행하는 코드 배포는 운영자가 직접 확인하세요.
3. 평가 요청 때의 정책 버전이 달라졌거나 스냅샷과 개발용 Genie 정의가 달라졌다면 새로 평가하세요. 기존 등록 버전의 벤치마크 미실행은 승인자가 판단합니다. 코드 에이전트의 품질 평가셋 실행은 아직 지원하지 않습니다.
4. 운영 Genie를 다시 읽은 결과가 승인본과 계속 다르면 배포가 실패합니다. 운영 공간에 쓰기가 이미 반영되었을 수 있으며 기존 사용자 권한은 유지됩니다. 자동 복원은 수행하지 않습니다. Job 로그의 공간 ID와 실제 정의·공유 대상을 확인하고, 승인본 재배포 또는 이전 버전 복원을 진행한 뒤 무결성 결과를 확인하세요.

## 유지한 설정과 다음 점검 시점

| 항목 | 판단과 확인 사항 |
| --- | --- |
| [서버리스 환경](https://docs.databricks.com/aws/en/release-notes/serverless/environment-version/) | Job의 환경 2는 Python 3.11이며 2027년 11월 21일까지 지원됩니다. 환경 6으로 올리기 전에 Python 3.12에서 wheel과 의존성을 검증하세요. |
| [Agent Runtime](https://docs.databricks.com/aws/en/agents/deploy/agent-runtime) | Databricks Apps 배포에 사용하는 `databricks-agentbricks==0.6.0`을 유지했습니다. 업데이트 시 개발 앱에서 배포, 권한과 추적을 먼저 시험하세요. |
| [Unity Gateway](https://docs.databricks.com/aws/en/ai-gateway/query-model-services) | 도구 호출에 쓰는 MLflow Chat Completions 경로가 문서에 남아 있습니다. 권장 Unified Responses로 옮길 때 도구 결과 형식을 검증하세요. 요청별 비용 집계는 [Beta 비용 테이블](https://docs.databricks.com/aws/en/ai-gateway/cost-table)을 사용할 수 있는 환경에서 별도 비교하세요. |
| [모델 지원 종료](https://docs.databricks.com/aws/en/machine-learning/retired-models-policy) | 12월에 종료된 GPT-5, GPT-5 mini, GPT-5 nano를 별도 정책에 지정했다면 교체하세요. 기본 평가·검토 모델인 `system.ai.claude-sonnet-4-6`, `system.ai.claude-sonnet-5-5`의 리전 제공 여부와 호출 권한도 확인하세요. |
| [MLflow Tracing](https://docs.databricks.com/aws/en/mlflow3/genai/tracing/overview) | 수집기가 사용하는 v2 조회 경로를 유지했습니다. v3 이전 전에는 실험별 조회, 시간 필터와 토큰 메타데이터를 대조하세요. 마지막 밀리초를 재조회하므로 같은 시각의 결과는 다시 수집할 수 있습니다. 그보다 늦게 도착한 과거 기록은 별도 대조가 필요합니다. |
