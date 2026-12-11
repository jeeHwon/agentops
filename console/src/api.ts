// The aops server API (/api/v1): the same calls the CLI makes.
export class ApiError extends Error {
  status: number;
  code?: string;
  data?: Record<string, unknown> | null;
  constructor(status: number, problem: { title?: string; code?: string; data?: Record<string, unknown> | null }) {
    super(problem.title || `HTTP ${status}`);
    this.status = status;
    this.code = problem.code;
    this.data = problem.data;
  }
}

export async function api<T = unknown>(method: string, path: string, body?: unknown): Promise<T> {
  const init: RequestInit = { method, credentials: 'same-origin', headers: {} };
  if (body instanceof FormData) {
    init.body = body;
  } else if (body !== undefined) {
    (init.headers as Record<string, string>)['Content-Type'] = 'application/json';
    init.body = JSON.stringify(body);
  }
  const resp = await fetch(`/api/v1${path}`, init);
  if (!resp.ok) {
    const raw = await resp.text();
    let problem: { title?: string; code?: string; data?: Record<string, unknown> | null };
    try {
      problem = JSON.parse(raw);
    } catch {
      problem = { title: raw.slice(0, 200) || `HTTP ${resp.status}` };
    }
    const login = problem.data?.login;
    if (resp.status === 401 && problem.code === 'login_required' && typeof login === 'string') {
      window.location.href = `${login}?next=${encodeURIComponent(location.pathname + location.search + location.hash)}`;
      return new Promise<T>(() => {});
    }
    throw new ApiError(resp.status, problem);
  }
  const text = await resp.text();
  return (text ? JSON.parse(text) : null) as T;
}

export const get = <T = unknown>(path: string) => api<T>('GET', path);
export const post = <T = unknown>(path: string, body: unknown = {}) => api<T>('POST', path, body);

export interface Me {
  user: string;
  groups: string[];
  roles: string[];
  /** oauth: signed in to this server (outside an app), so it can sign out */
  login?: string;
  workspace?: { name?: string; host?: string } | null;
}

export interface Agent {
  agent_id: string;
  name: string;
  description?: string | null;
  build_type: 'skill' | 'code' | 'no_code';
  owner: string;
  lifecycle: 'registered' | 'production' | 'archived';
  latest_version?: string | null;
  production_version?: string | null;
  last_validation?: string | null;
  last_review?: 'pass' | 'warn' | 'fail' | null;
  pending_gates?: number;
  updated_at?: string | null;
  scope?: 'personal' | 'team' | null;
  project_id?: string | null;
}

export interface Page<T> {
  items: T[];
}

export interface AgentDetail extends Agent {
  owner_group?: string | null;
  approvers: string[];
  collaborators: string[];
  service_criticality: string;
  data_sensitivity: string;
  security_level: string;
  target_workspace?: string | null;
  /** the policy the agent follows (the one chosen, else its project's default) */
  policy?: string | null;
}

export interface Version {
  version: string;
  status: 'registered' | 'production' | 'retired';
  note?: string | null;
  registered_by?: string | null;
  created_at: string;
  git_url?: string | null;
  source_sha256?: string | null;
}

export interface Gate {
  gate_id: string;
  agent_id: string;
  version: string;
  action?: 'deploy' | 'archive';
  requester: string;
  requested_at: string;
  upgrade_type?: string | null;
  decision: 'validating' | 'pending_approval' | 'approved' | 'rejected' | 'canceled';
  deployment_status?: 'running' | 'succeeded' | 'failed' | null;
  decision_reason?: string | null;
  review_verdict?: 'pass' | 'warn' | 'fail' | null;
  approvers: string[];
  plan?: { why?: string } | null;
}

export interface EvaluationRun {
  validation_run_id: string;
  version: string;
  status: string;
  failure_reason?: string | null;
  started_at?: string | null;
  ended_at?: string | null;
}

export interface Deployment {
  deployment_id: string;
  version: string;
  environment: 'dev' | 'production';
  app_name?: string | null;
  app_url?: string | null;
  status: 'running' | 'succeeded' | 'failed';
  target?: string | null;
  error?: string | null;
  started_at: string;
}

export interface AgentEvent {
  event_id: string;
  version?: string | null;
  event_type: string;
  actor: string;
  at: string;
}

export interface AgentWorkspace {
  workspace_path: string;
  folder_url?: string | null;
  open_url?: string | null;
}

export interface OwnerChange {
  owner?: { before?: string | null; after?: string | null } | null;
  approvers?: { before?: string[]; after?: string[] } | null;
  version?: string | null;
  proposed_by?: string | null;
}

/** The default policy and the server settings, merged the way the old console did (admins only; others get null). */
export type Settings = Record<string, unknown> & {
  approvers_required?: boolean;
  security_levels?: string[];
  workspaces?: Record<string, { roles?: string[]; host?: string }>;
  roles?: Record<string, string | { workspace: string } | (string | { workspace: string })[]>;
  default_target?: string | null;
};

export async function loadSettings(): Promise<Settings | null> {
  const [rules, settings] = await Promise.all([
    get<{ policy: Settings }>('/admin/policies/current').then((p) => p.policy).catch(() => null),
    get<Settings>('/admin/settings').catch(() => null),
  ]);
  return rules || settings ? { ...(rules || {}), ...(settings || {}) } : null;
}

/** The production workspaces (role prod; the older name target is read too). */
export function prodWorkspaces(pol: Settings | null): string[] {
  if (!pol) return [];
  const role = (r: string) => (r === 'target' ? 'prod' : r);
  const names = Object.keys(pol.workspaces || {});
  if (pol.roles) {
    const items = Object.entries(pol.roles).filter(([r]) => role(r) === 'prod').flatMap(([, v]) => ([] as (string | { workspace: string })[]).concat(v));
    return items.map((i) => (typeof i === 'string' ? i : i.workspace)).filter((n) => names.includes(n));
  }
  return names.filter((n) => (pol.workspaces?.[n].roles || []).map(role).includes('prod'));
}

export interface TraceLink {
  env: 'prod' | 'dev';
  experiment: string;
  experiment_id?: string | null;
  url?: string | null;
}

export interface UsageTotals {
  requests: number;
  input_tokens: number;
  output_tokens: number;
  cache_read_tokens: number;
  users: number;
  errors: number;
  p50_ms?: number | null;
  p90_ms?: number | null;
  without_tokens: number;
}

export interface UsageDay {
  day: string;
  env: string;
  requests: number;
  input_tokens: number;
  output_tokens: number;
  cache_read_tokens: number;
  errors: number;
}

export interface AgentUsage {
  agent_id: string;
  days: number;
  totals: UsageTotals;
  daily: UsageDay[];
}

export interface UsageRow {
  key: string;
  env?: string | null;
  requests: number;
  input_tokens: number;
  output_tokens: number;
  cache_read_tokens: number;
  users: number;
  errors: number;
  last_request?: string | null;
}
