import {
  Alert,
  Breadcrumb,
  Button,
  ChevronDownIcon,
  DropdownMenu,
  Empty,
  Header,
  KeyValueList,
  KeyValueListItem,
  Table,
  TableCell,
  TableHeader,
  TableRow,
  TableSkeleton,
  Tabs,
  Tag,
  Typography,
} from '@databricks/design-system';
import { DetailsPageContent } from '@databricks/design-system/layouts';
import type { ReactNode } from 'react';

import {
  get,
  type AgentDetail,
  type AgentEvent,
  type AgentWorkspace,
  type Deployment,
  type EvaluationRun,
  type Gate,
  type Me,
  type OwnerChange,
  type Page,
  type Version,
} from '../api';
import { EVENT, GATE_STATUS, KIND, LEVEL, RUN_STATUS, VERSION_STATUS, when } from '../format';
import { useLoad } from '../load';
import { go } from '../router';

const enc = encodeURIComponent;

function StatusTag({ map, value, id }: { map: Record<string, [string, Parameters<typeof Tag>[0]['color']]>; value: string; id: string }) {
  const [label, color] = map[value] || [value, 'default'];
  return (
    <Tag componentId={id} color={color}>
      {label}
    </Tag>
  );
}

function SimpleTable({ id, heads, rows, empty }: { id: string; heads: string[]; rows: ReactNode[][]; empty: string }) {
  if (!rows.length) return <Empty description={empty} />;
  return (
    <Table>
      <TableRow isHeader>
        {heads.map((h) => (
          <TableHeader key={h} componentId={`${id}.col`}>
            {h}
          </TableHeader>
        ))}
      </TableRow>
      {rows.map((cells, i) => (
        <TableRow key={i}>
          {cells.map((c, j) => (
            <TableCell key={j}>{c}</TableCell>
          ))}
        </TableRow>
      ))}
    </Table>
  );
}

function TabBody<T>({ load, render }: { load: { data: T | null; error: string | null; loading: boolean }; render: (data: T) => ReactNode }) {
  if (load.error) return <Alert componentId="aops.agent.tab.error" type="error" message="불러오지 못했습니다" description={load.error} closable={false} />;
  if (load.loading || !load.data) return <TableSkeleton lines={4} />;
  return <>{render(load.data)}</>;
}

export function AgentDetailPage({ id, me }: { id: string; me: Me | null }): JSX.Element {
  const agent = useLoad(() => get<AgentDetail>(`/agents/${enc(id)}`), [id]);
  const versions = useLoad(() => get<Page<Version>>(`/agents/${enc(id)}/versions`), [id]);
  const gates = useLoad(() => get<Page<Gate>>(`/release-gates?agent_id=${enc(id)}`), [id]);
  const runs = useLoad(() => get<Page<EvaluationRun>>(`/agents/${enc(id)}/evaluations`), [id]);
  const deploys = useLoad(() => get<Page<Deployment>>(`/agents/${enc(id)}/deployments`), [id]);
  const events = useLoad(() => get<Page<AgentEvent>>(`/agents/${enc(id)}/events`), [id]);
  const folder = useLoad(() => get<AgentWorkspace>(`/agents/${enc(id)}/workspace`).catch(() => null), [id]);
  const ownerChange = useLoad(() => get<OwnerChange | null>(`/agents/${enc(id)}/owner-change`).catch(() => null), [id]);

  if (agent.error) {
    return (
      <div css={{ padding: 'var(--db-space-8)' }}>
        <Alert componentId="aops.agent.error" type="error" message="에이전트를 불러오지 못했습니다" description={agent.error} closable={false} />
      </div>
    );
  }
  const a = agent.data;
  const isOwner = !!a && !!me && me.user === a.owner;
  const isCollab = isOwner || (!!a && !!me && a.collaborators.includes(me.user));
  const personal = a?.scope === 'personal';
  const archived = a?.lifecycle === 'archived';

  const status = !a ? null : archived ? (
    <Tag componentId="aops.agent.status" color="charcoal">보관됨</Tag>
  ) : a.production_version ? (
    <Tag componentId="aops.agent.status" color="lime">운영 {a.production_version}</Tag>
  ) : (
    <Tag componentId="aops.agent.status">등록됨</Tag>
  );

  const more = a && isCollab && (
    <DropdownMenu.Root key="more">
      <DropdownMenu.Trigger asChild>
        <Button componentId="aops.agent.more" endIcon={<ChevronDownIcon />}>
          작업
        </Button>
      </DropdownMenu.Trigger>
      <DropdownMenu.Content align="end">
        <DropdownMenu.Item componentId="aops.agent.selfcheck" onClick={() => go(`#/agents/${enc(id)}/check`)}>
          셀프 체크
        </DropdownMenu.Item>
        <DropdownMenu.Item componentId="aops.agent.evaluate" onClick={() => go(`#/agents/${enc(id)}/evaluate`)}>
          평가
        </DropdownMenu.Item>
        {!personal && (
          <DropdownMenu.Item componentId="aops.agent.register" onClick={() => go(`#/register?agent=${enc(id)}`)}>
            새 버전 등록
          </DropdownMenu.Item>
        )}
        {a.build_type === 'code' && (
          <DropdownMenu.Item componentId="aops.agent.dev" onClick={() => go(`#/agents/${enc(id)}/dev`)}>
            개발 배포
          </DropdownMenu.Item>
        )}
        <DropdownMenu.Separator />
        {isOwner && a.production_version && (
          <DropdownMenu.Item componentId="aops.agent.promote" onClick={() => go(`#/agents/${enc(id)}/promote`)}>
            권한 주기
          </DropdownMenu.Item>
        )}
        <DropdownMenu.Item componentId="aops.agent.archive" onClick={() => go(`#/agents/${enc(id)}/archive`)}>
          {archived ? '보관 풀기' : '보관'}
        </DropdownMenu.Item>
      </DropdownMenu.Content>
    </DropdownMenu.Root>
  );

  const header = (
    <Header
      breadcrumbs={
        <Breadcrumb includeTrailingCaret>
          <Breadcrumb.Item>
            <a href="#/agents">에이전트</a>
          </Breadcrumb.Item>
        </Breadcrumb>
      }
      title={a ? a.name || a.agent_id : id}
      titleAddOns={status}
      buttons={[
        more,
        a && !personal && !archived && isCollab && (
          <Button key="deploy" componentId="aops.agent.deploy" type="primary" onClick={() => go(`#/agents/${enc(id)}/deploy`)}>
            배포 요청
          </Button>
        ),
      ].filter(Boolean)}
    />
  );

  const notices = (
    <>
      {archived && (
        <Alert componentId="aops.agent.archived" type="info" closable={false} message="보관한 에이전트입니다" description="운영은 내려가 있고 새 등록·배포 요청·권한 주기를 막습니다. 아무것도 지우지 않았습니다." />
      )}
      {ownerChange.data && (
        <Alert
          componentId="aops.agent.owner-change"
          type="warning"
          closable={false}
          message="담당자·지정 승인자 변경이 확인을 기다립니다"
          description={`${ownerChange.data.proposed_by || ''}님이 ${ownerChange.data.version || ''}을 등록하며 바꿨습니다. 확인하기 전까지 이전 값을 씁니다.`}
        />
      )}
    </>
  );

  const sections = (
    <div css={{ display: 'flex', flexDirection: 'column', gap: 'var(--db-space-4)' }}>
      {notices}
      {a?.description && <Typography.Paragraph>{a.description}</Typography.Paragraph>}
      <Tabs.Root componentId="aops.agent.tabs" defaultValue="versions">
        <Tabs.List>
          <Tabs.Trigger value="versions">버전</Tabs.Trigger>
          <Tabs.Trigger value="evaluations">평가</Tabs.Trigger>
          <Tabs.Trigger value="gates">배포 요청</Tabs.Trigger>
          <Tabs.Trigger value="deploys">배포</Tabs.Trigger>
          <Tabs.Trigger value="events">이력</Tabs.Trigger>
        </Tabs.List>
        <Tabs.Content value="versions">
          <TabBody
            load={versions}
            render={(p) => (
              <SimpleTable
                id="aops.agent.versions"
                heads={['버전', '상태', '사유', '등록한 사람', '등록 시각']}
                empty={personal ? '개인용 에이전트는 등록하지 않습니다.' : '아직 등록한 버전이 없습니다.'}
                rows={p.items.map((v) => [
                  <Typography.Text bold>{v.version}</Typography.Text>,
                  <StatusTag id="aops.agent.version-status" map={VERSION_STATUS} value={v.status} />,
                  v.note || '–',
                  v.registered_by || '–',
                  when(v.created_at),
                ])}
              />
            )}
          />
        </Tabs.Content>
        <Tabs.Content value="evaluations">
          <TabBody
            load={runs}
            render={(p) => (
              <SimpleTable
                id="aops.agent.runs"
                heads={['시작', '버전', '결과', '이유']}
                empty="아직 평가한 적이 없습니다."
                rows={p.items.map((r) => [
                  when(r.started_at),
                  r.version,
                  <StatusTag id="aops.agent.run-status" map={RUN_STATUS} value={r.status} />,
                  <Typography.Text color="secondary">{r.failure_reason ? r.failure_reason.slice(0, 120) : '–'}</Typography.Text>,
                ])}
              />
            )}
          />
        </Tabs.Content>
        <Tabs.Content value="gates">
          <TabBody
            load={gates}
            render={(p) => (
              <SimpleTable
                id="aops.agent.gates"
                heads={['요청 시각', '버전', '종류', '상태', '요청한 사람']}
                empty="아직 배포 요청이 없습니다."
                rows={p.items.map((g) => [
                  <Typography.Link componentId="aops.agent.gate-open" href={`#/gates/${enc(g.gate_id)}`}>
                    {when(g.requested_at)}
                  </Typography.Link>,
                  g.version,
                  g.action === 'archive' ? '보관' : '배포',
                  <StatusTag id="aops.agent.gate-status" map={GATE_STATUS} value={g.decision} />,
                  g.requester,
                ])}
              />
            )}
          />
        </Tabs.Content>
        <Tabs.Content value="deploys">
          <TabBody
            load={deploys}
            render={(p) => (
              <SimpleTable
                id="aops.agent.deploys"
                heads={['시각', '버전', '환경', '결과', '대상']}
                empty="아직 배포한 적이 없습니다."
                rows={p.items.map((d) => [
                  when(d.started_at),
                  d.version,
                  d.environment === 'dev' ? '개발' : '운영',
                  <StatusTag id="aops.agent.deploy-status" map={RUN_STATUS} value={d.status} />,
                  d.app_url ? (
                    <Typography.Link componentId="aops.agent.deploy-open" href={d.app_url} openInNewTab>
                      {d.app_name || d.target}
                    </Typography.Link>
                  ) : (
                    d.target || '–'
                  ),
                ])}
              />
            )}
          />
        </Tabs.Content>
        <Tabs.Content value="events">
          <TabBody
            load={events}
            render={(p) => (
              <SimpleTable
                id="aops.agent.events"
                heads={['시각', '한 일', '버전', '한 사람']}
                empty="기록이 없습니다."
                rows={p.items.map((e) => [when(e.at), EVENT[e.event_type] || e.event_type, e.version || '–', e.actor])}
              />
            )}
          />
        </Tabs.Content>
      </Tabs.Root>
    </div>
  );

  const metadata = !a ? (
    <TableSkeleton lines={6} />
  ) : (
    <KeyValueList layout="vertical" aria-label="에이전트 정보">
      <KeyValueListItem label="종류">{KIND[a.build_type]}{personal ? ' · 개인용' : a.scope === 'team' ? ' · 조직용' : ''}</KeyValueListItem>
      {a.project_id && (
        <KeyValueListItem label="프로젝트">
          <Typography.Link componentId="aops.agent.project" href={`#/projects/${enc(a.project_id)}`}>
            {a.project_id}
          </Typography.Link>
        </KeyValueListItem>
      )}
      <KeyValueListItem label="담당자">{a.owner}</KeyValueListItem>
      {a.collaborators.length > 0 && <KeyValueListItem label="협업자">{a.collaborators.join(', ')}</KeyValueListItem>}
      <KeyValueListItem label="지정 승인자">{a.approvers.length ? a.approvers.join(', ') : '없음'}</KeyValueListItem>
      <KeyValueListItem label="중요도 · 민감도">
        {LEVEL[a.service_criticality] || a.service_criticality} · {LEVEL[a.data_sensitivity] || a.data_sensitivity}
      </KeyValueListItem>
      <KeyValueListItem label="최신 버전">{a.latest_version || '–'}</KeyValueListItem>
      {folder.data?.folder_url && (
        <KeyValueListItem label="폴더">
          <Typography.Link componentId="aops.agent.folder" href={folder.data.folder_url} openInNewTab>
            워크스페이스에서 열기
          </Typography.Link>
        </KeyValueListItem>
      )}
    </KeyValueList>
  );

  return <DetailsPageContent pageHeader={header} sections={sections} metadata={metadata} />;
}
