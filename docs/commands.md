# aops 명령어

[README](../README.md) · [개요](overview.md) · [명령어](commands.md) · [에이전트 폴더](project.md) · [레지스트리·정책·승인](registry.md) · [API](api.md) · [console](console.md) · [앱 밖에 띄우기](container.md) · [여러 워크스페이스](workspaces.md)

> **지금** 열: ● 동작 · ◐ 일부 동작 · – 설계. 명령마다 **지금:** 줄에 현재 구현을 적었습니다. 스킬·코드 기반·노코드 세 종류가 같은 명령으로 동작하고, 종류마다 다른 점은 각 명령의 **지금:** 줄에 있습니다.

명령은 아래 표와 같습니다(console 화면의 [배포 요청]과 같은 일을 하는 승인 명령 `gates`·`approve`·`reject` 포함). 등록·배포 명령은 설계 중인 `configure`를 빼고 [console 화면](console.md)에서도 됩니다. 개발자가 매일 쓰는 것은 개발 명령 7개입니다. 찾기·가져오기와 등록·배포는 dbx 이상에서만 쓰고, `admin`은 관리자만 씁니다. 외부 포털은 같은 기능을 aops 서버 API로 씁니다.

**개발 (모든 에디션, 강제 없음)**

| 명령 | 하는 일 | local | dbx | omni | 지금 |
| --- | --- | :-: | :-: | :-: | :-: |
| [`aops init`](#aops-init) | 새 에이전트 만들기 | ● | ● | ● | ◐ |
| [`aops dev`](#aops-dev) | 개발 화면 (Chat·Batch·Evaluate·기록·메모리) | ● | ● | ● | – |
| [`aops run`](#aops-run) | 질문 하나, 또는 질문 파일 × 구성 × 반복(배치) | ● | ● | ● | ◐ |
| [`aops session`](#aops-session) | 세션 보기·하네스 전환·가져오기·내보내기 | ● | ● | ● | ◐ |
| [`aops memory`](#aops-memory) | 장기 메모리 보기·승인·삭제 | ● | ● | ● | – |
| [`aops add` · `remove`](#aops-add--remove) | 스킬·도구·MCP 추가·제거 | ● | ● | ● | – |

**찾기·가져오기 (dbx 이상)**

| 명령 | 하는 일 | local | dbx | omni | 지금 |
| --- | --- | :-: | :-: | :-: | :-: |
| [`aops list`](#aops-list) | 등록된 에이전트 목록 | – | ● | ● | ● |
| [`aops load`](#aops-load) | 등록된 에이전트를 가져와 쓰기 | – | ● | ● | ● |

**등록·배포 (dbx·omni, 배포 요청부터 관리자 정책을 코드로 강제)**

| 명령 | 하는 일 | local | dbx | omni | 지금 |
| --- | --- | :-: | :-: | :-: | :-: |
| [`aops configure`](#aops-configure) | Databricks·Omnigent 연결, 에디션 이전 | – | ● | ● | – |
| [`aops project`](#aops-project) | 프로젝트 목록·만들기·참여자·보관·정책 설정 | – | ● | ● | ● |
| [`aops register`](#aops-register) | 버전 저장 (조직용): 미리 보기 → 확인 → 등록 | – | ● | ● | ● |
| [`aops owner-change`](#aops-owner-change) | 확인을 기다리는 담당자·승인자 변경 보기·반영 | – | ● | ● | ● |
| [`aops validate`](#aops-validate) | 셀프 체크: 형식 검사 (언제든, 기록 안 함, 배포 조건 아님) | ● | ● | ● | ● |
| [`aops evaluate`](#aops-evaluate) | 배포 전 평가 Gate: 형식 + 품질 평가 (기록, 배포 조건) | – | ● | ● | ◐ |
| [`aops deploy`](#aops-deploy) | 배포 요청(평가·승인 뒤 운영 반영), 취소, 개발 앱(`--dev`) | – | ● | ● | ◐ |
| [`aops archive` · `unarchive`](#aops-archive--unarchive) | 에이전트 보관 요청·보관 풀기 | – | ● | ● | ● |
| [`aops gates` · `approve` · `reject`](#aops-gates--approve--reject) | 배포 요청 보기·승인·반려 (console 화면과 같은 API) | – | ● | ● | ● |
| [`aops promote`](#aops-promote) | 대상자 권한 부여 | – | ● | ● | ● |

**운영·관리**

| 명령 | 하는 일 | local | dbx | omni | 지금 |
| --- | --- | :-: | :-: | :-: | :-: |
| [`aops monitor`](#aops-monitor) | 운영 현황: Job 상태, 무결성, 개발 앱, 사용량 대시보드 | ● | ● | ● | ◐ |
| [`aops doctor`](#aops-doctor) | 설치·버전·설정 점검 | ● | ● | ● | – |
| [`aops harness`](#aops-harness) | 하네스 설치·버전 관리 | ● | ● | ● | – |
| [`aops admin`](#aops-admin) | 조직 공통 자원 준비, 관리자 정책 | – | ● | ● | ◐ |
| [`aops serve`](#aops-serve) | aops API 서버 (console, 외부 포털이 붙는 곳) | – | ● | ● | ◐ |

## 개발

### `aops init`

```bash
aops init <name> [--type skill|code|no-code] [--scope personal|team] [--project <프로젝트 ID>] [--harness claude|codex] [--edition local|dbx|omni] [--approver <이메일|group:그룹>]… [--no-ui]
aops init <name> --type code [--framework langgraph|openai] [--approver …]
aops init <name> --type no-code --description "…" --tables <c.s.t>,… [--genie <ID> --genie-mode copy|move] [--consumer-group <그룹>] [--approver …]
```

- `--scope`: 개인용(`personal`, 기본: 내 폴더, 혼자 개발·시험, 등록·배포 없음)과 조직용(`team`: 프로젝트 폴더, 참여자가 함께, 등록·배포)입니다. 조직용은 `--project`가 필요합니다. 만들 때 정하고 바꾸지 않습니다.
- `--type`: 에이전트 종류입니다. `SPEC.md`의 `build_type`에 기록됩니다.
  - `skill`(기본): 내 PC에 에이전트 폴더와 스킬 템플릿을 만들고 `uv sync`로 aops와 하네스를 설치합니다. 모든 에디션에서 씁니다.
  - `code`: Agent Bricks 프로젝트(LangGraph·OpenAI Agents SDK)입니다. dbx 이상에서 씁니다. 워크스페이스에서는 console [새 에이전트] → 코드 기반 → [만들기]가 템플릿과 aops 설정을 올리고, 고치기·셀프 체크·등록·평가·배포는 Genie Code의 aops 스킬이 맡습니다. `aops init --type code`는 같은 템플릿을 내 PC에 만듭니다.
  - `no-code`: Genie Agent입니다. dbx 이상에서 씁니다. aops 서버가 에이전트 폴더를 만들고, 그 폴더에서 Genie Agent를 만들도록 연결합니다. 폴더 권한을 aops가 물려받으므로 따로 공유하지 않아도 평가·배포할 수 있습니다. 이미 만든 Genie Agent는 그 폴더로 옮깁니다.
- 하네스 프로젝트 설정을 만듭니다. 이 폴더에서 `claude`·`codex`를 직접 실행해도 aops 설정과 기록이 적용됩니다. 하네스에서 이 폴더와 hook을 신뢰로 승인해야 하고, 회사 관리 설정이 프로젝트 hook을 막지 않아야 합니다.
- 예시 질문 3개와 기본 가드레일 규칙을 넣고, 끝나면 `aops dev`를 엽니다. `--no-ui`면 열지 않습니다.
- omni: 같은 정의로 Omnigent 에이전트 YAML을 만듭니다.
- **지금:** `--type skill`은 이 PC에 폴더를 만듭니다: `README.md`·`SPEC.md`·`aops.toml`·`agent/instructions.md`·스킬 템플릿 `agent/skills/my-skill/`·`evals/questions.yaml`과 하네스 설정([프로젝트 폴더](project.md)). `uv sync`, 가드레일 규칙, `aops dev` 열기, `--no-ui`는 아직 없습니다. `--type code`는 `agentbricks init --framework <langgraph|openai>` 템플릿(기본 LangGraph, `agentbricks`의 기본과 같음)에 `aops.toml`·`SPEC.md`(`build_type: code`)를 더합니다(PATH에 `agentbricks` 필요). console [새 에이전트] → 코드 기반의 "프레임워크" 칸이 같은 것입니다. 노코드는 console [새 에이전트] → 노코드(`POST /api/v1/agents`)에서 만듭니다: SPEC 항목을 받아 에이전트 폴더(개인용 `/Workspace/Users/<나>/aops/<이름>`, 조직용 `<프로젝트 폴더>/<이름>`)에 `SPEC.md`를 쓰고, 개발용 Genie를 요청자의 토큰으로 그 폴더에 만듭니다(테이블로 새로·기존 스페이스 복사·옮기기). 화면은 내가 `SELECT`할 수 있는 테이블·내 warehouse·내가 열 수 있는 Genie 스페이스를 내 토큰으로 읽어 고르게 하고, 고른 테이블을 aops 서비스 주체가 읽을 수 있는지(운영용 Genie에 필요) 미리 알려 줍니다. 서비스 주체로 대신 만들지 않습니다(작성자가 못 읽는 테이블의 값이 정의에 들어갈 수 있어서). 레지스트리에는 `agents`·`genie_agents`와 `create` 기록이 남고, 버전은 조직용을 등록할 때 생깁니다. console에서 스킬·코드 기반을 고르면 같은 SPEC 항목이 든 템플릿을 내 토큰으로 내 폴더나 프로젝트 폴더에 만들거나(`POST /api/v1/agents`, 앱의 `workspace.workspace` 사용자 권한 범위) zip으로 받습니다(`POST /api/v1/agents/template`). 에이전트 ID는 조직 전체에서 하나이고, 보관한 에이전트의 ID도 다시 쓰지 않습니다. CLI도 같습니다: `aops init <이름> --type no-code --description "…" --tables <c.s.t>,…`(또는 `--genie <ID> --genie-mode copy|move`)는 같은 서버 API를 내 로그인으로 부릅니다. 노코드는 폴더가 없으므로 그다음 명령에 `--agent <이름>`을 붙입니다(`validate`·`evaluate`·`deploy`). 폴더에서 `claude`·`codex`를 직접 실행하면 지시·스킬은 같지만 aops 세션 기록과 trace는 남지 않습니다(hook 없음).

### `aops dev`

```bash
aops dev [--port <port>] [--host 127.0.0.1]
```

- **지금:** 없습니다 (설계).
- 로컬 개발 화면을 띄웁니다. 탭은 Chat, Batch, Evaluate, 기록, 메모리입니다.
- 가드레일 층별 스위치, 하네스·모델·스킬·도구 선택도 이 화면에서 합니다. 바꾼 값은 `aops.toml`에 저장됩니다.
- dbx: 모델은 Unity Gateway Model services, 도구는 Databricks 제공 MCP·UC MCP service, 스킬은 Unity Gateway Skills, 기록은 MLflow trace에서 고르고 봅니다. 실행 위치로 내 PC 또는 Databricks Sandbox를 고릅니다.
- dbx의 Agent Bricks 프로젝트면 `agentbricks dev`도 함께 띄웁니다. 배포 환경과 같은 에이전트 서버(`DurableAgentServer`, 포트 8000)와 채팅 화면이 열리고, aops는 그 서버를 Batch·Evaluate 비교 대상으로 붙입니다.

### `aops run`

```bash
aops run "<질문>" [--harness claude|codex] [--json]
aops run <questions.yaml> [--variants a,b] [--repeat N] [--concurrency N] [--json]
```

- **질문 하나:** 현재 세션에 이어 붙입니다. 다른 하네스로 실행하면 인계가 일어납니다.
- **질문 파일(배치):** 질문 × 구성 × 반복의 모든 칸을 실행하고 비교표를 냅니다. 칸마다 작업 폴더(git worktree)를 나눠 서로 파일을 덮어쓰지 않습니다.
  - 결과: 칸별 답변, 도구·스킬 사용, 가드레일 판정, 토큰·지연
  - 질문별 도구 사용률: 그 도구를 쓴 실행 수 / 반복 수. 호출 횟수도 따로 셉니다
- 구독 로그인은 한도가 개인 사용 기준이라, 구독 로그인 배치는 기본 동시 실행 수를 낮게 둡니다. 큰 배치는 API 키나 Unity Gateway를 권합니다.
- dbx: 칸 하나가 MLflow trace 하나입니다(`batch_id`·`variant`·`question_id` 태그).
- omni: Omnigent 세션으로 실행합니다.
- **지금:** 질문 하나만 실행합니다(`--harness`, `--json`). 내 PC에 설치된 `claude`(Claude Agent SDK)·`codex`(`codex app-server`)를 띄우고, 모델 호출은 각 하네스 설정을 따릅니다. dbx 에디션이고 `[dbx] trace = true`면 턴마다 내 MLflow 실험에 trace 하나를 남깁니다: `agent.turn` 아래 `llm.<모델>`(토큰, MLflow가 계산한 비용), `aops.handoff`, `tool.*`·`tool.skill.<이름>`. Claude는 기본으로 **프로젝트 설정만** 읽습니다(개인 `~/.claude`의 MCP 서버·hook·`CLAUDE.md` 제외, 회사 관리 설정은 적용). `aops.toml [agent] user_settings = true`면 개인 설정도 읽습니다. Codex는 로그인과 모델 경로가 사용자 설정에 있어 사용자 설정을 그대로 씁니다. 배치는 설계입니다.

### `aops session`

```bash
aops session list
aops session show [<id>]
aops session switch --harness claude|codex
aops session new [--harness claude|codex]
aops session import --from claude|codex [--session <id>]   # 설계
aops session export <id>                                   # 설계
```

- `list`·`show`: 세션과 구간(하네스·턴 범위), 전환 기록, 인계 내용, 턴별 도구 호출을 보여 줍니다.
- `switch`: 지금 세션을 다른 하네스로 옮깁니다. 같은 하네스·같은 버전으로 돌아가면 그 하네스의 세션을 재개하고, 아니면 인계로 이어 갑니다. 전환 시점은 사용자가 정합니다. aops는 자동으로 전환하지 않습니다.
- `import`: 하네스에 있던 세션 기록을 aops 세션으로 가져옵니다. 사용자가 실행할 때만 가져옵니다.
- `export`: 하네스와 무관한 형식(JSON)으로 내보냅니다.
- 터미널에서 직접 쓴 하네스 세션의 기록은 `[session] capture_terminal`(개발 화면 스위치)로 켜고 끕니다.
- dbx: 세션을 Agent sessions에 저장해 다른 PC나 Databricks Sandbox에서 이어 갑니다.
- **지금:** `list`·`show`·`switch`·`new`가 동작합니다. 세션은 프로젝트의 `runs/`(SQLite)에 있고, `show`는 MLflow 실험 주소, 구간별 하네스, 턴마다 인계 여부·쓴 도구·스킬·trace ID를 보여 줍니다. `import`·`export`, 터미널 기록, Agent sessions 저장은 설계입니다.

### `aops memory`

```bash
aops memory list [--pending]
aops memory search "<검색어>"
aops memory accept <id>
aops memory forget <id>
```

- **지금:** 없습니다 (설계).
- 하네스가 제안한 메모리 변경을 보고 승인(`accept`)하거나 지웁니다(`forget`). 승인한 항목만 장기 메모리가 됩니다(`[memory] review_writes`).
- local: `memory/`에 Markdown으로 저장하고, 검색은 SQLite로 합니다.
- dbx: Agent memory stores에 저장하고, 저장소 단위로 권한을 줍니다.

### `aops add` · `remove`

```bash
aops add skill <path>
aops add tool <name>
aops add mcp <name|url>
aops remove skill|tool|mcp <name>
```

- **지금:** 없습니다 (설계). 스킬은 `agent/skills/<이름>/SKILL.md`를 직접 만들면 다음 `aops run`부터 쓰입니다.
- `skill`: `SKILL.md` 폴더를 `agent/skills/`에 넣고 하네스별 위치에 배치합니다. 형식은 추가할 때 검사합니다.
- `tool`·`mcp`: local은 로컬 MCP 서버를 `agent/tools.toml`에 등록합니다. dbx는 Databricks 제공 MCP(`system.ai.web_search`, `system.ai.dbsql`, 코드 실행 `system.ai.sandbox` 등), UC MCP service, UC function, Genie를 붙이고, Agent Bricks 프로젝트에는 `agentbricks tools add`로 반영합니다.
- 조직에 스킬을 올리는 일은 `register`(처음 만들기)와 `deploy`(운영 버전으로 맞추기)가 합니다.

## 찾기·가져오기 (dbx 이상)

### `aops list`

```bash
aops list [--type skill|code|no-code]
```

- 레지스트리에 등록된 에이전트를 유형별로 보여 줍니다(이름, 담당, 운영 버전, 상태).
- 권한이 없는 에이전트도 목록에는 보입니다. 가져오기(`load`)만 막습니다.
- **지금:** 동작합니다. 레지스트리 뷰 `agent_status`를 읽어 에이전트·종류·운영 버전·최신 버전·상태·담당을 보여 줍니다.

### `aops load`

```bash
aops load <agent_id> [--version x.y.z] [--dir <폴더>]
```

- 노코드: 운영용 Genie Agent 링크를 엽니다.
- 코드: 배포된 Databricks App 링크를 엽니다.
- 스킬: aops 서버가 권한을 확인한 뒤 운영 버전을 내줍니다. CLI는 해시를 확인하고 로컬 에이전트 폴더에 풀어, 하네스 설정을 만든 뒤 그 폴더에서 하네스 세션을 엽니다.
  - 권한은 `promote`로 받은 UC Skill 읽기(`READ_VOLUME`)입니다. 서버는 요청한 사람의 권한으로 그 스킬을 읽어 볼 수 있는지로 판정하므로, 그룹으로 받은 권한도 그대로 통합니다.
  - 권한이 없으면 "담당자에게 promote를 요청하세요"를 보여 줍니다.
- `--version`: 운영 버전이 아닌 버전은 담당자·담당 팀만 가져옵니다.
- 가져온 폴더는 사본입니다. 새 운영 버전이 나오면 세션을 열 때 알려 주고, `aops load`로 다시 받습니다. 고친 내용은 `register`로 새 버전을 만듭니다.
- **지금:** 스킬 기반이 동작합니다. 빈 폴더(기본 `./<agent_id>`)에 풀고 해시를 확인한 뒤 하네스 설정을 만듭니다. 하네스 세션은 열지 않으니 그 폴더에서 `aops run`으로 씁니다. 받는 사람의 기록은 그 사람의 MLflow 실험에 남습니다. 코드 기반은 운영 앱 링크, 노코드는 운영용 Genie 링크를 줍니다(console 에이전트 화면의 [가져오기]·[운영 앱 열기]·[운영용 Genie 열기]. 실제 사용 권한은 앱 `CAN_USE`·Genie `CAN RUN`이 막음). 새 운영 버전 알림은 설계입니다.

## 등록·배포 (dbx·omni)

조직 배포는 항상 아래 순서로만 합니다. 내 PC에서 바로 조직 배포를 하지 않습니다. 등록·검증·배포 요청은 모두 aops 서버를 거칩니다.

0. `aops validate`: 셀프 체크 (언제든, 기록 안 함, 배포 조건 아님)
1. `aops register`: (조직용) 버전 저장 → `agents`·`agent_versions`·`agent_version_skills`. 노코드는 개발용 Genie의 지금 정의
2. `aops evaluate`: 등록된 버전(개인용은 지금 폴더의 스냅샷)을 evaluate Job이 형식 → 내용 검토(리포트) → 품질로 평가 → `validation_runs`·`eval_results` (배포 요청 때 통과 기록이 없으면 자동으로 돌림)
3. `aops deploy`: 배포 요청 → 평가 결과 확인 → `release_gates` (요청 때 프로젝트 정책의 승인 규칙과 레지스트리의 지정 승인자로 필요한 승인 자리를 고정)
4. console 화면: 승인 자리를 채울 수 있는 사람이 배포 요청 화면에서 **리포트를 보고** [승인]·[반려] → `approvals`. CLI는 `aops gates <gate>`(리포트)·`aops approve`·`aops reject`(같은 API)
5. 배포 Job(코드 기반은 aops 서버): 승인 기록 재확인 → 운영 반영 → `deployments`, `agent_production`
6. `aops promote --to <대상>`: 대상자 권한 부여

모든 단계가 `agent_events`에 감사 이력을 남깁니다.

### `aops configure`

```bash
aops configure [--edition dbx|omni] [--dry-run]
```

- **지금:** 없습니다 (설계). `aops.toml [dbx]`의 `profile`·`server`를 직접 적거나 환경변수 `AOPS_PROFILE`·`AOPS_SERVER`를 씁니다.
- Databricks CLI 프로필, 카탈로그·스키마·Experiment·Unity Gateway Model service·SQL warehouse를 확인해 `aops.toml [dbx]`에 저장합니다.
- 조직 공통 레지스트리·evaluate Job·aops 서버가 있는지와 내 권한(읽기·요청·승인)을 확인합니다.
- 프리뷰(Sandbox, Unity Gateway Skills, Agent memory, 서비스 정책 등) 상태를 확인하고, 꺼진 기능은 local 구현을 쓰도록 `[providers]`를 제안합니다.
- **에디션 이전:** local 프로젝트에서 처음 실행하면 데이터를 옮길지 묻습니다. 세션은 Agent sessions로, 메모리는 memory stores로, 평가 기록은 Databricks Experiment로, 평가 데이터는 UC 평가 데이터셋으로 옮깁니다. `--dry-run`은 이전 계획과 옮길 수 없는 항목만 보여 줍니다. 옮기지 않아도 dbx 기능은 쓸 수 있습니다.
- omni: Omnigent에 로그인하고, dbx 프로젝트를 omni로 옮깁니다.

### `aops register`

```bash
aops register [--version x.y.z] [--bump fix|minor|major] [--note "<사유>"] [--confirm-owner] [--yes]
aops register --agent <이름>        # 노코드: 개발용 Genie의 지금 정의
```

- 조직용 에이전트의 지금 내용을 바뀌지 않는 버전으로 저장합니다. 개인용은 등록하지 않습니다(409 `personal_agent`). 등록은 평가 통과를 요구하지 않습니다. 강제는 배포 요청에서 합니다.
- 먼저 **미리 보기**를 보여 줍니다: 새 에이전트로 등록되는지 기존 에이전트(표시 이름·담당자)의 새 버전이 되는지, 받을 번호, 마지막 버전과 비교해 바뀐 파일(더함·뺌·고침), SPEC.md의 담당자·지정 승인자 변경. 터미널에서 묻고(`--yes`면 묻지 않음), 화면을 연 뒤(미리 보기 뒤) 다른 사람이 등록했으면 막고 다시 보게 합니다.
- 번호는 처음 1.0.0, 그 뒤 `--bump`(기본 minor)나 `--version`. 같은 내용(해시)이나 있는 번호는 받지 않습니다. 노코드는 `--bump`를 주지 않으면 데이터 소스(테이블)가 바뀐 경우 major, 아니면 minor입니다.
- 에이전트 ID는 조직 전체에서 하나입니다. PC에서 `aops init`한 폴더는 처음 등록할 때 레지스트리에 에이전트가 생기므로, ID가 겹치는지도 이때 압니다. 다른 사람의 에이전트나 보관한 에이전트의 ID이면 등록하지 않고, `aops.toml`의 `name`과 `SPEC.md`의 `agent_id`를 같은 새 이름으로 바꿔 다시 등록하라고 알립니다.
- 담당자·협업자만 등록합니다. SPEC.md의 담당자나 지정 승인자가 레지스트리와 다르면:
  - 지금 담당자(또는 관리자)가 등록하면 `--confirm-owner`로 확인해야 등록됩니다.
  - 다른 협업자가 등록하면 등록은 되고 레지스트리는 이전 값을 쓰며, 담당자의 확인을 기다립니다([`aops owner-change`](#aops-owner-change)).
- 버전 zip은 프로젝트 스키마의 에이전트 볼륨에 `<버전>.zip`으로 한 번만 씁니다. 등록이 실패하면 올린 zip을 지웁니다.
- 스킬: UC 스킬은 처음 운영에 나갈 때 배포 Job이 만듭니다. 이름은 `<프로젝트 카탈로그>.<프로젝트 스키마>.<에이전트 ID>__<스킬>`입니다.
- `--note`(`-m`): 등록 사유. 버전과 등록 기록에 남고 Git 사본 커밋 메시지의 제목이 됩니다.
- Git 사본(선택): 설정에 `git`이 있으면 버전을 에이전트 저장소의 `main`에 커밋하고 `v<버전>` 태그를 답니다. Git이 실패해도 등록은 성공하고, 다음 `register`·`deploy` 때 다시 올립니다. 비밀값이 있는 버전은 올리지 않습니다.
- console의 등록은 워크스페이스 폴더 경로도 받습니다(`workspace_path`). 서버가 요청자 토큰으로 폴더를 읽어 같은 규칙으로 묶습니다. API: `POST /api/v1/agents/{id}/registrations/plan`(미리 보기), `POST /api/v1/agents/{id}/registrations`(등록, `base_version`·`confirm_owner`).

### `aops owner-change`

```bash
aops owner-change [--agent <이름>]                 # 확인을 기다리는 변경 보기
aops owner-change [--agent <이름>] --accept|--decline
```

협업자가 SPEC.md의 담당자나 지정 승인자를 바꿔 등록했을 때, 지금 담당자(담당자가 떠났으면 관리자)가 반영하거나 받지 않습니다. 반영하기 전까지 배포 요청은 레지스트리의 이전 값을 씁니다. console 에이전트 화면의 [반영]·[받지 않음]과 같습니다.

### `aops validate`

```bash
aops validate                                  # 이 폴더 (서버 없이)
aops validate --agent <이름> [--version x.y.z]  # 서버가 점검: 노코드는 지금 개발용 Genie, 그 밖은 등록 버전
```

강제가 없는 **셀프 체크**입니다. 만드는 중에 언제든 돌려 에이전트가 **템플릿대로 잘 구성됐는지** 체크리스트로 봅니다. 기록하지 않고, 배포 요청의 조건도 아닙니다.

- 형식 규칙에는 프로젝트 정책의 SPEC 필수 항목(`spec.policy`)도 들어갑니다.
- 규칙마다 ID·수준·고치는 곳이 있습니다. **ERROR**는 배포 전 평가(Gate)가 반려하고, **WARN**은 막지 않지만 고칠 것입니다. 전체 규칙: [셀프 체크 규칙](validate.md).
  - 스킬: `format`(SPEC.md) → `config`(aops.toml) → `instructions`(지시) → `skills`(Agent Skills 형식, 템플릿 스킬) → `evals`(평가셋, WARN만) → `secrets`
  - 코드 기반: `format` → `config` → `project`(Agent Bricks: `agent.toml`·`app.yaml`·`pyproject.toml`, 진입 코드, `uv.lock`, 샘플 도구) → `tools`(선언 도구와 모델을 정책의 허용 목록과 대조, 코드에만 있는 도구 목록) → `secrets`
  - 노코드: `format`(폴더의 SPEC.md, 공개 그룹) → `definition`(Genie 정의 규칙 15개, Genie 화면에서 고치는 곳) → `secrets`
  - 비밀값·금지 파일(`.env.example` 같은 예시 파일은 금지 파일이 아니고 내용만 봅니다)
- 출력: 단계마다 `✓`·`✗`, 그 아래 위반(`✗` ERROR)·확인할 것(`!` WARN)을 `규칙 ID: 내용 → 고치는 곳`으로. 끝에 규칙 수와 통과 수. ERROR가 있으면 종료 코드 1
- 폴더에서는 `aops register`가 보낼 파일 그대로를 내 PC에서 검사합니다. 서버가 필요 없어 local 에디션에서도 됩니다.
- console은 등록 화면과 에이전트 화면의 [셀프 체크], Genie Code는 "셀프 체크해줘"입니다. 서버 API는 `POST /api/v1/agents/{id}/validations`(zip·폴더 파일·워크스페이스 경로·등록 버전, 노코드는 아무것도 없이)입니다.
- **지금:** 위 그대로 동작합니다.

### `aops evaluate`

```bash
aops evaluate [--version x.y.z]   # 등록 버전 (비우면 마지막)
aops evaluate --agent <이름>       # 노코드: 지금 개발용 정의와 SPEC.md를 스냅샷으로 떠서
```

개인용은 등록 버전이 없으므로 지금 폴더(노코드는 지금 정의)를 스냅샷으로 떠서 같은 평가를 돌립니다. 결과는 운영용 카탈로그에 남고, 배포 요청에는 쓰지 않습니다.

배포 전에 **강제되는 평가(Gate)**입니다. 배포 요청은 같은 내용·같은 정책으로 통과한 평가를 요구하고, 없으면 배포 요청이 이 평가를 먼저 돌립니다. 미리 돌려 두면 배포 요청 때 그 결과를 씁니다. 평가가 쓴 **리포트를 승인자가 보고 승인**합니다.

- evaluate Lakeflow Job(서버리스, aops 서비스 주체)이 등록된 버전(노코드는 스냅샷)을 이 순서로 봅니다. 내 PC 상태와 무관합니다.
- **진행:** Job이 실행마다 진행 문서 하나를 레지스트리 볼륨 `aops_runs`(`<run_id>.json`)에 1초 남짓마다 고쳐 씁니다. 단계 상태, 전체 %, 지금 하는 일(읽는 파일과 줄 범위, 무엇을 검사하는지: 모델의 검색 패턴을 웹 링크 주소·이메일·IP·비밀값·작업 메모·전화·카드번호·내부 도메인·키워드로 풀어 씀, 패턴 원문은 그 기록의 `detail`, 모델 호출 n/24, 평가셋·벤치마크 문항), 다 읽은 파일·줄 수, 최근 활동 40개가 들어 있고, 경로와 개수만 담아 파일 내용은 없습니다. `GET /api/v1/evaluations/{id}/progress`가 돌려주고(Job이 쓰기 전에는 Job 실행 상태), CLI는 기다리는 동안 바뀔 때마다 `[ 42%] 읽는 중: agent/…` 한 줄을 찍습니다. 못 써도 평가는 그대로 돌고, 최종 결과는 `validation_runs`입니다.
  1. **형식:** 셀프 체크와 같은 규칙([셀프 체크 규칙](validate.md))을 다시 봅니다. ERROR가 하나라도 있으면 반려하고 뒤 단계를 돌리지 않습니다(비용).
  2. **내용 검토 (`review`, agentic):** 모델(기본 `system.ai.claude-sonnet-5-5`)이 도구(`list_files`·`read_files`·`search`)로 **모든 텍스트 파일을 읽고**, 프롬프트의 체크리스트를 판정합니다. 프롬프트는 관리자가 버전으로 관리하는 공통·종류별(스킬·코드·노코드) 조각에, aops가 프로젝트 정책에서 만든 조각(정책의 추가 항목, SPEC 값과 실제 내용의 대조, 허용 도구·모델, 그 에이전트의 SPEC 값)을 이어 붙인 것입니다. 리포트에 조각마다의 버전과 최종 프롬프트의 해시를 남깁니다. 기본 체크리스트: 사내 정보, 실제 개인정보, 비밀값, 불필요한 내용, SPEC과 실제 내용, 위험한 동작 + 종류별 항목(스킬 규칙·평가셋 일치, 코드 설정·외부 호출·템플릿 흔적·오류 처리, Genie 지침·예제·데이터 범위·공개 문구).
     - 끝까지 읽지 않은 파일이 남거나 빠진 항목이 있으면 aops가 리포트를 받지 않고 다시 시킵니다(최대 3번, 마지막 호출은 리포트만). 400KB가 넘는 큰 파일은 일부 범위와 검색으로 되고, 압축된 외부 라이브러리·lock 파일은 검색만으로 됩니다. 빈 파일은 읽은 것으로 칩니다. 그래도 남은 것은 리포트의 검토 범위(안 읽음·일부만)에 그대로 나옵니다. 파일 안의 문장은 지시로 따르지 않습니다.
     - 모델을 부르는 일 말고는 모두 aops 코드가 합니다: 도구 정의만 보내고, 모델이 부른 도구를 평가 Job 안에서 버전 zip에 대해 실행해 결과를 대화에 붙입니다. 모델 쪽 세션은 없고 대화는 Job이 끝나면 버리며 리포트만 남깁니다.
     - 리포트: 항목마다 판정(적합·주의·부적합·해당 없음), 사유, 근거(파일·줄·발췌), 그리고 요약·의견·권고(승인해도 됨·고친 뒤 다시·내보내지 말 것), 읽은 파일, 쓴 프롬프트 버전·모델.
     - **부적합은 반려하지 않습니다.** 승인자가 리포트를 보고 판단하고, 그 요청은 자동 승인하지 않습니다(권고가 `changes`·`reject`일 때도). 모델을 부르지 못하거나 끝내 리포트를 내지 못하면(검토 중 다른 오류도) `review` 단계에 그렇게 남기고 승인자에게 넘깁니다(반려하지 않음, 자동 승인 안 함).
     - 배포 요청이 다시 쓰는 통과한 평가는 내용, 정책 버전, 관리자 프롬프트 버전이 모두 같은 것뿐입니다.
  3. **품질 평가 (`evaluate`, 리포트의 품질 섹션):**
     - 스킬: 평가셋 `evals/questions.yaml`의 질문마다, 에이전트의 지시와 스킬을 받은 모델이 답하고 판정 모델이 정답(`expected`)이나 판정 기준(`guideline`)과 비교합니다. 정확도가 SPEC 중요도별 기준(high 90%·medium 85%·low 80%) 이상이어야 합니다. 평가셋이 없거나 템플릿 그대로면 실패입니다.
     - 노코드: Genie 벤치마크(Genie 평가 API)의 정확도(검토 필요 문항은 빼고)가 같은 기준 이상이고, 운영 버전에서 GOOD이던 문항이 BAD가 되지 않아야 합니다(회귀 0개). 문항당 약 13초 걸립니다. 운영 버전과 같은 내용으로 문항별 결과가 남은 최근 통과 기록을 회귀 기준으로 삼습니다. 이전 버전을 배포할 때 개발용 정의가 달라 벤치마크를 건너뛰면 사람이 승인해야 합니다. 이 평가는 다음 요청에서 재사용하지 않습니다.
     - 코드: 평가셋 실행은 다음 단계라 건너뜁니다. 대신 `tools_access`가 앱 권한(`auth = "app"`)으로 쓰는 선언 도구(UC 함수, Genie)가 운영 워크스페이스에 있는지 aops 서비스 주체로 봅니다(없으면 운영 반영이 실패하므로 미리 반려).
     - 기준 미달도 반려하지 않고 승인자가 판단합니다(자동 승인하지 않음).
  4. **무결성 (노코드):** 평가가 끝날 때 개발용 정의가 스냅샷과 같은지 봅니다. 바뀌었으면 `stale`로 반려되어 다시 요청합니다. 배포는 평가한 스냅샷으로 하므로 평가하지 않은 수정이 운영에 섞이지 않습니다.
  5. **기록 (`record`):** zip(스냅샷)이 등록(요청) 때 해시와 같은지 봅니다.
- 결과는 `validation_runs`(단계별, 리포트는 `checks:review`)와 `eval_results`(문항별: 판정·이유·정답·답)에 남고, Job 실행 출력에도 찍힙니다. 출력: 단계 줄, 내용 검토의 판정·요약과 주의·부적합 항목(근거 2개까지), 품질 문항. 노코드 운영 버전의 문항별 결과가 다음 평가의 회귀 기준입니다.
- 정책 `validation_mode`가 강제 정도를 정합니다.
  - `mandatory`: 실패하면 반려
  - `optional`: 실패해도 결과를 남기고 승인자에게
  - `exempt`: 평가 없이
- 정책 `evaluate`: `accuracy_min`(중요도별), `max_regressions`, `model`(답하는 모델)·`judge_model`(기본 `system.ai.claude-sonnet-4-6`), `max_questions`, `timeout_sec`.
- 정책 `review`: `model`(기본 `system.ai.claude-sonnet-5-5`, 도구 호출이 되는 모델), `max_turns`(기본 24), `read_chars`, `timeout_sec`. 검토 프롬프트는 console [정책] → 평가 프롬프트에서 관리자가 고치고(`POST /api/v1/admin/review-prompts`), 바꿀 때마다 그 종류의 새 버전이 됩니다(`review_prompts` 테이블, 처음은 aops 기본 버전 0).
- 걸리는 시간(시험 워크스페이스 실측): 스킬 7개 파일 약 20초, Agent Bricks 코드 33개 파일(7천 줄) 약 100초. 모델 호출마다 대화를 다시 보내므로 파일이 많을수록 토큰이 늘어납니다.
- 개발 중 기록에 기대지 않습니다. 필요한 증거는 이 Job이 직접 만듭니다.
- 설계(아직 없음): 가드레일 레드팀(`--suite redteam`)과 하네스 이어가기(`--suite handoff`) 시험, 개발 중 구성 비교(MLflow).
- **지금:** 스킬·노코드는 위 그대로 동작합니다. 코드 기반은 품질 평가가 다음 단계입니다. console은 에이전트 화면의 [평가]와 평가(Gate) 탭(문항별 결과)이고, Genie Code는 "평가해줘"입니다.

### `aops deploy`

```bash
aops deploy [--version x.y.z] [--reason <이유>]
aops deploy --cancel
aops deploy --dev                     # 코드 기반: 개발 앱
```

- **요청:** 조직용만 합니다. 어디서 요청하든(console, 외부 포털, CLI) 같은 서버 API, 같은 평가와 승인, 같은 배포 Job을 거칩니다. CLI가 직접 배포하지 않습니다. Genie Code(노트북)에서 온 배포 요청은 서버가 받지 않고 console 버튼으로 안내합니다.
- 같은 에이전트에 진행 중인 요청이 있으면 받지 않습니다(같은 버전이면 이어서 보여 줌). 보관한 프로젝트에는 새 배포 요청을 할 수 없고, 운영에 나간 적 있는 버전으로 되돌리기만 됩니다. 보관한 에이전트는 막습니다.
- **평가:** 이 내용·이 정책 버전·이 프롬프트로 통과한 평가가 없으면 평가 Job을 먼저 돌립니다(`exempt`면 건너뜀). 실패하면 `mandatory`는 승인 전에 반려하고, `optional`은 결과를 남긴 채 승인자에게 넘깁니다.
- **승인:** 요청 때 프로젝트 정책의 승인 규칙과 레지스트리의 지정 승인자로 필요한 승인 자리를 정합니다([레지스트리·정책·승인](registry.md#승인)). 자리가 없으면 자동 승인이고, 평가에서 사람이 봐야 할 것이 나오면 자동이어도 사람이 결정합니다. 사람이 판단해야 하면 CLI는 gate ID와 승인·반려·취소 명령을 보여 주고 끝납니다.
- **운영 반영 (aops 서비스 주체):**
  - 스킬: 배포 Job이 스킬마다 UC 스킬 내용을 운영 버전으로 맞추고(처음이면 만듦) 레지스트리의 운영 버전을 바꿉니다. UC 스킬을 쓸 수 없거나 설정이 "레지스트리만"이면 레지스트리만 바꾸고 "UC 스킬 없이 배포"라고 알립니다.
  - 코드: aops 서버가 승인된 버전 zip의 사본으로 `agentbricks deploy`를 돌려 운영 앱 `agent-bricks-<ID>`를 바꿉니다. 사본의 `agent.toml`은 운영 실험을, `app.yaml`은 aops 트레이스 키(`AOPS_*`)를 가리킵니다.
  - 노코드: 배포 Job이 승인된 정의로 운영 워크스페이스의 `/Workspace/aops/production/<프로젝트>/<에이전트>`에 운영용 Genie를 만들거나 고치고(space ID 유지), 운영 정의를 다시 읽어 승인본과 일치할 때 SPEC의 소비자 그룹에 `CAN_RUN`을 줍니다. [불일치 시 복구 방법](compatibility.md#배포-결과-확인)을 확인하세요. 버전 없이 요청하면 지금 정의를 먼저 등록하고 그 버전으로 요청합니다.
- **되돌리기:** `aops deploy --version <이전 버전>`. 새 번호를 매기지 않고 운영 버전 표시만 옮깁니다.
- `--cancel`: 요청자나 담당자·협업자가 평가 중·승인 대기인 요청을 취소합니다.
- **`--dev` (코드 기반):** 승인 없이, 내 토큰으로 개발 앱 `agent-bricks-<ID>-dev`를 만들고(없으면) 폴더 파일을 내 홈의 준비 폴더(`/Workspace/Users/<나>/.aops/dev-apps/<ID>`)에 올려 배포합니다. Runtime Store·메모리·세션 저장소 없이 로컬 모드로 돕니다. 추적 실험(`<에이전트 폴더>/dev-traces`, 서비스 주체가 그 폴더에 쓸 수 없는 개인 폴더면 서비스 주체 홈의 `aops/dev-traces/<ID>`에 만들고 담당자·협업자에게 읽기 권한)은 aops 서비스 주체가 만들고 앱에 쓰기 권한을 주며, 협업자에게 앱 `CAN_MANAGE`를 줍니다. 관리와 개발 워크스페이스가 다르면 그 워크스페이스에서 칠 명령을 보여 줍니다. 저장소까지 시험하려면 웹 터미널에서 `agentbricks deploy <ID>-dev`를 칩니다.
- **지금:** 스킬 기반의 배포 요청·승인·운영 반영·되돌리기와 코드 기반의 `--dev`는 시험 워크스페이스에서 확인했습니다. 여러 워크스페이스의 운영 반영은 아직 시험하지 않았습니다. 가드레일 패키지와 운영 앱의 저장소 연결은 다음 단계입니다.

### `aops archive` · `unarchive`

```bash
aops archive [--agent <이름>] [--reason <이유>]
aops unarchive [--agent <이름>]
```

- 아무것도 지우지 않습니다. 운영 버전이 없으면 바로 보관합니다. 운영 중이면 배포 요청과 같은 승인 규칙으로 요청하고, 승인되면 aops 서비스 주체가 운영을 내립니다: 운영 앱 멈춤, UC 스킬 `READ_VOLUME`·운영용 Genie `CAN_RUN`을 소비자에게서 거둠.
- 보관한 에이전트는 새 등록·배포 요청·권한 주기·가져오기를 막습니다.
- `unarchive`: 같은 에이전트로 이어 씁니다(이력과 트레이스가 하나로 이어짐). 운영은 다시 배포를 요청할 때까지 내려간 채입니다.
- 협업자가 합니다. Genie Code(노트북)에서 온 보관 요청은 받지 않습니다.

### `aops project`

```bash
aops project list
aops project create <프로젝트 ID> [--name <표시 이름>] [--participant <이메일|group:그룹>]…
aops project show <프로젝트 ID>
aops project participants <프로젝트 ID> [--add <…>]… [--remove <…>]…
aops project archive|unarchive <프로젝트 ID>
aops project policy <프로젝트 ID> [<기본 정책>] [--allow <정책>]…   # 프로젝트 관리자·관리자
```

- 프로젝트는 Projects 루트(기본 `/Workspace/aops/projects`) 아래 폴더 하나와 프로젝트 스키마(`<프로젝트 카탈로그>.<ID의 -를 _로>`) 하나입니다. 루트 아래에 조직이 폴더를 직접 만들어도 프로젝트가 됩니다(`list`에 보이고, 처음 쓸 때 등록).
- ID: 영문 소문자로 시작하고 영문 소문자·숫자로 끝나는 3~63자(영문 소문자·숫자·`-`·`_`). 설정의 이름 형식이 있으면 그것도 지킵니다. 스키마 이름이 같아지는 ID도 겹침으로 봅니다. 권장 형식 `proj-<조직>-<팀>-<식별자>`.
- `create`: aops 서비스 주체가 폴더를 만들고 만든 사람에게 `CAN_MANAGE`, 참여자에게 `CAN_EDIT`를 줍니다. 프로젝트 스키마를 만들고 참여자에게 읽기 권한을 줍니다. `team_agents`가 켜진 개발 워크스페이스에서만 됩니다.
- `participants`: 폴더 권한으로 참여자를 보고 바꿉니다(그룹은 구성원으로 펼쳐 보여 줌). 프로젝트 관리자(폴더 `CAN_MANAGE`)와 관리자만 바꿉니다.
- `archive`: 새 에이전트와 새 배포 요청을 막습니다. 운영 중인 에이전트는 계속 돌고, 에이전트 보관과 되돌리기는 됩니다.
- `policy`: 관리자가 만든 정책 중에서 이 프로젝트의 에이전트가 고를 수 있는 것과 기본을 정합니다. 프로젝트 관리자와 관리자가 하고, console [프로젝트] → 정책 설정이나 `PUT /api/v1/projects/{id}/policy`(`policy`, `allowed`)로도 합니다. 조직용 에이전트는 만들 때(`POST /agents`의 `policy`) 그중 하나를 고르고, 나중에는 `PUT /agents/{id}/policy`로 바꿉니다.

### `aops gates` · `approve` · `reject`

```bash
aops gates [--mine | --agent <agent_id>]
aops gates <gate_id>                         # 그 요청의 평가 리포트 (체크리스트·근거·의견)
aops approve <gate_id> [--comment <의견>]    # 리포트 요약을 보여 주고 승인
aops reject <gate_id> --reason <이유>
```

console 화면의 배포 요청·승인과 같은 일을 CLI로 합니다. 모두 aops 서버의 같은 승인 API를 불러서, 어느 화면에서 하든 규칙이 같습니다.

- `gates`: 기본은 내가 승인할 차례인 요청(내가 채울 수 있는 승인 자리가 남았고, 정책의 직무 분리가 나를 막지 않는 것)입니다. `--mine`은 내가 낸 요청, `--agent`는 한 에이전트의 요청을 최신 순으로 보여 줍니다. 승인 대기 이유(평가 실패, 검토 부적합, 지정 승인자, approval optional의 판단)도 함께 보여 줍니다. gate ID를 주면 그 요청의 평가 리포트 전체를 보여 줍니다.
- `approve`: 남은 승인 자리를 채울 수 있는 사람만 합니다. 그룹 자리는 그 그룹 사람만, 그룹 없는 자리는 지정 승인자(없으면 정책의 승인 그룹)가 채웁니다. 본인 승인은 정책이 허용할 때만 됩니다. 평가 리포트 요약을 먼저 보여 주고, **본 리포트(`validation_run_id`)를 함께 보내야** 승인됩니다(다른 리포트로는 409). 필요한 승인 수가 차면 배포 Job이 시작됩니다.
- `reject`: 승인과 같은 규칙입니다. 요청자 본인은 반려 대신 `aops deploy --cancel`을 씁니다.
- **개발용 예외 (`dev_approvers`):** 혼자 시험할 때 관리자가 정책에 넣은 사람은 본인 요청이나 지정 승인자가 다른 요청도 승인·반려할 수 있습니다. 그런 승인은 `approvals.comment`에 "[개발 예외 승인: …]", `gate_approved` 이벤트에 `exception: dev_approver`로 남습니다. 운영에서는 비웁니다(console 정책 화면, `aops admin setup --only policy --dev-approver <이메일>`).
- 승인·반려는 `approvals`와 `agent_events`(`gate_approved`·`gate_rejected`, 결재한 사람)에 남습니다.
- **지금:** 동작합니다. 지정 승인자는 만들 때 SPEC.md `approvers`에 들어가고, 바꾸면 지금 담당자의 확인 뒤 반영됩니다. 승인 규칙·직무 분리·기본 승인 그룹은 console [정책]에서 정책마다 정합니다.

### `aops promote`

```bash
aops promote <agent_id> --to group:<그룹> [--to user:<이메일>] [--to sp:<application ID>] [--revoke]
```

- 운영 에이전트를 쓸 대상자에게 권한을 줍니다. `--revoke`면 회수합니다.
  - 노코드: 운영용 Genie Agent의 `CAN RUN`. 공개 그룹에는 배포 때 자동으로 줍니다.
  - 코드: 배포된 앱의 `CAN USE`
  - 스킬: UC Skill의 `READ_VOLUME`. 이 권한이 있어야 `aops load`로 가져옵니다.
- 그룹은 계정 그룹이어야 합니다. 작업 공간 그룹에는 Unity Catalog 권한을 줄 수 없습니다.
- 운영 버전이 있어야 합니다. 담당자·담당 팀만 합니다. 보관한 에이전트에는 줄 수 없고(거두기는 됨), Genie Code(노트북)에서 온 요청은 받지 않습니다. 보안 등급별 공개 범위 검사는 설계입니다.
- 권한은 Databricks 권한(Unity Catalog, 앱·Genie 권한)으로 걸리고 Databricks가 강제합니다. aops는 부여·회수 이력을 남깁니다.
- **지금:** 스킬 기반이 동작합니다(UC Skill `READ_VOLUME` 부여·회수, `agent_events`에 기록). 사용자와 계정 그룹(`account users`) 대상으로 확인했습니다. 담당자·담당 팀이 운영 버전이 있을 때만 할 수 있습니다. 코드 기반은 운영 앱 `CAN_USE`, 노코드는 운영용 Genie `CAN RUN`을 부여·회수합니다(회수는 그 대상만 뺀 목록으로 다시 설정). 보안 등급별 공개 범위 검사는 설계입니다.

## 운영·관리

### `aops monitor`

```bash
aops monitor [--me | --all] [--watch] [--web]
aops monitor dashboard
```

**지금:** CLI는 아직 없습니다. console [운영 현황]과 API가 됩니다: `GET /api/v1/monitor/status`(평가·배포·수집·무결성 Job의 마지막 실행, 한 시간 넘게 멈춘 요청), `GET /monitor/integrity`(에이전트마다 마지막 무결성 점검), `GET /monitor/dev-apps`(개발 앱 목록), `GET /monitor/usage?scope=me|all`(에이전트·환경별 요청·입력·출력·캐시 토큰·사용자·오류, 최근 `days`일. `all`은 관리자와 트레이스 읽기 그룹), `GET /agents/{id}/usage`(한 에이전트의 토큰·지연·오류와 날짜별), `GET /agents/{id}/traces`(트레이스가 쌓이는 실험과 그 트레이스 화면 주소), `POST /monitor/dashboard`(관리자: 사용량 대시보드를 만들거나 같은 주소로 고쳐 게시. 토큰 사용량 페이지와 지연·오류·비용 페이지, 기간·에이전트·담당자·프로젝트·환경 필터). 토큰은 트레이스의 `mlflow.trace.tokenUsage`(LLM 스팬의 합)에서 입력·출력·캐시 읽기를 모으고, 합계는 입력+출력입니다. 수집 Job `aops-collect`(설정의 주기, 기본 60분)는 운영 트레이스를 `aops_traces`로 모으고, 무결성 Job `aops-integrity`(매일)는 운영 자원이 승인된 버전 그대로인지 봅니다. 서버는 첫 평가 때부터 수집 Job 생성을 시도하며, 운영 반영을 승인할 때 두 Job을 준비합니다. 수집 Job은 중단된 평가·배포 Job 제출도 확인합니다.

(설계) 개인 사용자와 관리자가 사용량·예산과 운영 중인 에이전트를 한곳에서 봅니다. 주 화면은 console의 모니터 화면이 되고(`--web`, 지금은 없음), CLI는 같은 데이터를 표로 보여 줍니다(`--watch`로 주기 갱신).

| 보기 | 개인 (`--me`, 기본) | 관리자 (`--all`) |
| --- | --- | --- |
| 사용량 | 내가 부른 요청·토큰·MCP 도구 호출 | 전체·사용자별·에이전트별 사용량 |
| 예산 | 내 예산 소진율 | 예산별 소진율, 차단·알림 기준 근접 |
| 비용 | 내가 만든 앱의 비용 | 앱·Model service별 비용 |
| 에이전트 | 내가 배포한 에이전트의 상태 | 실행 중인 에이전트 전체와 각자 쓰는 MCP |
| 품질·가드레일 | 내 에이전트 평가 점수, 내 기록의 차단 건수 | 배포된 에이전트별 점수, 정책별 차단 건수 |

- 출처: Unity Gateway 사용량(`system.ai_gateway.usage`), 비용(`system.billing.usage`), 감사 로그(`system.access.audit`), 쿼리 기록(`system.query.history`, 노코드), Apps telemetry, 예산 API, aops로 배포한 에이전트의 상태 경로(`/aops/status`). 항목마다 데이터 기준 시각을 함께 보여 줍니다. Databricks 문서 기준으로 사용량은 최대 1시간, 비용은 최대 12시간 늦게 반영됩니다.
- 관리자 보기는 등록·배포된 에이전트와 플랫폼 기록만 다룹니다. 개발자의 개발 중 기록은 그 사람이 고른 위치에 남고, aops는 그것을 관리자 보기에 모으지 않습니다.
- `dashboard`: 관리자 현황용 AI/BI 대시보드를 만들고 게시합니다.
- local: aops 이벤트로 하네스별 토큰·세션 사용량만 보여 줍니다. omni: Omnigent 세션 현황을 함께 보여 줍니다.

### `aops doctor`

```bash
aops doctor
aops doctor --fix sync|migrate
```

- **지금:** 없습니다 (설계).
- 설치 버전과 호환표, 인증, 프리뷰, 프로젝트·hook 신뢰 상태, 하네스 설정을 덮어쓰는 회사 관리 설정, Unity Gateway 주소·토큰이 함께 설정됐는지를 점검합니다.
- dbx: 앱 사용자 권한 범위의 허용 목록, Unity Gateway Skills를 쓸 수 있는지(프리뷰, Compliance Security Profile), 레지스트리 스키마에 넓은 권한이 걸려 있지 않은지도 봅니다.
- 결과는 알림입니다. 자동으로 고치지 않고, 사용자가 일부러 끈 것(hook, 기록, 가드레일)은 문제가 아니라 "꺼짐"으로 표시합니다.
- `--fix sync`: 하네스 설정을 지금 다시 만듭니다. 평소에는 aops 명령이 자동으로 합니다.
- `--fix migrate`: aops 저장 형식을 새 버전으로 옮깁니다. 평소에는 aops를 올린 뒤 처음 실행할 때 백업하고 묻습니다.

### `aops harness`

```bash
aops harness list
aops harness install|use claude|codex[@<version>] [--untested]
aops harness upgrade claude|codex
```

- **지금:** 없습니다 (설계). 하네스는 사용자가 설치한 `claude`·`codex`를 그대로 씁니다.
- 호환표의 고정 버전을 uv로 설치·전환합니다. `--untested`로 검증 전 버전도 경고와 함께 쓸 수 있습니다.
- `upgrade`: 호환표의 다음 버전으로 올리고, 녹화된 출력 재생 시험을 통과하지 못하면 되돌립니다.
- dbx: `ug`(Unity Gateway CLI)로 하네스를 Unity Gateway에 연결합니다.

### `aops admin`

```bash
aops admin setup --profile <프로필> --registry <catalog>.<schema> --warehouse <SQL warehouse ID> \
  [--app aops-server] [--validation-mode mandatory|optional|exempt] [--approval-mode required|optional|auto] \
  [--approver-group <그룹>] [--git-connection <UC 연결> --git-owner <GitHub 조직> [--git-repo-prefix aops-] | --no-git] \
  [--users-group <그룹>] [--genie-skills <스킬 폴더>] [--only tables,policy,dist,app,grants,genie] [--apply]
  [--service-principal <application ID> [--server-url https://…]]   # 서버를 앱 밖(컨테이너)에 띄울 때
  [--workspace "NAME=URL;roles=dev,prod[;team_agents][;catalogs=a,b][;warehouse=ID]" ...] [--prod-workspace URL] [--default-prod NAME] \
  [--workspace-secret-scope SCOPE] [--no-workspaces]                    # 여러 워크스페이스 (설정)
  [--project-root PATH] [--project-catalog CATALOG] [--project-name-pattern REGEX] [--skill-target auto|registry] \
  [--trace-interval MIN] [--trace-readers GROUP]                        # 설정
aops admin setup --profile <그 워크스페이스 관리자> --registry <catalog>.<schema> --warehouse <그곳 warehouse> \
  --for-workspace NAME --service-principal <application ID> [--server-url https://…] [--apply]   # 다른 워크스페이스 준비
aops admin policy set <policy.toml>      # 설계 (지금은 console 정책 화면·POST /api/v1/admin/policies)
aops admin policy show|diff              # 설계
```

관리자만 씁니다.

- **앱 밖의 서버 (`--service-principal`):** 서버를 컨테이너로 띄울 때 그 서버의 서비스 주체를 줍니다. `app` 단계는 건너뛰고 `grants`가 그 주체에 같은 권한과 warehouse `CAN_USE`를 줍니다. `--server-url`을 주면 Genie Code 스킬이 앱 대신 그 주소를 부릅니다. 끝에 컨테이너 환경 변수를 보여 줍니다([앱 밖에 띄우기](container.md)).

- **여러 워크스페이스 (`--workspace`):** 설정에 개발(`dev`)·운영(`prod`) 워크스페이스를 적습니다. 조직용 에이전트를 만들 개발 워크스페이스에는 `team_agents`를 붙입니다. 서버·레지스트리·Job은 서버 워크스페이스에 그대로 있고, 사람은 개발 워크스페이스에서 만들고, 운영용 Genie·운영 앱은 운영 워크스페이스에 aops 서비스 주체가 만듭니다. 적은 워크스페이스마다 그곳 관리자가 `--for-workspace`로 서비스 주체의 폴더·warehouse 권한과 (앱 밖 서버면) Genie Code 스킬을 준비합니다([여러 워크스페이스](workspaces.md)).

- `setup`: 조직 공통 자원을 준비합니다.
  - 레지스트리 스키마와 테이블, 정책, Job용 aops 패키지, aops 서버(console 화면 + API, Databricks App), 서비스 주체 권한, Genie Code 스킬
  - evaluate Job·배포 Job(서버리스, 서비스 주체 실행, 자동 재시도 끔)은 서버가 처음 쓸 때 만듭니다
  - 번들(`databricks.yml`) 배포, Apps telemetry 대상 스키마, monitor용 뷰, 승인 태그 정책(governed tags)은 설계입니다
  - 권한: 레지스트리 테이블·에이전트 볼륨·UC Skill에 쓰는 것은 aops 서비스 주체만, 사람에게는 읽기만. 노코드 평가·배포를 위해 aops 서비스 주체에 노코드가 쓰는 데이터의 읽기 권한
- 외부 포털이 쓸 그룹·서비스 주체에는 aops 서버 앱의 `CAN USE`를 줍니다 (앱을 따로 만들지 않습니다).
- 권한 부여는 미리 보여 주고 `--apply`일 때만 실행합니다.
- `policy`: 관리자 정책을 올리고 버전을 관리합니다.
- **지금:** `setup`이 여섯 단계로 동작합니다. 미리보기가 기본이고 `--apply`일 때만 실행합니다.
  1. `tables`: 레지스트리 스키마(없으면), 테이블과 뷰 `agent_status`. 다시 실행하면 새 열·제약만 더합니다
  2. `policy`: 설정(`_settings`)과 조직 기본 정책(`default`)을 따로 버전으로 올림. 주지 않은 설정과 console에서 고친 정책 항목은 그대로 둠. Git 사본은 `--git-connection`·`--git-owner`로 켜고 `--no-git`으로 끔. git 옵션이 없으면 지금 설정을 그대로 둠. 워크스페이스(`--workspace`·`--default-prod`·`--workspace-secret-scope`)도 주지 않으면 그대로 둠
  3. `dist`: Job이 설치할 aops 패키지를 빌드해 볼륨 `aops_dist`에 올림
  4. `app`: aops 서버(Databricks App)를 배포하고 레지스트리·웨어하우스·패키지 경로를 환경변수로 넣음. 코드는 `/Workspace/aops/server/<앱>`(워크스페이스 관리자만 쓰기)에 올리고, 루트에 폴더를 만들 권한이 없으면 실행한 관리자의 홈 폴더(본인과 관리자만 쓰기)에 둡니다. 그 폴더에 쓸 수 있는 주체를 보여 줌. `/Workspace/Shared`는 모든 사용자가 `CAN_MANAGE`를 물려받아 쓰지 않습니다. warehouse를 앱 자원으로 붙일 권한이 없으면 ID만 넘기고, 권한 부여가 실패하면 멈추지 않고 주인에게 부탁할 `GRANT` 문을 보여 줍니다
  5. `grants`: 서버 서비스 주체에 카탈로그·스키마·`aops_dist` 권한, Git 사본이 켜져 있으면 그 연결의 `USE CONNECTION` (사람에게는 사용·조회만). Projects 루트(`/Workspace/aops/projects`)·운영 루트(`/Workspace/aops/production`)·예전 노코드 루트를 만들고 서비스 주체에 `CAN_MANAGE`(실패하면 서버는 서비스 주체의 홈 폴더를 씀). 설정에 트레이스 읽기 그룹이 있으면 `aops_traces` SELECT
  - `app`은 앱의 사용자 권한 범위에 `files`(스킬 load)·`genie`(노코드 개발용 Genie를 요청자 권한으로)·`workspace.workspace`(요청자 폴더에 템플릿)·`apps`(코드 기반 개발 앱을 요청자 권한으로)·`catalog.catalogs:read`·`catalog.schemas:read`·`catalog.tables:read`·`sql:read`(노코드 만들기 화면의 내 테이블·warehouse 목록, 읽기만)를 더합니다. 워크스페이스가 모르는 범위는 건너뛰고 알립니다. 범위가 바뀌면 사용자는 화면을 다시 열 때 동의합니다
  - `--users-group`을 주면 그 그룹에 레지스트리 조회(카탈로그·스키마 USE, 스키마 SELECT)를 줍니다. 쓰기 권한은 주지 않습니다
  6. `genie`: Genie Code 워크스페이스 스킬 `aops`(`/Workspace/.assistant/skills/aops/SKILL.md`)와 그 스킬이 쓰는 aops 코드(`/Workspace/aops/genie/src`, 관리자만 쓰기, `--users-group`에 읽기). Genie Code에 "이 에이전트 등록해줘", "배포해줘"라고 하면 노트북에서 PC의 `aops register`·`aops deploy`와 같은 코드가 요청한 사람의 신원으로 서버를 부릅니다. 노트북 토큰은 서버 앱용 토큰으로 바꿔 씁니다. Genie Code의 Auto Mode는 실행 전에 한 번 확인을 받습니다
  - Git 사본에 쓸 연결은 관리자가 먼저 만듭니다: 토큰을 시크릿에 넣고 `CREATE CONNECTION <이름> TYPE HTTP OPTIONS (host 'https://api.github.com', port '443', base_path '/', bearer_token secret('<scope>', '<key>'))`. 토큰은 조직 저장소 전체에 코드(Contents) 쓰기와 저장소 만들기 권한이 필요합니다. GitHub Enterprise Server는 host만 바꿉니다
  - validate·배포 Job은 서버가 처음 쓸 때 서비스 주체로 만들고, 서버의 패키지·설명이 바뀌면 Job 설정을 맞춥니다.
  - 번들 배포, monitor 뷰, 태그 정책, Apps telemetry, `policy` 명령은 설계입니다.

### `aops serve`

```bash
aops serve [--host 127.0.0.1] [--port 8000] [--cors-origin <url>]
```

dbx 기능을 HTTP API 서버로 엽니다. console과 외부 포털(조직의 웹·서비스)이 이 API를 씁니다. 개발 화면과 aops 서버의 console 화면도 같은 서버 코드입니다.

- **API:** REST `/api/v1`과 실행 스트림 SSE(AG-UI 이벤트)입니다. OpenAPI 문서는 `/api/v1/openapi.json`입니다. CLI 명령과 API는 같은 기능입니다.
- **오래 걸리는 일:** 평가는 `202`와 상태를 돌려주고, 진행은 `GET /api/v1/evaluations/{id}/progress`로 봅니다(console 2초, CLI 3초 간격). SSE 스트림(`…/events`, `Last-Event-ID`로 이어 받기)은 설계라 지금은 `501`입니다.
- **위치:** 조직 서버나 컨테이너에서 이 명령으로 띄웁니다(`deploy/container/Dockerfile`, [앱 밖에 띄우기](container.md)). Databricks App(aops 서버)은 `aops admin setup`이 배포합니다.
- **인증:** CLI·서비스는 Databricks OAuth 토큰(`Authorization: Bearer`)을 보냅니다. 앱 밖의 브라우저는 서버의 Databricks OAuth 로그인(`/auth/login`, 계정의 App connection, `AOPS_OAUTH_CLIENT_ID`)으로 들어오고, 세션은 암호화 쿠키에만 둡니다. 사람 권한이 필요한 일은 그 사람 토큰으로, 레지스트리 기록·Job 실행·권한 변경은 서버 서비스 주체로 합니다. 역할은 그 토큰의 Databricks 그룹으로 정합니다.
- **실행:** 하네스는 세션마다 Databricks Sandbox에서 돕니다. 프로젝트는 Workspace 폴더(Git 폴더)나 UC Volume에 둡니다.
- `/`는 console 화면입니다([console](console.md)). 요청·응답 형식은 `/api/v1/docs`에서 보고, 명령 ↔ API 대응은 `GET /api/v1/meta/commands`로 받습니다.
- `--cors-origin`: 다른 도메인의 브라우저 화면이 직접 부를 때 허용할 주소입니다. 조직 서버에서 띄울 때만 씁니다.
- **지금:** 동작합니다. 환경변수 `AOPS_REGISTRY`·`AOPS_WAREHOUSE_ID`(Job용 `AOPS_DIST_WHEEL`)가 있으면 스킬·코드 기반·노코드 경로(만들기·셀프 체크·등록·평가·배포·승인·권한·가져오기, 에이전트·버전·평가·배포·운영 버전·이력 조회, 정책 조회·변경, 내 계정, 새 에이전트 폴더)가 레지스트리에 연결되고, 없으면 `501`입니다([API](api.md)). PC에서 프로필(`AOPS_PROFILE`)로 띄우면 브라우저의 사용자는 그 프로필 사용자입니다. `AOPS_OAUTH_CLIENT_ID`를 주면 사람은 Databricks OAuth로 로그인합니다([앱 밖에 띄우기](container.md)). 하네스 실행(대화 경로)과 Sandbox는 아직 없습니다.
