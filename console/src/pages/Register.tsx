import {
  Accordion,
  Alert,
  Breadcrumb,
  Button,
  Checkbox,
  FolderIcon,
  FormUI,
  Header,
  Input,
  KeyValueList,
  KeyValueListItem,
  Modal,
  SegmentedControlButton,
  SegmentedControlGroup,
  Typography,
  UploadIcon,
  useSnackBar,
} from '@databricks/design-system';
import { type ReactNode, useRef, useState } from 'react';

import { api, ApiError } from '../api';
import { go } from '../router';
import { enc, Page, SimpleTable, StatusTag } from '../ui';
import { VERSION_STATUS } from '../format';
import { CheckResult, type CheckDoc } from './AgentActions';

// 에이전트 등록 (aops register): a workspace folder, a PC folder or a zip becomes a version.
// The dev Genie of a no-code agent (?genie=1) is registered as it is now.

const EXCLUDE_DIRS = new Set(['runs', '.aops', '.claude', '.agents', '.codex', '.git', '__pycache__', '.venv', 'node_modules']);
const EXCLUDE_FILES = new Set(['CLAUDE.md', 'AGENTS.md', '.DS_Store']);
const ID = /^[a-z0-9][a-z0-9-]{0,62}$/;

/** Preview only; the server applies the same rule (aops.package.included). */
function included(rel: string): boolean {
  const parts = rel.split('/');
  if (parts.some((p) => EXCLUDE_DIRS.has(p))) return false;
  return !((parts.length === 1 && EXCLUDE_FILES.has(parts[0])) || parts[parts.length - 1] === '.DS_Store');
}

type Source = 'workspace' | 'folder' | 'zip';

interface Picked {
  kind: Source | 'genie';
  name: string;
  files?: { rel: string; file: File }[];
  skipped?: number;
  zip?: File;
  path?: string;
}

interface Plan {
  agent_id: string;
  latest_version?: string | null;
  version: string;
  unchanged?: string | null;
  changed_files?: { added: string[]; removed: string[]; modified: string[] } | null;
  owner_change?: { owner?: { before: unknown; after: unknown } | null; approvers?: { before: unknown; after: unknown } | null } | null;
  may_confirm_owner: boolean;
  /** true: a new agent with this ID; false: a new version of the agent that has it */
  new_agent?: boolean;
  agent_name?: string | null;
  owner?: string | null;
}

interface Registered {
  version: string;
  status: string;
  note?: string | null;
  artifact_path: string;
  owner_change?: { status?: string | null } | null;
}

function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <div css={{ display: 'flex', flexDirection: 'column', gap: 'var(--db-space-1)' }}>
      <FormUI.Label>{label}</FormUI.Label>
      {hint && <FormUI.Hint>{hint}</FormUI.Hint>}
      {children}
    </div>
  );
}

const list = (v: unknown) => (Array.isArray(v) ? v.join(', ') || '없음' : (v as string) || '없음');

export function RegisterPage({ agent, genie, path }: { agent?: string | null; genie: boolean; path?: string | null }): JSX.Element {
  const { addSnack } = useSnackBar();
  const [source, setSource] = useState<Source>(path ? 'workspace' : 'folder');
  const [wsPath, setWsPath] = useState(path || '');
  const [picked, setPicked] = useState<Picked | null>(genie && agent ? { kind: 'genie', name: agent } : null);
  const [bump, setBump] = useState(genie ? '' : 'minor');
  const [version, setVersion] = useState('');
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [check, setCheck] = useState<CheckDoc | null>(null);
  const [plan, setPlan] = useState<Plan | null>(null);
  const [confirmOwner, setConfirmOwner] = useState(false);
  const [done, setDone] = useState<Registered | null>(null);
  const folderInput = useRef<HTMLInputElement>(null);
  const zipInput = useRef<HTMLInputElement>(null);

  const workspacePicked = (): Picked | null => {
    const p = wsPath.trim().replace(/\/+$/, '');
    return p.startsWith('/Workspace/') ? { kind: 'workspace', name: agent || p.split('/').pop() || '', path: p } : null;
  };
  const current = genie ? picked : source === 'workspace' ? workspacePicked() : picked?.kind === source ? picked : null;

  const pickFolder = async (files: File[]) => {
    const entries = files.map((file) => ({ file, rel: file.webkitRelativePath.split('/').slice(1).join('/') }));
    const toml = entries.find((e) => e.rel === 'aops.toml');
    if (!toml) return setError('aops.toml이 없는 폴더입니다. aops init으로 만든 에이전트 폴더를 고르세요');
    const name = ((await toml.file.text()).match(/^\s*name\s*=\s*"([^"]+)"/m) || [])[1] || '';
    const kept = entries.filter((e) => included(e.rel));
    setError(null);
    setPicked({ kind: 'folder', name, files: kept, skipped: entries.length - kept.length });
  };
  const pickZip = (file: File) => {
    setError(null);
    setPicked({ kind: 'zip', name: agent || file.name.replace(/(-\d+\.\d+\.\d+)?\.zip$/, ''), zip: file });
  };

  const form = (p: Picked) => {
    const f = new FormData();
    if (p.kind === 'zip' && p.zip) f.append('archive', p.zip, p.zip.name);
    else if (p.kind === 'workspace' && p.path) f.append('workspace_path', p.path);
    else if (p.kind === 'folder') p.files?.forEach((x) => f.append('files', x.file, `${p.name}/${x.rel}`));
    if (version.trim()) f.append('version', version.trim());
    else if (bump) f.append('bump', bump);
    return f;
  };

  const run = async <T,>(work: () => Promise<T>): Promise<T | null> => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      return await work();
    } catch (e) {
      setError(e instanceof ApiError && e.code === 'stale_base' ? `그사이 다른 사람이 등록했습니다. 다시 확인하세요. ${e.message}` : (e as Error).message);
      return null;
    } finally {
      setBusy(false);
    }
  };

  const selfCheck = () => current && run(async () => setCheck(await api<CheckDoc>('POST', `/agents/${enc(current.name)}/validations`, form(current))));
  const preview = () =>
    current &&
    run(async () => {
      const r = await api<Plan>('POST', `/agents/${enc(current.name)}/registrations/plan`, form(current));
      if (r.unchanged) setNotice(`이미 등록된 ${r.unchanged}과 내용이 같습니다. 고친 뒤 등록하세요`);
      else {
        setConfirmOwner(false);
        setPlan(r);
      }
    });
  const commit = () =>
    current &&
    plan &&
    run(async () => {
      const f = form(current);
      if (note.trim()) f.append('note', note.trim());
      f.append('base_version', plan.latest_version || '');
      if (confirmOwner) f.append('confirm_owner', 'true');
      setPlan(null);
      const row = await api<Registered>('POST', `/agents/${enc(current.name)}/registrations`, f);
      setDone(row);
      addSnack({ componentId: 'aops.register.done', content: `등록했습니다: ${current.name} ${row.version}` });
    });

  const title = agent ? `${agent} 새 버전 등록` : '에이전트 등록';
  const header = (
    <Header
      breadcrumbs={
        agent ? (
          <Breadcrumb includeTrailingCaret>
            <Breadcrumb.Item>
              <a href="#/agents">에이전트</a>
            </Breadcrumb.Item>
            <Breadcrumb.Item>
              <a href={`#/agents/${enc(agent)}`}>{agent}</a>
            </Breadcrumb.Item>
          </Breadcrumb>
        ) : undefined
      }
      title={title}
    />
  );

  if (done && current) {
    const id = current.name;
    return (
      <Page>
        <div css={{ display: 'flex', flexDirection: 'column', gap: 'var(--db-space-4)', maxWidth: 720 }}>
          {header}
          <Alert componentId="aops.register.made" type="success" closable={false} message={`${id} ${done.version}을 등록했습니다`} description="평가와 승인은 배포 요청 때 합니다." />
          {done.owner_change?.status === 'pending' && (
            <Alert componentId="aops.register.owner" type="warning" closable={false} message="담당자·지정 승인자 변경은 지금 담당자의 확인을 기다립니다" />
          )}
          <KeyValueList layout="horizontal" aria-label="등록한 버전">
            <KeyValueListItem label="상태">
              <StatusTag id="aops.register.status" map={VERSION_STATUS} value={done.status} />
            </KeyValueListItem>
            {done.note && <KeyValueListItem label="사유">{done.note}</KeyValueListItem>}
            <KeyValueListItem label="버전 zip">
              <Typography.Text code>{done.artifact_path}</Typography.Text>
            </KeyValueListItem>
          </KeyValueList>
          <div css={{ display: 'flex', gap: 'var(--db-space-2)' }}>
            <Button componentId="aops.register.deploy" type="primary" onClick={() => go(`#/agents/${enc(id)}/deploy`)}>
              배포 요청
            </Button>
            <Button componentId="aops.register.evaluate" onClick={() => go(`#/agents/${enc(id)}/evaluate`)}>
              평가
            </Button>
            <Button componentId="aops.register.agent" onClick={() => go(`#/agents/${enc(id)}`)}>
              에이전트 보기
            </Button>
          </div>
        </div>
      </Page>
    );
  }

  const changed = plan?.changed_files;
  const changes = changed
    ? [
        ...changed.added.map((f) => ['더함', f]),
        ...changed.removed.map((f) => ['뺌', f]),
        ...changed.modified.map((f) => ['고침', f]),
      ]
    : [];
  const ownerBlocks = !!plan?.owner_change && plan.may_confirm_owner && !confirmOwner;

  return (
    <Page>
      <div css={{ maxWidth: 720, display: 'flex', flexDirection: 'column', gap: 'var(--db-space-6)' }}>
        {header}
        {genie ? (
          <Typography.Paragraph withoutMargins>개발용 Genie의 지금 정의와 SPEC.md를 버전으로 저장합니다.</Typography.Paragraph>
        ) : (
          <>
            <Field label="보낼 것">
              <SegmentedControlGroup componentId="aops.register.source" name="source" value={source} onChange={(e) => setSource(e.target.value)}>
                <SegmentedControlButton value="workspace">워크스페이스 폴더</SegmentedControlButton>
                <SegmentedControlButton value="folder">PC 폴더</SegmentedControlButton>
                <SegmentedControlButton value="zip">zip</SegmentedControlButton>
              </SegmentedControlGroup>
            </Field>
            {source === 'workspace' && (
              <Field label="폴더 경로" hint="aops.toml이 있는 폴더">
                <Input componentId="aops.register.path" placeholder="/Workspace/…/<에이전트>" value={wsPath} onChange={(e) => setWsPath(e.target.value)} />
              </Field>
            )}
            {source !== 'workspace' && (
              <div>
                <input ref={folderInput} type="file" multiple hidden {...{ webkitdirectory: '' }} onChange={(e) => e.target.files && pickFolder([...e.target.files])} />
                <input ref={zipInput} type="file" accept=".zip" hidden onChange={(e) => e.target.files?.[0] && pickZip(e.target.files[0])} />
                {source === 'folder' ? (
                  <Button componentId="aops.register.folder" icon={<FolderIcon />} onClick={() => folderInput.current?.click()}>
                    폴더 고르기
                  </Button>
                ) : (
                  <Button componentId="aops.register.zip" icon={<UploadIcon />} onClick={() => zipInput.current?.click()}>
                    zip 고르기
                  </Button>
                )}
              </div>
            )}
            {current && current.kind === source && source !== 'workspace' && (
              <KeyValueList layout="horizontal" aria-label="고른 것">
                <KeyValueListItem label="에이전트">{current.name || '(aops.toml에 이름 없음)'}</KeyValueListItem>
                <KeyValueListItem label="보낼 것">
                  {current.kind === 'zip' ? current.zip?.name : `파일 ${current.files?.length}개${current.skipped ? ` (${current.skipped}개 제외)` : ''}`}
                </KeyValueListItem>
              </KeyValueList>
            )}
            {current?.kind === 'folder' && source === 'folder' && (
              <Accordion componentId="aops.register.files">
                <Accordion.Panel header={`파일 ${current.files?.length}개`} key="files">
                  {current.files?.map((f) => (
                    <div key={f.rel}>
                      <Typography.Text code>{f.rel}</Typography.Text>
                    </div>
                  ))}
                </Accordion.Panel>
              </Accordion>
            )}
            {agent && current && current.kind === source && current.name && current.name !== agent && (
              <Alert componentId="aops.register.mismatch" type="warning" closable={false} message={`이 폴더는 ${current.name}입니다 (${agent}의 새 버전이 아닙니다)`} />
            )}
          </>
        )}

        <div css={{ display: 'flex', gap: 'var(--db-space-6)', flexWrap: 'wrap' }}>
          <Field label="버전 올리는 폭" hint={genie ? '고르지 않으면 데이터 소스가 바뀐 경우 major, 아니면 minor' : '처음 등록은 1.0.0'}>
            <SegmentedControlGroup componentId="aops.register.bump" name="bump" value={bump} onChange={(e) => setBump(e.target.value)}>
              <SegmentedControlButton value="fix">fix</SegmentedControlButton>
              <SegmentedControlButton value="minor">minor</SegmentedControlButton>
              <SegmentedControlButton value="major">major</SegmentedControlButton>
            </SegmentedControlGroup>
          </Field>
          <Field label="또는 버전 직접">
            <Input componentId="aops.register.version" placeholder="예: 1.2.0" value={version} onChange={(e) => setVersion(e.target.value)} css={{ width: 160 }} />
          </Field>
        </div>
        <Field label="사유" hint="버전 기록과 Git 커밋 메시지에 남습니다">
          <Input componentId="aops.register.note" placeholder="무엇을 바꿨는지 (선택)" value={note} onChange={(e) => setNote(e.target.value)} maxLength={500} />
        </Field>

        {notice && <Alert componentId="aops.register.unchanged" type="warning" closable={false} message="바뀐 것이 없습니다" description={notice} />}
        {error && <Alert componentId="aops.register.error" type="error" closable={false} message="등록하지 못했습니다" description={error} />}
        <div css={{ display: 'flex', gap: 'var(--db-space-2)' }}>
          <Button componentId="aops.register.next" type="primary" loading={busy} disabled={!current || !ID.test(current.name)} onClick={preview}>
            등록
          </Button>
          {!genie && (
            <Button componentId="aops.register.check" disabled={!current || !ID.test(current.name) || busy} onClick={selfCheck}>
              셀프 체크
            </Button>
          )}
        </div>
        {check && <CheckResult result={check} />}
      </div>

      <Modal
        componentId="aops.register.plan"
        title={plan ? `${plan.agent_id} ${plan.version} 등록` : '등록'}
        visible={!!plan}
        okText="등록"
        cancelText="취소"
        okButtonProps={{ disabled: ownerBlocks, loading: busy }}
        onOk={commit}
        onCancel={() => setPlan(null)}
        size="wide"
      >
        {plan && (
          <div css={{ display: 'flex', flexDirection: 'column', gap: 'var(--db-space-3)' }}>
            {plan.new_agent ? (
              <Alert componentId="aops.register.new-agent" type="info" closable={false} message="새 에이전트로 등록합니다" description={`에이전트 ID ${plan.agent_id}`} />
            ) : (
              <Alert
                componentId="aops.register.existing-agent"
                type="warning"
                closable={false}
                message="기존 에이전트의 새 버전으로 등록합니다"
                description={`${plan.agent_name || plan.agent_id} · 담당자 ${plan.owner || '-'} · 지금 최신 ${plan.latest_version || '없음'}. 상관없는 에이전트라면 취소하고 aops.toml의 name과 SPEC.md의 agent_id를 새 이름으로 바꾸세요`}
              />
            )}
            <KeyValueList layout="horizontal" aria-label="등록 미리 보기">
              <KeyValueListItem label="지금 최신">{plan.latest_version || '없음 (첫 버전)'}</KeyValueListItem>
              <KeyValueListItem label="받을 번호">{plan.version}</KeyValueListItem>
            </KeyValueList>
            {changed && (
              <SimpleTable id="aops.register.changes" heads={['', '바뀐 파일']} widths={[64]} empty="바뀐 파일이 없습니다 (SPEC 값만 다름)" rows={changes.map(([k, f]) => [k, <Typography.Text code>{f}</Typography.Text>])} />
            )}
            {plan.owner_change && (
              <Alert
                componentId="aops.register.owner-change"
                type="warning"
                closable={false}
                message="SPEC.md의 담당자·지정 승인자가 바뀌었습니다"
                description={[
                  plan.owner_change.owner && `담당자 ${list(plan.owner_change.owner.before)} → ${list(plan.owner_change.owner.after)}`,
                  plan.owner_change.approvers && `지정 승인자 ${list(plan.owner_change.approvers.before)} → ${list(plan.owner_change.approvers.after)}`,
                  !plan.may_confirm_owner && '지금 담당자가 확인할 때까지 이전 값을 씁니다.',
                ]
                  .filter(Boolean)
                  .join(' · ')}
              />
            )}
            {plan.owner_change && plan.may_confirm_owner && (
              <Checkbox componentId="aops.register.confirm-owner" isChecked={confirmOwner} onChange={setConfirmOwner}>
                이 변경을 반영합니다
              </Checkbox>
            )}
          </div>
        )}
      </Modal>
    </Page>
  );
}
