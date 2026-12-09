import {
  Accordion,
  Alert,
  Button,
  FormUI,
  Header,
  Input,
  KeyValueList,
  KeyValueListItem,
  Modal,
  PlusIcon,
  SegmentedControlButton,
  SegmentedControlGroup,
  SimpleSelect,
  SimpleSelectOption,
  Switch,
  TableSkeleton,
  Tabs,
  Tag,
  Typography,
  useSnackBar,
} from '@databricks/design-system';
import { type ReactNode, useState } from 'react';

import { get, post, type Me, type Settings } from '../api';
import { when } from '../format';
import { useLoad } from '../load';
import { go } from '../router';
import { enc, Loaded, Page, SimpleTable } from '../ui';

// 정책: the rules a deploy request follows (per policy name), the content-review prompts, and the installation settings.

type Rule = { when?: Record<string, string[]>; auto?: boolean; group?: string; count?: number };

interface PolicyDoc {
  validation_mode?: string;
  approval_mode?: string;
  approver_group?: string | null;
  required_approvals?: number;
  approval_rules?: Rule[];
  separation?: string;
  approvers_required?: boolean;
  dev_approvers?: string[];
  spec_required?: Record<string, string[] | null>;
  review_checklist?: string | null;
  code_tools?: string[];
  code_models?: string[];
  code_only_tools?: string;
}

interface PolicyVersion {
  policy_version: number;
  status: string;
  policy: PolicyDoc;
  created_by: string;
  created_at: string;
}

interface PolicyName {
  name: string;
  policy_version?: number | null;
  projects?: string[];
}

const MODE: Record<string, string> = { mandatory: '필수', optional: '선택', exempt: '면제', required: '사람 승인', auto: '자동 승인' };
const SPEC_FIELDS: [string, string][] = [
  ['data_sensitivity', '민감도'],
  ['service_criticality', '중요도'],
  ['security_level', '보안 등급'],
  ['build_type', '종류'],
];
const NAME = /^[a-z][a-z0-9-]{1,30}[a-z0-9]$/;
const lines = (v: string) => v.split('\n').map((x) => x.trim()).filter(Boolean);
const commas = (v: string) => v.split(',').map((x) => x.trim()).filter(Boolean);
const label = (name: string) => (name === 'default' ? '조직 기본' : name);

function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <div css={{ display: 'flex', flexDirection: 'column', gap: 'var(--db-space-1)' }}>
      <FormUI.Label>{label}</FormUI.Label>
      {hint && <FormUI.Hint>{hint}</FormUI.Hint>}
      {children}
    </div>
  );
}

function Segments({ id, value, onChange, options, disabled }: { id: string; value: string; onChange: (v: string) => void; options: [string, string][]; disabled: boolean }) {
  return (
    <SegmentedControlGroup componentId={id} name={id} value={value} onChange={(e) => onChange(e.target.value)} disabled={disabled}>
      {options.map(([v, l]) => (
        <SegmentedControlButton key={v} value={v}>
          {l}
        </SegmentedControlButton>
      ))}
    </SegmentedControlGroup>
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

function RulesTable({ rules, setRules, admin }: { rules: Rule[]; setRules: (r: Rule[]) => void; admin: boolean }) {
  const update = (i: number, r: Rule) => setRules(rules.map((x, j) => (j === i ? r : x)));
  return (
    <div css={{ display: 'flex', flexDirection: 'column', gap: 'var(--db-space-2)' }}>
      {!rules.length && <Typography.Text color="secondary">규칙이 없습니다. 모든 요청에 기본 승인 방식을 씁니다.</Typography.Text>}
      {rules.length > 0 && <SimpleTable
        id="aops.policy.rules"
        heads={['조건', '필요한 승인', '']}
        widths={[undefined, undefined, 72]}
        empty="규칙이 없습니다. 모든 요청에 기본 승인 방식을 씁니다."
        rows={rules.map((r, i) => {
          const field = Object.keys(r.when || {})[0] || 'data_sensitivity';
          const values = (r.when || {})[field] || [];
          return [
            <div css={{ display: 'flex', gap: 'var(--db-space-2)' }}>
              <SimpleSelect componentId="aops.policy.rule.field" id={`aops-rule-field-${i}`} value={field} disabled={!admin} width={120} onChange={(e) => update(i, { ...r, when: values.length ? { [e.target.value]: values } : {} })}>
                {SPEC_FIELDS.map(([k, l]) => (
                  <SimpleSelectOption key={k} value={k}>
                    {l}
                  </SimpleSelectOption>
                ))}
              </SimpleSelect>
              <Input
                componentId="aops.policy.rule.values"
                placeholder="값, 쉼표로 (비우면 늘 맞음)"
                disabled={!admin}
                defaultValue={values.join(', ')}
                onChange={(e) => {
                  const v = commas(e.target.value);
                  update(i, { ...r, when: v.length ? { [field]: v } : {} });
                }}
              />
            </div>,
            <div css={{ display: 'flex', gap: 'var(--db-space-2)', alignItems: 'center' }}>
              <SimpleSelect componentId="aops.policy.rule.kind" id={`aops-rule-kind-${i}`} value={r.auto ? 'auto' : 'people'} disabled={!admin} width={110} onChange={(e) => update(i, { ...r, auto: e.target.value === 'auto' || undefined })}>
                <SimpleSelectOption value="people">사람 승인</SimpleSelectOption>
                <SimpleSelectOption value="auto">자동</SimpleSelectOption>
              </SimpleSelect>
              {!r.auto && (
                <>
                  <Input componentId="aops.policy.rule.group" placeholder="그룹 (비우면 지정 승인자)" disabled={!admin} value={r.group || ''} onChange={(e) => update(i, { ...r, group: e.target.value.trim() || undefined })} />
                  <Input componentId="aops.policy.rule.count" type="number" min={1} disabled={!admin} value={r.count || 1} onChange={(e) => update(i, { ...r, count: Number(e.target.value) || 1 })} css={{ width: 64 }} />
                  <Typography.Text>명</Typography.Text>
                </>
              )}
            </div>,
            admin ? (
              <Button componentId="aops.policy.rule.remove" type="link" size="small" onClick={() => setRules(rules.filter((_, j) => j !== i))}>
                빼기
              </Button>
            ) : (
              ''
            ),
          ];
        })}
      />}
      {admin && (
        <div>
          <Button componentId="aops.policy.rule.add" size="small" icon={<PlusIcon />} onClick={() => setRules([...rules, { when: {}, count: 1 }])}>
            규칙 더하기
          </Button>
        </div>
      )}
    </div>
  );
}

function PolicyForm({ name, current, admin, onSaved }: { name: string; current: PolicyVersion | null; admin: boolean; onSaved: () => void }) {
  const { addSnack } = useSnackBar();
  const pol = current?.policy || {};
  const [validation, setValidation] = useState(pol.validation_mode || 'mandatory');
  const [approval, setApproval] = useState(pol.approval_mode || 'required');
  const [rules, setRules] = useState<Rule[]>((pol.approval_rules || []).map((r) => ({ ...r })));
  const [group, setGroup] = useState(pol.approver_group || '');
  const [count, setCount] = useState(pol.required_approvals || 1);
  const [separation, setSeparation] = useState(pol.separation || 'no_self');
  const [required, setRequired] = useState(!!pol.approvers_required);
  const [dev, setDev] = useState((pol.dev_approvers || []).join(', '));
  const [spec, setSpec] = useState(Object.entries(pol.spec_required || {}).map(([k, v]) => (v && v.length ? `${k}: ${v.join(', ')}` : k)).join('\n'));
  const [checklist, setChecklist] = useState(pol.review_checklist || '');
  const [tools, setTools] = useState((pol.code_tools || []).join('\n'));
  const [models, setModels] = useState((pol.code_models || []).join('\n'));
  const [codeOnly, setCodeOnly] = useState(pol.code_only_tools || 'WARN');
  const [busy, setBusy] = useState(false);

  const save = async () => {
    setBusy(true);
    try {
      const specMap = Object.fromEntries(
        lines(spec).map((line) => {
          const [k, rest] = line.split(':');
          const values = commas(rest || '');
          return [k.trim(), values.length ? values : null];
        }),
      );
      const saved = await post<{ policy_version: number }>('/admin/policies', {
        name, validation_mode: validation, approval_mode: approval, approver_group: group.trim(), approvers_required: required,
        required_approvals: count, approval_rules: rules, separation, spec_required: specMap, review_checklist: checklist.trim(),
        code_tools: lines(tools), code_models: lines(models), code_only_tools: codeOnly, dev_approvers: commas(dev),
      });
      addSnack({ componentId: 'aops.policy.saved', content: `${label(name)} v${saved.policy_version}을 적용했습니다` });
      onSaved();
    } catch (e) {
      addSnack({ componentId: 'aops.policy.failed', content: (e as Error).message });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div css={{ display: 'flex', flexDirection: 'column', gap: 'var(--db-space-8)', maxWidth: 960 }}>
      <Section title="평가">
        <Field label="평가 방식" hint="필수: 실패하면 반려 · 선택: 실패해도 승인자에게 · 면제: 평가 없이">
          <Segments id="aops.policy.validation" value={validation} onChange={setValidation} disabled={!admin} options={[['mandatory', '필수'], ['optional', '선택'], ['exempt', '면제']]} />
        </Field>
      </Section>

      <Section title="승인">
        <Field label="승인 규칙" hint="위에서부터 처음 맞는 규칙을 씁니다. 그룹 자리는 그 그룹 사람만 채웁니다">
          <RulesTable rules={rules} setRules={setRules} admin={admin} />
        </Field>
        <Field label="기본 승인 방식" hint="맞는 규칙이 없을 때. 선택: 중요도 low이고 민감도 public·internal이면 자동">
          <Segments id="aops.policy.approval" value={approval} onChange={setApproval} disabled={!admin} options={[['required', '사람 승인'], ['optional', '선택'], ['auto', '자동 승인']]} />
        </Field>
        <div css={{ display: 'flex', gap: 'var(--db-space-4)' }}>
          <Field label="기본 승인 그룹" hint="지정 승인자도 없을 때">
            <Input componentId="aops.policy.group" placeholder="비우면 요청자가 아닌 누구나" value={group} disabled={!admin} onChange={(e) => setGroup(e.target.value)} css={{ width: 320 }} />
          </Field>
          <Field label="기본 승인 수">
            <Input componentId="aops.policy.count" type="number" min={1} value={count} disabled={!admin} onChange={(e) => setCount(Number(e.target.value) || 1)} css={{ width: 96 }} />
          </Field>
        </div>
        <Field label="직무 분리">
          <Segments id="aops.policy.separation" value={separation} onChange={setSeparation} disabled={!admin} options={[['no_self', '본인 승인 금지'], ['no_team', '담당 팀 승인 금지'], ['self_allowed', '본인 승인 허용']]} />
        </Field>
        <Switch componentId="aops.policy.required" checked={required} disabled={!admin} onChange={setRequired} label="에이전트마다 지정 승인자 필수" />
        <Field label="개발용 예외 승인자" hint="본인 요청도 승인합니다. 혼자 시험할 때만 쓰고 운영에서는 비웁니다">
          <Input componentId="aops.policy.dev" placeholder="비움" value={dev} disabled={!admin} onChange={(e) => setDev(e.target.value)} />
        </Field>
        {commas(dev).length > 0 && <Alert componentId="aops.policy.dev-warning" type="warning" closable={false} message="개발용 예외 승인자가 있습니다" description="승인마다 예외로 기록됩니다." />}
      </Section>

      <Section title="평가 항목">
        <div css={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 'var(--db-space-4)' }}>
          <Field label="SPEC 필수 항목" hint="한 줄에 하나, 허용 값은 콜론 뒤에">
            <Input.TextArea componentId="aops.policy.spec" rows={4} value={spec} disabled={!admin} placeholder={'owner_group\ndata_sensitivity: internal, confidential'} onChange={(e) => setSpec(e.target.value)} />
          </Field>
          <Field label="내용 검토 추가 항목" hint="이 정책에서만 보는 항목">
            <Input.TextArea componentId="aops.policy.checklist" rows={4} value={checklist} disabled={!admin} placeholder="- hr_terms: 인사 용어집의 표현을 쓴다" onChange={(e) => setChecklist(e.target.value)} />
          </Field>
          <Field label="코드 기반: 쓸 수 있는 도구" hint="<종류>:<대상>, 비우면 모두 허용">
            <Input.TextArea componentId="aops.policy.tools" rows={3} value={tools} disabled={!admin} placeholder={'uc_function:main.hr.*\ngenie_agent:*'} onChange={(e) => setTools(e.target.value)} />
          </Field>
          <Field label="코드 기반: 쓸 수 있는 모델" hint="비우면 모두 허용">
            <Input.TextArea componentId="aops.policy.models" rows={3} value={models} disabled={!admin} placeholder="system.ai.claude-*" onChange={(e) => setModels(e.target.value)} />
          </Field>
        </div>
        <Field label="코드에만 있는 도구">
          <Segments id="aops.policy.code-only" value={codeOnly} onChange={setCodeOnly} disabled={!admin} options={[['WARN', '경고'], ['ERROR', '막기']]} />
        </Field>
      </Section>

      {admin ? (
        <div>
          <Button componentId="aops.policy.save" type="primary" loading={busy} onClick={save}>
            {current ? '새 버전으로 적용' : '이 정책 만들기'}
          </Button>
        </div>
      ) : (
        <Typography.Text color="secondary">관리자만 바꿉니다.</Typography.Text>
      )}
    </div>
  );
}

function RulesTab({ name, admin }: { name: string; admin: boolean }) {
  const names = useLoad(() => get<PolicyName[]>('/admin/policies/names'), []);
  const page = useLoad(() => get<{ items: PolicyVersion[] }>(`/admin/policies?name=${enc(name)}`), [name]);
  const [creating, setCreating] = useState(false);
  const [newName, setNewName] = useState('');
  const current = page.data?.items.find((p) => p.status === 'active') || null;
  const used = names.data?.find((n) => n.name === name)?.projects || [];
  const all = names.data ? (names.data.some((n) => n.name === name) ? names.data : [...names.data, { name }]) : [];
  return (
    <div css={{ display: 'flex', flexDirection: 'column', gap: 'var(--db-space-6)' }}>
      <div css={{ display: 'flex', gap: 'var(--db-space-3)', alignItems: 'center', flexWrap: 'wrap' }}>
        <SimpleSelect componentId="aops.policy.name" id="aops-policy-name" value={name} onChange={(e) => go(`#/policy?name=${enc(e.target.value)}`)} width={220}>
          {all.map((n) => (
            <SimpleSelectOption key={n.name} value={n.name}>
              {label(n.name)}
            </SimpleSelectOption>
          ))}
        </SimpleSelect>
        {admin && (
          <Button componentId="aops.policy.new" icon={<PlusIcon />} onClick={() => setCreating(true)}>
            새 정책
          </Button>
        )}
        <Typography.Text color="secondary">
          {current ? `v${current.policy_version} · ${current.created_by} · ${when(current.created_at)}` : name === 'default' ? 'aops 기본값을 씁니다' : '저장하면 만들어집니다'}
          {' · '}
          {name === 'default' ? '정책을 지정하지 않은 프로젝트와 개인용 에이전트' : used.length ? `프로젝트 ${used.join(', ')}` : '지정한 프로젝트 없음'}
        </Typography.Text>
      </div>
      {page.loading || !page.data ? <TableSkeleton lines={8} /> : <PolicyForm key={`${name}-${current?.policy_version ?? 0}`} name={name} current={current} admin={admin} onSaved={() => { page.reload(); names.reload(); }} />}
      {page.data && page.data.items.length > 0 && (
        <Accordion componentId="aops.policy.history">
          <Accordion.Panel header={`${label(name)}의 버전 ${page.data.items.length}개`} key="history">
            <SimpleTable
              id="aops.policy.versions"
              heads={['버전', '상태', '평가', '승인', '올린 사람', '시각']}
              empty=""
              rows={page.data.items.map((p) => [
                `v${p.policy_version}`,
                p.status === 'active' ? <Tag componentId="aops.policy.active" color="lime">적용 중</Tag> : <Tag componentId="aops.policy.old">이전</Tag>,
                MODE[p.policy.validation_mode || ''] || p.policy.validation_mode || '–',
                MODE[p.policy.approval_mode || ''] || p.policy.approval_mode || '–',
                p.created_by,
                when(p.created_at),
              ])}
            />
          </Accordion.Panel>
        </Accordion>
      )}
      <Modal
        componentId="aops.policy.new-modal"
        title="새 정책"
        visible={creating}
        okText="다음"
        cancelText="취소"
        okButtonProps={{ disabled: !NAME.test(newName) }}
        onOk={() => {
          setCreating(false);
          go(`#/policy?name=${enc(newName)}`);
        }}
        onCancel={() => setCreating(false)}
      >
        <Field label="정책 이름" hint="영문 소문자·숫자·하이픈 3~32자. 저장하면 만들어지고, 프로젝트 화면에서 지정합니다">
          <Input componentId="aops.policy.new-name" placeholder="strict" value={newName} onChange={(e) => setNewName(e.target.value.trim())} />
        </Field>
      </Modal>
    </div>
  );
}

interface Prompt {
  version: number;
  body: string;
  created_by?: string | null;
  created_at?: string | null;
  note?: string | null;
}

interface PromptHistory {
  kind: string;
  prompt_version: number;
  status: string;
  note?: string | null;
  created_by: string;
  created_at: string;
}

const PROMPT_KIND: [string, string][] = [
  ['common', '공통'],
  ['skill', '스킬 기반'],
  ['code', '코드 기반'],
  ['no_code', '노코드'],
];

/** The checklist items a prompt yields ('## 체크리스트' then '- <id>: <pass condition>'), as the server parses them. */
function checklistOf(body: string): [string, string][] {
  const found: [string, string][] = [];
  let inside = false;
  for (const line of body.split('\n')) {
    if (/^#{2,3}\s*체크리스트\s*$/.test(line.trim())) {
      inside = true;
      continue;
    }
    if (inside && line.startsWith('#')) break;
    const m = inside && line.match(/^\s*[-*]\s*`?([a-z][a-z0-9_.-]{1,63})`?\s*[:：]\s*(.+?)\s*$/);
    if (m) found.push([m[1], m[2]]);
  }
  return found;
}

function PromptEditor({ kind, prompt, history, admin, onSaved }: { kind: string; prompt: Prompt; history: PromptHistory[]; admin: boolean; onSaved: () => void }) {
  const { addSnack } = useSnackBar();
  const [body, setBody] = useState(prompt.body);
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const items = checklistOf(body);
  const save = async () => {
    setBusy(true);
    try {
      const saved = await post<{ version: number }>('/admin/review-prompts', { kind, body, note: note.trim() || null });
      addSnack({ componentId: 'aops.prompts.saved', content: `평가 프롬프트 v${saved.version}을 저장했습니다` });
      onSaved();
    } catch (e) {
      addSnack({ componentId: 'aops.prompts.failed', content: (e as Error).message });
    } finally {
      setBusy(false);
    }
  };
  return (
    <div css={{ display: 'flex', flexDirection: 'column', gap: 'var(--db-space-4)' }}>
      <Typography.Text color="secondary">
        {prompt.version ? `v${prompt.version} · ${prompt.created_by || ''} · ${when(prompt.created_at || '')}${prompt.note ? ` · ${prompt.note}` : ''}` : '기본 프롬프트'}
        {kind === 'common' ? ' · 모든 에이전트에 들어갑니다' : ' · 공통 항목 뒤에 붙습니다'}
      </Typography.Text>
      <div css={{ display: 'grid', gridTemplateColumns: 'minmax(0, 3fr) minmax(0, 2fr)', gap: 'var(--db-space-4)', alignItems: 'start' }}>
        <Input.TextArea componentId="aops.prompts.body" rows={22} value={body} disabled={!admin} onChange={(e) => setBody(e.target.value)} />
        <div css={{ display: 'flex', flexDirection: 'column', gap: 'var(--db-space-2)' }}>
          <Typography.Title level={4} withoutMargins>
            리포트 항목 {items.length}개
          </Typography.Title>
          {items.length ? (
            <SimpleTable id="aops.prompts.items" heads={['ID', '통과 조건']} widths={[160]} multiline empty="" rows={items.map(([id, t]) => [<Typography.Text code>{id}</Typography.Text>, t])} />
          ) : (
            <Alert componentId="aops.prompts.no-items" type="error" closable={false} message="'## 체크리스트' 아래에 '- <id>: <통과 조건>' 줄이 없습니다" />
          )}
        </div>
      </div>
      {admin && (
        <div css={{ display: 'flex', gap: 'var(--db-space-2)', maxWidth: 720 }}>
          <Input componentId="aops.prompts.note" placeholder="바꾼 이유 (선택)" value={note} onChange={(e) => setNote(e.target.value)} />
          <Button componentId="aops.prompts.save" type="primary" loading={busy} disabled={!items.length || body === prompt.body} onClick={save}>
            새 버전으로 저장
          </Button>
        </div>
      )}
      {history.length > 0 && (
        <Accordion componentId="aops.prompts.history">
          <Accordion.Panel header={`버전 ${history.length}개`} key="history">
            <SimpleTable
              id="aops.prompts.versions"
              heads={['버전', '상태', '바꾼 이유', '올린 사람', '시각']}
              empty=""
              rows={history.map((r) => [
                `v${r.prompt_version}`,
                r.status === 'active' ? <Tag componentId="aops.prompts.active" color="lime">적용 중</Tag> : <Tag componentId="aops.prompts.old">이전</Tag>,
                r.note || '–',
                r.created_by,
                when(r.created_at),
              ])}
            />
          </Accordion.Panel>
        </Accordion>
      )}
    </div>
  );
}

function PromptsTab({ admin }: { admin: boolean }) {
  const load = useLoad(() => get<{ active: Record<string, Prompt>; history: PromptHistory[] }>('/admin/review-prompts'), []);
  const [kind, setKind] = useState('common');
  return (
    <Loaded load={load}>
      {(data) => (
        <div css={{ display: 'flex', flexDirection: 'column', gap: 'var(--db-space-4)' }}>
          <SegmentedControlGroup componentId="aops.prompts.kind" name="kind" value={kind} onChange={(e) => setKind(e.target.value)}>
            {PROMPT_KIND.map(([k, l]) => (
              <SegmentedControlButton key={k} value={k}>
                {l} v{data.active[k]?.version ?? 0}
              </SegmentedControlButton>
            ))}
          </SegmentedControlGroup>
          <PromptEditor key={`${kind}-${data.active[kind]?.version}`} kind={kind} prompt={data.active[kind]} history={data.history.filter((r) => r.kind === kind)} admin={admin} onSaved={load.reload} />
        </div>
      )}
    </Loaded>
  );
}

type SettingsDoc = Settings & {
  project_root?: string;
  project_catalog?: string;
  project_name_pattern?: string;
  skill_target?: string;
  git?: { provider: string; owner: string; connection: string; mode: string; repo_prefix: string } | null;
  workspace_credentials?: { secret_scope: string } | null;
};

type RoleItem = string | { workspace: string; team_agents?: boolean; catalogs?: string[]; warehouse?: string; warehouse_id?: string };

function SettingsTab() {
  const load = useLoad(() => get<SettingsDoc>('/admin/settings'), []);
  return (
    <Loaded load={load}>
      {(s) => {
        const roleName: Record<string, string> = { dev: '개발', prod: '운영', target: '운영', control: '관리' };
        const roleItems = (r: string) => ([] as RoleItem[]).concat((s.roles?.[r] as RoleItem | RoleItem[] | undefined) || []);
        const find = (r: string, w: string) => roleItems(r).find((i) => (typeof i === 'string' ? i : i.workspace) === w);
        const listed = Object.entries(s.workspaces || {}).map(([name, w]) => {
          const roles = s.roles ? Object.keys(s.roles).filter((r) => find(r, name)) : w.roles || [];
          const dev = find('dev', name);
          const prod = find('prod', name) || find('target', name);
          return { name, host: w.host, roles, team: typeof dev === 'object' && !!dev.team_agents, prod: typeof prod === 'object' ? prod : null };
        });
        return (
          <div css={{ display: 'flex', flexDirection: 'column', gap: 'var(--db-space-8)', maxWidth: 1080 }}>
            <Section title="설치">
              <KeyValueList layout="horizontal" aria-label="설치 설정">
                <KeyValueListItem label="Projects 루트">{s.project_root || '/Workspace/aops/projects'}</KeyValueListItem>
                <KeyValueListItem label="프로젝트 카탈로그">{s.project_catalog || '운영용 카탈로그'}</KeyValueListItem>
                <KeyValueListItem label="프로젝트 이름 형식">{s.project_name_pattern || '형식 없음'}</KeyValueListItem>
                <KeyValueListItem label="보안 등급">{(s.security_levels || []).join(' · ') || '–'}</KeyValueListItem>
                <KeyValueListItem label="스킬의 운영 반영">{s.skill_target === 'registry' ? '레지스트리만' : 'UC 스킬 (못 쓰면 레지스트리만)'}</KeyValueListItem>
                <KeyValueListItem label="Git 사본">{s.git ? `${s.git.provider} · ${s.git.owner} · ${s.git.mode}` : '꺼짐'}</KeyValueListItem>
              </KeyValueList>
            </Section>
            <Section title="워크스페이스">
              {!listed.length && <Typography.Text color="secondary">aops 서버의 워크스페이스 하나에서 관리·개발·운영을 합니다.</Typography.Text>}
              {listed.length > 0 && <SimpleTable
                id="aops.settings.workspaces"
                heads={['이름', '주소', '역할', '조직용', '운영 데이터 카탈로그', 'warehouse']}
                empty="aops 서버의 워크스페이스 하나에서 관리·개발·운영을 합니다."
                rows={listed.map((w) => [
                  w.name,
                  w.host || '–',
                  w.roles.map((r) => roleName[r] || r).join(' · ') || '–',
                  w.roles.includes('dev') ? (w.team ? '켜짐' : '꺼짐') : '–',
                  w.prod?.catalogs?.join(', ') || '제한 없음',
                  w.prod?.warehouse || w.prod?.warehouse_id || '–',
                ])}
              />}
            </Section>
            <Typography.Text color="secondary">설정은 aops admin setup으로 바꿉니다.</Typography.Text>
          </div>
        );
      }}
    </Loaded>
  );
}

export function PolicyPage({ me, name, tab }: { me: Me | null; name: string; tab: string }): JSX.Element {
  const admin = !!me?.roles.includes('admin');
  return (
    <Page>
      <div css={{ display: 'flex', flexDirection: 'column', gap: 'var(--db-space-4)' }}>
        <Header title="정책" />
        <Tabs.Root componentId="aops.policy.tabs" value={tab} onValueChange={(v) => go(`#/policy?name=${enc(name)}&tab=${v}`)}>
          <Tabs.List>
            <Tabs.Trigger value="rules">승인·평가 규칙</Tabs.Trigger>
            <Tabs.Trigger value="prompts">평가 프롬프트</Tabs.Trigger>
            <Tabs.Trigger value="settings">설정</Tabs.Trigger>
          </Tabs.List>
          <Tabs.Content value="rules">
            <RulesTab name={name} admin={admin} />
          </Tabs.Content>
          <Tabs.Content value="prompts">
            <PromptsTab admin={admin} />
          </Tabs.Content>
          <Tabs.Content value="settings">
            <SettingsTab />
          </Tabs.Content>
        </Tabs.Root>
      </div>
    </Page>
  );
}
