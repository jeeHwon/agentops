import { Accordion, Alert, TableSkeleton, type TagColors, Typography } from '@databricks/design-system';

import { RUN_STATUS } from './format';
import { SimpleTable, StatusTag } from './ui';

// The evaluation report: what an approver reads in a deploy request, and what an evaluation run shows on its own.

export interface ReviewItem {
  id: string;
  title: string;
  status: 'pass' | 'warn' | 'fail' | 'na' | 'unchecked';
  reason: string;
  findings: { file: string; line?: number | null; excerpt: string; issue: string }[];
}

export interface Review {
  verdict: 'pass' | 'warn' | 'fail';
  recommendation: 'approve' | 'changes' | 'reject';
  summary: string;
  opinion: string;
  items: ReviewItem[];
}

export interface Step {
  name: string;
  status: string;
  detail?: string | null;
  advisory?: boolean;
}

export interface Result {
  question_id: string;
  question?: string | null;
  assessment?: string | null;
  reasons: unknown[];
}

export interface Run {
  validation_run_id: string;
  version?: string;
  status: string;
  started_at?: string;
  failure_reason?: string | null;
  steps: Step[];
  results: Result[];
  review?: Review | null;
}

const VERDICT: Record<string, { type: 'success' | 'warning' | 'error'; label: string }> = {
  pass: { type: 'success', label: '내용 검토: 문제 없음' },
  warn: { type: 'warning', label: '내용 검토: 확인할 점 있음' },
  fail: { type: 'error', label: '내용 검토: 고칠 점 있음' },
};
const ITEM: Record<string, [string, TagColors]> = {
  pass: ['적합', 'lime'], warn: ['주의', 'lemon'], fail: ['부적합', 'coral'], na: ['해당 없음', 'default'], unchecked: ['답 없음', 'charcoal'],
};
const ASSESS: Record<string, [string, TagColors]> = { GOOD: ['맞음', 'lime'], BAD: ['틀림', 'coral'], NEEDS_REVIEW: ['확인 필요', 'lemon'] };
const STEP_NAME: Record<string, string> = {
  format: 'SPEC.md', config: 'aops.toml', instructions: '지시', skills: '스킬', evals: '평가 문항', project: 'Agent Bricks 프로젝트', tools: '도구·모델',
  definition: 'Genie 정의', target: '운영 위치', secrets: '비밀값', review: '내용 검토', evaluate: '품질 평가', integrity: '무결성', record: '기록',
  tools_access: '도구 권한',
};
const STEP_STATUS: Record<string, [string, TagColors]> = { ...RUN_STATUS, warned: ['주의', 'lemon'], skipped: ['건너뜀', 'default'] };

function ReviewView({ review }: { review: Review }) {
  const order = { fail: 0, unchecked: 1, warn: 2, pass: 3, na: 4 };
  const items = [...review.items].sort((a, b) => order[a.status] - order[b.status]);
  const issues = items.filter((i) => i.status !== 'pass' && i.status !== 'na');
  const rest = items.filter((i) => i.status === 'pass' || i.status === 'na');
  const row = (i: ReviewItem) => [
    <StatusTag id="aops.report.item" map={ITEM} value={i.status} />,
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
      <Alert componentId="aops.report.verdict" type={v.type} closable={false} message={v.label} description={review.summary} />
      {review.opinion && <Typography.Paragraph withoutMargins>{review.opinion}</Typography.Paragraph>}
      {issues.length > 0 && <SimpleTable id="aops.report.issues" heads={['판정', '항목']} rows={issues.map(row)} empty="" widths={[96]} multiline />}
      {rest.length > 0 && (
        <Accordion componentId="aops.report.passed">
          <Accordion.Panel header={`문제 없는 항목 ${rest.length}개`} key="passed">
            <SimpleTable id="aops.report.passed-items" heads={['판정', '항목']} rows={rest.map(row)} empty="" widths={[96]} multiline />
          </Accordion.Panel>
        </Accordion>
      )}
    </div>
  );
}

export function EvaluationReport({ run }: { run: Run }): JSX.Element {
  const failed = run.steps.filter((s) => s.status === 'failed' && !s.advisory);
  const formFailed = failed.filter((s) => !['review', 'evaluate', 'integrity', 'record'].includes(s.name));
  const quality = failed.find((s) => s.name === 'evaluate');
  return (
    <div css={{ display: 'flex', flexDirection: 'column', gap: 'var(--db-space-3)' }}>
      {run.status === 'error' && run.failure_reason && (
        <Alert componentId="aops.report.error" type="error" closable={false} message="평가가 끝나지 못했습니다" description={run.failure_reason} />
      )}
      {formFailed.length > 0 && (
        <Alert
          componentId="aops.report.failed-steps"
          type="error"
          closable={false}
          message="형식 검사를 통과하지 못했습니다"
          description={formFailed.map((s) => `${STEP_NAME[s.name] || s.name}: ${s.detail || ''}`).join(' · ')}
        />
      )}
      {quality && <Alert componentId="aops.report.quality" type="error" closable={false} message="품질 평가가 기준에 못 미쳤습니다" description={quality.detail || undefined} />}
      {run.review ? <ReviewView review={run.review} /> : run.status === 'running' || run.status === 'queued' ? <TableSkeleton lines={3} /> : null}
      {run.results.length > 0 && (
        <>
          <Typography.Title level={4} withoutMargins>
            품질 평가
          </Typography.Title>
          <SimpleTable
            id="aops.report.results"
            heads={['판정', '문항']}
            empty=""
            widths={[96]}
            multiline
            rows={run.results.map((r) => [
              <StatusTag id="aops.report.assess" map={ASSESS} value={r.assessment || ''} />,
              <div css={{ display: 'flex', flexDirection: 'column' }}>
                <Typography.Text>{r.question || r.question_id}</Typography.Text>
                {r.assessment !== 'GOOD' && r.reasons.length > 0 && <Typography.Text color="secondary">{String(r.reasons[0])}</Typography.Text>}
              </div>,
            ])}
          />
        </>
      )}
      {run.steps.length > 0 && (
        <Accordion componentId="aops.report.steps">
          <Accordion.Panel header="검사 단계" key="steps">
            <SimpleTable
              id="aops.report.step-table"
              heads={['단계', '결과', '내용']}
              empty=""
              widths={[160, 96]}
              multiline
              rows={run.steps.map((s) => [
                STEP_NAME[s.name] || s.name,
                <StatusTag id="aops.report.step" map={STEP_STATUS} value={s.status} />,
                <Typography.Text color="secondary">{s.detail || ''}</Typography.Text>,
              ])}
            />
          </Accordion.Panel>
        </Accordion>
      )}
    </div>
  );
}
