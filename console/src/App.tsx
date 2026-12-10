import {
  BookIcon,
  ChartLineIcon,
  DropdownMenu,
  FolderIcon,
  GavelIcon,
  RobotIcon,
  SendIcon,
  SparkleIcon,
  Typography,
  UploadIcon,
} from '@databricks/design-system';
import { useEffect, useState } from 'react';

import { get, type Me } from './api';
import { AgentDetailPage } from './pages/AgentDetail';
import { AgentsPage } from './pages/Agents';
import { GateDetailPage } from './pages/GateDetail';
import { GatesPage } from './pages/Gates';
import { GenieCheckPage } from './pages/GenieCheck';
import { GuidePage } from './pages/Guide';
import { MonitorPage } from './pages/Monitor';
import { NewAgentPage } from './pages/NewAgent';
import { PolicyPage } from './pages/Policy';
import { ProjectDetailPage, ProjectsPage } from './pages/Projects';
import { RegisterPage } from './pages/Register';
import { NotFound } from './pages/NotFound';
import { PageTemplateMain } from './page-templates/PageTemplateMain';
import { WorkspaceShell, type WorkspaceShellNavigationItem } from './page-templates/workspace-shell';
import { go, useRoute } from './router';

const NAVIGATION: WorkspaceShellNavigationItem[] = [
  { id: 'agents', label: '에이전트', icon: <RobotIcon /> },
  { id: 'projects', label: '프로젝트', icon: <FolderIcon /> },
  { id: 'gates', label: '배포 요청', icon: <SendIcon /> },
  { id: 'register', label: '에이전트 등록', icon: <UploadIcon />, group: '도구' },
  { id: 'genie', label: 'Genie 점검', icon: <SparkleIcon />, group: '도구' },
  { id: 'policy', label: '정책', icon: <GavelIcon />, group: '관리' },
  { id: 'monitor', label: '운영 현황', icon: <ChartLineIcon />, group: '관리' },
  { id: 'guide', label: '가이드', icon: <BookIcon />, group: '_footer' },
];

function workspaceLabel(me: Me | null): string {
  const ws = me?.workspace;
  if (!ws) return 'aops';
  if (ws.name && ws.name !== 'home') return ws.name;
  try {
    return new URL(ws.host || '').hostname.split('.')[0];
  } catch {
    return 'aops';
  }
}

const ROLE: Record<string, string> = { developer: '개발자', approver: '승인자', admin: '관리자' };

async function signOut(): Promise<void> {
  await fetch('/auth/logout', { method: 'POST', credentials: 'same-origin' }).catch(() => null);
  window.location.href = '/auth/signed-out';
}

export function App(): JSX.Element {
  const route = useRoute();
  const [me, setMe] = useState<Me | null>(null);
  const [version, setVersion] = useState<{ aops: string; edition: string } | null>(null);
  const [toApprove, setToApprove] = useState(0);
  // requests waiting for me: read when the screen changes (an approval or a new request shows on the next move)
  useEffect(() => {
    get<{ items: unknown[] }>('/release-gates?to_approve=true').then((p) => setToApprove(p.items.length)).catch(() => setToApprove(0));
  }, [route.parts.join('/')]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    get<Me>('/meta/me').then(setMe).catch(() => setMe(null));
    get<{ aops: string; edition: string }>('/meta/version').then(setVersion).catch(() => setVersion(null));
  }, []);
  const userMenu = me && (
    <>
      <DropdownMenu.Label>{me.user}</DropdownMenu.Label>
      <DropdownMenu.Label>
        <Typography.Text color="secondary">{me.roles.map((r) => ROLE[r] || r).join(' · ')}</Typography.Text>
      </DropdownMenu.Label>
      {version && (
        <DropdownMenu.Label>
          <Typography.Text color="secondary">
            aops {version.aops} · {version.edition}
          </Typography.Text>
        </DropdownMenu.Label>
      )}
      {me.login === 'oauth' && (
        <>
          <DropdownMenu.Separator />
          <DropdownMenu.Item componentId="aops.user.logout" onClick={signOut}>
            로그아웃
          </DropdownMenu.Item>
        </>
      )}
    </>
  );
  const section = route.parts[0] || 'agents';

  return (
    <WorkspaceShell
      componentId="aops.shell"
      navigation={NAVIGATION.map((n) => (n.id === 'gates' ? { ...n, badge: toApprove } : n))}
      activeNavigationId={section === 'new' ? 'agents' : section === 'help' ? 'guide' : section}
      onNavigationChange={(id) => go(`#/${id}`)}
      navigationFooterGroup="_footer"
      onNewClick={() => go('#/new')}
      newLabel="새 에이전트"
      logo={<span css={{ fontWeight: 600, fontSize: 'var(--db-font-size-lg, 16px)' }}>aops</span>}
      workspaceName={workspaceLabel(me)}
      userName={me?.user}
      userMenu={userMenu}
      showSearch={false}
      height="100vh"
    >
      <PageTemplateMain>
        {section === 'agents' && !route.parts[1] ? (
          <AgentsPage />
        ) : section === 'agents' && route.parts[1] ? (
          <AgentDetailPage id={route.parts[1]} me={me} action={route.parts[2]} target={route.parts[3]} />
        ) : section === 'gates' && route.parts[1] ? (
          <GateDetailPage id={route.parts[1]} me={me} />
        ) : section === 'gates' ? (
          <GatesPage view={route.params.get('tab')} />
        ) : section === 'projects' && route.parts[1] ? (
          <ProjectDetailPage id={route.parts[1]} me={me} />
        ) : section === 'projects' ? (
          <ProjectsPage />
        ) : section === 'policy' ? (
          <PolicyPage me={me} name={route.params.get('name') || 'default'} tab={route.params.get('tab') || 'rules'} />
        ) : section === 'monitor' ? (
          <MonitorPage me={me} />
        ) : section === 'genie' ? (
          <GenieCheckPage key={route.params.get('space') || ''} space={route.params.get('space')} />
        ) : section === 'guide' || section === 'help' ? (
          <GuidePage tab={route.params.get('tab') || 'start'} />
        ) : section === 'register' ? (
          <RegisterPage key={route.params.toString()} agent={route.params.get('agent')} genie={!!route.params.get('genie')} path={route.params.get('path')} />
        ) : section === 'new' ? (
          <NewAgentPage key={route.params.get('project') || ''} me={me} project={route.params.get('project')} />
        ) : (
          <NotFound />
        )}
      </PageTemplateMain>
    </WorkspaceShell>
  );
}
