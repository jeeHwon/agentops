import {
  Alert,
  Button,
  Checkbox,
  DownloadIcon,
  FormUI,
  Header,
  Input,
  Radio,
  RadioTile,
  SegmentedControlButton,
  SegmentedControlGroup,
  SimpleSelect,
  SimpleSelectOption,
  Tag,
  Typography,
  useSnackBar,
} from '@databricks/design-system';
import { type ReactNode, useEffect, useState } from 'react';

import { ApiError, get, loadSettings, post, prodWorkspaces, type Me, type Settings } from '../api';
import { go } from '../router';
import { enc, Page } from '../ui';

interface Project {
  project_id: string;
  display_name?: string | null;
  status: string;
  policy?: string | null;
  allowed_policies?: string[];
}

interface Principal {
  principal: string;
  kind: string;
  name?: string | null;
}

const ID = /^[a-z0-9][a-z0-9-]{0,62}$/;

function Field({ label, hint, required, children }: { label: string; hint?: ReactNode; required?: boolean; children: ReactNode }) {
  return (
    <div css={{ display: 'flex', flexDirection: 'column', gap: 'var(--db-space-1)' }}>
      <FormUI.Label required={required}>{label}</FormUI.Label>
      {hint && <FormUI.Hint>{hint}</FormUI.Hint>}
      {children}
    </div>
  );
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section css={{ display: 'flex', flexDirection: 'column', gap: 'var(--db-space-4)' }}>
      <Typography.Title level={3} withoutMargins>
        {title}
      </Typography.Title>
      {children}
    </section>
  );
}

function ApproverPicker({ value, onChange }: { value: string[]; onChange: (v: string[]) => void }) {
  const [q, setQ] = useState('');
  const [found, setFound] = useState<Principal[]>([]);
  useEffect(() => {
    if (q.trim().length < 2) return setFound([]);
    const t = setTimeout(() => get<Principal[]>(`/directory?q=${enc(q.trim())}`).then(setFound).catch(() => setFound([])), 250);
    return () => clearTimeout(t);
  }, [q]);
  const add = (p: string) => {
    if (p && !value.includes(p)) onChange([...value, p]);
    setQ('');
  };
  return (
    <div css={{ display: 'flex', flexDirection: 'column', gap: 'var(--db-space-2)' }}>
      <Input
        componentId="aops.new.approver.search"
        placeholder="이름·이메일로 찾거나 이메일·group:<그룹>을 적고 Enter"
        value={q}
        onChange={(e) => setQ(e.target.value)}
        onPressEnter={() => add(q.trim())}
      />
      {found.length > 0 && (
        <div css={{ display: 'flex', flexWrap: 'wrap', gap: 'var(--db-space-1)' }}>
          {found.slice(0, 8).map((p) => (
            <Button key={p.principal} componentId="aops.new.approver.add" size="small" onClick={() => add(p.principal)}>
              {p.name && p.name !== p.principal ? `${p.name} (${p.principal})` : p.principal}
            </Button>
          ))}
        </div>
      )}
      {value.length > 0 && (
        <div css={{ display: 'flex', flexWrap: 'wrap', gap: 'var(--db-space-1)' }}>
          {value.map((p) => (
            <Tag key={p} componentId="aops.new.approver.tag" closable onClose={() => onChange(value.filter((x) => x !== p))}>
              {p}
            </Tag>
          ))}
        </div>
      )}
    </div>
  );
}

interface Picked {
  full_name: string;
  kind: 'table' | 'metric_view';
}

const MAX_TABLES = 50;

/** The production Genie runs as the aops service principal: say early which picked tables it cannot read. */
function ServiceAccess({ tables }: { tables: string[] }) {
  const [missing, setMissing] = useState<string[]>([]);
  const key = tables.join(',');
  useEffect(() => {
    if (!tables.length) return setMissing([]);
    const t = setTimeout(
      () =>
        post<{ full_name: string; status: string }[]>('/no-code/table-access', { tables })
          .then((rows) => setMissing(rows.filter((r) => r.status === 'missing').map((r) => r.full_name)))
          .catch(() => setMissing([])),
      400,
    );
    return () => clearTimeout(t);
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!missing.length) return null;
  return (
    <Alert
      componentId="aops.new.table-access"
      type="warning"
      closable={false}
      message="aops 서비스 주체가 읽지 못하는 테이블이 있습니다"
      description={`${missing.join(', ')} · 배포 전에 서비스 주체의 SELECT 권한을 확인하세요. Genie 사용자도 모든 데이터 소스에 SELECT가 필요합니다.`}
    />
  );
}

function TablePicker({ value, onChange }: { value: Picked[]; onChange: (v: Picked[]) => void }) {
  const [catalogs, setCatalogs] = useState<string[]>([]);
  const [catalog, setCatalog] = useState('');
  const [schemas, setSchemas] = useState<string[]>([]);
  const [schema, setSchema] = useState('');
  const [tables, setTables] = useState<{ full_name: string; name: string; kind: 'table' | 'metric_view'; comment?: string | null }[]>([]);
  const [failed, setFailed] = useState<string | null>(null);
  const fail = (what: string) => (e: Error) => setFailed(`${what}을 불러오지 못했습니다: ${e.message}`);
  useEffect(() => {
    get<{ items: { name: string }[] }>('/me/catalogs').then((r) => setCatalogs(r.items.map((c) => c.name))).catch(fail('카탈로그 목록'));
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    setSchema('');
    setTables([]);
    if (catalog) get<{ items: { name: string }[] }>(`/me/catalogs/${enc(catalog)}/schemas`).then((r) => setSchemas(r.items.map((s) => s.name))).catch(fail('스키마 목록'));
  }, [catalog]);
  useEffect(() => {
    if (catalog && schema)
      get<{ items: { full_name: string; name: string; kind: 'table' | 'metric_view'; comment?: string | null }[] }>(`/me/catalogs/${enc(catalog)}/schemas/${enc(schema)}/tables`)
        .then((r) => setTables(r.items))
        .catch(fail('테이블 목록'));
  }, [catalog, schema]);
  return (
    <div css={{ display: 'flex', flexDirection: 'column', gap: 'var(--db-space-2)' }}>
      <div css={{ display: 'flex', gap: 'var(--db-space-2)' }}>
        <SimpleSelect componentId="aops.new.catalog" id="aops-new-catalog" placeholder="카탈로그" value={catalog} onChange={(e) => setCatalog(e.target.value)} width={220}>
          {catalogs.map((c) => (
            <SimpleSelectOption key={c} value={c}>
              {c}
            </SimpleSelectOption>
          ))}
        </SimpleSelect>
        <SimpleSelect componentId="aops.new.schema" id="aops-new-schema" placeholder="스키마" value={schema} onChange={(e) => setSchema(e.target.value)} width={220} disabled={!catalog}>
          {schemas.map((s) => (
            <SimpleSelectOption key={s} value={s}>
              {s}
            </SimpleSelectOption>
          ))}
        </SimpleSelect>
      </div>
      {tables.length > 0 && (
        <div css={{ display: 'flex', flexDirection: 'column', gap: 'var(--db-space-1)', maxHeight: 220, overflow: 'auto', border: '1px solid var(--db-border-base)', borderRadius: 'var(--db-shape-control)', padding: 'var(--db-space-2)' }}>
          {tables.map((t) => (
            <Checkbox
              key={t.full_name}
              componentId="aops.new.table"
              isChecked={value.some((x) => x.full_name === t.full_name)}
              onChange={(on) => onChange(on ? [...value, { full_name: t.full_name, kind: t.kind }] : value.filter((x) => x.full_name !== t.full_name))}
            >
              {t.name}
              {t.kind === 'metric_view' ? ' (메트릭 뷰)' : ''}
              {t.comment ? ` — ${t.comment}` : ''}
            </Checkbox>
          ))}
        </div>
      )}
      {failed && <Alert componentId="aops.new.tables.error" type="error" closable={false} message={failed} description="내 권한으로 테이블 목록을 읽어야 만들 수 있습니다. 관리자에게 카탈로그 권한을 확인하세요." />}
      <ServiceAccess tables={value.map((t) => t.full_name)} />
      {value.length > 0 && (
        <div css={{ display: 'flex', flexWrap: 'wrap', gap: 'var(--db-space-1)' }}>
          {value.map((t) => (
            <Tag key={t.full_name} componentId="aops.new.table.tag" closable onClose={() => onChange(value.filter((x) => x.full_name !== t.full_name))}>
              {t.full_name}
            </Tag>
          ))}
        </div>
      )}
    </div>
  );
}

interface Space {
  space_id: string;
  title: string;
  description?: string | null;
}

function SpacePicker({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  const [spaces, setSpaces] = useState<Space[] | null>(null);
  useEffect(() => {
    get<{ items: Space[] }>('/genie/spaces').then((r) => setSpaces(r.items)).catch(() => setSpaces([]));
  }, []);
  if (spaces && !spaces.length)
    return <Input componentId="aops.new.space" placeholder="Genie 주소나 스페이스 ID" value={value} onChange={(e) => onChange((e.target.value.match(/[0-9a-f]{32}/) || [e.target.value.trim()])[0])} />;
  return (
    <SimpleSelect componentId="aops.new.space" id="aops-new-space" placeholder={spaces ? '스페이스 고르기' : '불러오는 중…'} value={value} onChange={(e) => onChange(e.target.value)} disabled={!spaces}>
      {(spaces || []).map((s) => (
        <SimpleSelectOption key={s.space_id} value={s.space_id}>
          {s.title}
        </SimpleSelectOption>
      ))}
    </SimpleSelect>
  );
}

interface Warehouse {
  id: string;
  name: string;
  state?: string | null;
  size?: string | null;
  serverless: boolean;
  default: boolean;
}

function WarehousePicker({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  const [list, setList] = useState<{ items: Warehouse[]; default?: string | null } | null>(null);
  useEffect(() => {
    get<{ items: Warehouse[]; default?: string | null }>('/me/warehouses').then(setList).catch(() => setList({ items: [] }));
  }, []);
  const others = (list?.items || []).filter((w) => !w.default);
  return (
    <SimpleSelect componentId="aops.new.warehouse" id="aops-new-warehouse" value={value || '_default'} onChange={(e) => onChange(e.target.value === '_default' ? '' : e.target.value)} width={360}>
      <SimpleSelectOption value="_default">aops 기본{list?.default ? ` (${list.default})` : ''}</SimpleSelectOption>
      {others.map((w) => (
        <SimpleSelectOption key={w.id} value={w.id}>
          {w.name} · {[w.serverless ? 'serverless' : null, w.size].filter(Boolean).join(' · ')}
        </SimpleSelectOption>
      ))}
    </SimpleSelect>
  );
}

interface Made {
  agent_id: string;
  location: string;
  dev_space_id?: string | null;
  links: { label: string; url: string }[];
  warnings: string[];
}

export function NewAgentPage({ me, project: presetProject }: { me: Me | null; project?: string | null }): JSX.Element {
  const { addSnack } = useSnackBar();
  const [scope, setScope] = useState<'personal' | 'team'>(presetProject ? 'team' : 'personal');
  const [projects, setProjects] = useState<Project[]>([]);
  const [project, setProject] = useState(presetProject || '');
  const [policy, setPolicy] = useState('');
  const [collaborators, setCollaborators] = useState('');
  const [kind, setKind] = useState<'skill' | 'code' | 'no_code'>('skill');
  const [name, setName] = useState('');
  const [display, setDisplay] = useState('');
  const [description, setDescription] = useState('');
  const [crit, setCrit] = useState('medium');
  const [sens, setSens] = useState('internal');
  const [group, setGroup] = useState('');
  const [approvers, setApprovers] = useState<string[]>([]);
  const [harness, setHarness] = useState('claude');
  const [framework, setFramework] = useState('langgraph');
  const [location, setLocation] = useState('');
  const [genieMode, setGenieMode] = useState('new');
  const [tables, setTables] = useState<Picked[]>([]);
  const [space, setSpace] = useState('');
  const [warehouse, setWarehouse] = useState('');
  const [consumer, setConsumer] = useState('');
  const [security, setSecurity] = useState('general');
  const [target, setTarget] = useState('');
  const [settings, setSettings] = useState<Settings | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [made, setMade] = useState<Made | null>(null);

  useEffect(() => {
    get<Project[]>('/projects').then((rows) => setProjects(rows.filter((r) => r.status !== 'archived'))).catch(() => setProjects([]));
    loadSettings().then(setSettings);
  }, []);
  // the policies the chosen project lets its agents choose (its default first, picked beforehand)
  const chosenProject = projects.find((x) => x.project_id === project);
  const policyOptions = chosenProject ? (chosenProject.allowed_policies?.length ? chosenProject.allowed_policies : [chosenProject.policy || 'default']) : [];
  useEffect(() => {
    if (!policyOptions.includes(policy)) setPolicy(policyOptions[0] || '');
  }, [project, projects]); // eslint-disable-line react-hooks/exhaustive-deps
  const targets = prodWorkspaces(settings);
  const levels = settings?.security_levels || ['general', 'important', 'secret'];
  const mustApprove = !!settings?.approvers_required;

  const body = () => ({
    name, type: kind, harness, framework, display_name: display || null, description: description || null, owner_group: group || null,
    service_criticality: crit, data_sensitivity: sens, security_level: security, approvers, scope,
    target_workspace: kind !== 'skill' && target ? target : null,
    project: scope === 'team' ? project || null : null,
    policy: scope === 'team' ? policy || null : null,
    collaborators: scope === 'team' ? collaborators.split(',').map((x) => x.trim()).filter(Boolean) : [],
  });
  const problem = !ID.test(name)
    ? '이름은 영문 소문자·숫자·하이픈으로 적습니다'
    : scope === 'team' && !project
      ? '프로젝트를 고르세요'
      : kind === 'no_code' && !description
        ? '노코드는 설명이 필요합니다 (운영 Genie의 설명이 됩니다)'
        : kind === 'no_code' && genieMode === 'new' && !tables.length
          ? '데이터로 쓸 테이블을 고르세요'
          : kind === 'no_code' && genieMode === 'new' && tables.length > MAX_TABLES
            ? `테이블은 ${MAX_TABLES}개까지입니다`
            : kind === 'no_code' && genieMode !== 'new' && !space
            ? 'Genie 스페이스를 고르세요'
            : mustApprove && !approvers.length
              ? '승인자를 한 명 이상 고르세요 (정책)'
              : approvers.length && approvers.every((a) => a.toLowerCase() === me?.user.toLowerCase())
              ? '나 말고 다른 승인자를 더하세요'
              : null;

  const make = async () => {
    setBusy(true);
    setError(null);
    try {
      const extra =
        kind === 'no_code'
          ? {
              genie_mode: genieMode,
              tables: genieMode === 'new' ? tables.filter((t) => t.kind === 'table').map((t) => t.full_name) : [],
              metric_views: genieMode === 'new' ? tables.filter((t) => t.kind === 'metric_view').map((t) => t.full_name) : [],
              genie_space_id: genieMode === 'new' ? null : space,
              warehouse_id: genieMode === 'move' ? null : warehouse || null,
              consumer_group: consumer || null,
            }
          : { location: scope === 'personal' ? location || null : null };
      const row = await post<Made>('/agents', { ...body(), ...extra });
      setMade(row);
      addSnack({ componentId: 'aops.new.done', content: `만들었습니다: ${row.agent_id}` });
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  const zip = async () => {
    const resp = await fetch('/api/v1/agents/template', { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body()) });
    if (!resp.ok) {
      const problem = await resp.json().catch(() => ({}));
      return setError(problem.title || `zip을 받지 못했습니다 (HTTP ${resp.status})`);
    }
    const url = URL.createObjectURL(await resp.blob());
    const a = document.createElement('a');
    a.href = url;
    a.download = `${name}.zip`;
    a.click();
  };

  if (made) {
    return (
      <Page>
        <Header title="새 에이전트" />
        <div css={{ display: 'flex', flexDirection: 'column', gap: 'var(--db-space-3)', maxWidth: 720 }}>
          <Alert componentId="aops.new.made" type="success" closable={false} message={`${made.agent_id}을 만들었습니다`} description={made.location} />
          {made.warnings.map((w, i) => (
            <Alert key={i} componentId="aops.new.warning" type="warning" closable={false} message={w} />
          ))}
        </div>
        <div css={{ display: 'flex', gap: 'var(--db-space-2)', marginTop: 'var(--db-space-4)' }}>
          {made.links.map((l, i) => (
            <Button key={l.url} componentId="aops.new.open" type={i === 0 ? 'primary' : undefined} href={l.url} target="_blank">
              {l.label}
            </Button>
          ))}
          {scope === 'team' && kind !== 'no_code' && (
            <Button componentId="aops.new.register" onClick={() => go(`#/register?agent=${enc(made.agent_id)}&path=${enc(made.location)}`)}>
              이 폴더에서 등록
            </Button>
          )}
          <Button componentId="aops.new.agent" onClick={() => go(`#/agents/${enc(made.agent_id)}`)}>
            에이전트 보기
          </Button>
        </div>
      </Page>
    );
  }

  return (
    <Page>
      <div css={{ maxWidth: 720, display: 'flex', flexDirection: 'column', gap: 'var(--db-space-6)' }}>
        <Header title="새 에이전트" />
        <Section title="사용 범위">
          <Radio.Group componentId="aops.new.scope" name="scope" value={scope} onChange={(e) => setScope(e.target.value)} layout="horizontal">
            <RadioTile value="personal" description="내 폴더에서 혼자 개발하고 시험합니다. 등록·배포는 하지 않습니다.">
              개인용
            </RadioTile>
            <RadioTile value="team" description="프로젝트에서 함께 개발하고, 등록해 운영에 내보냅니다.">
              조직용
            </RadioTile>
          </Radio.Group>
          {scope === 'team' && (
            <>
              <Field label="프로젝트" required hint={<Typography.Link componentId="aops.new.new-project" href="#/projects">새 프로젝트 만들기</Typography.Link>}>
                <SimpleSelect componentId="aops.new.project" id="aops-new-project" placeholder="프로젝트 고르기" value={project} onChange={(e) => setProject(e.target.value)} width={360}>
                  {projects.map((p) => (
                    <SimpleSelectOption key={p.project_id} value={p.project_id}>
                      {p.display_name && p.display_name !== p.project_id ? `${p.display_name} (${p.project_id})` : p.project_id}
                    </SimpleSelectOption>
                  ))}
                </SimpleSelect>
              </Field>
              {(() => {
                // the policies this project lets its agents choose (its default first); one choice needs no field
                const options = policyOptions;
                return (
                  options.length > 0 && (
                    <Field label="정책" hint={options.length > 1 ? '이 프로젝트가 허용한 정책 중에서 고릅니다. 평가와 승인 규칙이 여기에 따릅니다' : '이 프로젝트의 정책입니다'}>
                      <SimpleSelect componentId="aops.new.policy" id="aops-new-policy" value={policy} onChange={(e) => setPolicy(e.target.value)} width={240} disabled={options.length < 2}>
                        {options.map((n, i) => (
                          <SimpleSelectOption key={n} value={n}>
                            {n === 'default' ? '조직 기본' : n}
                            {i === 0 ? ' (기본)' : ''}
                          </SimpleSelectOption>
                        ))}
                      </SimpleSelect>
                    </Field>
                  )
                );
              })()}
              <Field label="협업자" hint="등록·평가·배포 요청을 함께 할 참여자. 나는 늘 들어갑니다">
                <Input componentId="aops.new.collaborators" placeholder="이메일, 쉼표로" value={collaborators} onChange={(e) => setCollaborators(e.target.value)} />
              </Field>
            </>
          )}
        </Section>

        <Section title="종류">
          <Radio.Group componentId="aops.new.kind" name="kind" value={kind} onChange={(e) => setKind(e.target.value)} layout="horizontal">
            <RadioTile value="skill" description="지시와 스킬로 만듭니다. 운영은 UC 스킬">
              스킬 기반
            </RadioTile>
            <RadioTile value="code" description="Agent Bricks 코드로 만듭니다. 운영은 앱">
              코드 기반
            </RadioTile>
            <RadioTile value="no_code" description="Genie로 데이터 질문에 답합니다. 운영은 운영용 Genie">
              노코드
            </RadioTile>
          </Radio.Group>
        </Section>

        <Section title="기본 정보">
          <Field label="이름" required hint="에이전트 ID. 영문 소문자·숫자·하이픈, 나중에 바꾸지 않습니다">
            <Input componentId="aops.new.name" placeholder="price-helper" value={name} onChange={(e) => setName(e.target.value.trim())} />
          </Field>
          <Field label="표시 이름">
            <Input componentId="aops.new.display" placeholder="비우면 이름" value={display} onChange={(e) => setDisplay(e.target.value)} />
          </Field>
          <Field label="설명" required={kind === 'no_code'}>
            <Input componentId="aops.new.description" placeholder="이 에이전트가 하는 일을 한 줄로" value={description} onChange={(e) => setDescription(e.target.value)} />
          </Field>
        </Section>

        <Section title="분류와 승인">
          <div css={{ display: 'flex', gap: 'var(--db-space-4)' }}>
            <Field label="중요도">
              <SimpleSelect componentId="aops.new.crit" id="aops-new-crit" value={crit} onChange={(e) => setCrit(e.target.value)} width={160}>
                <SimpleSelectOption value="low">낮음</SimpleSelectOption>
                <SimpleSelectOption value="medium">보통</SimpleSelectOption>
                <SimpleSelectOption value="high">높음</SimpleSelectOption>
              </SimpleSelect>
            </Field>
            <Field label="데이터 민감도">
              <SimpleSelect componentId="aops.new.sens" id="aops-new-sens" value={sens} onChange={(e) => setSens(e.target.value)} width={160}>
                <SimpleSelectOption value="public">공개</SimpleSelectOption>
                <SimpleSelectOption value="internal">사내</SimpleSelectOption>
                <SimpleSelectOption value="confidential">기밀</SimpleSelectOption>
                <SimpleSelectOption value="personal">개인정보</SimpleSelectOption>
              </SimpleSelect>
            </Field>
            <Field label="보안 등급">
              <SimpleSelect componentId="aops.new.security" id="aops-new-security" value={security} onChange={(e) => setSecurity(e.target.value)} width={160}>
                {levels.map((l) => (
                  <SimpleSelectOption key={l} value={l}>
                    {l}
                  </SimpleSelectOption>
                ))}
              </SimpleSelect>
            </Field>
            <Field label="담당 팀">
              <Input componentId="aops.new.group" placeholder="계정 그룹 (선택)" value={group} onChange={(e) => setGroup(e.target.value)} />
            </Field>
          </div>
          <Field label="지정 승인자" required={mustApprove} hint="배포 요청을 승인할 사람이나 그룹">
            <ApproverPicker value={approvers} onChange={setApprovers} />
          </Field>
        </Section>

        <Section title={kind === 'no_code' ? '개발용 Genie' : '만들 곳'}>
          {kind === 'skill' && (
            <Field label="기본 하네스" hint="PC에서 aops run으로 돌릴 때">
              <SimpleSelect componentId="aops.new.harness" id="aops-new-harness" value={harness} onChange={(e) => setHarness(e.target.value)} width={200}>
                <SimpleSelectOption value="claude">Claude Code</SimpleSelectOption>
                <SimpleSelectOption value="codex">Codex</SimpleSelectOption>
              </SimpleSelect>
            </Field>
          )}
          {kind === 'code' && (
            <Field label="프레임워크">
              <SimpleSelect componentId="aops.new.framework" id="aops-new-framework" value={framework} onChange={(e) => setFramework(e.target.value)} width={240}>
                <SimpleSelectOption value="langgraph">LangGraph</SimpleSelectOption>
                <SimpleSelectOption value="openai">OpenAI Agents SDK</SimpleSelectOption>
              </SimpleSelect>
            </Field>
          )}
          {kind !== 'no_code' && scope === 'personal' && (
            <Field label="폴더" hint="비우면 /Workspace/Users/<나>/aops/<이름>">
              <Input componentId="aops.new.location" placeholder="/Workspace/Users/…" value={location} onChange={(e) => setLocation(e.target.value)} />
            </Field>
          )}
          {kind !== 'no_code' && scope === 'team' && <Typography.Text color="secondary">프로젝트 폴더 안에 만듭니다.</Typography.Text>}
          {kind === 'no_code' && (
            <>
              <SegmentedControlGroup componentId="aops.new.genie-mode" name="genie-mode" value={genieMode} onChange={(e) => setGenieMode(e.target.value)}>
                <SegmentedControlButton value="new">테이블로 새로 만들기</SegmentedControlButton>
                <SegmentedControlButton value="copy">기존 스페이스 복사</SegmentedControlButton>
                <SegmentedControlButton value="move">기존 스페이스 옮기기</SegmentedControlButton>
              </SegmentedControlGroup>
              {genieMode === 'new' ? (
                <Field label="데이터" hint="내가 SELECT할 수 있는 테이블만 보입니다">
                  <TablePicker value={tables} onChange={setTables} />
                </Field>
              ) : (
                <Field label="Genie 스페이스" hint={genieMode === 'copy' ? '원본은 그대로 두고 복사합니다. 원본 편집 권한이 필요합니다' : '그 스페이스를 에이전트 폴더로 옮깁니다. CAN MANAGE가 필요합니다'}>
                  <SpacePicker value={space} onChange={setSpace} />
                </Field>
              )}
              {genieMode !== 'move' && (
                <Field label="SQL warehouse" hint="Genie 질문을 돌릴 곳. 내가 쓸 수 있어야 합니다">
                  <WarehousePicker value={warehouse} onChange={setWarehouse} />
                </Field>
              )}
              <Field label="공개 그룹" hint="운영 반영 때 운영용 Genie를 쓸 수 있는 그룹">
                <Input componentId="aops.new.consumer" placeholder="계정 그룹 (선택)" value={consumer} onChange={(e) => setConsumer(e.target.value)} />
              </Field>
            </>
          )}
        </Section>

        {kind !== 'skill' && targets.length > 1 && (
          <Field label="운영 워크스페이스" hint={kind === 'code' ? '운영 앱이 생기는 곳' : '운영용 Genie가 생기는 곳'}>
            <SimpleSelect componentId="aops.new.target" id="aops-new-target" placeholder="기본" value={target} onChange={(e) => setTarget(e.target.value)} width={280}>
              {targets.map((t) => (
                <SimpleSelectOption key={t} value={t}>
                  {t}
                </SimpleSelectOption>
              ))}
            </SimpleSelect>
          </Field>
        )}

        {error && <Alert componentId="aops.new.error" type="error" closable={false} message="만들지 못했습니다" description={error} />}
        <div css={{ display: 'flex', gap: 'var(--db-space-2)', alignItems: 'center' }}>
          <Button componentId="aops.new.make" type="primary" loading={busy} disabled={!!problem} onClick={make}>
            만들기
          </Button>
          {kind !== 'no_code' && (
            <Button componentId="aops.new.zip" icon={<DownloadIcon />} disabled={!ID.test(name)} onClick={zip}>
              폴더 받기 (zip)
            </Button>
          )}
          {problem && name && <Typography.Text color="secondary">{problem}</Typography.Text>}
        </div>
      </div>
    </Page>
  );
}
