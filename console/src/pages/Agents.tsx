import {
  Alert,
  Button,
  Empty,
  Header,
  SimpleSelect,
  SimpleSelectOption,
  Table,
  TableCell,
  TableFilterInput,
  TableHeader,
  TableRow,
  TableSkeleton,
  Tag,
  type TagColors,
  Typography,
} from '@databricks/design-system';
import { ListPageContent } from '@databricks/design-system/layouts';
import { useEffect, useMemo, useState } from 'react';

import { get, type Agent, type Page } from '../api';
import { KIND, when } from '../format';
import { go } from '../router';

type Status = '' | 'production' | 'registered' | 'archived' | 'fix';

const needsFix = (a: Agent) => ['failed', 'error', 'stale'].includes(a.last_validation || '') || a.last_review === 'fail';

function status(a: Agent): { label: string; color: TagColors } {
  if (a.lifecycle === 'archived') return { label: '보관됨', color: 'charcoal' };
  if (needsFix(a)) return { label: '고칠 것 있음', color: 'coral' };
  if (a.pending_gates) return { label: '승인 대기', color: 'lemon' };
  if (a.production_version) return { label: '운영 중', color: 'lime' };
  return { label: '등록됨', color: 'default' };
}

export function AgentsPage(): JSX.Element {
  const [items, setItems] = useState<Agent[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState('');
  const [kind, setKind] = useState('');
  const [state, setState] = useState<Status>('');

  useEffect(() => {
    get<Page<Agent>>('/agents')
      .then((page) => setItems(page.items))
      .catch((e: Error) => setError(e.message));
  }, []);

  const rows = useMemo(() => {
    const q = query.trim().toLowerCase();
    return (items || []).filter(
      (a) =>
        (!kind || a.build_type === kind) &&
        (!state || (state === 'fix' ? needsFix(a) : state === 'production' ? !!a.production_version && a.lifecycle !== 'archived' : a.lifecycle === state)) &&
        (!q || `${a.agent_id} ${a.name} ${a.description || ''} ${a.owner}`.toLowerCase().includes(q)),
    );
  }, [items, query, kind, state]);

  const header = <Header title="에이전트" />;

  const controls = (
    <div css={{ display: 'flex', gap: 'var(--db-space-2)', flexWrap: 'wrap' }}>
      <TableFilterInput
        componentId="aops.agents.filter"
        placeholder="이름, 설명, 담당자로 찾기"
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        onClear={() => setQuery('')}
      />
      <SimpleSelect
        componentId="aops.agents.kind"
        id="aops-agents-kind"
        placeholder="종류"
        value={kind}
        onChange={(e) => setKind(e.target.value)}
        allowClear
        width={140}
      >
        <SimpleSelectOption value="skill">스킬 기반</SimpleSelectOption>
        <SimpleSelectOption value="code">코드 기반</SimpleSelectOption>
        <SimpleSelectOption value="no_code">노코드</SimpleSelectOption>
      </SimpleSelect>
      <SimpleSelect
        componentId="aops.agents.status"
        id="aops-agents-status"
        placeholder="상태"
        value={state}
        onChange={(e) => setState(e.target.value as Status)}
        allowClear
        width={140}
      >
        <SimpleSelectOption value="production">운영 중</SimpleSelectOption>
        <SimpleSelectOption value="registered">등록됨</SimpleSelectOption>
        <SimpleSelectOption value="fix">고칠 것 있음</SimpleSelectOption>
        <SimpleSelectOption value="archived">보관됨</SimpleSelectOption>
      </SimpleSelect>
    </div>
  );

  let content: JSX.Element;
  if (error) {
    content = <Alert componentId="aops.agents.error" type="error" message="에이전트 목록을 불러오지 못했습니다" description={error} closable={false} />;
  } else if (!items) {
    content = <TableSkeleton lines={6} />;
  } else if (!rows.length) {
    content = (
      <Empty
        title={items.length ? '맞는 에이전트가 없습니다' : '아직 에이전트가 없습니다'}
        description={items.length ? '찾는 말이나 종류·상태를 바꿔 보세요.' : '새 에이전트를 만들어 시작하세요.'}
        button={
          items.length ? undefined : (
            <Button componentId="aops.agents.empty.new" type="primary" onClick={() => go('#/new')}>
              새 에이전트
            </Button>
          )
        }
      />
    );
  } else {
    content = (
      <Table>
        <TableRow isHeader>
          <TableHeader componentId="aops.agents.col.name">이름</TableHeader>
          <TableHeader componentId="aops.agents.col.kind">종류</TableHeader>
          <TableHeader componentId="aops.agents.col.status">상태</TableHeader>
          <TableHeader componentId="aops.agents.col.prod">운영 버전</TableHeader>
          <TableHeader componentId="aops.agents.col.latest">최신 버전</TableHeader>
          <TableHeader componentId="aops.agents.col.owner">담당자</TableHeader>
          <TableHeader componentId="aops.agents.col.updated">바뀐 시각</TableHeader>
        </TableRow>
        {rows.map((a) => {
          const s = status(a);
          return (
            <TableRow key={a.agent_id}>
              <TableCell>
                <div css={{ display: 'flex', flexDirection: 'column', minWidth: 0 }}>
                  <Typography.Link componentId="aops.agents.open" href={`#/agents/${encodeURIComponent(a.agent_id)}`}>
                    {a.name || a.agent_id}
                  </Typography.Link>
                  {a.description && (
                    <Typography.Text color="secondary" size="sm">
                      {a.description}
                    </Typography.Text>
                  )}
                </div>
              </TableCell>
              <TableCell>{KIND[a.build_type] || a.build_type}</TableCell>
              <TableCell>
                <Tag componentId="aops.agents.status-tag" color={s.color}>
                  {s.label}
                </Tag>
              </TableCell>
              <TableCell>{a.production_version || '–'}</TableCell>
              <TableCell>{a.latest_version || '–'}</TableCell>
              <TableCell>{a.owner}</TableCell>
              <TableCell>{when(a.updated_at)}</TableCell>
            </TableRow>
          );
        })}
      </Table>
    );
  }

  return <ListPageContent pageHeader={header} controls={controls} content={content} />;
}
