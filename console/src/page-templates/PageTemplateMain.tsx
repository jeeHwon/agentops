import type { ReactNode } from 'react';

export interface PageTemplateMainProps {
  children: ReactNode;
}

/**
 * The workspace shell's content card. The page templates render no frame of their own, so a host
 * application that already draws one around its main area gets a single card.
 */
export function PageTemplateMain({ children }: PageTemplateMainProps): JSX.Element {
  return (
    <main
      css={{
        backgroundColor: 'var(--db-surface-base)',
        border: '1px solid var(--db-border-base)',
        borderRadius: 'var(--db-shape-container-large)',
        display: 'flex',
        flex: 1,
        flexDirection: 'column',
        margin: '0 var(--db-space-2) var(--db-space-2) 0',
        minHeight: 0,
        minWidth: 0,
        overflow: 'hidden',
      }}
    >
      {children}
    </main>
  );
}
