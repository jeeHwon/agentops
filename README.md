# aops

Databricks 위에서 AI 에이전트를 만들고, 평가하고, 승인받아 운영에 내보내고, 지켜보는 오픈소스 도구입니다. 에이전트를 만드는 사람은 Claude Code·Codex 같은 하네스나 Databricks 작업 공간(Genie Code, Genie)을 그대로 쓰고, aops는 버전·평가·승인·운영 반영·기록을 Databricks 기능으로 맡습니다.

![aops 아키텍처](docs/architecture.png)

## 한눈에 보기

- **에이전트 세 종류:** 스킬 기반(누구나), 코드 기반(AI 개발자, Agent Bricks), 노코드(데이터 실무자, Genie Agent)를 같은 레지스트리·평가·승인·운영 반영으로 관리합니다.
- **개인용과 조직용:** 개인용은 내 폴더에서 혼자 개발하고 시험만 합니다. 조직용은 프로젝트에 속하고, 참여자가 함께 고치고, 등록해서 운영에 내보냅니다.
- **프로젝트:** 조직용 에이전트를 묶는 단위입니다. Projects 루트 아래의 폴더 하나와 프로젝트 스키마 하나입니다. aops 화면에서 만들거나, 조직이 루트 아래에 폴더를 직접 만들어도 됩니다.
- **프로젝트마다 정책:** 승인 규칙, 직무 분리, SPEC.md에서 꼭 채울 항목, 내용 검토에 더할 항목, 코드 기반이 쓸 수 있는 도구·모델을 정책으로 정하고, 관리자가 프로젝트마다 하나를 지정합니다.
- **평가 뒤 승인, 승인 뒤 운영:** 배포를 요청하면 평가 Job이 형식 검사 → 내용 검토(승인자용 리포트) → 품질 평가를 돌리고, 정책대로 승인을 받은 버전만 aops 서비스 주체가 운영에 내보냅니다.
- **워크스페이스 역할:** aops 서버가 있는 관리 워크스페이스, 사람이 만드는 개발 워크스페이스, 운영 자원이 있는 운영 워크스페이스를 나눌 수 있습니다. 기본은 워크스페이스 하나입니다.
- **트레이스와 운영 현황:** 모든 트레이스에 같은 `aops.*` 키를 붙이고, 수집 Job이 운영 트레이스를 중앙 테이블(`aops_traces`)로 모읍니다. 무결성 점검 Job이 운영 자원이 승인된 버전 그대로인지 매일 봅니다.

## 에디션

| 에디션 | 쓰는 곳 | 하는 일 |
| --- | --- | --- |
| `local` | 내 PC만 | 스킬 기반을 만들고 하네스로 돌려 봄. 기록은 MLflow 오픈소스 |
| `dbx` | Databricks | 세 종류 모두. 레지스트리, 평가·승인·운영 반영, 프로젝트, 트레이스 수집 |
| `omni` | Databricks + Git | `dbx`에 더해 Git 브랜치·PR로 함께 고치고, 합친 커밋을 등록 |

## 흐름

| 단계 | 하는 일 | 누가 | 명령 · 화면 |
| --- | --- | --- | --- |
| 만들기 | 개인용·조직용을 고르고, 종류를 고르고, SPEC 항목을 채움 | 만드는 사람 | console [새 에이전트] · `aops init` |
| 개발 | 폴더를 고치고 셀프 체크. 코드 기반은 개발 앱으로 시험 | 참여자 · 협업자 | 편집기 + Genie Code · `aops validate` · [개발 배포] |
| 등록 (조직용) | 지금 내용을 바뀌지 않는 버전으로 저장 | 협업자 | console [에이전트 등록] · `aops register` |
| 배포 요청 | 평가 → 정책대로 승인 → 운영 반영 | 협업자 → 승인자 → aops 서비스 주체 | console [배포 요청] · `aops deploy` |
| 권한 주기 | 소비자에게 운영 에이전트 권한 | 담당자 | console [작업 → 권한 주기] · `aops promote` |
| 되돌리기 | 이전 운영 버전으로 배포 요청 | 협업자 | `aops deploy --version <이전 버전>` |
| 보관 | 운영을 내리고 새 등록·배포 요청을 막음 (지우지 않음) | 협업자 → 승인자 | console [작업 → 보관] · `aops archive` |

## 시작하기

**설치** (Python 3.11 이상, [uv](https://docs.astral.sh/uv/)). 하네스 `claude`(Claude Code)·`codex`(Codex)는 따로 설치해 로그인해 둡니다.

```bash
uv tool install "aops-cli[claude,codex,dbx] @ git+https://github.com/jeeHwon/agentops.git"
```

**관리자 (조직에 한 번)**: 저장소를 받은 폴더에서 실행합니다. `--apply` 없이 돌리면 미리 보기만 합니다.

```bash
git clone https://github.com/jeeHwon/agentops.git && cd agentops
uv run --extra dbx aops admin setup --profile <프로필> --registry <catalog>.<schema> --warehouse <SQL warehouse ID> --apply
```

aops 서버(Databricks App)와 레지스트리 테이블, 평가·배포 Job, Projects 루트(`/Workspace/aops/projects`)가 준비됩니다. 정책(승인 규칙 등)은 console의 [정책]에서 고칩니다. 서버 주소(`https://<app>.databricksapps.com`)를 사용자에게 알려 줍니다.

**조직용 스킬 기반 에이전트 한 바퀴**

```bash
export AOPS_PROFILE=<프로필> AOPS_SERVER=https://<aops 서버 주소>
aops project create proj-hr-team1-0001 --name "인사팀 에이전트"   # 또는 console [프로젝트]
aops init price-helper --edition dbx --scope team --project proj-hr-team1-0001 && cd price-helper
# SPEC.md(description 등), agent/instructions.md, agent/skills/ 를 내 것으로 고치고
# evals/questions.yaml에 질문과 정답(expected)을 적는다
aops validate                        # 셀프 체크 (서버 없이, 기록 안 함)
aops run "<질문>"                    # 내 PC의 하네스로 실행, 트레이스는 MLflow에
aops register                        # 바뀐 파일을 보여 주고 물은 뒤 1.0.0으로 저장
aops deploy                          # 평가 → 승인 → 운영 반영 (UC 스킬)
aops promote price-helper --to group:<계정 그룹>
```

**승인자**

```bash
aops gates                           # 내가 승인할 차례인 요청
aops approve <gate_id>               # 또는 aops reject <gate_id> --reason <이유>
```

**받는 사람** (`promote`로 권한을 받은 뒤)

```bash
aops load price-helper && cd price-helper && aops run "<질문>"
```

코드 기반과 노코드는 console에서 만드는 것이 가장 쉽습니다. 코드 기반은 워크스페이스 폴더에서 Genie Code로 고치고 [개발 배포]로 개발 앱을 띄워 시험합니다. 노코드는 에이전트 폴더 안의 개발용 Genie를 고치고, 등록하면 지금 정의가 버전이 됩니다.

## 지금 상태

- 시험 워크스페이스 하나에서 실제로 돌려 본 것: 프로젝트 만들기, 조직용 스킬 기반의 셀프 체크 → 등록(미리 보기, 담당자 확인) → 평가 → 정책대로 승인 → 운영 반영(프로젝트 스키마의 UC 스킬) → 권한 → 보관(권한 회수) → 보관 풀기, Genie Code에서 온 배포 요청 거절, 코드 기반 개발 앱(로컬 모드, 개발 실험에 트레이스), 트레이스 수집, 무결성 점검, 사용량 대시보드, 노코드 등록 미리 보기, 개인용 스냅샷 평가, console 화면.
- 아직 실제로 돌려 보지 않은 것: 여러 워크스페이스, 새 흐름으로 코드 기반·노코드를 운영에 내보내는 한 바퀴, 노트북의 Genie Code 스킬.
- `omni` 에디션의 Git 브랜치·PR 흐름은 다음 단계입니다. 지금 Git은 `dbx`의 선택 사본(버전마다 커밋·태그)만 있습니다.
- 코드 기반의 품질 평가(평가셋 실행)는 다음 단계입니다. 지금은 형식·도구·모델·비밀값과 내용 검토를 봅니다.
- 미등록 에이전트 찾기, 알림, 예산·가드레일 집계는 다음 단계입니다.
- API 중 처리되는 경로와 형식만 있는 경로는 [API](docs/api.md)에 있습니다.

## 문서

- [Databricks 호환성과 업그레이드](docs/compatibility.md)에서 OAuth 이전, 지원 버전과 배포 전 확인 사항을 안내합니다.
- [개요](docs/overview.md): 개념(에디션, 워크스페이스 역할, 프로젝트, 개인용·조직용, 정책)과 단계별 Databricks 기능
- [명령어](docs/commands.md): 전체 명령과 옵션
- [console 화면](docs/console.md): 화면별로 하는 일과 대응하는 명령
- [에이전트 폴더](docs/project.md): 폴더 구조, `SPEC.md`, `aops.toml`
- [레지스트리·정책·승인](docs/registry.md): 정책과 설정, 승인 규칙, 권한, 테이블
- [셀프 체크 규칙](docs/validate.md): 규칙과 수준
- [API](docs/api.md): HTTP API와 명령 대응표
- [여러 워크스페이스](docs/workspaces.md): 관리·개발·운영 워크스페이스를 나눌 때
- [앱 밖에 띄우기](docs/container.md): 컨테이너·PC의 aops 서버와 Databricks OAuth 로그인

## 라이선스

[MIT](LICENSE)
