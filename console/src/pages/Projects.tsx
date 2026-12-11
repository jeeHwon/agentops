import {
  Alert,
  Breadcrumb,
  Button,
  FormUI,
  Header,
  Input,
  KeyValueList,
  KeyValueListItem,
  Modal,
  PlusIcon,
  SimpleSelect,
  SimpleSelectOption,
  TableSkeleton,
  Tag,
  Typography,
  useSnackBar,
} from '@databricks/design-system';
import { DetailsPageContent } from '@databricks/design-system/layouts';
import { type ReactNode, useEffect, useState } from 'react';

import { api, ApiError, get, post, type Me } from '../api';
import { useLoad } from '../load';
import { go } from '../router';
import { enc, Framed, Loaded, Page, SimpleTable } from '../ui';

interface ProjectRow {
  project_id: string;
  display_name?: string | null;
  folder_path: string;
  schema_full_name?: string | null;
  known: boolean;
  policy?: string | null;
  status: string;
  warning?: string | null;
  workspace?: string | null;
  origin?: string | null;
}

interface Participant {
  principal: string;
  level: 'CAN_MANAGE' | 'CAN_EDIT' | string;
  members?: string[];
}

const PID = /^[a-z][a-z0-9_-]{1,61}[a-z0-9]$/;
const split = (v: string) => v.split(',').map((x) => x.trim()).filter(Boolean);

function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <div css={{ display: 'flex', flexDirection: 'column', gap: 'var(--db-space-1)' }}>
      <FormUI.Label>{label}</FormUI.Label>
      {hint && <FormUI.Hint>{hint}</FormUI.Hint>}
      {children}
    </div>
  );
}

function NewProject({ onClose }: { onClose: () => void }) {
  const { addSnack } = useSnackBar();
  const [id, setId] = useState('');
  const [name, setName] = useState('');
  const [people, setPeople] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const make = async () => {
    setBusy(true);
    setError(null);
    try {
      const row = await post<ProjectRow>('/projects', { project_id: id, display_name: name.trim() || null, participants: split(people) });
      addSnack({ componentId: 'aops.projects.made', content: `만들었습니다: ${row.project_id}` });
      go(`#/projects/${enc(row.project_id)}`);
    } catch (e) {
      const suggestion = e instanceof ApiError ? (e.data?.suggestion as string | undefined) : undefined;
      if (suggestion) setId(suggestion);
      setError((e as Error).message);
      setBusy(false);
    }
  };
  return (
    <Modal componentId="aops.projects.new" title="새 프로젝트" visible okText="만들기" cancelText="취소" okButtonProps={{ disabled: !PID.test(id), loading: busy }} onOk={make} onCancel={onClose}>
      <div css={{ display: 'flex', flexDirection: 'column', gap: 'var(--db-space-4)' }}>
        <Field label="프로젝트 ID" hint="영문 소문자·숫자·-·_, 3~63자. 바뀌지 않습니다">
          <Input componentId="aops.projects.new.id" placeholder="proj-<조직>-<팀>-<식별자>" value={id} onChange={(e) => setId(e.target.value.trim())} />
        </Field>
        <Field label="표시 이름">
          <Input componentId="aops.projects.new.name" placeholder="선택" value={name} onChange={(e) => setName(e.target.value)} />
        </Field>
        <Field label="참여자" hint="편집 권한을 받습니다. 나는 관리 권한">
          <Input componentId="aops.projects.new.people" placeholder="이메일이나 group:<그룹>, 쉼표로" value={people} onChange={(e) => setPeople(e.target.value)} />
        </Field>
        {error && <Alert componentId="aops.projects.new.error" type="error" closable={false} message="만들지 못했습니다" description={error} />}
      </div>
    </Modal>
  );
}

export function ProjectsPage(): JSX.Element {
  const load = useLoad(() => get<ProjectRow[]>('/projects'), []);
  const [creating, setCreating] = useState(false);
  return (
    <Page>
      <Header
        title="프로젝트"
        buttons={
          <Button componentId="aops.projects.create" type="primary" icon={<PlusIcon />} onClick={() => setCreating(true)}>
            새 프로젝트
          </Button>
        }
      />
      <div css={{ marginTop: 'var(--db-space-4)' }}>
        <Loaded load={load}>
          {(rows) => (
            <SimpleTable
              id="aops.projects"
              heads={['프로젝트', '스키마', '정책', '상태']}
              empty="프로젝트가 없습니다. 새 프로젝트를 만드세요."
              rows={rows.map((r) => [
                <div css={{ display: 'flex', flexDirection: 'column' }}>
                  <Typography.Link componentId="aops.projects.open" href={`#/projects/${enc(r.project_id)}`}>
                    {r.display_name && r.display_name !== r.project_id ? r.display_name : r.project_id}
                  </Typography.Link>
                  {r.display_name && r.display_name !== r.project_id && <Typography.Text color="secondary">{r.project_id}</Typography.Text>}
                  {r.warning && <Typography.Text color="warning">{r.warning}</Typography.Text>}
                </div>,
                r.schema_full_name ? r.schema_full_name : <Typography.Text color="secondary">처음 쓸 때 만듦</Typography.Text>,
                r.policy || <Typography.Text color="secondary">조직 기본</Typography.Text>,
                r.status === 'archived' ? (
                  <Tag componentId="aops.projects.status" color="charcoal">
                    보관됨
                  </Tag>
                ) : (
                  <Tag componentId="aops.projects.status" color="lime">
                    사용 중
                  </Tag>
                ),
              ])}
            />
          )}
        </Loaded>
      </div>
      {creating && <NewProject onClose={() => setCreating(false)} />}
    </Page>
  );
}

export function ProjectDetailPage({ id, me }: { id: string; me: Me | null }): JSX.Element {
  const { addSnack } = useSnackBar();
  const row = useLoad(() => get<ProjectRow>(`/projects/${enc(id)}`), [id]);
  const people = useLoad(() => get<Participant[]>(`/projects/${enc(id)}/participants`).catch(() => []), [id]);
  const isAdmin = !!me?.roles.includes('admin');
  const [names, setNames] = useState<string[]>([]);
  const [policy, setPolicy] = useState<string | null>(null);
  const [add, setAdd] = useState('');
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (isAdmin) get<{ name: string }[]>('/admin/policies/names').then((r) => setNames(r.map((n) => n.name))).catch(() => setNames([]));
  }, [isAdmin]);

  const act = async (work: () => Promise<unknown>, done: string, reload: () => void) => {
    setBusy(true);
    try {
      await work();
      addSnack({ componentId: 'aops.project.done', content: done });
      reload();
    } catch (e) {
      addSnack({ componentId: 'aops.project.failed', content: (e as Error).message });
    } finally {
      setBusy(false);
    }
  };

  const p = row.data;
  const archived = p?.status === 'archived';
  const header = (
    <Header
      breadcrumbs={
        <Breadcrumb includeTrailingCaret>
          <Breadcrumb.Item>
            <a href="#/projects">프로젝트</a>
          </Breadcrumb.Item>
        </Breadcrumb>
      }
      title={p ? p.display_name || p.project_id : id}
      titleAddOns={
        archived && (
          <Tag componentId="aops.project.status" color="charcoal">
            보관됨
          </Tag>
        )
      }
      buttons={[
        p && (
          <Button key="archive" componentId="aops.project.archive" disabled={busy} onClick={() => act(() => post(`/projects/${enc(id)}/${archived ? 'unarchive' : 'archive'}`, {}), archived ? '보관을 풀었습니다' : '보관했습니다', row.reload)}>
            {archived ? '보관 풀기' : '보관'}
          </Button>
        ),
        p && !archived && (
          <Button key="new" componentId="aops.project.new-agent" type="primary" icon={<PlusIcon />} onClick={() => go(`#/new?project=${enc(id)}`)}>
            새 에이전트
          </Button>
        ),
      ].filter(Boolean)}
    />
  );

  if (row.error) {
    return (
      <Page>
        <Alert componentId="aops.project.error" type="error" closable={false} message="프로젝트를 불러오지 못했습니다" description={row.error} />
      </Page>
    );
  }

  const sections = (
    <div css={{ display: 'flex', flexDirection: 'column', gap: 'var(--db-space-4)' }}>
      {archived && <Alert componentId="aops.project.archived" type="info" closable={false} message="보관한 프로젝트입니다" description="새 에이전트와 새 배포 요청을 막습니다. 운영 중인 에이전트는 계속 돕니다." />}
      <Typography.Title level={3} withoutMargins>
        참여자
      </Typography.Title>
      {people.loading ? (
        <TableSkeleton lines={3} />
      ) : (
        <SimpleTable
          id="aops.project.people"
          heads={['참여자', '권한', '']}
          widths={[undefined, 96, 80]}
          empty="편집 권한자가 없습니다."
          rows={(people.data || []).map((x) => [
            <div css={{ display: 'flex', flexDirection: 'column' }}>
              <Typography.Text>{x.principal}</Typography.Text>
              {!!x.members?.length && <Typography.Text color="secondary">{x.members.join(', ')}</Typography.Text>}
            </div>,
            x.level === 'CAN_MANAGE' ? '관리' : '편집',
            x.level === 'CAN_EDIT' ? (
              <Button componentId="aops.project.remove" size="small" type="link" disabled={busy} onClick={() => act(() => post(`/projects/${enc(id)}/participants`, { remove: [x.principal] }), '참여자를 뺐습니다', people.reload)}>
                빼기
              </Button>
            ) : (
              ''
            ),
          ])}
        />
      )}
      <div css={{ display: 'flex', gap: 'var(--db-space-2)', maxWidth: 560 }}>
        <Input componentId="aops.project.add" placeholder="이메일이나 group:<그룹>, 쉼표로" value={add} onChange={(e) => setAdd(e.target.value)} />
        <Button
          componentId="aops.project.add-btn"
          disabled={!split(add).length || busy}
          onClick={() =>
            act(() => post(`/projects/${enc(id)}/participants`, { add: split(add) }).then(() => setAdd('')), '참여자를 더했습니다', people.reload)
          }
        >
          더하기
        </Button>
      </div>
    </div>
  );

  const current = policy ?? (p?.policy || 'default');
  const metadata = !p ? (
    <TableSkeleton lines={5} />
  ) : (
    <KeyValueList layout="vertical" aria-label="프로젝트 정보">
      <KeyValueListItem label="ID">{p.project_id}</KeyValueListItem>
      <KeyValueListItem label="폴더">
        <span css={{ wordBreak: 'break-all' }}>{p.folder_path}</span>
      </KeyValueListItem>
      <KeyValueListItem label="스키마">{p.schema_full_name || '처음 쓸 때 만듦'}</KeyValueListItem>
      <KeyValueListItem label="워크스페이스">{p.workspace || '서버의 워크스페이스'}</KeyValueListItem>
      <KeyValueListItem label="정책">
        {isAdmin && names.length ? (
          <div css={{ display: 'flex', gap: 'var(--db-space-2)', alignItems: 'center' }}>
            <SimpleSelect componentId="aops.project.policy" id="aops-project-policy" value={current} onChange={(e) => setPolicy(e.target.value)} width={150}>
              {names.map((n) => (
                <SimpleSelectOption key={n} value={n}>
                  {n === 'default' ? '조직 기본' : n}
                </SimpleSelectOption>
              ))}
            </SimpleSelect>
            <Button
              componentId="aops.project.policy-set"
              size="small"
              disabled={busy || current === (p.policy || 'default')}
              onClick={() => act(() => api('PUT', `/projects/${enc(id)}/policy`, { policy: current === 'default' ? null : current }), '정책을 지정했습니다', row.reload)}
            >
              지정
            </Button>
          </div>
        ) : (
          p.policy || '조직 기본'
        )}
      </KeyValueListItem>
    </KeyValueList>
  );

  return <Framed><DetailsPageContent pageHeader={header} sections={sections} metadata={metadata} /></Framed>;
}
