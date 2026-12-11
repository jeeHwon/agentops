import {
  Alert,
  Button,
  Input,
  KeyValueList,
  KeyValueListItem,
  TableSkeleton,
  Modal,
  Progress,
  SimpleSelect,
  SimpleSelectOption,
  Switch,
  Typography,
  useSnackBar,
} from '@databricks/design-system';
import { useEffect, useState } from 'react';

import { api, get, post, type AgentDetail, type AgentWorkspace, type Version } from '../api';
import { RUN_STATUS, VERSION_STATUS, when } from '../format';
import { EvaluationReport, type Run } from '../report';
import { go } from '../router';
import { enc, SimpleTable, StatusTag } from '../ui';

// The dialogs of an agent's 작업 menu. Each is a route (#/agents/<id>/<action>) so it can be linked and closed with Back.

interface Props {
  agent: AgentDetail;
  versions: Version[];
  folder: AgentWorkspace | null;
  onDone: () => void;
  /** the run or version the dialog is about (#/agents/<id>/runs/<run>, #/agents/<id>/versions/<version>) */
  target?: string;
}

const close = (id: string) => go(`#/agents/${enc(id)}`);

interface Rule {
  id: string;
  level: string;
  passed: boolean;
  message: string;
  fix?: string | null;
}

export interface CheckDoc {
  status: string;
  source: string;
  steps: { name: string; rules: Rule[] }[];
  /** team agents: who a deploy request of this would need */
  approval?: string | null;
}

/** A self-check result: passed or not, then only the rules that did not pass. */
export function CheckResult({ result }: { result: CheckDoc }): JSX.Element {
  const problems = result.steps.flatMap((s) => s.rules.filter((r) => !r.passed));
  return (
    <div css={{ display: 'flex', flexDirection: 'column', gap: 'var(--db-space-3)' }}>
      <Alert
        componentId="aops.check.result"
        type={result.status === 'passed' ? (problems.length ? 'warning' : 'success') : 'error'}
        closable={false}
        message={result.status === 'passed' ? (problems.length ? '통과 (확인할 것 있음)' : '통과') : '고칠 곳이 있습니다'}
        description={`${result.source} · 기록하지 않습니다`}
      />
      {result.approval && <Alert componentId="aops.check.approval" type="info" closable={false} message="배포 요청 때 필요한 승인" description={result.approval} />}
      {problems.length > 0 && (
        <SimpleTable
          id="aops.check.rules"
          heads={['수준', '내용', '고치는 곳']}
          widths={[80, undefined, 240]}
          multiline
          empty=""
          rows={problems.map((r) => [r.level === 'ERROR' ? '오류' : '경고', r.message, <Typography.Text color="secondary">{r.fix || ''}</Typography.Text>])}
        />
      )}
    </div>
  );
}

function SelfCheck({ agent, versions, folder }: Props) {
  const [result, setResult] = useState<CheckDoc | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    const form = new FormData();
    if (agent.build_type !== 'no_code') {
      if (folder?.workspace_path) form.append('workspace_path', folder.workspace_path);
      else if (versions[0]) form.append('version', versions[0].version);
    }
    api<CheckDoc>('POST', `/agents/${enc(agent.agent_id)}/validations`, form).then(setResult).catch((e: Error) => setError(e.message));
  }, [agent, versions, folder]);
  return (
    <Modal componentId="aops.action.check" title="셀프 체크" visible onCancel={() => close(agent.agent_id)} footer={null} size="wide">
      {error && <Alert componentId="aops.action.check.error" type="error" closable={false} message="점검하지 못했습니다" description={error} />}
      {!result && !error && <Progress.Root value={null as unknown as number}><Progress.Indicator /></Progress.Root>}
      {result && <CheckResult result={result} />}
    </Modal>
  );
}

interface ProgressDoc {
  status: string;
  run_status?: string | null;
  percent: number;
  message: string;
}

function Evaluate({ agent, versions, folder, onDone }: Props) {
  const [run, setRun] = useState<string | null>(null);
  const [progress, setProgress] = useState<ProgressDoc | null>(null);
  const [report, setReport] = useState<Run | null>(null);
  const [error, setError] = useState<string | null>(null);
  const personal = agent.scope === 'personal';
  useEffect(() => {
    const body = personal ? { workspace_path: folder?.workspace_path ?? null } : { version: agent.build_type === 'no_code' ? null : versions[0]?.version ?? null };
    post<{ validation_run_id: string }>(`/agents/${enc(agent.agent_id)}/evaluations`, body)
      .then((r) => setRun(r.validation_run_id))
      .catch((e: Error) => setError(e.message));
  }, [agent, versions, folder, personal]);
  useEffect(() => {
    if (!run) return;
    const t = setInterval(async () => {
      const p = await get<ProgressDoc>(`/evaluations/${enc(run)}/progress`).catch(() => null);
      if (p) setProgress(p);
      if (p?.status === 'done') {
        clearInterval(t);
        setReport(await get<Run>(`/evaluations/${enc(run)}`).catch(() => null));
        onDone();
      }
    }, 2000);
    return () => clearInterval(t);
  }, [run]); // eslint-disable-line react-hooks/exhaustive-deps
  const done = progress?.status === 'done';
  if (done && report) {
    return (
      <Modal componentId="aops.action.evaluate" title={`평가 ${report.version || ''}`} visible onCancel={() => close(agent.agent_id)} footer={null} size="wide">
        <div css={{ display: 'flex', flexDirection: 'column', gap: 'var(--db-space-3)' }}>
          <StatusTag id="aops.action.evaluate.status" map={RUN_STATUS} value={report.status} />
          <EvaluationReport run={report} />
        </div>
      </Modal>
    );
  }
  return (
    <Modal componentId="aops.action.evaluate" title="평가" visible onCancel={() => close(agent.agent_id)} footer={null} size="wide">
      {error && <Alert componentId="aops.action.evaluate.error" type="error" closable={false} message="평가를 시작하지 못했습니다" description={error} />}
      {!error && (
        <div css={{ display: 'flex', flexDirection: 'column', gap: 'var(--db-space-3)' }}>
          <Progress.Root value={progress?.percent ?? 0}>
            <Progress.Indicator />
          </Progress.Root>
          <Typography.Text>{progress?.message || '평가 Job을 준비하는 중'}</Typography.Text>
          {done && progress?.run_status && <StatusTag id="aops.action.evaluate.status" map={RUN_STATUS} value={progress.run_status} />}
        </div>
      )}
    </Modal>
  );
}

function Deploy({ agent, versions }: Props) {
  const noCode = agent.build_type === 'no_code';
  const [version, setVersion] = useState(noCode ? '' : versions[0]?.version || '');
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const rollback = !!agent.production_version && !!version && version !== agent.production_version && versions.findIndex((v) => v.version === version) > versions.findIndex((v) => v.version === agent.production_version);
  const send = async () => {
    setBusy(true);
    setError(null);
    try {
      const g = await post<{ gate_id: string }>(`/agents/${enc(agent.agent_id)}/deploy-requests`, { version: version || null, reason: reason || null });
      go(`#/gates/${enc(g.gate_id)}`);
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  };
  return (
    <Modal
      componentId="aops.action.deploy"
      title={rollback ? '되돌리기 요청' : '배포 요청'}
      visible
      okText="요청"
      cancelText="취소"
      confirmLoading={busy}
      okButtonProps={{ disabled: !noCode && !version }}
      onOk={send}
      onCancel={() => close(agent.agent_id)}
    >
      <div css={{ display: 'flex', flexDirection: 'column', gap: 'var(--db-space-3)' }}>
        <SimpleSelect componentId="aops.action.deploy.version" id="aops-deploy-version" label="버전" value={version} onChange={(e) => setVersion(e.target.value)} placeholder={noCode ? '지금 정의 (먼저 등록)' : '버전'}>
          {versions.map((v) => (
            <SimpleSelectOption key={v.version} value={v.version}>
              {v.version}
              {v.version === agent.production_version ? ' (운영 중)' : ''}
            </SimpleSelectOption>
          ))}
        </SimpleSelect>
        <Input componentId="aops.action.deploy.reason" placeholder="사유 (선택)" value={reason} onChange={(e) => setReason(e.target.value)} />
        <Typography.Text color="secondary">평가를 거쳐 정책대로 승인되면 운영에 반영됩니다.</Typography.Text>
        {error && <Alert componentId="aops.action.deploy.error" type="error" closable={false} message="요청하지 못했습니다" description={error} />}
      </div>
    </Modal>
  );
}

function Promote({ agent, onDone }: Props) {
  const [who, setWho] = useState('');
  const [revoke, setRevoke] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const { addSnack } = useSnackBar();
  const principals = who.split(',').map((x) => x.trim()).filter(Boolean);
  const send = async () => {
    setBusy(true);
    try {
      await post(`/agents/${enc(agent.agent_id)}/promote`, { principals, revoke });
      addSnack({ componentId: 'aops.action.promote.done', content: revoke ? '권한을 거뒀습니다' : '권한을 줬습니다' });
      onDone();
      close(agent.agent_id);
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  };
  return (
    <Modal componentId="aops.action.promote" title="권한" visible okText={revoke ? '거두기' : '주기'} cancelText="취소" confirmLoading={busy} okButtonProps={{ disabled: !principals.length }} onOk={send} onCancel={() => close(agent.agent_id)}>
      <div css={{ display: 'flex', flexDirection: 'column', gap: 'var(--db-space-3)' }}>
        <Input componentId="aops.action.promote.who" placeholder="group:<계정 그룹> 또는 user:<이메일>, 쉼표로" value={who} onChange={(e) => setWho(e.target.value)} />
        <Switch componentId="aops.action.promote.revoke" checked={revoke} onChange={setRevoke} label="권한 거두기" />
        {error && <Alert componentId="aops.action.promote.error" type="error" closable={false} message="바꾸지 못했습니다" description={error} />}
      </div>
    </Modal>
  );
}

function Archive({ agent, onDone }: Props) {
  const archived = agent.lifecycle === 'archived';
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const { addSnack } = useSnackBar();
  const send = async () => {
    setBusy(true);
    try {
      if (archived) {
        await post(`/agents/${enc(agent.agent_id)}/unarchive`);
        addSnack({ componentId: 'aops.action.archive.done', content: '보관을 풀었습니다' });
        onDone();
        close(agent.agent_id);
        return;
      }
      const r = await post<{ status: string; gate?: { gate_id: string } | null }>(`/agents/${enc(agent.agent_id)}/archive-requests`, { reason: reason || null });
      if (r.gate) go(`#/gates/${enc(r.gate.gate_id)}`);
      else {
        addSnack({ componentId: 'aops.action.archive.done', content: '보관했습니다' });
        onDone();
        close(agent.agent_id);
      }
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  };
  return (
    <Modal componentId="aops.action.archive" title={archived ? '보관 풀기' : '보관'} visible okText={archived ? '보관 풀기' : '보관'} cancelText="취소" confirmLoading={busy} onOk={send} onCancel={() => close(agent.agent_id)}>
      <div css={{ display: 'flex', flexDirection: 'column', gap: 'var(--db-space-3)' }}>
        <Typography.Paragraph>
          {archived
            ? '같은 에이전트로 이어 씁니다. 운영은 다시 배포를 요청할 때까지 내려간 채입니다.'
            : agent.production_version
              ? '운영 중이라 정책대로 승인을 받은 뒤 운영을 내립니다. 아무것도 지우지 않습니다.'
              : '운영 버전이 없어 바로 보관합니다. 아무것도 지우지 않습니다.'}
        </Typography.Paragraph>
        {!archived && <Input componentId="aops.action.archive.reason" placeholder="사유 (선택)" value={reason} onChange={(e) => setReason(e.target.value)} />}
        {error && <Alert componentId="aops.action.archive.error" type="error" closable={false} message="하지 못했습니다" description={error} />}
      </div>
    </Modal>
  );
}

function DevDeploy({ agent, onDone }: Props) {
  const [result, setResult] = useState<{ status: string; app_name: string; app_url?: string | null; steps?: string[]; note?: string | null } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const send = async () => {
    setBusy(true);
    try {
      setResult(await post(`/agents/${enc(agent.agent_id)}/dev-deployments`, { workspace_path: null }));
      onDone();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal
      componentId="aops.action.dev"
      title="개발 배포"
      visible
      okText={result ? '닫기' : '배포'}
      cancelText="취소"
      confirmLoading={busy}
      onOk={result ? () => close(agent.agent_id) : send}
      onCancel={() => close(agent.agent_id)}
    >
      <div css={{ display: 'flex', flexDirection: 'column', gap: 'var(--db-space-3)' }}>
        {!result && <Typography.Paragraph>내 권한으로 개발 앱을 띄웁니다. 승인이 필요 없고 운영과 상관없습니다.</Typography.Paragraph>}
        {result?.status === 'running' && <Alert componentId="aops.action.dev.running" type="info" closable={false} message={`${result.app_name}을 켜고 올리는 중입니다`} description="몇 분 걸립니다. 배포 탭에서 결과를 봅니다." />}
        {result?.status === 'manual' && (
          <Alert componentId="aops.action.dev.manual" type="info" closable={false} message="그 워크스페이스에서 직접 만듭니다" description={[result.note, ...(result.steps || [])].filter(Boolean).join('\n')} />
        )}
        {error && <Alert componentId="aops.action.dev.error" type="error" closable={false} message="배포하지 못했습니다" description={error} />}
      </div>
    </Modal>
  );
}

function RunReport({ agent, target }: Props) {
  const [run, setRun] = useState<Run | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (target) get<Run>(`/evaluations/${enc(target)}`).then(setRun).catch((e: Error) => setError(e.message));
  }, [target]);
  return (
    <Modal componentId="aops.action.run" title={run ? `평가 ${run.version || ''}` : '평가'} visible onCancel={() => close(agent.agent_id)} footer={null} size="wide">
      {error && <Alert componentId="aops.action.run.error" type="error" closable={false} message="불러오지 못했습니다" description={error} />}
      {!run && !error && <TableSkeleton lines={6} />}
      {run && (
        <div css={{ display: 'flex', flexDirection: 'column', gap: 'var(--db-space-3)' }}>
          <div css={{ display: 'flex', gap: 'var(--db-space-2)', alignItems: 'center' }}>
            <StatusTag id="aops.action.run.status" map={RUN_STATUS} value={run.status} />
            <Typography.Text color="secondary">{when(run.started_at)}</Typography.Text>
          </div>
          <EvaluationReport run={run} />
        </div>
      )}
    </Modal>
  );
}

interface VersionDoc {
  version: string;
  status: string;
  registered_by?: string | null;
  registered_at?: string | null;
  created_at?: string | null;
  note?: string | null;
  artifact_path?: string | null;
  source_sha256?: string | null;
  skills: { skill_alias: string; uc_name?: string | null }[];
  git?: { url?: string | null; status: string; error?: string | null } | null;
  spec?: Record<string, unknown> | null;
}

function VersionDetail({ agent, target }: Props) {
  const [v, setV] = useState<VersionDoc | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (target) get<VersionDoc>(`/agents/${enc(agent.agent_id)}/versions/${enc(target)}`).then(setV).catch((e: Error) => setError(e.message));
  }, [agent, target]);
  const zip = async () => {
    const resp = await fetch(`/api/v1/agents/${enc(agent.agent_id)}/versions/${enc(target || '')}/archive`, { credentials: 'same-origin' });
    if (!resp.ok) return setError(`받지 못했습니다 (HTTP ${resp.status})`);
    const url = URL.createObjectURL(await resp.blob());
    const a = document.createElement('a');
    a.href = url;
    a.download = `${agent.agent_id}-${target}.zip`;
    a.click();
  };
  return (
    <Modal componentId="aops.action.version" title={`${agent.agent_id} ${target || ''}`} visible onCancel={() => close(agent.agent_id)} footer={null} size="wide">
      {error && <Alert componentId="aops.action.version.error" type="error" closable={false} message="불러오지 못했습니다" description={error} />}
      {!v && !error && <TableSkeleton lines={6} />}
      {v && (
        <div css={{ display: 'flex', flexDirection: 'column', gap: 'var(--db-space-4)' }}>
          <KeyValueList layout="horizontal" aria-label="버전">
            <KeyValueListItem label="상태">
              <StatusTag id="aops.action.version.status" map={VERSION_STATUS} value={v.status} />
            </KeyValueListItem>
            <KeyValueListItem label="등록">{`${v.registered_by || ''} · ${when(v.registered_at || v.created_at)}`}</KeyValueListItem>
            {v.note && <KeyValueListItem label="사유">{v.note}</KeyValueListItem>}
            <KeyValueListItem label="Git">
              {v.git?.url ? (
                <Typography.Link componentId="aops.action.version.git" href={v.git.url} openInNewTab>
                  {v.git.url}
                </Typography.Link>
              ) : v.git ? (
                `${v.git.status}${v.git.error ? `: ${v.git.error}` : ''}`
              ) : (
                '–'
              )}
            </KeyValueListItem>
            {v.skills.length > 0 && <KeyValueListItem label="스킬">{v.skills.map((s) => (s.uc_name ? `${s.skill_alias} → ${s.uc_name}` : s.skill_alias)).join(', ')}</KeyValueListItem>}
          </KeyValueList>
          {v.spec && (
            <SimpleTable
              id="aops.action.version.spec"
              heads={['SPEC.md', '값']}
              widths={[200]}
              multiline
              empty=""
              rows={Object.entries(v.spec).map(([k, val]) => [k, typeof val === 'object' ? JSON.stringify(val) : String(val)])}
            />
          )}
          <div>
            <Button componentId="aops.action.version.zip" onClick={zip}>
              버전 zip 받기
            </Button>
          </div>
        </div>
      )}
    </Modal>
  );
}

function PolicyChange({ agent, onDone }: Props) {
  const [options, setOptions] = useState<string[] | null>(null);
  const [policy, setPolicy] = useState(agent.policy || 'default');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const { addSnack } = useSnackBar();
  useEffect(() => {
    if (!agent.project_id) return setOptions([]);
    get<{ policy?: string | null; allowed_policies?: string[] }>(`/projects/${enc(agent.project_id)}`)
      .then((p) => setOptions(p.allowed_policies?.length ? p.allowed_policies : [p.policy || 'default']))
      .catch((e: Error) => setError(e.message));
  }, [agent]);
  const label = (n: string) => (n === 'default' ? '조직 기본' : n);
  const send = async () => {
    setBusy(true);
    try {
      await api('PUT', `/agents/${enc(agent.agent_id)}/policy`, { policy });
      addSnack({ componentId: 'aops.action.policy.done', content: `정책을 ${label(policy)}(으)로 바꿨습니다` });
      onDone();
      close(agent.agent_id);
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  };
  return (
    <Modal
      componentId="aops.action.policy"
      title="정책 바꾸기"
      visible
      okText="바꾸기"
      cancelText="취소"
      confirmLoading={busy}
      okButtonProps={{ disabled: !options || policy === (agent.policy || 'default') }}
      onOk={send}
      onCancel={() => close(agent.agent_id)}
    >
      <div css={{ display: 'flex', flexDirection: 'column', gap: 'var(--db-space-3)' }}>
        <SimpleSelect componentId="aops.action.policy.name" id="aops-action-policy" label="정책" value={policy} onChange={(e) => setPolicy(e.target.value)} disabled={!options}>
          {(options || []).map((n, i) => (
            <SimpleSelectOption key={n} value={n}>
              {label(n)}
              {i === 0 ? ' (프로젝트 기본)' : ''}
            </SimpleSelectOption>
          ))}
        </SimpleSelect>
        <Typography.Text color="secondary">프로젝트가 허용한 정책 중에서 고릅니다. 진행 중인 배포 요청은 시작할 때의 정책을 그대로 씁니다.</Typography.Text>
        {error && <Alert componentId="aops.action.policy.error" type="error" closable={false} message="바꾸지 못했습니다" description={error} />}
      </div>
    </Modal>
  );
}

export function AgentAction({ action, ...props }: Props & { action: string }): JSX.Element | null {
  const dialogs: Record<string, (p: Props) => JSX.Element> = {
    check: SelfCheck, evaluate: Evaluate, deploy: Deploy, promote: Promote, archive: Archive, dev: DevDeploy, runs: RunReport, versions: VersionDetail, policy: PolicyChange,
  };
  const Dialog = dialogs[action];
  return Dialog ? <Dialog {...props} /> : null;
}
