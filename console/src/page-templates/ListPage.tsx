import { ListPageContent, type ListPageContentProps } from '@databricks/design-system/layouts';

import { PageTemplateMain } from './PageTemplateMain';
import { WorkspaceShell, type WorkspaceShellProps } from './workspace-shell';

export interface ListPageProps extends ListPageContentProps {
  componentId: string;
  workspaceShell?: Omit<WorkspaceShellProps, 'componentId' | 'children'>;
}

export function ListPage({ workspaceShell, ...contentProps }: ListPageProps): JSX.Element {
  const content = <ListPageContent {...contentProps} />;

  if (!workspaceShell) {
    return content;
  }

  return (
    <WorkspaceShell componentId={`${contentProps.componentId}.workspace-shell`} {...workspaceShell}>
      <PageTemplateMain>{content}</PageTemplateMain>
    </WorkspaceShell>
  );
}
