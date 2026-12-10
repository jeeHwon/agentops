import { AppIcon, Button, NavListSidebar, PlusIcon, Tooltip, Typography } from '@databricks/design-system';

import type { ReactNode } from 'react';
import { useState } from 'react';

import { WorkspaceShellTopBar } from './workspace-shell-top-bar';

const EXPANDED_NAVIGATION_WIDTH = 'calc(var(--db-size-8) * 6.25)';
const COMPACT_MEDIA_QUERY = '@media (max-width: 767px)';

export interface WorkspaceShellNavigationItem {
  id: string;
  label: string;
  icon?: ReactNode;
  group?: string;
  active?: boolean;
  disabled?: boolean;
  /** aops: a count after the label (e.g. requests waiting for me); hidden when 0 */
  badge?: number;
}

export interface WorkspaceShellProps {
  componentId: string;
  children: ReactNode;
  navigation: readonly WorkspaceShellNavigationItem[];
  activeNavigationId?: string;
  onNavigationChange?: (id: string) => void;
  defaultNavigationCollapsed?: boolean;
  /** Defaults to zero to hide the sidebar; pass a positive width to keep an icon rail. */
  collapsedNavigationWidth?: number | string;
  expandedNavigationWidth?: number | string;
  onNavigationCollapseChange?: (collapsed: boolean) => void;
  workspaceName: string;
  workspaceIcon?: ReactNode;
  cloudName?: string;
  userName?: string;
  userAvatar?: ReactNode;
  environmentLabel?: ReactNode;
  logo?: ReactNode;
  logoAdditionalElement?: ReactNode;
  showSearch?: boolean;
  search?: ReactNode;
  onGenieClick?: () => void;
  searchPlaceholder?: string;
  onSearchSubmit?: (query: string) => void;
  onSearchClick?: () => void;
  onNewClick?: () => void;
  /** The label of the New button (aops: 새 에이전트). */
  newLabel?: string;
  onWorkspaceClick?: () => void;
  onUserClick?: () => void;
  /** aops: the items of a menu under the avatar. */
  userMenu?: ReactNode;
  onAssistantClick?: () => void;
  onAppSwitcherClick?: () => void;
  navigationFooterGroup?: string;
  height?: number | string;
}

interface RenderNavigationItemsOptions {
  items: readonly WorkspaceShellNavigationItem[];
  componentId: string;
  activeNavigationId?: string;
  collapsed: boolean;
  railCollapsed: boolean;
  compactMediaQuery: string;
  onNavigationChange: (id: string) => void;
}

function renderNavigationItems({
  items,
  componentId,
  activeNavigationId,
  collapsed,
  railCollapsed,
  compactMediaQuery,
  onNavigationChange,
}: RenderNavigationItemsOptions): ReactNode {
  return items.map((item, index) => {
    const isActive = activeNavigationId === item.id;
    // aops: a group whose name starts with '_' (the footer) shows no heading
    const showGroup = item.group !== undefined && !item.group.startsWith('_') && item.group !== items[index - 1]?.group;
    const navigationButton = (
      <Button
        aria-current={isActive ? 'page' : undefined}
        aria-label={item.label}
        block
        componentId={`${componentId}.navigation.item`}
        disabled={item.disabled}
        onClick={() => {
          if (!item.disabled) {
            onNavigationChange(item.id);
          }
        }}
        type="tertiary"
      >
        <span
          css={{
            alignItems: 'center',
            display: 'flex',
            gap: 'var(--db-space-2)',
            insetInlineEnd: collapsed ? 0 : 'var(--db-space-2)',
            insetInlineStart: collapsed ? 0 : 'var(--db-space-2)',
            justifyContent: collapsed ? 'center' : 'flex-start',
            minWidth: 0,
            overflow: 'hidden',
            pointerEvents: 'none',
            position: 'absolute',
            [compactMediaQuery]: {
              insetInlineEnd: 'var(--db-space-2)',
              insetInlineStart: 'var(--db-space-2)',
              justifyContent: 'flex-start',
            },
          }}
        >
          <span
            css={{
              color: isActive
                ? 'var(--legacy-color-action-danger-default-text-default)'
                : 'var(--legacy-color-action-default-icon-default)',
              display: 'inline-flex',
              flexShrink: 0,
            }}
          >
            {item.icon ?? <AppIcon />}
          </span>
          <span
            css={{
              display: collapsed ? 'none' : 'block',
              minWidth: 0,
              overflow: 'hidden',
              textAlign: 'left',
              textOverflow: 'ellipsis',
              whiteSpace: 'nowrap',
              [compactMediaQuery]: {
                display: 'block',
              },
            }}
          >
            <Typography.Text bold={isActive} color="primary" size="md">
              {item.label}
            </Typography.Text>
          </span>
          {!!item.badge && (
            <span
              aria-label={`${item.badge}건`}
              css={{
                display: collapsed ? 'none' : 'inline-flex',
                marginInlineStart: 'auto',
                padding: '0 var(--db-space-1)',
                borderRadius: 'var(--db-shape-control)',
                background: 'var(--db-dialog-combobox-count-badge-surface)',
                color: 'var(--db-nav-list-badge-text)',
                fontSize: 'var(--db-nav-list-badge-font-size)',
                [compactMediaQuery]: { display: 'inline-flex' },
              }}
            >
              {item.badge}
            </span>
          )}
        </span>
      </Button>
    );

    return (
      <div key={item.id}>
        {showGroup && (
          <div
            aria-hidden={railCollapsed}
            css={{
              display: 'grid',
              gridTemplateRows: railCollapsed ? '0fr' : '1fr',
              opacity: railCollapsed ? 0 : 1,
              transition: [
                'grid-template-rows var(--db-nav-list-sidebar-transition-duration) linear',
                'opacity var(--db-nav-list-sidebar-transition-duration) linear',
              ].join(', '),
              '@media (prefers-reduced-motion: reduce)': { transition: 'none' },
            }}
          >
            <div css={{ minHeight: 0, overflow: 'hidden' }}>
              <div
                css={{
                  paddingInline: 'var(--db-space-2)',
                  paddingBottom: 'var(--db-space-1)',
                  paddingTop: 'var(--db-space-4)',
                }}
              >
                <Typography.Text size="sm" color="secondary">
                  {item.group}
                </Typography.Text>
              </div>
            </div>
          </div>
        )}
        <div
          css={{
            borderRadius: 'var(--db-shape-control)',
            ...(isActive ? { backgroundColor: 'var(--db-accent-surface-subtle)' } : undefined),
          }}
        >
          {item.disabled ? (
            navigationButton
          ) : (
            <Tooltip componentId={`${componentId}.navigation.tooltip`} content={item.label} side="right">
              {navigationButton}
            </Tooltip>
          )}
        </div>
      </div>
    );
  });
}

export function WorkspaceShell({
  componentId,
  children,
  navigation,
  activeNavigationId,
  onNavigationChange,
  defaultNavigationCollapsed = false,
  collapsedNavigationWidth = 0,
  expandedNavigationWidth = EXPANDED_NAVIGATION_WIDTH,
  onNavigationCollapseChange,
  workspaceName,
  workspaceIcon,
  cloudName = 'AWS',
  userName = 'Account',
  userAvatar,
  environmentLabel,
  logo,
  logoAdditionalElement,
  showSearch,
  search,
  onGenieClick,
  searchPlaceholder = 'Search data, notebooks, recents, and more...',
  onSearchSubmit,
  onSearchClick,
  onNewClick,
  newLabel = 'New',
  onWorkspaceClick,
  onUserClick,
  userMenu,
  onAssistantClick,
  onAppSwitcherClick,
  navigationFooterGroup,
  height = '100dvh',
}: WorkspaceShellProps): JSX.Element {
  const firstActiveNavigationId =
    navigation.find((item) => item.active)?.id ?? navigation.find((item) => !item.disabled)?.id;
  const [uncontrolledActiveNavigationId, setUncontrolledActiveNavigationId] = useState<string | undefined>(
    activeNavigationId ?? firstActiveNavigationId,
  );
  const [navigationCollapsed, setNavigationCollapsed] = useState(defaultNavigationCollapsed);
  const [mobileNavigationOpen, setMobileNavigationOpen] = useState(false);
  const selectedNavigationId =
    activeNavigationId ??
    (navigation.some((item) => item.id === uncontrolledActiveNavigationId)
      ? uncontrolledActiveNavigationId
      : firstActiveNavigationId);

  const handleNavigationChange = (id: string): void => {
    setUncontrolledActiveNavigationId(id);
    setMobileNavigationOpen(false);
    onNavigationChange?.(id);
  };

  const mainNavigation = navigationFooterGroup
    ? navigation.filter((item) => item.group !== navigationFooterGroup)
    : navigation;
  const footerNavigation = navigationFooterGroup
    ? navigation.filter((item) => item.group === navigationFooterGroup)
    : [];
  const compactMediaQuery = COMPACT_MEDIA_QUERY;

  return (
    <div
      css={{
        colorScheme: 'light',
        display: 'flex',
        flexDirection: 'column',
        height,
        maxWidth: '100%',
        minHeight: 0,
        overflow: 'hidden',
        width: '100%',
        '.du-bois-dark &': { colorScheme: 'dark' },
        '&.du-bois-dark': { colorScheme: 'dark' },
      }}
    >
      <WorkspaceShellTopBar
        componentId={componentId}
        mobileNavigationOpen={mobileNavigationOpen}
        navigationCollapsed={navigationCollapsed}
        onAppSwitcherClick={onAppSwitcherClick}
        onAssistantClick={onAssistantClick}
        onMobileNavigationOpenChange={setMobileNavigationOpen}
        onNavigationCollapsedChange={(collapsed) => {
          setNavigationCollapsed(collapsed);
          onNavigationCollapseChange?.(collapsed);
        }}
        onSearchClick={onSearchClick}
        onSearchSubmit={onSearchSubmit}
        onUserClick={onUserClick}
        userMenu={userMenu}
        onWorkspaceClick={onWorkspaceClick}
        searchPlaceholder={searchPlaceholder}
        environmentLabel={environmentLabel}
        logo={logo}
        logoAdditionalElement={logoAdditionalElement}
        showSearch={showSearch}
        search={search}
        onGenieClick={onGenieClick}
        userAvatar={userAvatar}
        userName={userName}
        workspaceIcon={workspaceIcon}
        workspaceName={workspaceName}
        cloudName={cloudName}
      />

      <div
        css={{
          backgroundColor: 'var(--db-surface-subtle)',
          display: 'flex',
          flex: 1,
          minHeight: 0,
          minWidth: 0,
          overflow: 'hidden',
          position: 'relative',
        }}
      >
        <NavListSidebar
          collapsed={navigationCollapsed && !mobileNavigationOpen}
          collapsedWidth={collapsedNavigationWidth}
          componentId={`${componentId}.navigation`}
          expandedWidth={expandedNavigationWidth}
          id={`${componentId}-navigation`}
          showToggle={false}
          css={{
            backgroundColor: 'var(--db-surface-subtle)',
            borderInlineEnd: 0,
            display: 'flex',
            flexDirection: 'column',
            [compactMediaQuery]: {
              bottom: 0,
              display: mobileNavigationOpen ? 'flex' : 'none',
              left: 0,
              position: 'absolute',
              top: 0,
              width: expandedNavigationWidth,
              zIndex: 1,
            },
          }}
        >
          {({ collapsed, showExpandedContent }) => {
            const navigationContentCollapsed = !showExpandedContent;

            return (
              <nav
                aria-label="Workspace navigation"
                css={{
                  backgroundColor: 'var(--db-surface-subtle)',
                  boxSizing: 'border-box',
                  display: 'flex',
                  flex: 1,
                  flexDirection: 'column',
                  minHeight: 0,
                  minWidth: 0,
                  overflow: 'hidden',
                  width: '100%',
                }}
              >
                <div
                  css={{
                    display: 'flex',
                    flex: 1,
                    flexDirection: 'column',
                    gap: 0,
                    minHeight: 0,
                    overflowX: 'hidden',
                    overflowY: 'auto',
                    scrollbarWidth: 'none',
                    '&::-webkit-scrollbar': { display: 'none' },
                  }}
                >
                  {onNewClick && (
                    <div
                      css={{
                        backgroundColor: 'var(--legacy-color-action-danger-default-background-hover)',
                        border: '1px solid var(--legacy-color-action-danger-default-background-press)',
                        borderRadius: 'var(--db-shape-container-small)',
                        flexShrink: 0,
                        marginBottom: 'var(--db-space-2)',
                        padding: 'calc(var(--db-space-1) * 0.75)',
                      }}
                    >
                      <Tooltip componentId={`${componentId}.new.tooltip`} content={newLabel} side="right">
                        <Button
                          aria-label={newLabel}
                          block
                          componentId={`${componentId}.new`}
                          onClick={onNewClick}
                          type="tertiary"
                        >
                          <span
                            css={{
                              alignItems: 'center',
                              display: 'flex',
                              gap: 'var(--db-space-2)',
                              insetInlineEnd: navigationContentCollapsed ? 0 : 'var(--db-space-2)',
                              insetInlineStart: navigationContentCollapsed ? 0 : 'var(--db-space-2)',
                              justifyContent: navigationContentCollapsed ? 'center' : 'flex-start',
                              pointerEvents: 'none',
                              position: 'absolute',
                              [`${compactMediaQuery}`]: {
                                insetInlineEnd: 'var(--db-space-2)',
                                insetInlineStart: 'var(--db-space-2)',
                                justifyContent: 'flex-start',
                              },
                            }}
                          >
                            <span
                              css={{
                                color: 'var(--legacy-color-action-danger-default-text-default)',
                                display: 'inline-flex',
                              }}
                            >
                              <PlusIcon />
                            </span>
                            <span
                              css={{
                                display: navigationContentCollapsed ? 'none' : 'block',
                                [`${compactMediaQuery}`]: { display: 'block' },
                              }}
                            >
                              <Typography.Text bold color="primary" size="md">
                                {newLabel}
                              </Typography.Text>
                            </span>
                          </span>
                        </Button>
                      </Tooltip>
                    </div>
                  )}
                  {renderNavigationItems({
                    items: mainNavigation,
                    componentId,
                    activeNavigationId: selectedNavigationId,
                    collapsed: navigationContentCollapsed,
                    railCollapsed: collapsed,
                    compactMediaQuery,
                    onNavigationChange: handleNavigationChange,
                  })}
                </div>

                {footerNavigation.length > 0 && (
                  <div
                    css={{
                      display: 'flex',
                      flexDirection: 'column',
                      gap: 'var(--db-space-1)',
                      marginTop: 'var(--db-space-4)',
                      minHeight: 0,
                      overflowX: 'hidden',
                      overflowY: 'auto',
                    }}
                  >
                    {renderNavigationItems({
                      items: footerNavigation,
                      componentId,
                      activeNavigationId: selectedNavigationId,
                      collapsed: navigationContentCollapsed,
                      railCollapsed: collapsed,
                      compactMediaQuery,
                      onNavigationChange: handleNavigationChange,
                    })}
                  </div>
                )}
              </nav>
            );
          }}
        </NavListSidebar>

        <div
          css={{
            display: 'flex',
            flex: 1,
            flexDirection: 'column',
            minHeight: 0,
            minWidth: 0,
            overflow: 'hidden',
            [`${compactMediaQuery}`]: { display: mobileNavigationOpen ? 'none' : 'flex' },
          }}
        >
          {children}
        </div>
      </div>
    </div>
  );
}
