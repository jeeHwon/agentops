import { Alert, Button, Header, Typography, useSnackBar } from '@databricks/design-system';
import { type ReactNode, useState } from 'react';

import { get, post, type Me } from '../api';
import { RUN_STATUS, when } from '../format';
import { useLoad } from '../load';
import { enc, Loaded, Page, SimpleTable, StatusTag } from '../ui';

interface Status {
  server_version: string;
  registry: string;
  jobs: { name: string; job_id?: number | null; last?: { url: string; start_time: number; result?: string | null; state?: string | null } | null }[];
  stuck: { gate_id: string; agent_id: string; version: string }[];
}

interface Integrity {
  agent_id: string;
  version: string;
  status: 'ok' | 'mismatch' | 'error' | string;
  detail?: { different?: string[]; error?: string } | null;
  checked_at: string;
}

interface DevApp {
  agent_id: string;
  app_name: string;
  app_url?: string | null;
  status: string;
  started_at: string;
}

const JOB_RESULT: Record<string, [string, 'lime' | 'coral' | 'charcoal']> = { SUCCESS: ['성공', 'lime'], FAILED: ['실패', 'coral'], CANCELED: ['취소', 'charcoal'] };
const INTEGRITY: Record<string, [string, 'lime' | 'coral' | 'lemon']> = { ok: ['같음', 'lime'], mismatch: ['다름', 'coral'], error: ['점검 못함', 'lemon'] };

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section css={{ display: 'flex', flexDirection: 'column', gap: 'var(--db-space-3)' }}>
      <Typography.Title level={3} withoutMargins>
        {title}
      </Typography.Title>
      {children}
    </section>
  );
}

export function MonitorPage({ me }: { me: Me | null }): JSX.Element {
  const { addSnack } = useSnackBar();
  const status = useLoad(() => get<Status>('/monitor/status'), []);
  const integrity = useLoad(() => get<Integrity[]>('/monitor/integrity').catch(() => []), []);
  const devApps = useLoad(() => get<DevApp[]>('/monitor/dev-apps').catch(() => []), []);
  const [busy, setBusy] = useState(false);
  const admin = !!me?.roles.includes('admin');

  const dashboard = async () => {
    setBusy(true);
    try {
      const r = await post<{ url: string }>('/monitor/dashboard', {});
      addSnack({ componentId: 'aops.monitor.dashboard.done', content: '대시보드를 만들었습니다' });
      window.open(r.url, '_blank');
    } catch (e) {
      addSnack({ componentId: 'aops.monitor.dashboard.failed', content: (e as Error).message });
    } finally {
      setBusy(false);
    }
  };

  return (
    <Page>
      <div css={{ display: 'flex', flexDirection: 'column', gap: 'var(--db-space-8)' }}>
        <div css={{ display: 'flex', flexDirection: 'column', gap: 'var(--db-space-1)' }}>
          <Header
            title="운영 현황"
            buttons={
              admin && (
                <Button componentId="aops.monitor.dashboard" loading={busy} onClick={dashboard}>
                  사용량 대시보드
                </Button>
              )
            }
          />
          {status.data && (
            <Typography.Text color="secondary">
              서버 {status.data.server_version} · 레지스트리 {status.data.registry}
            </Typography.Text>
          )}
        </div>

        {status.data && status.data.stuck.length > 0 && (
          <Alert
            componentId="aops.monitor.stuck"
            type="warning"
            closable={false}
            message={`한 시간 넘게 멈춘 요청 ${status.data.stuck.length}건`}
            description={
              <span css={{ display: 'flex', gap: 'var(--db-space-3)', flexWrap: 'wrap' }}>
                {status.data.stuck.map((g) => (
                  <Typography.Link key={g.gate_id} componentId="aops.monitor.stuck.open" href={`#/gates/${enc(g.gate_id)}`}>
                    {g.agent_id} {g.version}
                  </Typography.Link>
                ))}
              </span>
            }
          />
        )}

        <Section title="Job">
          <Loaded load={status}>
            {(s) => (
              <SimpleTable
                id="aops.monitor.jobs"
                heads={['Job', '마지막 실행', '결과']}
                empty="Job이 없습니다."
                rows={s.jobs.map((j) => [
                  j.name,
                  j.last ? (
                    <Typography.Link componentId="aops.monitor.job.open" href={j.last.url} openInNewTab>
                      {when(new Date(j.last.start_time).toISOString())}
                    </Typography.Link>
                  ) : (
                    <Typography.Text color="secondary">{j.job_id ? '실행 없음' : '아직 없음'}</Typography.Text>
                  ),
                  j.last ? <StatusTag id="aops.monitor.job.result" map={JOB_RESULT} value={j.last.result || j.last.state || ''} /> : '–',
                ])}
              />
            )}
          </Loaded>
        </Section>

        <Section title="무결성 점검">
          <Loaded load={integrity}>
            {(rows) => (
              <SimpleTable
                id="aops.monitor.integrity"
                heads={['에이전트', '버전', '결과', '다른 것', '점검']}
                empty="아직 점검 결과가 없습니다. 처음 운영에 내보낸 뒤 하루 한 번 돕니다."
                rows={rows.map((r) => [
                  <Typography.Link componentId="aops.monitor.integrity.agent" href={`#/agents/${enc(r.agent_id)}`}>
                    {r.agent_id}
                  </Typography.Link>,
                  r.version,
                  <StatusTag id="aops.monitor.integrity.status" map={INTEGRITY} value={r.status} />,
                  r.detail?.different?.join(', ') || r.detail?.error || '–',
                  when(r.checked_at),
                ])}
              />
            )}
          </Loaded>
        </Section>

        <Section title="개발 앱">
          <Loaded load={devApps}>
            {(rows) => (
              <SimpleTable
                id="aops.monitor.dev-apps"
                heads={['에이전트', '개발 앱', '마지막 개발 배포', '시각']}
                empty="개발 앱이 없습니다."
                rows={rows.map((d) => [
                  <Typography.Link componentId="aops.monitor.dev.agent" href={`#/agents/${enc(d.agent_id)}`}>
                    {d.agent_id}
                  </Typography.Link>,
                  d.app_url ? (
                    <Typography.Link componentId="aops.monitor.dev.app" href={d.app_url} openInNewTab>
                      {d.app_name}
                    </Typography.Link>
                  ) : (
                    d.app_name
                  ),
                  <StatusTag id="aops.monitor.dev.status" map={RUN_STATUS} value={d.status} />,
                  when(d.started_at),
                ])}
              />
            )}
          </Loaded>
        </Section>
      </div>
    </Page>
  );
}
