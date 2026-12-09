import { Header, Tabs, Typography } from '@databricks/design-system';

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
            <Tabs.Trigger value="kinds">에이전트 종류</Tabs.Trigger>
            <Tabs.Trigger value="actions">작업</Tabs.Trigger>
            <Tabs.Trigger value="cli">CLI·Genie Code</Tabs.Trigger>
          </Tabs.List>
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
