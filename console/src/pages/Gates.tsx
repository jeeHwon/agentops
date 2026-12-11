import { Header, Tabs, Typography } from '@databricks/design-system';
import { ListPageContent } from '@databricks/design-system/layouts';
import { useState } from 'react';

import { get, type Gate, type Page } from '../api';
import { GATE_STATUS, when } from '../format';
import { useLoad } from '../load';
import { enc, Framed, Loaded, SimpleTable, StatusTag } from '../ui';

const VIEWS: [string, string, string][] = [
  ['approve', '내가 승인할 요청', '?to_approve=true'],
  ['mine', '내 요청', '?mine=true'],
  ['all', '전체', ''],
];

function GateTable({ query }: { query: string }) {
  const load = useLoad(() => get<Page<Gate>>(`/release-gates${query}`), [query]);
  return (
    <Loaded load={load}>
      {(p) => (
        <SimpleTable
          id="aops.gates.table"
          heads={['에이전트', '버전', '종류', '상태', '요청한 사람', '요청 시각']}
          empty="해당하는 요청이 없습니다."
          rows={p.items.map((g) => [
            <Typography.Link componentId="aops.gates.open" href={`#/gates/${enc(g.gate_id)}`}>
              {g.agent_id}
            </Typography.Link>,
            g.version,
            g.action === 'archive' ? '보관' : '배포',
            <StatusTag id="aops.gates.status" map={GATE_STATUS} value={g.decision === 'approved' && g.deployment_status === 'running' ? 'deploying' : g.decision} />,
            g.requester,
            when(g.requested_at),
          ])}
        />
      )}
    </Loaded>
  );
}

export function GatesPage({ view }: { view?: string | null }): JSX.Element {
  const [tab, setTab] = useState(view || 'approve');
  const content = (
    <Tabs.Root componentId="aops.gates.tabs" value={tab} onValueChange={setTab}>
      <Tabs.List>
        {VIEWS.map(([key, label]) => (
          <Tabs.Trigger key={key} value={key}>
            {label}
          </Tabs.Trigger>
        ))}
      </Tabs.List>
      {VIEWS.map(([key, , query]) => (
        <Tabs.Content key={key} value={key}>
          {tab === key && <GateTable query={query} />}
        </Tabs.Content>
      ))}
    </Tabs.Root>
  );
  return <Framed><ListPageContent pageHeader={<Header title="배포 요청" />} controls={null} content={content} /></Framed>;
}
