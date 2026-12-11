import {
  Alert,
  Breadcrumb,
  Button,
  ChevronDownIcon,
  DropdownMenu,
  Header,
  KeyValueList,
  KeyValueListItem,
  Stepper,
  Table,
  TableSkeleton,
  Tabs,
  Tag,
  Typography,
  useSnackBar,
} from '@databricks/design-system';
import { DetailsPageContent } from '@databricks/design-system/layouts';
import type { ReactNode } from 'react';

import {
  get,
  post,
  type AgentDetail,
  type AgentEvent,
  type AgentWorkspace,
  type Deployment,
  type EvaluationRun,
  type Gate,
  type Me,
  type OwnerChange,
  type Page,
  type TraceLink,
  type AgentUsage,
  type Version,
} from '../api';
import { EVENT, GATE_STATUS, KIND, LEVEL, RUN_STATUS, VERSION_STATUS, when } from '../format';
import { useLoad } from '../load';
import { go } from '../router';
import { compact, Framed, SimpleTable, Stat, StatusTag } from '../ui';
import { AgentAction } from './AgentActions';

const enc = encodeURIComponent;
const list = (v: unknown) => (Array.isArray(v) ? v.join(', ') || '없음' : (v as string) || '없음');

function TabBody<T>({ load, render }: { load: { data: T | null; error: string | null; loading: boolean }; render: (data: T) => ReactNode }) {
  if (load.error) return <Alert componentId="aops.agent.tab.error" type="error" message="불러오지 못했습니다" description={load.error} closable={false} />;
  if (load.loading || !load.data) return <TableSkeleton lines={4} />;
  return <>{render(load.data)}</>;
}

export function AgentDetailPage({ id, me, action, target }: { id: string; me: Me | null; action?: string; target?: string }): JSX.Element {
  const agent = useLoad(() => get<AgentDetail>(`/agents/${enc(id)}`), [id]);
  const versions = useLoad(() => get<Page<Version>>(`/agents/${enc(id)}/versions`), [id]);
  const gates = useLoad(() => get<Page<Gate>>(`/release-gates?agent_id=${enc(id)}`), [id]);
  const runs = useLoad(() => get<Page<EvaluationRun>>(`/agents/${enc(id)}/evaluations`), [id]);
  const deploys = useLoad(() => get<Page<Deployment>>(`/agents/${enc(id)}/deployments`), [id]);
  const events = useLoad(() => get<Page<AgentEvent>>(`/agents/${enc(id)}/events`), [id]);
  const folder = useLoad(() => get<AgentWorkspace>(`/agents/${enc(id)}/workspace`).catch(() => null), [id]);
  const ownerChange = useLoad(() => get<OwnerChange | null>(`/agents/${enc(id)}/owner-change`).catch(() => null), [id]);
  const noCode = useLoad(() => get<{ folder_url?: string | null; dev_url?: string | null; prod_url?: string | null; prod_workspace?: string | null }>(`/no-code/agents/${enc(id)}`).catch(() => null), [id]);
  // the project managers (CAN_MANAGE on the folder) change a team agent's policy, with admins
  const projectPeople = useLoad(
    () => (agent.data?.project_id ? get<{ principal: string; level: string }[]>(`/projects/${enc(agent.data.project_id)}/participants`).catch(() => []) : Promise.resolve([])),
    [agent.data?.project_id],
  );
  const devApp = useLoad(() => get<{ app_name?: string | null; app_url?: string | null }>(`/agents/${enc(id)}/dev-app`).catch(() => null), [id]);
  const { addSnack } = useSnackBar();
  const traceLinks = useLoad(() => get<TraceLink[]>(`/agents/${enc(id)}/traces`).catch(() => []), [id]);
  const usage = useLoad(() => get<AgentUsage>(`/agents/${enc(id)}/usage?days=30`), [id]);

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
  const kind = a?.build_type;
  const nc = kind === 'no_code' ? noCode.data : null;
  const prodApp = kind === 'code' ? deploys.data?.items.find((d) => d.environment !== 'dev' && d.status === 'succeeded' && d.app_url)?.app_url : null;

  // 가져오기 (aops load): a skill comes as a zip; an app or a Genie opens (in a window made during the click, so it is not blocked)
  const load = async () => {
    const win = kind === 'skill' ? null : window.open('', '_blank');
    try {
      const info = await post<{ version: string; link?: string | null; allowed?: boolean; archive?: { url: string } | null }>(`/agents/${enc(id)}/load`, {});
      if (info.link) {
        if (win) win.location.href = info.link;
        return;
      }
      win?.close();
      if (!info.allowed || !info.archive) throw new Error('운영 UC 스킬 읽기 권한이 필요합니다 (담당자에게 요청)');
      const resp = await fetch(info.archive.url, { credentials: 'same-origin' });
      if (!resp.ok) throw new Error(`받지 못했습니다 (HTTP ${resp.status})`);
      const url = URL.createObjectURL(await resp.blob());
      const link = document.createElement('a');
      link.href = url;
      link.download = `${id}-${info.version}.zip`;
      link.click();
    } catch (e) {
      win?.close();
      addSnack({ componentId: 'aops.agent.load.failed', content: (e as Error).message });
    }
  };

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
          <DropdownMenu.Item componentId="aops.agent.register" onClick={() => go(`#/register?agent=${enc(id)}${a.build_type === 'no_code' ? '&genie=1' : folder.data?.workspace_path ? `&path=${enc(folder.data.workspace_path)}` : ''}`)}>
            새 버전 등록
          </DropdownMenu.Item>
        )}
        {a.build_type === 'code' && (
          <DropdownMenu.Item componentId="aops.agent.dev" onClick={() => go(`#/agents/${enc(id)}/dev`)}>
            개발 배포
          </DropdownMenu.Item>
        )}
        <DropdownMenu.Separator />
        {a.scope === 'team' &&
          (me?.roles.includes('admin') ||
            (projectPeople.data || []).some((x) => x.level === 'CAN_MANAGE' && (x.principal === me?.user || (me?.groups || []).some((g) => x.principal === `group:${g}`)))) && (
            <DropdownMenu.Item componentId="aops.agent.policy" onClick={() => go(`#/agents/${enc(id)}/policy`)}>
              정책 바꾸기
            </DropdownMenu.Item>
          )}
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
        a && a.production_version && (
          <Button key="load" componentId="aops.agent.load" onClick={load}>
            {kind === 'skill' ? '가져오기' : kind === 'code' ? '운영 앱 열기' : '운영용 Genie 열기'}
          </Button>
        ),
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
        <div css={{ display: 'flex', flexDirection: 'column', gap: 'var(--db-space-2)' }}>
          <Alert
            componentId="aops.agent.owner-change"
            type="warning"
            closable={false}
            message="담당자·지정 승인자 변경이 확인을 기다립니다"
            description={[
              `${ownerChange.data.proposed_by || ''}님이 ${ownerChange.data.version || ''}을 등록하며 바꿨습니다. 확인하기 전까지 이전 값을 씁니다.`,
              ownerChange.data.owner && `담당자 ${list(ownerChange.data.owner.before)} → ${list(ownerChange.data.owner.after)}`,
              ownerChange.data.approvers && `지정 승인자 ${list(ownerChange.data.approvers.before)} → ${list(ownerChange.data.approvers.after)}`,
            ]
              .filter(Boolean)
              .join(' · ')}
          />
          {(isOwner || me?.roles.includes('admin')) && (
            <div css={{ display: 'flex', gap: 'var(--db-space-2)' }}>
              <Button componentId="aops.agent.owner-accept" type="primary" size="small" onClick={() => decideOwner(true)}>
                반영
              </Button>
              <Button componentId="aops.agent.owner-decline" size="small" onClick={() => decideOwner(false)}>
                받지 않기
              </Button>
            </div>
          )}
        </div>
      )}
    </>
  );

  // the lifecycle at a glance: where this agent is (the actions are in the 작업 menu); personal agents stop at the evaluation
  type StepStatus = 'completed' | 'loading' | 'upcoming' | 'error' | 'warning';
  const lastRun = a?.last_validation;
  const reviewNeeded = ['failed', 'error', 'stale'].includes(lastRun || '') || a?.last_review === 'fail';
  const openGate = gates.data?.items.find((g) => g.decision === 'validating' || g.decision === 'pending_approval');
  const lastGate = gates.data?.items[0];
  const lifecycle: { title: string; description?: string; status: StepStatus }[] = !a
    ? []
    : [
        { title: '개발', status: 'completed', description: kind === 'no_code' ? '개발용 Genie' : folder.data ? '워크스페이스 폴더' : 'PC 폴더' },
        { title: '셀프 체크', status: a.latest_version || lastRun ? 'completed' : 'upcoming', description: '언제든, 기록 안 함' },
        ...(personal
          ? []
          : [{ title: '등록', status: (a.latest_version ? 'completed' : 'upcoming') as StepStatus, description: a.latest_version ? `최신 ${a.latest_version}` : '아직 버전 없음' }]),
        {
          title: '평가',
          status: !lastRun ? 'upcoming' : reviewNeeded ? 'error' : lastRun === 'running' || lastRun === 'queued' ? 'loading' : 'completed',
          description: !lastRun ? '아직' : reviewNeeded ? '검토 필요' : lastRun === 'running' || lastRun === 'queued' ? '평가 중' : '통과',
        },
        ...(personal
          ? []
          : [
              {
                title: '승인',
                status: (openGate ? 'loading' : lastGate?.decision === 'rejected' ? 'error' : lastGate?.decision === 'approved' ? 'completed' : 'upcoming') as StepStatus,
                description: openGate ? `${GATE_STATUS[openGate.decision]?.[0] || openGate.decision} ${openGate.version}` : lastGate ? `${GATE_STATUS[lastGate.decision]?.[0] || lastGate.decision} ${lastGate.version}` : '배포 요청 때',
              },
              { title: '운영', status: (a.production_version ? 'completed' : 'upcoming') as StepStatus, description: a.production_version ? `운영 ${a.production_version}` : '아직 운영 버전 없음' },
            ]),
      ];
  const currentStep = lifecycle.findIndex((s) => s.status !== 'completed');

  const sections = (
    <div css={{ display: 'flex', flexDirection: 'column', gap: 'var(--db-space-4)' }}>
      {notices}
      {a?.description && <Typography.Paragraph>{a.description}</Typography.Paragraph>}
      {lifecycle.length > 0 && (
        <Stepper steps={lifecycle} currentStepIndex={currentStep === -1 ? lifecycle.length - 1 : currentStep} localizeStepNumber={(n) => String(n)} />
      )}
      <Tabs.Root componentId="aops.agent.tabs" defaultValue="versions">
        <Tabs.List>
          <Tabs.Trigger value="versions">버전</Tabs.Trigger>
          <Tabs.Trigger value="evaluations">평가</Tabs.Trigger>
          <Tabs.Trigger value="gates">배포 요청</Tabs.Trigger>
          <Tabs.Trigger value="deploys">배포</Tabs.Trigger>
          <Tabs.Trigger value="usage">사용량</Tabs.Trigger>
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
                  <Typography.Link componentId="aops.agent.version-open" href={`#/agents/${enc(id)}/versions/${enc(v.version)}`}>
                    {v.version}
                  </Typography.Link>,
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
                  <Typography.Link componentId="aops.agent.run-open" href={`#/agents/${enc(id)}/runs/${enc(r.validation_run_id)}`}>
                    {when(r.started_at)}
                  </Typography.Link>,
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
        <Tabs.Content value="usage">
          {usage.error ? (
            <Typography.Text color="secondary">{usage.error}</Typography.Text>
          ) : !usage.data ? (
            <TableSkeleton lines={4} />
          ) : (
            <div css={{ display: 'flex', flexDirection: 'column', gap: 'var(--db-space-4)' }}>
              <Typography.Text color="secondary">
                최근 {usage.data.days}일, 중앙 트레이스 기준 (수집 주기만큼 늦음)
                {usage.data.totals.without_tokens > 0 ? ` · 토큰 기록이 없는 요청 ${usage.data.totals.without_tokens}건` : ''}
              </Typography.Text>
              <div css={{ display: 'flex', gap: 'var(--db-space-3)', flexWrap: 'wrap' }}>
                {(() => {
                  const t = usage.data.totals;
                  const total = t.input_tokens + t.output_tokens;
                  return (
                    <>
                      <Stat label="총 토큰" value={compact(total)} title={`${total.toLocaleString()}`} />
                      <Stat label="입력" value={compact(t.input_tokens)} title={`${t.input_tokens.toLocaleString()}`} />
                      <Stat label="출력" value={compact(t.output_tokens)} title={`${t.output_tokens.toLocaleString()}`} />
                      <Stat label="요청" value={compact(t.requests)} />
                      <Stat label="요청당 토큰" value={t.requests ? compact(total / t.requests) : '–'} />
                      <Stat label="캐시 비율" value={t.input_tokens ? `${Math.round((t.cache_read_tokens / t.input_tokens) * 100)}%` : '–'} />
                      <Stat label="사용자" value={t.users} />
                      <Stat label="오류" value={t.errors} />
                      <Stat label="응답 p50 · p90" value={t.p50_ms != null ? `${(t.p50_ms / 1000).toFixed(1)}s · ${((t.p90_ms || 0) / 1000).toFixed(1)}s` : '–'} />
                    </>
                  );
                })()}
              </div>
              <SimpleTable
                id="aops.agent.usage-daily"
                heads={['날짜', '환경', '요청', '입력', '출력', '캐시 읽기', '오류']}
                empty="아직 모은 트레이스가 없습니다. 코드 기반 에이전트가 운영·개발 앱에서 요청을 받으면 쌓입니다."
                rows={usage.data.daily.map((d) => [d.day, d.env === 'prod' ? '운영' : d.env === 'dev' ? '개발' : d.env, d.requests, compact(d.input_tokens), compact(d.output_tokens), compact(d.cache_read_tokens), d.errors])}
              />
            </div>
          )}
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
      {a.scope === 'team' && a.policy && (
        <KeyValueListItem label="정책">
          <Typography.Link componentId="aops.agent.policy-open" href={`#/policy?name=${enc(a.policy)}`}>
            {a.policy === 'default' ? '조직 기본' : a.policy}
          </Typography.Link>
        </KeyValueListItem>
      )}
      <KeyValueListItem label="최신 버전">{a.latest_version || '–'}</KeyValueListItem>
      {(() => {
        // where production lives, when it is not the server's own workspace (skills are UC skills: no workspace)
        const target = kind === 'no_code' ? nc?.prod_workspace || a.target_workspace : kind === 'code' ? a.target_workspace : null;
        return target && target !== 'home' ? <KeyValueListItem label="운영 워크스페이스">{target}</KeyValueListItem> : null;
      })()}
      {(() => {
        const links: [string, string | null | undefined][] = nc
          ? [['개발용 Genie', nc.dev_url], ['운영용 Genie', nc.prod_url], ['폴더', nc.folder_url]]
          : [['폴더', folder.data?.folder_url], ['편집기', folder.data?.open_url], ['개발 앱', devApp.data?.app_url], ['운영 앱', prodApp]];
        for (const t of traceLinks.data || []) links.push([t.env === 'prod' ? '트레이스 (운영)' : '트레이스 (개발)', t.url]);
        const shown = links.filter(([, url]) => url);
        return shown.length > 0 && (
          <KeyValueListItem label="열기">
            <div css={{ display: 'flex', flexDirection: 'column', gap: 'var(--db-space-1)' }}>
              {shown.map(([text, url]) => (
                <Typography.Link key={text} componentId="aops.agent.open" href={url || undefined} openInNewTab>
                  {text}
                </Typography.Link>
              ))}
            </div>
          </KeyValueListItem>
        );
      })()}
    </KeyValueList>
  );

  const decideOwner = async (accept: boolean) => {
    try {
      await post(`/agents/${enc(id)}/owner-change`, { accept });
      addSnack({ componentId: 'aops.agent.owner.done', content: accept ? '담당자·승인자 변경을 반영했습니다' : '변경을 받지 않았습니다' });
      ownerChange.reload();
      agent.reload();
    } catch (e) {
      addSnack({ componentId: 'aops.agent.owner.failed', content: (e as Error).message });
    }
  };

  const reloadAll = () => {
    agent.reload();
    runs.reload();
    versions.reload();
    gates.reload();
    deploys.reload();
    events.reload();
  };
  return (
    <>
      <Framed><DetailsPageContent pageHeader={header} sections={sections} metadata={metadata} /></Framed>
      {action && a && versions.data && (
        <AgentAction action={action} target={target} agent={a} versions={versions.data.items} folder={folder.data} onDone={reloadAll} />
      )}
    </>
  );
}
