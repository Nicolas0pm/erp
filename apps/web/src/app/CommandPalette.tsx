import { useMemo, useState } from 'react';
import { Spotlight, type SpotlightActionData, type SpotlightActionGroupData } from '@mantine/spotlight';
import { IconSearch } from '@tabler/icons-react';
import { useNavigate } from 'react-router';
import { useTranslation } from 'react-i18next';
import { usePermissions } from '@/shared/hooks/usePermissions';
import { allowedCreateActions, buildNavigation } from './navModel';

/** Paleta Ctrl+K: ir a, crear y buscar en listados (todo en cliente; sin endpoint de búsqueda en F1). */
export function CommandPalette() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { permissions, can } = usePermissions();
  const [query, setQuery] = useState('');

  const actions = useMemo<(SpotlightActionGroupData | SpotlightActionData)[]>(() => {
    const go = (to: string) => () => void navigate(to);
    const goTo: SpotlightActionData[] = buildNavigation(permissions).flatMap((s) =>
      s.items.map((i) => {
        const Icon = i.icon;
        return { id: `go-${i.id}`, label: t(i.labelKey), description: t(s.labelKey), leftSection: <Icon size={18} aria-hidden />, onClick: go(i.to) };
      }),
    );
    const create: SpotlightActionData[] = allowedCreateActions(permissions).map((c) => {
      const Icon = c.icon;
      return { id: c.id, label: t(c.labelKey), leftSection: <Icon size={18} aria-hidden />, onClick: go(c.to) };
    });
    const q = query.trim();
    const search: SpotlightActionData[] = [];
    if (q) {
      const enc = encodeURIComponent(q);
      const targets: [string, string, string][] = [
        ['masterdata.customer.view', 'nav.customers', `/masters/customers?q=${enc}`],
        ['masterdata.supplier.view', 'nav.suppliers', `/masters/suppliers?q=${enc}`],
        ['masterdata.product.view', 'nav.products', `/masters/products?q=${enc}`],
        ['core.user.view', 'nav.users', `/settings/users?q=${enc}`],
      ];
      for (const [perm, key, to] of targets) {
        if (can(perm)) {
          search.push({ id: `search-${key}`, label: t('palette.searchIn', { where: t(key), query: q }), keywords: [q], leftSection: <IconSearch size={18} aria-hidden />, onClick: go(to) });
        }
      }
    }
    return [
      { group: t('palette.goTo'), actions: goTo },
      ...(create.length ? [{ group: t('palette.create'), actions: create }] : []),
      ...(search.length ? [{ group: t('palette.search'), actions: search }] : []),
    ];
  }, [permissions, can, navigate, t, query]);

  return (
    <Spotlight
      actions={actions}
      query={query}
      onQueryChange={setQuery}
      shortcut={['mod + K']}
      nothingFound={t('palette.nothingFound')}
      highlightQuery
      searchProps={{ leftSection: <IconSearch size={18} aria-hidden />, placeholder: t('palette.placeholder'), 'aria-label': t('palette.placeholder') }}
    />
  );
}
