import {
  Accordion,
  Alert,
  Breadcrumb,
  Button,
  Checkbox,
  Header,
  Input,
  KeyValueList,
  KeyValueListItem,
  Modal,
  Stepper,
  TableSkeleton,
  Typography,
  useSnackBar,
} from '@databricks/design-system';
import { DetailsPageContent } from '@databricks/design-system/layouts';
import { useEffect, useState } from 'react';

import { get, post, type Gate, type Me } from '../api';
import { GATE_STATUS, RUN_STATUS, when } from '../format';
import { useLoad } from '../load';
import { go } from '../router';
import { enc, SimpleTable, StatusTag } from '../ui';

interface ReviewItem {
  id: string;
  title: string;
  status: 'pass' | 'warn' | 'fail' | 'na' | 'unchecked';
  reason: string;
  findings: { file: string; line?: number | null; excerpt: string; issue: string }[];
}

interface Review {
  verdict: 'pass' | 'warn' | 'fail';
  recommendation: 'approve' | 'changes' | 'reject';
  summary: string;
  opinion: string;
  items: ReviewItem[];
}

interface Step {
  name: string;
  status: string;
  detail?: string | null;
  advisory?: boolean;
}

interface Result {
  question_id: string;
  question?: string | null;
  assessment?: string | null;
  reasons: unknown[];
}

interface GateDetail extends Gate {
  validation_policy_mode: string;
  approvals: number;
  required_approvals: number;
  target_workspace?: string | null;
  reason?: string | null;
  can_approve: boolean;
  approve_as_exception: boolean;
  evaluation?: { validation_run_id: string; status: string; steps: Step[]; results: Result[]; review?: Review | null } | null;
  history: { approver: string; decision: 'approve' | 'reject'; comment?: string | null; decided_at: string }[];
}

const VERDICT: Record<string, { type: 'success' | 'warning' | 'error'; label: string }> = {
  pass: { type: 'success', label: '내용 검토: 문제 없음' },
  warn: { type: 'warning', label: '내용 검토: 확인할 점 있음' },
  fail: { type: 'error', label: '내용 검토: 고칠 점 있음' },
};
const ITEM: Record<string, [string, Parameters<typeof StatusTag>[0]['map'][string][1]]> = {
  pass: ['적합', 'lime'], warn: ['주의', 'lemon'], fail: ['부적합', 'coral'], na: ['해당 없음', 'default'], unchecked: ['답 없음', 'charcoal'],
};
const ASSESS: Record<string, [string, Parameters<typeof StatusTag>[0]['map'][string][1]]> = {
  GOOD: ['맞음', 'lime'], BAD: ['틀림', 'coral'], NEEDS_REVIEW: ['확인 필요', 'lemon'],
};
const STEP_NAME: Record<string, string> = {
  format: 'SPEC.md', config: 'aops.toml', instructions: '지시', skills: '스킬', evals: '평가 문항', project: 'Agent Bricks 프로젝트', tools: '도구·모델',
  definition: 'Genie 정의', target: '운영 위치', secrets: '비밀값', review: '내용 검토', evaluate: '품질 평가', integrity: '무결성', record: '기록',
  tools_access: '도구 권한',
};

function Report({ review }: { review: Review }) {
  const order = { fail: 0, unchecked: 1, warn: 2, pass: 3, na: 4 };
  const items = [...review.items].sort((a, b) => order[a.status] - order[b.status]);
  const issues = items.filter((i) => i.status !== 'pass' && i.status !== 'na');
  const rest = items.filter((i) => i.status === 'pass' || i.status === 'na');
  const row = (i: ReviewItem) => [
    <StatusTag id="aops.gate.item" map={ITEM} value={i.status} />,
    <div css={{ display: 'flex', flexDirection: 'column', gap: 'var(--db-space-1)' }}>
      <Typography.Text bold>{i.title}</Typography.Text>
      {i.reason && <Typography.Text color="secondary">{i.reason}</Typography.Text>}
      {i.findings.map((f, n) => (
        <Typography.Text key={n} size="sm" code>
          {f.file}
          {f.line ? `:${f.line}` : ''} {f.issue}
        </Typography.Text>
      ))}
    </div>,
  ];
  const v = VERDICT[review.verdict];
  return (
    <div css={{ display: 'flex', flexDirection: 'column', gap: 'var(--db-space-3)' }}>
      <Alert componentId="aops.gate.verdict" type={v.type} closable={false} message={v.label} description={review.summary} />
      {review.opinion && <Typography.Paragraph>{review.opinion}</Typography.Paragraph>}
      {issues.length > 0 && <SimpleTable id="aops.gate.issues" heads={['판정', '항목']} rows={issues.map(row)} empty="" widths={[96]} multiline />}
      {rest.length > 0 && (
        <Accordion componentId="aops.gate.passed">
          <Accordion.Panel header={`문제 없는 항목 ${rest.length}개`} key="passed">
            <SimpleTable id="aops.gate.passed-items" heads={['판정', '항목']} rows={rest.map(row)} empty="" widths={[96]} multiline />
          </Accordion.Panel>
        </Accordion>
      )}
    </div>
  );
}

export function GateDetailPage({ id, me }: { id: string; me: Me | null }): JSX.Element {
  const load = useLoad(() => get<GateDetail>(`/release-gates/${enc(id)}`), [id]);
  const { addSnack } = useSnackBar();
  const [read, setRead] = useState(false);
  const [comment, setComment] = useState('');
  const [rejecting, setRejecting] = useState(false);
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const g = load.data;
  const moving = !!g && (g.decision === 'validating' || (g.decision === 'approved' && g.deployment_status === 'running'));

  useEffect(() => {
    if (!moving) return;
    const t = setInterval(load.reload, 4000);
    return () => clearInterval(t);
  }, [moving]); // eslint-disable-line react-hooks/exhaustive-deps

  const act = async (path: string, body: unknown, done: string) => {
    setBusy(true);
    try {
      await post(`/release-gates/${enc(id)}/${path}`, body);
      addSnack({ componentId: 'aops.gate.done', content: done });
      setRejecting(false);
      load.reload();
    } catch (e) {
      addSnack({ componentId: 'aops.gate.failed', content: (e as Error).message });
    } finally {
      setBusy(false);
    }
  };

  if (load.error) {
    return (
      <div css={{ padding: 'var(--db-space-8)' }}>
        <Alert componentId="aops.gate.error" type="error" message="배포 요청을 불러오지 못했습니다" description={load.error} closable={false} />
      </div>
    );
  }
  const archive = g?.action === 'archive';
  const open = !!g && (g.decision === 'validating' || g.decision === 'pending_approval');
  const statusKey = !g ? '' : g.decision === 'approved' && g.deployment_status === 'running' ? 'deploying' : g.decision;

  const header = (
    <Header
      breadcrumbs={
        <Breadcrumb includeTrailingCaret>
          <Breadcrumb.Item>
            <a href="#/gates">배포 요청</a>
          </Breadcrumb.Item>
        </Breadcrumb>
      }
      title={g ? `${archive ? '보관 요청' : '배포 요청'} · ${g.agent_id} ${g.version}` : '배포 요청'}
      titleAddOns={g && <StatusTag id="aops.gate.status" map={GATE_STATUS} value={statusKey} />}
      buttons={[
        g && open && me?.user === g.requester && (
          <Button key="cancel" componentId="aops.gate.cancel" disabled={busy} onClick={() => act('cancel', {}, '요청을 취소했습니다')}>
            요청 취소
          </Button>
        ),
        g && (
          <Button key="agent" componentId="aops.gate.agent" onClick={() => go(`#/agents/${enc(g.agent_id)}`)}>
            에이전트 보기
          </Button>
        ),
      ].filter(Boolean)}
    />
  );

  if (!g) return <DetailsPageContent pageHeader={header} sections={<TableSkeleton lines={8} />} metadata={null} />;

  const run = g.evaluation;
  const evalStatus = archive ? 'completed' : !run ? 'upcoming' : run.status === 'passed' ? 'completed' : ['failed', 'error', 'stale'].includes(run.status) ? 'error' : 'loading';
  const approveStatus = g.decision === 'approved' ? 'completed' : g.decision === 'rejected' ? 'error' : g.decision === 'pending_approval' ? 'loading' : 'upcoming';
  const deployStatus = g.deployment_status === 'succeeded' ? 'completed' : g.deployment_status === 'failed' ? 'error' : g.deployment_status === 'running' ? 'loading' : 'upcoming';
  const steps = [
    ...(archive ? [] : [{ title: '평가', status: evalStatus as 'completed' }]),
    { title: '승인', status: approveStatus as 'completed', description: g.decision === 'approved' ? `${g.approvals}/${g.required_approvals}` : undefined },
    { title: archive ? '운영 내리기' : '운영 반영', status: (archive && g.decision === 'approved' ? 'completed' : deployStatus) as 'completed' },
  ];
  const current = Math.max(0, steps.findIndex((s) => s.status !== 'completed'));

  const decision = g.can_approve && g.decision === 'pending_approval' && (
    <div css={{ border: '1px solid var(--db-border-base)', borderRadius: 'var(--db-shape-container-small)', padding: 'var(--db-space-4)', display: 'flex', flexDirection: 'column', gap: 'var(--db-space-3)' }}>
      <Typography.Title level={4} withoutMargins>
        승인
      </Typography.Title>
      {g.approve_as_exception && (
        <Alert componentId="aops.gate.exception" type="warning" closable={false} message="개발용 예외로 결정합니다" description="정책의 개발용 예외 승인자라서 결정할 수 있습니다. 기록에 예외로 남습니다." />
      )}
      {run && (
        <Checkbox componentId="aops.gate.read" isChecked={read} onChange={setRead}>
          아래 평가 리포트를 확인했습니다
        </Checkbox>
      )}
      <Input componentId="aops.gate.comment" placeholder="의견 (선택)" value={comment} onChange={(e) => setComment(e.target.value)} />
      <div css={{ display: 'flex', gap: 'var(--db-space-2)', justifyContent: 'flex-end' }}>
        <Button componentId="aops.gate.reject" danger disabled={busy} onClick={() => setRejecting(true)}>
          반려
        </Button>
        <Button
          componentId="aops.gate.approve"
          type="primary"
          loading={busy}
          disabled={!!run && !read}
          onClick={() => act('approve', { comment: comment || null, validation_run_id: run?.validation_run_id ?? null }, '승인했습니다')}
        >
          승인
        </Button>
      </div>
    </div>
  );

  const failedSteps = (run?.steps || []).filter((s) => s.status === 'failed' && !s.advisory);
  const sections = (
    <div css={{ display: 'flex', flexDirection: 'column', gap: 'var(--db-space-6)' }}>
      <Stepper steps={steps} currentStepIndex={current} localizeStepNumber={(i) => `${i + 1}`} />
      {g.decision === 'rejected' && g.decision_reason && (
        <Alert componentId="aops.gate.rejected" type="error" closable={false} message="반려되었습니다" description={g.decision_reason} />
      )}
      {decision}
      {run && (
        <div css={{ display: 'flex', flexDirection: 'column', gap: 'var(--db-space-3)' }}>
          <Typography.Title level={3} withoutMargins>
            평가 리포트
          </Typography.Title>
          {failedSteps.length > 0 && (
            <Alert
              componentId="aops.gate.failed-steps"
              type="error"
              closable={false}
              message="형식 검사를 통과하지 못했습니다"
              description={failedSteps.map((s) => `${STEP_NAME[s.name] || s.name}: ${s.detail || ''}`).join(' · ')}
            />
          )}
          {run.review ? <Report review={run.review} /> : run.status === 'running' || run.status === 'queued' ? <TableSkeleton lines={3} /> : null}
          {run.results.length > 0 && (
            <>
              <Typography.Title level={4} withoutMargins>
                품질 평가
              </Typography.Title>
              <SimpleTable
                id="aops.gate.results"
                heads={['판정', '문항']}
                empty=""
                widths={[96]}
                multiline
                rows={run.results.map((r) => [
                  <StatusTag id="aops.gate.assess" map={ASSESS} value={r.assessment || ''} />,
                  <div css={{ display: 'flex', flexDirection: 'column' }}>
                    <Typography.Text>{r.question || r.question_id}</Typography.Text>
                    {r.assessment !== 'GOOD' && r.reasons.length > 0 && <Typography.Text color="secondary">{String(r.reasons[0])}</Typography.Text>}
                  </div>,
                ])}
              />
            </>
          )}
          <Accordion componentId="aops.gate.steps">
            <Accordion.Panel header="검사 단계" key="steps">
              <SimpleTable
                id="aops.gate.step-table"
                heads={['단계', '결과', '내용']}
                empty=""
                widths={[160, 96]}
                multiline
                rows={run.steps.map((s) => [
                  STEP_NAME[s.name] || s.name,
                  <StatusTag id="aops.gate.step" map={{ ...RUN_STATUS, warned: ['주의', 'lemon'], skipped: ['건너뜀', 'charcoal'] }} value={s.status} />,
                  <Typography.Text color="secondary">{s.detail || ''}</Typography.Text>,
                ])}
              />
            </Accordion.Panel>
          </Accordion>
        </div>
      )}
      <Modal
        componentId="aops.gate.reject-modal"
        title="반려"
        visible={rejecting}
        okText="반려"
        cancelText="취소"
        okButtonProps={{ danger: true, disabled: !reason.trim(), loading: busy }}
        onOk={() => act('reject', { reason: reason.trim() }, '반려했습니다')}
        onCancel={() => setRejecting(false)}
      >
        <Input.TextArea componentId="aops.gate.reject-reason" rows={3} placeholder="반려 이유 (요청한 사람에게 보입니다)" value={reason} onChange={(e) => setReason(e.target.value)} />
      </Modal>
    </div>
  );

  const metadata = (
    <KeyValueList layout="vertical" aria-label="요청 정보">
      <KeyValueListItem label="요청한 사람">{g.requester}</KeyValueListItem>
      <KeyValueListItem label="요청 시각">{when(g.requested_at)}</KeyValueListItem>
      {g.reason && <KeyValueListItem label="사유">{g.reason}</KeyValueListItem>}
      {g.plan?.why && <KeyValueListItem label="필요한 승인">{g.plan.why}</KeyValueListItem>}
      {g.history.length > 0 && (
        <KeyValueListItem label="결정">
          {g.history.map((h, i) => (
            <div key={i}>
              {h.decision === 'approve' ? '승인' : '반려'} · {h.approver} · {when(h.decided_at)}
            </div>
          ))}
        </KeyValueListItem>
      )}
      {g.target_workspace && <KeyValueListItem label="운영 워크스페이스">{g.target_workspace}</KeyValueListItem>}
    </KeyValueList>
  );

  return <DetailsPageContent pageHeader={header} sections={sections} metadata={metadata} />;
}
