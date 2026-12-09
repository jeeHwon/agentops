# 에이전트 폴더

[README](../README.md) · [개요](overview.md) · [명령어](commands.md) · [에이전트 폴더](project.md) · [레지스트리·정책·승인](registry.md) · [API](api.md) · [console](console.md) · [앱 밖에 띄우기](container.md) · [여러 워크스페이스](workspaces.md)

모든 종류에 `SPEC.md`와 `aops.toml`이 있습니다. 폴더가 어디에 생기는지는 개인용·조직용이 정합니다.

| 구분 | 폴더 |
| --- | --- |
| 개인용 | `/Workspace/Users/<나>/aops/<에이전트>` (PC에서 `aops init`으로 만들면 그 자리) |
| 조직용 | `<Projects 루트>/<프로젝트>/<에이전트>` (기본 루트 `/Workspace/aops/projects`) |

## 스킬 기반

```text
my-agent/
├── README.md                 [안내] 폴더 구조, 고칠 곳, 쓰는 법
├── SPEC.md                   [고침] 에이전트 명세 (레지스트리에 들어가는 값)
├── aops.toml                 [고침] aops 설정
├── agent/
│   ├── instructions.md       [고침] 하네스 공통 지시
│   └── skills/
│       └── my-skill/
│           └── SKILL.md      [고침] 스킬 템플릿: 폴더 이름과 내용을 내 스킬로
├── evals/
│   └── questions.yaml        [고침] 평가 문항: 질문과 정답(expected)이나 판정 기준(guideline)
├── .gitignore                runs/, .aops/
├── CLAUDE.md  AGENTS.md      [aops] Claude Code·Codex용 지시 (instructions.md 사본)
├── .claude/skills/           [aops] Claude Code용 스킬 사본
├── .agents/skills/           [aops] Codex용 스킬 사본
├── runs/                     [aops] 세션·턴·원본 이벤트 (SQLite)
└── .aops/                    [aops] 인계 파일, 설정 생성 기록
```

- **[고침]**은 사람이 고치는 원본이고, **[aops]**는 aops가 원본에서 만듭니다. `aops run` 직전마다 원본에서 하네스 설정을 다시 맞춥니다.
- 버전 zip에는 원본만 들어갑니다. 하네스 설정과 기록(`runs/`·`.aops/`)은 빼고, 받는 쪽(`aops load`)에서 다시 만듭니다.
- 스킬은 [Agent Skills](https://agentskills.io) 형식입니다. 폴더 이름이 스킬 이름이고, `SKILL.md`의 `name`은 폴더 이름과 같아야 합니다.
- 운영에 나갈 때 스킬 폴더마다 UC 스킬 `<프로젝트 카탈로그>.<프로젝트 스키마>.<에이전트 ID>__<스킬>`이 생기고, 내용은 늘 운영 버전입니다. 지시문은 UC 스킬이 아니라 버전 zip에만 있습니다.
- 템플릿(`my-skill`, 템플릿 설명)을 그대로 두면 셀프 체크에서 ERROR이고 평가에서 반려됩니다. 규칙 전체: [셀프 체크 규칙](validate.md).
- 평가 문항은 질문마다 `id`·`text`와 `expected`나 `guideline`을 씁니다. 평가가 에이전트의 지시·스킬을 받은 모델로 답하고 판정 모델로 채점합니다. 정확도 기준은 SPEC 중요도별(high 90%·medium 85%·low 80%)이고, 미달은 반려하지 않고 승인자에게 보여 줍니다.

## 코드 기반 (Agent Bricks)

Agent Bricks 템플릿(`agent.toml`, `app.yaml`, `pyproject.toml`, `agent/`, `runtime/`, `ui/`, `tests/`)에 `SPEC.md`와 `aops.toml`이 더해진 폴더입니다.

- `agent.toml`의 `[[tools]]`에 선언한 도구(`uc_function`·`mcp`·`genie_agent`·`genie_one`·`sandbox`)는 정책의 허용 목록과 대조합니다. 운영 반영 때 Agent Bricks가 `auth = "app"`인 도구의 권한을 aops 서비스 주체 권한으로 운영 앱에 주므로, 평가가 그 도구가 운영 워크스페이스에 있는지 미리 봅니다.
- 코드에만 있는 도구(`agent/tools/`의 함수, `agent/mcps.py`의 주소, 직접 부르는 API)는 목록으로 보여 줍니다(기본 WARN).
- 쓰는 모델(`[experimental.model_services]`, 코드 안의 모델 이름)은 정책의 허용 모델과 대조합니다.
- 개발 앱(`agent-bricks-<ID>-dev`)과 운영 앱(`agent-bricks-<ID>`)은 이 폴더의 원본을 고치지 않고 사본의 `app.yaml`에 추적 실험과 aops 트레이스 키(`AOPS_*`)를 넣어 배포합니다. 개발 실험은 에이전트 폴더의 `dev-traces`이고, aops 서비스 주체가 쓸 수 없는 개인 폴더면 서비스 주체 홈에 두고 담당자·협업자가 읽습니다.

## 노코드 (Genie Agent)

폴더에는 `SPEC.md`와 개발용 Genie(폴더 안의 객체)가 있습니다. 등록하면 aops가 개발용 Genie의 지금 정의를 JSON(`genie/space.json`)으로 떠서 `SPEC.md`·`aops.toml`과 함께 버전 zip으로 둡니다. 운영용 Genie는 프로젝트 폴더가 아니라 운영 워크스페이스의 `/Workspace/aops/production/<프로젝트>/<에이전트>`에 aops 서비스 주체가 만듭니다.

## `SPEC.md`

```yaml
---
agent_id: price-helper
name: 가격 도우미
build_type: skill              # skill | code | no_code
scope: team                    # personal | team (만들 때 정하고 바꾸지 않음)
project: proj-hr-team1-0001    # team일 때 속한 프로젝트
owner:                         # 담당자. 비우면 처음 등록한 사람
owner_group:                   # 담당 팀
approvers:                     # 지정 승인자: 이메일이나 group:<그룹>, 쉼표로
service_criticality: medium    # low | medium | high
data_sensitivity: internal     # public | internal | confidential | personal
security_level: general        # 설정의 보안 등급
consumer_group:                # (노코드) 운영 반영 때 CAN_RUN을 받을 그룹
target_workspace:              # (코드·노코드, 선택) 운영 워크스페이스 이름. 비우면 설정의 기본
description: 대량 구매 할인 규정으로 합계를 계산한다
---
```

- 꼭 채울 항목과 허용 값은 프로젝트 정책이 더 정합니다(`spec_required`). 어기면 셀프 체크·평가 ERROR입니다.
- 담당자와 지정 승인자는 레지스트리에 기록된 값이 기준입니다. SPEC.md에서 바꿔 등록하면 따로 보여 주고, 지금 담당자가 확인해야 반영합니다(`aops register --confirm-owner`, `aops owner-change`).

## `aops.toml`

```toml
config_version = 1

[project]
name = "price-helper"
edition = "dbx"                # local | dbx | omni

[agent]
harness = "claude"             # (스킬) 새 세션의 기본 하네스: claude | codex
instructions = "agent/instructions.md"
skills = ["agent/skills/*"]
user_settings = false          # true면 aops run(Claude)이 개인 설정(~/.claude)도 읽음

[session]
handoff_tokens = { codex = 2000, claude = 4000 }   # 하네스를 바꿀 때 넘길 앞 대화의 크기

[dbx]
profile = ""                   # Databricks CLI 프로필. 환경 변수 AOPS_PROFILE이 먼저
server = ""                    # aops 서버 주소. 환경 변수 AOPS_SERVER가 먼저
trace = true                   # aops run마다 개발 트레이스를 남김
experiment = ""                # 비우면 /Users/<나>/aops/<이름>
```

- 노코드 폴더의 `aops.toml`에는 `[agent] build_type = "no_code"`가 있습니다. 종류는 SPEC.md의 `build_type`이 정합니다.
- `edition = "custom"`으로 된 예전 폴더는 `dbx`로 읽습니다.
- `aops run`의 트레이스에는 `aops.agent_id`·`aops.version`(`dev`)·`aops.project`·`aops.scope`·`aops.build_type`·`aops.env`·`aops.workspace` 키가 붙습니다.
