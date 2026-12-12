import { useState, type CSSProperties } from 'react';
import {
  ActionIcon, AppShell, Burger, Button, Collapse, Group, Menu, Select, Text, Tooltip, UnstyledButton, useComputedColorScheme,
  useMantineColorScheme,
} from '@mantine/core';
import { useHotkeys, useLocalStorage } from '@mantine/hooks';
import { spotlight } from '@mantine/spotlight';
import {
  IconChevronDown, IconKeyboard, IconKey, IconLayoutList, IconLogout, IconMoon, IconSearch, IconSun, IconUserCircle,
} from '@tabler/icons-react';
import { Link, Outlet, useLocation } from 'react-router';
import { useTranslation } from 'react-i18next';
import { CommandPalette } from './CommandPalette';
import { HotkeysHelp } from './HotkeysHelp';
import { buildNavigation, isNavActive } from './navModel';
import { SessionTimeoutDialog } from './SessionTimeoutDialog';
import { useDensity } from './preferences';
import { useSession } from './session-context';
import { usePermissions } from '@/shared/hooks/usePermissions';
import { ErrorBoundary } from '@/shared/components/ErrorBoundary';
import { DemoBanner } from '@/shared/components/DemoBanner';
import { OfflineBanner, ServerWakeBanner } from '@/shared/components/Banners';
import './shell.css';

const HEADER_H = 52;
const DEMO_BANNER_H = 40;

export function Shell() {
  const { t } = useTranslation();
  const { me, logout, switchCompany } = useSession();
  const { permissions } = usePermissions();
  const loc = useLocation();
  const [navOpen, setNavOpen] = useState(false);
  const [helpOpen, setHelpOpen] = useState(false);
  const { setColorScheme } = useMantineColorScheme();
  const scheme = useComputedColorScheme('light');
  const { density, toggle: toggleDensity } = useDensity();
  const [closedGroups, setClosedGroups] = useLocalStorage<string[]>({ key: 'erp-nav-closed', defaultValue: [] });

  useHotkeys([['shift+?', () => setHelpOpen(true)]]);

  const sections = buildNavigation(permissions);
  const demo = me.is_demo;
  const multiCompany = me.companies.length > 1 && !demo;

  return (
    <AppShell
      header={{ height: demo ? HEADER_H + DEMO_BANNER_H : HEADER_H }}
      navbar={{ width: 232, breakpoint: 'md', collapsed: { mobile: !navOpen } }}
      padding={0}
      style={demo ? ({ '--erp-header-h': `${HEADER_H + DEMO_BANNER_H}px` } as CSSProperties) : undefined}
    >
      <a href="#main" className="erp-skip-link">{t('nav.skip')}</a>
      <AppShell.Header component="header" role="banner" className="erp-header">
        {demo && <DemoBanner height={DEMO_BANNER_H} onExit={() => void logout()} />}
        <Group h={HEADER_H} px="md" gap="md" wrap="nowrap" justify="space-between">
          <Group gap="sm" wrap="nowrap">
            <Burger opened={navOpen} onClick={() => setNavOpen((o) => !o)} hiddenFrom="md" size="sm" aria-label={t('nav.toggleMenu')} />
            <Text component={Link} to="/" fw={700} fz="lg" style={{ textDecoration: 'none', color: 'var(--erp-primary)' }}>
              ERP
            </Text>
            {multiCompany && (
              <Select
                aria-label={t('header.company')}
                data={me.companies.map((c) => ({ value: c.id, label: c.name }))}
                value={me.active_company.id}
                onChange={(v) => v && v !== me.active_company.id && void switchCompany(v)}
                allowDeselect={false}
                w={{ base: 140, sm: 240 }}
              />
            )}
          </Group>
          <div role="search" style={{ flex: 1, maxWidth: 440 }}>
            <Button variant="default" fullWidth justify="space-between" onClick={() => spotlight.open()} leftSection={<IconSearch size={16} aria-hidden />} rightSection={<kbd className="erp-kbd">Ctrl K</kbd>} aria-keyshortcuts="Control+K" visibleFrom="sm" style={{ color: 'var(--erp-text-dim)', fontWeight: 400 }}>
              {t('header.search')}
            </Button>
            <ActionIcon hiddenFrom="sm" aria-label={t('header.search')} onClick={() => spotlight.open()}>
              <IconSearch size={20} />
            </ActionIcon>
          </div>
          <Group gap={4} wrap="nowrap">
            <Tooltip label={t('header.shortcuts')}>
              <ActionIcon aria-label={t('header.shortcuts')} onClick={() => setHelpOpen(true)} visibleFrom="sm"><IconKeyboard size={20} /></ActionIcon>
            </Tooltip>
            <Tooltip label={density === 'compact' ? t('header.densityNormal') : t('header.densityCompact')}>
              <ActionIcon aria-label={density === 'compact' ? t('header.densityNormal') : t('header.densityCompact')} aria-pressed={density === 'compact'} onClick={toggleDensity} visibleFrom="sm">
                <IconLayoutList size={20} />
              </ActionIcon>
            </Tooltip>
            <Tooltip label={scheme === 'dark' ? t('header.lightMode') : t('header.darkMode')}>
              <ActionIcon aria-label={scheme === 'dark' ? t('header.lightMode') : t('header.darkMode')} onClick={() => setColorScheme(scheme === 'dark' ? 'light' : 'dark')}>
                {scheme === 'dark' ? <IconSun size={20} /> : <IconMoon size={20} />}
              </ActionIcon>
            </Tooltip>
            <Menu position="bottom-end">
              <Menu.Target>
                <Button variant="subtle" color="gray" leftSection={<IconUserCircle size={20} aria-hidden />} rightSection={<IconChevronDown size={14} aria-hidden />} aria-label={t('header.userMenu', { name: me.user.name })}>
                  <Text component="span" visibleFrom="sm" size="sm">{me.user.name}</Text>
                </Button>
              </Menu.Target>
              <Menu.Dropdown>
                <Menu.Label>{me.active_company.name}</Menu.Label>
                {!demo && <Menu.Item component={Link} to="/account/password" leftSection={<IconKey size={16} />}>{t('header.changePassword')}</Menu.Item>}
                <Menu.Item leftSection={<IconKeyboard size={16} />} onClick={() => setHelpOpen(true)}>{t('header.shortcuts')}</Menu.Item>
                {multiCompany && <Menu.Label>{t('header.sharedCompanyNote')}</Menu.Label>}
                <Menu.Divider />
                <Menu.Item color="red" leftSection={<IconLogout size={16} />} onClick={() => void logout()}>{demo ? t('header.demoExit') : t('actions.logout')}</Menu.Item>
              </Menu.Dropdown>
            </Menu>
          </Group>
        </Group>
      </AppShell.Header>

      <AppShell.Navbar component="div" className="erp-nav" p="xs">
        <nav aria-label={t('nav.main')}>
          {sections.map((s) => {
            const open = !closedGroups.includes(s.id);
            const gid = `nav-group-${s.id}`;
            return (
              <div key={s.id} className="erp-nav-group">
                <UnstyledButton className="erp-nav-group-btn" aria-expanded={open} aria-controls={gid} onClick={() => setClosedGroups(open ? [...closedGroups, s.id] : closedGroups.filter((g) => g !== s.id))}>
                  <span>{t(s.labelKey)}</span>
                  <IconChevronDown size={14} aria-hidden style={{ transform: open ? undefined : 'rotate(-90deg)' }} />
                </UnstyledButton>
                <Collapse in={open} id={gid}>
                  <ul className="erp-nav-list">
                    {s.items.map((i) => {
                      const Icon = i.icon;
                      return (
                        <li key={i.id}>
                          <Link to={i.to} className={isNavActive(i.to, loc.pathname, loc.search) ? 'erp-nav-link active' : 'erp-nav-link'} aria-current={isNavActive(i.to, loc.pathname, loc.search) ? 'page' : undefined} onClick={() => setNavOpen(false)}>
                            <Icon size={18} aria-hidden />
                            <span>{t(i.labelKey)}</span>
                          </Link>
                        </li>
                      );
                    })}
                  </ul>
                </Collapse>
              </div>
            );
          })}
        </nav>
      </AppShell.Navbar>

      <AppShell.Main id="main" tabIndex={-1} className="erp-main">
        <ServerWakeBanner />
        <OfflineBanner />
        <div className="erp-content">
          <ErrorBoundary>
            <Outlet />
          </ErrorBoundary>
        </div>
      </AppShell.Main>
      <CommandPalette />
      <HotkeysHelp opened={helpOpen} onClose={() => setHelpOpen(false)} />
      <SessionTimeoutDialog />
    </AppShell>
  );
}
