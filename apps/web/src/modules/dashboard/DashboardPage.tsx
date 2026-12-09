import { Button, Group, Paper, SimpleGrid, Stack, Text, Title } from '@mantine/core';
import { IconPlus } from '@tabler/icons-react';
import { Link } from 'react-router';
import { useTranslation } from 'react-i18next';
import { useSession } from '@/app/session-context';
import { allowedCreateActions } from '@/app/navModel';
import { KpiCard } from '@/shared/components/KpiCard';
import { PageHeader } from '@/shared/components/PageHeader';
import { usePermissions } from '@/shared/hooks/usePermissions';

interface KpiDef {
  id: string;
  labelKey: string;
  permission: string;
}

/** KPIs previstos en F1 (docs/07 §7.2). El endpoint /dashboard llega con Informes: aquí son marcadores. */
const KPIS: KpiDef[] = [
  { id: 'sales_month', labelKey: 'dashboard.kpi.salesMonth', permission: 'reporting.dashboard.view' },
  { id: 'overdue', labelKey: 'dashboard.kpi.overdue', permission: 'sales.invoice.view' },
  { id: 'pending_orders', labelKey: 'dashboard.kpi.pendingOrders', permission: 'sales.order.view' },
  { id: 'no_stock', labelKey: 'dashboard.kpi.noStock', permission: 'inventory.stock.view' },
];

export function DashboardPage() {
  const { t } = useTranslation();
  const { me } = useSession();
  const { can, permissions } = usePermissions();
  const kpis = KPIS.filter((k) => can(k.permission));
  const quick = allowedCreateActions(permissions);

  return (
    <>
      <PageHeader title={t('dashboard.greeting', { name: me.user.name })} description={me.active_company.name} />
      <Stack gap="lg">
        {kpis.length > 0 ? (
          <SimpleGrid cols={{ base: 1, sm: 2, lg: 4 }} aria-label={t('dashboard.kpis')} component="section">
            {kpis.map((k) => (
              <KpiCard key={k.id} label={t(k.labelKey)} value="—" hint={t('dashboard.placeholder')} definition={t(`${k.labelKey}Def`)} />
            ))}
          </SimpleGrid>
        ) : (
          <Paper p="lg">
            <Title order={2} mb="xs">{t('dashboard.welcomeTitle')}</Title>
            <Text c="dimmed">{t('dashboard.welcomeText')}</Text>
          </Paper>
        )}
        {quick.length > 0 && (
          <Paper p="md" component="section" aria-labelledby="quick-title">
            <Title order={2} id="quick-title" mb="sm">{t('dashboard.quick')}</Title>
            <Group gap="sm">
              {quick.map((a) => (
                <Button key={a.id} component={Link} to={a.to} variant="default" leftSection={<IconPlus size={16} aria-hidden />}>
                  {t(a.labelKey)}
                </Button>
              ))}
            </Group>
          </Paper>
        )}
        <Button component={Link} to="/account/password" variant="subtle" w="fit-content">{t('header.changePassword')}</Button>
      </Stack>
    </>
  );
}
