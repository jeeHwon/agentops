import {
  AppIcon,
  Avatar,
  Button,
  ChevronDownIcon,
  CloseIcon,
  DropdownMenu,
  GenieCodeIcon,
  Input,
  type InputRef,
  OverflowIcon,
  SearchIcon,
  SidebarClosedIcon,
  SidebarOpenIcon,
  Tooltip,
  Typography,
} from '@databricks/design-system';

import type { ReactNode } from 'react';
import { useEffect, useRef, useState } from 'react';

const COMPACT_MEDIA_QUERY = '@media (max-width: 767px)';
const TABLET_MEDIA_QUERY = '@media (max-width: 1199px)';

export interface WorkspaceShellTopBarProps {
  componentId: string;
  workspaceName: string;
  workspaceIcon?: ReactNode;
  cloudName?: string;
  userName?: string;
  userAvatar?: ReactNode;
  /** Logo supplied by the host application. */
  logo?: ReactNode;
  /** Optional branding beside the logo. */
  logoAdditionalElement?: ReactNode;
  /** Optional badge supplied by the host application. */
  environmentLabel?: ReactNode;
  /** Defaults to showing search when a search callback or custom search is supplied. */
  showSearch?: boolean;
  /** Replaces the default search control. */
  search?: ReactNode;
  searchPlaceholder?: string;
  navigationCollapsed: boolean;
  mobileNavigationOpen: boolean;
  onNavigationCollapsedChange: (collapsed: boolean) => void;
  onMobileNavigationOpenChange: (open: boolean) => void;
  onSearchSubmit?: (query: string) => void;
  onSearchClick?: () => void;
  onWorkspaceClick?: () => void;
  onUserClick?: () => void;
  /** aops: the items of a menu under the avatar (DropdownMenu items); replaces onUserClick. */
  userMenu?: ReactNode;
  onGenieClick?: () => void;
  /** @deprecated Use onGenieClick. */
  onAssistantClick?: () => void;
  onAppSwitcherClick?: () => void;
}

export function WorkspaceShellTopBar({
  componentId,
  workspaceName,
  workspaceIcon,
  cloudName = 'AWS',
  userName = 'Account',
  userAvatar,
  logo,
  logoAdditionalElement,
  environmentLabel,
  showSearch,
  search,
  searchPlaceholder = 'Search data, notebooks, recents, and more...',
  navigationCollapsed,
  mobileNavigationOpen,
  onNavigationCollapsedChange,
  onMobileNavigationOpenChange,
  onSearchSubmit,
  onSearchClick,
  onWorkspaceClick,
  onUserClick,
  userMenu,
  onGenieClick,
  onAssistantClick,
  onAppSwitcherClick,
}: WorkspaceShellTopBarProps): JSX.Element {
  const [searchQuery, setSearchQuery] = useState('');
  const [mobileSearchOpen, setMobileSearchOpen] = useState(false);
  const searchInputRef = useRef<InputRef>(null);
  const mobileSearchButtonRef = useRef<HTMLButtonElement>(null);
  const restoreSearchFocus = useRef(false);
  const closeMobileSearch = (): void => {
    restoreSearchFocus.current = true;
    setMobileSearchOpen(false);
  };
  const searchVisible = showSearch ?? Boolean(search || onSearchSubmit || onSearchClick);
  useEffect(() => {
    if (mobileSearchOpen && searchVisible) {
      searchInputRef.current?.focus();
    } else if (restoreSearchFocus.current && searchVisible) {
      mobileSearchButtonRef.current?.focus();
      restoreSearchFocus.current = false;
    }
  }, [mobileSearchOpen, searchVisible]);
  const genieClick = onGenieClick ?? onAssistantClick;
  const searchControl = search ?? (
    <Input
      aria-label="Search workspace"
      ref={searchInputRef}
      onKeyDown={(event) => {
        if (mobileSearchOpen && event.key === 'Escape') closeMobileSearch();
      }}
      componentId={`${componentId}.search`}
      name="workspace-search"
      onChange={(event) => setSearchQuery(event.target.value)}
      onClick={onSearchClick}
      onPressEnter={() => {
        onSearchSubmit?.(searchQuery);
        if (mobileSearchOpen) closeMobileSearch();
      }}
      placeholder={searchPlaceholder}
      prefix={<SearchIcon />}
      shouldPreventFormSubmission
      type="search"
      value={searchQuery}
    />
  );

  return (
    <header
      aria-label="Workspace header"
      css={{
        alignItems: 'center',
        backgroundColor: 'var(--db-surface-subtle)',
        boxSizing: 'border-box',
        display: 'grid',
        flexShrink: 0,
        gap: 'var(--db-space-3)',
        gridTemplateColumns: searchVisible
          ? 'minmax(max-content, 1fr) minmax(0, calc(var(--db-size-8) * 18)) minmax(max-content, 1fr)'
          : 'minmax(0, 1fr) auto',
        height: 'var(--db-size-12)',
        minWidth: 0,
        paddingInline: 'var(--db-space-3)',
        width: '100%',
        [TABLET_MEDIA_QUERY]: {
          gridTemplateColumns: searchVisible ? 'auto minmax(0, 1fr) auto' : 'minmax(0, 1fr) auto',
        },
        [COMPACT_MEDIA_QUERY]: {
          gridTemplateColumns: mobileSearchOpen && searchVisible ? 'auto minmax(0, 1fr)' : 'minmax(0, 1fr) auto',
        },
      }}
    >
      <div css={{ alignItems: 'center', display: 'flex', gap: 'var(--db-space-3)', minWidth: 0 }}>
        <div css={{ flexShrink: 0, [COMPACT_MEDIA_QUERY]: { display: 'none' } }}>
          <Tooltip
            componentId={`${componentId}.navigation.tooltip`}
            content={navigationCollapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          >
            <Button
              aria-controls={`${componentId}-navigation`}
              aria-label={navigationCollapsed ? 'Expand sidebar' : 'Collapse sidebar'}
              aria-expanded={!navigationCollapsed}
              componentId={`${componentId}.navigation.toggle`}
              icon={
                <span css={{ color: 'var(--db-text-subtle)', display: 'inline-flex' }}>
                  {navigationCollapsed ? <SidebarClosedIcon /> : <SidebarOpenIcon />}
                </span>
              }
              onClick={() => onNavigationCollapsedChange(!navigationCollapsed)}
              type="tertiary"
            />
          </Tooltip>
        </div>
        <div css={{ display: 'none', flexShrink: 0, [COMPACT_MEDIA_QUERY]: { display: 'block' } }}>
          <Tooltip
            componentId={`${componentId}.navigation.mobileTooltip`}
            content={mobileNavigationOpen ? 'Close navigation' : 'Open navigation'}
          >
            <Button
              aria-controls={`${componentId}-navigation`}
              aria-label={mobileNavigationOpen ? 'Close navigation' : 'Open navigation'}
              aria-expanded={mobileNavigationOpen}
              componentId={`${componentId}.navigation.mobileToggle`}
              icon={
                <span css={{ color: 'var(--db-text-subtle)', display: 'inline-flex' }}>
                  {mobileNavigationOpen ? <SidebarOpenIcon /> : <SidebarClosedIcon />}
                </span>
              }
              onClick={() => onMobileNavigationOpenChange(!mobileNavigationOpen)}
              type="tertiary"
            />
          </Tooltip>
        </div>
        {logo && (
          <div
            css={{
              display: 'flex',
              flexShrink: 0,
              [COMPACT_MEDIA_QUERY]: { display: mobileSearchOpen && searchVisible ? 'none' : 'flex' },
            }}
          >
            {logo}
          </div>
        )}
        {(logoAdditionalElement || environmentLabel) && (
          <div
            css={{
              alignItems: 'center',
              display: 'flex',
              gap: 'var(--db-space-2)',
              maxWidth: 'calc(var(--db-size-8) * 6)',
              minWidth: 0,
              overflow: 'hidden',
              whiteSpace: 'nowrap',
              [TABLET_MEDIA_QUERY]: { display: 'none' },
            }}
          >
            {logoAdditionalElement}
            {environmentLabel}
          </div>
        )}
      </div>

      {searchVisible && (
        <div
          css={{
            alignItems: 'center',
            display: 'flex',
            gap: 'var(--db-space-1)',
            minWidth: 0,
            [COMPACT_MEDIA_QUERY]: { display: mobileSearchOpen ? 'flex' : 'none' },
          }}
        >
          <div css={{ flex: 1, minWidth: 0 }}>{searchControl}</div>
          <div css={{ display: 'none', [COMPACT_MEDIA_QUERY]: { display: 'block' } }}>
            <Tooltip componentId={`${componentId}.mobileSearch.close.tooltip`} content="Close workspace search">
              <Button
                aria-label="Close workspace search"
                componentId={`${componentId}.mobileSearch.close`}
                icon={<CloseIcon />}
                onClick={closeMobileSearch}
                type="tertiary"
              />
            </Tooltip>
          </div>
        </div>
      )}

      <div
        css={{
          alignItems: 'center',
          display: 'flex',
          gap: 'var(--db-space-2)',
          justifyContent: 'flex-end',
          minWidth: 'max-content',
          [COMPACT_MEDIA_QUERY]: { display: 'none' },
        }}
      >
        <Button
          aria-label={`${cloudName} workspace: ${workspaceName}`}
          componentId={`${componentId}.workspace`}
          disabled={!onWorkspaceClick}
          endIcon={
            <span css={{ color: 'var(--db-text-subtle)', display: 'inline-flex' }}>
              <ChevronDownIcon />
            </span>
          }
          icon={workspaceIcon}
          onClick={onWorkspaceClick}
          type="tertiary"
        >
          <span
            title={workspaceName}
            css={{
              display: 'block',
              maxWidth: 'calc(var(--db-size-8) * 6)',
              overflow: 'hidden',
              textOverflow: 'ellipsis',
              whiteSpace: 'nowrap',
              [TABLET_MEDIA_QUERY]: { maxWidth: 'calc(var(--db-size-8) * 4)' },
            }}
          >
            <Typography.Text color="primary">{workspaceName}</Typography.Text>
          </span>
        </Button>
        {genieClick && (
          <Tooltip componentId={`${componentId}.genie.tooltip`} content="Open Genie">
            <Button
              aria-label="Open Genie"
              componentId={`${componentId}.genie`}
              icon={<GenieCodeIcon color="ai" />}
              onClick={genieClick}
              type="tertiary"
            />
          </Tooltip>
        )}
        {onAppSwitcherClick && (
          <Tooltip componentId={`${componentId}.appSwitcher.tooltip`} content="Open app switcher">
            <Button
              aria-label="Open app switcher"
              componentId={`${componentId}.appSwitcher`}
              icon={
                <span css={{ color: 'var(--db-text-subtle)', display: 'inline-flex' }}>
                  <AppIcon />
                </span>
              }
              onClick={onAppSwitcherClick}
              type="tertiary"
            />
          </Tooltip>
        )}
        {userMenu ? (
          <DropdownMenu.Root>
            <DropdownMenu.Trigger asChild>
              <Button
                aria-label={`Profile options for ${userName}`}
                componentId={`${componentId}.user`}
                icon={userAvatar ?? <Avatar label={userName} size="sm" type="user" />}
                type="tertiary"
              />
            </DropdownMenu.Trigger>
            <DropdownMenu.Content align="end">{userMenu}</DropdownMenu.Content>
          </DropdownMenu.Root>
        ) : onUserClick ? (
          <Tooltip componentId={`${componentId}.user.tooltip`} content="Profile options">
            <Button
              aria-label={`Profile options for ${userName}`}
              componentId={`${componentId}.user`}
              icon={userAvatar ?? <Avatar label={userName} size="sm" type="user" />}
              onClick={onUserClick}
              type="tertiary"
            />
          </Tooltip>
        ) : (
          (userAvatar ?? <Avatar label={userName} size="sm" type="user" />)
        )}
      </div>

      <div
        css={{
          display: 'none',
          [COMPACT_MEDIA_QUERY]: {
            alignItems: 'center',
            display: mobileSearchOpen && searchVisible ? 'none' : 'flex',
            gap: 'var(--db-space-1)',
          },
        }}
      >
        {searchVisible && (
          <Tooltip componentId={`${componentId}.mobileSearch.tooltip`} content="Search workspace">
            <Button
              aria-label="Search workspace"
              componentId={`${componentId}.mobileSearch.open`}
              ref={mobileSearchButtonRef}
              icon={<SearchIcon />}
              onClick={() => {
                onSearchClick?.();
                if (search || onSearchSubmit) setMobileSearchOpen(true);
              }}
              type="tertiary"
            />
          </Tooltip>
        )}
        <DropdownMenu.Root>
          <DropdownMenu.Trigger asChild>
            <Button
              aria-label="Workspace actions"
              componentId={`${componentId}.mobileActions`}
              icon={<OverflowIcon />}
              type="tertiary"
            />
          </DropdownMenu.Trigger>
          <DropdownMenu.Content align="end">
            <DropdownMenu.Item
              componentId={`${componentId}.mobileActions.workspace`}
              disabled={!onWorkspaceClick}
              onSelect={onWorkspaceClick}
            >
              {workspaceName}
            </DropdownMenu.Item>
            {genieClick && (
              <DropdownMenu.Item componentId={`${componentId}.mobileActions.genie`} onSelect={genieClick}>
                Open Genie
              </DropdownMenu.Item>
            )}
            {onAppSwitcherClick && (
              <DropdownMenu.Item componentId={`${componentId}.mobileActions.appSwitcher`} onSelect={onAppSwitcherClick}>
                Open app switcher
              </DropdownMenu.Item>
            )}
            {onUserClick && (
              <DropdownMenu.Item componentId={`${componentId}.mobileActions.user`} onSelect={onUserClick}>
                Profile options for {userName}
              </DropdownMenu.Item>
            )}
          </DropdownMenu.Content>
        </DropdownMenu.Root>
      </div>
    </header>
  );
}
