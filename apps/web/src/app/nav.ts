import type { ComponentType } from 'react';
import {
  IconBuildingStore, IconBuildingWarehouse, IconCategory, IconCoin, IconCreditCard, IconHome, IconPackage, IconPercentage,
  IconRuler2, IconSettings, IconShieldLock, IconTruckDelivery, IconUser, IconUsers,
} from '@tabler/icons-react';
import type { PermissionGated } from '@/shared/lib/permissions';

export type NavGroupId = 'home' | 'inventory' | 'masters' | 'settings';

export interface NavItem extends PermissionGated {
  id: string;
  /** Clave i18n en `nav.*`. */
  labelKey: string;
  to: string;
  group: NavGroupId;
  icon: ComponentType<{ size?: number; 'aria-hidden'?: boolean }>;
  /** Palabras clave extra para la paleta de comandos. */
  keywords?: string[];
}

export const NAV_GROUPS: { id: NavGroupId; labelKey: string }[] = [
  { id: 'home', labelKey: 'nav.groups.home' },
  { id: 'inventory', labelKey: 'nav.groups.inventory' },
  { id: 'masters', labelKey: 'nav.groups.masters' },
  { id: 'settings', labelKey: 'nav.groups.settings' },
];

/** Navegación implementada (docs/07 §4.3 filtrada a lo construido en la Fase A). */
export const NAV_ITEMS: NavItem[] = [
  { id: 'dashboard', labelKey: 'nav.dashboard', to: '/', group: 'home', icon: IconHome },
  { id: 'warehouses', labelKey: 'nav.warehouses', to: '/inventory/warehouses', group: 'inventory', icon: IconBuildingWarehouse, permission: 'inventory.warehouse.view' },
  { id: 'customers', labelKey: 'nav.customers', to: '/masters/customers', group: 'masters', icon: IconUser, permission: 'masterdata.customer.view' },
  { id: 'suppliers', labelKey: 'nav.suppliers', to: '/masters/suppliers', group: 'masters', icon: IconTruckDelivery, permission: 'masterdata.supplier.view' },
  { id: 'products', labelKey: 'nav.products', to: '/masters/products', group: 'masters', icon: IconPackage, permission: 'masterdata.product.view' },
  { id: 'categories', labelKey: 'nav.categories', to: '/masters/categories', group: 'masters', icon: IconCategory, permission: 'masterdata.product.view' },
  { id: 'uoms', labelKey: 'nav.uoms', to: '/masters/uoms', group: 'masters', icon: IconRuler2, permission: 'masterdata.uom.view' },
  { id: 'taxes', labelKey: 'nav.taxes', to: '/masters/taxes', group: 'masters', icon: IconPercentage, permission: 'masterdata.tax.view' },
  { id: 'currencies', labelKey: 'nav.currencies', to: '/masters/currencies', group: 'masters', icon: IconCoin, permission: 'masterdata.currency.view' },
  { id: 'paymentTerms', labelKey: 'nav.paymentTerms', to: '/masters/payment-terms', group: 'masters', icon: IconCreditCard, permission: 'masterdata.payment_term.view' },
  { id: 'company', labelKey: 'nav.company', to: '/settings/company', group: 'settings', icon: IconBuildingStore, permission: 'core.company.view' },
  { id: 'users', labelKey: 'nav.users', to: '/settings/users', group: 'settings', icon: IconUsers, permission: 'core.user.view' },
  { id: 'roles', labelKey: 'nav.roles', to: '/settings/roles', group: 'settings', icon: IconShieldLock, permission: 'core.role.view' },
];

export interface CreateAction extends PermissionGated {
  id: string;
  labelKey: string;
  to: string;
  icon: NavItem['icon'];
}

export const CREATE_ACTIONS: CreateAction[] = [
  { id: 'new-customer', labelKey: 'nav.create.customer', to: '/masters/customers/new', icon: IconUser, permission: 'masterdata.customer.create' },
  { id: 'new-supplier', labelKey: 'nav.create.supplier', to: '/masters/suppliers/new', icon: IconTruckDelivery, permission: 'masterdata.supplier.create' },
  { id: 'new-product', labelKey: 'nav.create.product', to: '/masters/products/new', icon: IconPackage, permission: 'masterdata.product.create' },
  { id: 'new-user', labelKey: 'nav.create.user', to: '/settings/users/new', icon: IconUsers, permission: 'core.user.create' },
  { id: 'new-role', labelKey: 'nav.create.role', to: '/settings/roles/new', icon: IconSettings, permission: 'core.role.create' },
];
