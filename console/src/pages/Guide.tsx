import { Header, SegmentedControlButton, SegmentedControlGroup, Tabs, Typography } from '@databricks/design-system';
import { useState } from 'react';

import { get } from '../api';
import { useLoad } from '../load';
import { go } from '../router';
import { Loaded, Page, SimpleTable } from '../ui';

// 가이드: which kind to make, what each action does, and where each screen action lives in the CLI and Genie Code.

const KINDS: [string, string, string, string][] = [
  ['스킬 기반', '규칙·절차·문서 양식을 알려 주면 되는 일', 'SKILL.md에 지시와 규칙을 적습니다', 'UC 스킬. 받아서 Claude·Codex나 Genie Code에서 씁니다'],
  ['코드 기반', '도구 호출·외부 API·여러 단계를 코드로 짜야 하는 일', 'Agent Bricks 프로젝트(LangGraph·OpenAI Agents SDK)를 고칩니다', 'Databricks 앱 agent-bricks-<이름>'],
  ['노코드', '테이블 데이터에 자연어로 묻고 답을 받는 일', '테이블을 고르면 개발용 Genie가 생깁니다', '운영용 Genie. 공개 그룹이 씁니다'],
];

// 시작하기: from nothing to production, step by step, for each kind (the same steps as the agent page's lifecycle bar)
const START: Record<string, [string, string][]> = {
  skill: [
    ['만들기', '[새 에이전트] → 조직용 → 프로젝트 → 스킬 기반 → 이름·설명·분류·지정 승인자 → [만들기]'],
    ['개발', '[편집기에서 열기]로 SKILL.md와 지시를 고칩니다. Genie Code에 고칠 내용을 말해도 됩니다. 평가 문항은 evals/questions.yaml'],
    ['셀프 체크', '에이전트 → [작업] → 셀프 체크. 고칠 것만 나옵니다. 몇 번이고 해도 기록되지 않습니다'],
    ['등록', '[작업] → 새 버전 등록 → [등록]. 미리 보기에서 받을 번호와 바뀐 파일을 보고 [등록]'],
    ['평가 (선택)', '[작업] → 평가. 배포 요청 때 자동으로 돌지만, 미리 돌려 리포트를 볼 수 있습니다'],
    ['배포 요청', '[배포 요청] → 버전 고르기 → [요청]. 평가 → 승인 → 운영 반영이 이어집니다'],
    ['승인', '승인자가 [배포 요청] → 내가 승인할 요청에서 리포트를 보고 승인합니다'],
    ['운영·권한', '운영은 UC 스킬입니다. [작업] → 권한 주기로 쓸 사람·그룹에 권한을 줍니다. 받은 사람은 [가져오기]'],
  ],
  code: [
    ['만들기', '[새 에이전트] → 조직용 → 프로젝트 → 코드 기반 → 프레임워크 → [만들기]'],
    ['개발', '[편집기에서 열기]로 agent/agent.py를 고칩니다. Genie Code에 고칠 내용을 말해도 됩니다'],
    ['개발 시험', '[작업] → 개발 배포. 승인 없이 내 권한으로 개발 앱을 띄워 시험합니다'],
    ['셀프 체크', '[작업] → 셀프 체크'],
    ['등록', '[작업] → 새 버전 등록 → [등록]'],
    ['배포 요청·승인', '[배포 요청] → 평가 → 승인 → 운영 앱 agent-bricks-<이름>'],
    ['운영·권한', '[작업] → 권한 주기로 운영 앱 사용 권한을 줍니다. 받은 사람은 [운영 앱 열기]'],
  ],
  no_code: [
    ['만들기', '[새 에이전트] → 조직용 → 프로젝트 → 노코드 → 설명 → 테이블 고르기(또는 기존 스페이스) → [만들기]'],
    ['개발', '[Genie에서 열기]로 개발용 Genie의 지침·예시 SQL·벤치마크를 채웁니다'],
    ['셀프 체크', '[작업] → 셀프 체크. Genie 정의 규칙의 준수율과 고칠 곳'],
    ['등록', '[작업] → 새 버전 등록. 개발용 Genie의 지금 정의가 버전이 됩니다 (배포 요청 때 버전을 비우면 자동으로 등록)'],
    ['배포 요청·승인', '[배포 요청] → 벤치마크 평가 → 승인 → 운영용 Genie'],
    ['운영·권한', '공개 그룹은 운영 반영 때 자동으로 CAN RUN. 그 밖은 [작업] → 권한 주기. 받은 사람은 [운영용 Genie 열기]'],
  ],
};

const ACTIONS: [string, string][] = [
  ['셀프 체크', '템플릿대로 구성됐는지 봅니다. 기록하지 않습니다'],
  ['등록', '지금 폴더를 버전으로 저장합니다. 등록만으로는 운영에 나가지 않습니다'],
  ['평가', '형식 검사, 내용 검토, 평가셋 채점. 배포 요청 때 자동으로 돕니다'],
  ['배포 요청', '버전을 운영에 올려 달라고 요청합니다. 평가 → 승인 → 운영 반영'],
  ['승인', '승인자가 평가 리포트를 보고 결정합니다. 승인하면 운영 반영이 시작됩니다'],
  ['권한 주기', '운영 버전을 쓸 사람·그룹에 권한을 줍니다'],
  ['보관', '운영을 내리고 새 등록·배포를 막습니다. 아무것도 지우지 않습니다'],
];

const SCREEN: Record<string, string> = {
  'aops init': '새 에이전트',
  'aops list': '에이전트',
  'aops validate': '에이전트 → 작업 → 셀프 체크 · Genie 점검',
  'aops evaluate': '에이전트 → 작업 → 평가',
  'aops register': '에이전트 등록',
  'aops deploy': '에이전트 → 배포 요청',
  'aops deploy --cancel': '배포 요청 → 요청 취소',
  'aops gates': '배포 요청',
  'aops approve': '배포 요청 → 승인',
  'aops reject': '배포 요청 → 반려',
  'aops promote': '에이전트 → 작업 → 권한 주기',
  'aops load': '에이전트 → 가져오기 (운영 앱·운영용 Genie 열기)',
  'aops admin setup': '정책',
};

function Start() {
  const [kind, setKind] = useState('skill');
  return (
    <div css={{ display: 'flex', flexDirection: 'column', gap: 'var(--db-space-4)' }}>
      <Typography.Paragraph withoutMargins>
        조직용 에이전트를 처음 만들어 운영에 내보내기까지의 순서입니다. 개인용은 만들기·개발·셀프 체크·평가까지만 합니다. 에이전트 화면 위의 단계 막대가 지금 어디인지 보여 줍니다.
      </Typography.Paragraph>
      <SegmentedControlGroup componentId="aops.guide.start.kind" name="start-kind" value={kind} onChange={(e) => setKind(e.target.value)}>
        <SegmentedControlButton value="skill">스킬 기반</SegmentedControlButton>
        <SegmentedControlButton value="code">코드 기반</SegmentedControlButton>
        <SegmentedControlButton value="no_code">노코드</SegmentedControlButton>
      </SegmentedControlGroup>
      <SimpleTable
        id="aops.guide.start"
        heads={['', '단계', '하는 법']}
        widths={[48, 140]}
        multiline
        empty=""
        rows={START[kind].map(([step, how], i) => [`${i + 1}`, <Typography.Text bold>{step}</Typography.Text>, how])}
      />
    </div>
  );
}

function Commands() {
  const load = useLoad(() => get<{ command: string; routes: string[] }[]>('/meta/commands'), []);
  return (
    <Loaded load={load}>
      {(rows) => (
        <SimpleTable
          id="aops.guide.commands"
          heads={['CLI', '화면']}
          widths={[260]}
          empty=""
          rows={rows.filter((r) => SCREEN[r.command]).map((r) => [<Typography.Text code>{r.command}</Typography.Text>, SCREEN[r.command]])}
        />
      )}
    </Loaded>
  );
}

export function GuidePage({ tab }: { tab: string }): JSX.Element {
  return (
    <Page>
      <div css={{ display: 'flex', flexDirection: 'column', gap: 'var(--db-space-4)', maxWidth: 1080 }}>
        <Header title="가이드" />
        <Tabs.Root componentId="aops.guide.tabs" value={tab} onValueChange={(v) => go(`#/guide?tab=${v}`)}>
          <Tabs.List>
            <Tabs.Trigger value="start">시작하기</Tabs.Trigger>
            <Tabs.Trigger value="kinds">에이전트 종류</Tabs.Trigger>
            <Tabs.Trigger value="actions">작업</Tabs.Trigger>
            <Tabs.Trigger value="cli">CLI·Genie Code</Tabs.Trigger>
          </Tabs.List>
          <Tabs.Content value="start">
            <Start />
          </Tabs.Content>
          <Tabs.Content value="kinds">
            <SimpleTable id="aops.guide.kinds" heads={['종류', '이럴 때', '만드는 법', '운영']} widths={[120]} multiline empty="" rows={KINDS.map((k) => [...k])} />
          </Tabs.Content>
          <Tabs.Content value="actions">
            <SimpleTable id="aops.guide.actions" heads={['작업', '하는 일']} widths={[160]} multiline empty="" rows={ACTIONS.map((a) => [...a])} />
          </Tabs.Content>
          <Tabs.Content value="cli">
            <div css={{ display: 'flex', flexDirection: 'column', gap: 'var(--db-space-4)' }}>
              <Typography.Paragraph withoutMargins>
                화면, PC CLI, Genie Code가 같은 aops 서버 API를 부릅니다. 어디서 하든 같은 기록이 남습니다. 하네스(Claude·Codex) 실행(<Typography.Text code>aops run</Typography.Text>)만 PC에서 합니다.
              </Typography.Paragraph>
              <Commands />
            </div>
          </Tabs.Content>
        </Tabs.Root>
      </div>
    </Page>
  );
}
