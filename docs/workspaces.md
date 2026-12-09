# 여러 워크스페이스 (관리 · 개발 · 운영)

[README](../README.md) · [개요](overview.md) · [명령어](commands.md) · [에이전트 폴더](project.md) · [레지스트리·정책·승인](registry.md) · [API](api.md) · [console](console.md) · [앱 밖에 띄우기](container.md) · [여러 워크스페이스](workspaces.md)

aops는 기본으로 워크스페이스 하나에서 돕니다. 필요하면 역할마다 워크스페이스를 나눕니다.

> 코드와 단위 테스트까지 됩니다. 같은 메타스토어의 실제 워크스페이스 여러 개에서는 아직 시험하지 않았습니다.

## 역할

| 역할 | 하는 일 | 정하는 법 |
| --- | --- | --- |
| 관리 (control) | aops 서버, 운영용 카탈로그(레지스트리·`aops_traces`), 평가·배포·수집·무결성 Job | 늘 aops 서버의 워크스페이스 |
| 개발 (dev) | 사람이 에이전트를 만들고 고치는 곳. 조직용은 `team_agents`가 켜진 곳에서만 | 설정 `roles.dev` |
| 운영 (prod) | 운영 앱, 운영용 Genie, 운영 실험이 있는 곳 | 설정 `roles.prod` |

- 한 워크스페이스가 여러 역할을 가질 수 있습니다.
- 개발 워크스페이스를 적지 않으면 서버의 워크스페이스가 개발을 맡고 조직용도 만들 수 있습니다. 운영을 적지 않으면 서버의 워크스페이스가 운영을 맡습니다.
- 스킬 기반의 운영(UC 스킬)은 메타스토어에 있어 어느 워크스페이스에도 매이지 않습니다.

## 설정

```bash
# ① 워크스페이스 하나: 설정 없음

# ② 운영만 나눔
aops admin setup ... --prod-workspace https://adb-2.azuredatabricks.net --only policy --apply

# ③ 관리 · 개발 여럿 · 운영을 모두 나눔 (aops 서버는 관리 워크스페이스에 있음)
aops admin setup --profile <관리 워크스페이스 관리자> --registry <catalog>.<schema> --warehouse <ID> \
  --workspace "personal=https://adb-1.azuredatabricks.net;roles=dev" \
  --workspace "team=https://adb-2.azuredatabricks.net;roles=dev;team_agents" \
  --workspace "prod=https://adb-3.azuredatabricks.net;roles=prod;catalogs=prod;warehouse=<운영 warehouse ID>" \
  --workspace-secret-scope aops --only tables,policy,grants --apply
```

| 옵션 | 뜻 |
| --- | --- |
| `--workspace NAME=URL;roles=…` | 워크스페이스를 더하거나 바꿉니다(여러 번). `roles`는 `dev`·`prod`. 예전 이름 `target`은 `prod`로 읽습니다 |
| `team_agents` | (개발) 조직용 에이전트를 만들 수 있는 곳. 기본은 꺼짐 |
| `catalogs=a,b` | (운영) 운영 데이터가 있어도 되는 카탈로그. 노코드의 데이터 소스가 밖에 있으면 ERROR |
| `warehouse=ID` | 그 워크스페이스의 SQL warehouse |
| `--prod-workspace URL` | 운영만 나눌 때 (이름 `prod`) |
| `--default-prod NAME` | 운영 워크스페이스가 여럿일 때 SPEC.md `target_workspace`가 없으면 쓸 곳 |
| `--workspace-secret-scope SCOPE` | 다른 워크스페이스를 부를 aops 서비스 주체의 OAuth client ID·secret이 든 시크릿 범위 |
| `--no-workspaces` | 다시 워크스페이스 하나 |

설정은 워크스페이스 주소를 한 번 적고(`workspaces`), 역할이 이름을 가리키는 형태(`roles`)로 남습니다. 역할을 워크스페이스마다 적던 예전 형태도 읽습니다.

### 다른 워크스페이스 준비

설정에 적은 워크스페이스마다 그 워크스페이스의 관리자 프로필로 한 번 실행합니다.

```bash
aops admin setup --profile <그 워크스페이스 관리자> --registry <catalog>.<schema> --warehouse <그 워크스페이스 warehouse ID> \
  --for-workspace team --service-principal <aops 서비스 주체 application ID> [--server-url https://<앱 밖 서버>] --apply
```

aops 서비스 주체가 배정돼 있는지 보고(없으면 계정 관리자에게 부탁하라고 하고 멈춤), Projects 루트·`/Workspace/aops/production`에 서비스 주체 `CAN_MANAGE`, warehouse `CAN_USE`를 줍니다. 처음에는 aops 서비스 주체를 각 워크스페이스의 관리자로 두고, 나중에 필요한 권한만 남깁니다.

## 관리와 개발을 나눌 때

앱이 받는 사용자 토큰과 Genie Code가 쓰는 토큰은 앱의 워크스페이스에서만 통합니다. 그래서 관리와 개발을 다른 워크스페이스로 나누면 개발 워크스페이스에서 할 수 있는 일이 줄어듭니다.

| 할 일 | 관리 = 개발 | 관리 ≠ 개발 |
| --- | --- | --- |
| 브라우저로 aops 화면 쓰기 | 됨 | 됨 |
| 개발 워크스페이스의 Genie Code로 aops 부르기 | 됨 | 안 됨 |
| 에이전트 만들기 | 됨 (그 사람의 권한으로) | aops 서비스 주체가 만들고, 만든 사람에게 그 폴더 권한을 줌 |
| 노코드의 개발용 Genie 만들기 | 됨 | 본인이 그 워크스페이스의 Genie 화면에서 에이전트 폴더 안에 만들고, aops가 찾아 연결 |
| 폴더에서 등록 | 됨 | 협업자인지 확인한 뒤 aops 서비스 주체가 폴더를 읽어 버전을 만듦 |
| 코드 기반의 개발 앱 | [개발 배포] 버튼 | aops가 그 워크스페이스에서 칠 명령을 알려 줌. 앱이 생긴 뒤 버튼을 다시 누르면 실험과 협업자 권한을 붙임 |
| 폴더·zip 올려 등록, 배포 요청, 승인, 권한 주기, 조회 | 됨 | 됨 |

> 관리 ≠ 개발 열에서 aops 서비스 주체가 대신하는 일(에이전트 만들기, 개발용 Genie를 찾아 연결, 폴더를 읽어 등록)은 다음 단계입니다. 지금은 앱 밖 서버로 개발 워크스페이스의 토큰을 쓰거나, 폴더·zip을 올려 등록합니다. 개발 앱 안내는 됩니다.

관리와 개발을 나누고도 개발 워크스페이스의 Genie Code까지 쓰려면 앱 밖 서버([앱 밖에 띄우기](container.md))를 씁니다. 앱 밖 서버는 기본 설치에 없는 선택 모듈입니다.

## 요청이 어느 워크스페이스에서 왔나

CLI와 Genie Code는 앱 밖 서버를 부를 때 자기 토큰과 함께 `X-Aops-Workspace: <그 워크스페이스 주소>`를 보냅니다. 서버는 설정에 있는 주소일 때만 받고, 그 워크스페이스에서 신원을 확인합니다. Databricks App 안에서는 이 헤더를 읽지 않습니다.

- 만들기는 개발 워크스페이스에서만, 조직용은 `team_agents`가 켜진 곳에서만 됩니다.
- 에이전트 폴더는 그 폴더가 있는 워크스페이스의 토큰으로만 읽습니다.

## 운영으로 넘기기

- 배포 요청 때 운영 워크스페이스가 정해져 요청 기록에 남습니다(SPEC.md `target_workspace`, 없으면 기본).
- **노코드:** 평가(벤치마크)는 개발용 Genie에서 돕니다. 승인되면 배포 Job이 운영 워크스페이스의 `/Workspace/aops/production/<프로젝트>/<에이전트>`에 운영용 Genie를 만들거나 고칩니다. 프로젝트 폴더에 두지 않는 것은, 참여자가 고칠 수 있는 곳에 있으면 고치는 즉시 운영이 바뀌기 때문입니다.
- **코드 기반:** aops 서버가 운영 워크스페이스에 그곳의 서비스 주체로 `agentbricks deploy`합니다. 운영 실험은 운영 워크스페이스가 프로젝트의 워크스페이스와 같으면 에이전트 폴더 안(`<에이전트 폴더>/traces`), 다르면 `/Workspace/aops/production/<프로젝트>/<에이전트>/traces`에 둡니다.
- **권한·가져오기:** 운영 자원이 있는 워크스페이스에서 합니다. 노코드 `CAN_RUN`은 그 워크스페이스에 배정된 사람·그룹에게만 줄 수 있습니다.
- 개발자는 운영 워크스페이스에 들어가지 않아도 aops 화면(배포 상태, 리포트, 운영 버전)과 중앙 트레이스로 운영을 봅니다.

## 카탈로그 바인딩

- 운영용 카탈로그(레지스트리, `aops_traces`)는 관리 워크스페이스에만 묶어도 됩니다.
- 프로젝트 스키마(버전 파일, UC 스킬)는 개발 워크스페이스에서도 읽혀야 합니다. 프로젝트 카탈로그를 운영용 카탈로그와 따로 둘 때는 개발 워크스페이스에도 묶습니다.
- 노코드 운영 데이터 카탈로그(`catalogs`)는 운영 워크스페이스에 묶여 있어야 운영용 Genie가 읽습니다.

## 서비스 주체의 자격

서버가 다른 워크스페이스를 부를 때 이 순서로 찾습니다.

1. `AOPS_WORKSPACE_PROFILES=name=profile,…`: PC에서 띄운 서버의 시험용 CLI 프로필
2. 설정의 시크릿 범위(`--workspace-secret-scope`): 서버와 Job이 읽음
3. 서버 자신의 OAuth 클라이언트(앱 밖 서버의 서비스 주체)

여러 워크스페이스를 쓰면 계정 수준 서비스 주체 하나를 각 워크스페이스에 배정합니다. Databricks App의 서비스 주체는 앱 하나에 묶이므로 다른 워크스페이스에는 전용 서비스 주체를 씁니다.
