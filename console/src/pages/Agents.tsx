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
import { Framed } from '../ui';

type Status = '' | 'production' | 'pending' | 'registered' | 'personal' | 'archived';
type Evaluation = '' | 'passed' | 'review';

const needsReview = (a: Agent) => ['failed', 'error', 'stale'].includes(a.last_validation || '') || a.last_review === 'fail';

/** Where the agent is in its life: production, waiting for approval, registered, archived (a personal agent is never registered). */
function status(a: Agent): { key: Status; label: string; color: TagColors } {
  if (a.lifecycle === 'archived') return { key: 'archived', label: '보관됨', color: 'charcoal' };
  if (a.scope === 'personal') return { key: 'personal', label: '개인용', color: 'default' };
  if (a.pending_gates) return { key: 'pending', label: '승인 대기', color: 'lemon' };
  if (a.production_version) return { key: 'production', label: '운영 중', color: 'lime' };
  return { key: 'registered', label: '등록됨', color: 'default' };
}

/** The last evaluation of any version (it may be newer than production, or a later run of the production version). */
function evaluation(a: Agent): { key: Evaluation; label: string; color: TagColors } | null {
  if (!a.last_validation) return null;
  if (needsReview(a)) return { key: 'review', label: '검토 필요', color: 'coral' };
  if (a.last_validation === 'running' || a.last_validation === 'queued') return { key: '', label: '평가 중', color: 'indigo' };
  return { key: 'passed', label: '통과', color: 'lime' };
}

export function AgentsPage(): JSX.Element {
  const [items, setItems] = useState<Agent[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState('');
  const [kind, setKind] = useState('');
  const [state, setState] = useState<Status>('');
  const [evalState, setEvalState] = useState<Evaluation>('');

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
        (!state || status(a).key === state) &&
        (!evalState || evaluation(a)?.key === evalState) &&
        (!q || `${a.agent_id} ${a.name} ${a.description || ''} ${a.owner}`.toLowerCase().includes(q)),
    );
  }, [items, query, kind, state, evalState]);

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
        <SimpleSelectOption value="pending">승인 대기</SimpleSelectOption>
        <SimpleSelectOption value="registered">등록됨</SimpleSelectOption>
        <SimpleSelectOption value="personal">개인용</SimpleSelectOption>
        <SimpleSelectOption value="archived">보관됨</SimpleSelectOption>
      </SimpleSelect>
      <SimpleSelect
        componentId="aops.agents.evaluation"
        id="aops-agents-evaluation"
        placeholder="마지막 평가"
        value={evalState}
        onChange={(e) => setEvalState(e.target.value as Evaluation)}
        allowClear
        width={140}
      >
        <SimpleSelectOption value="passed">통과</SimpleSelectOption>
        <SimpleSelectOption value="review">검토 필요</SimpleSelectOption>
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
        description={items.length ? '찾는 말이나 종류·상태·마지막 평가를 바꿔 보세요.' : '새 에이전트를 만들어 시작하세요.'}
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
          <TableHeader componentId="aops.agents.col.evaluation">마지막 평가</TableHeader>
          <TableHeader componentId="aops.agents.col.owner">담당자</TableHeader>
          <TableHeader componentId="aops.agents.col.updated">바뀐 시각</TableHeader>
        </TableRow>
        {rows.map((a) => {
          const s = status(a);
          const e = evaluation(a);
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
              <TableCell>
                {e ? (
                  <Tag componentId="aops.agents.evaluation-tag" color={e.color}>
                    {e.label}
                  </Tag>
                ) : (
                  '–'
                )}
              </TableCell>
              <TableCell>{a.owner}</TableCell>
              <TableCell>{when(a.updated_at)}</TableCell>
            </TableRow>
          );
        })}
      </Table>
    );
  }

  return <Framed><ListPageContent pageHeader={header} controls={controls} content={content} /></Framed>;
}
