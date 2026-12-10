import type { ComponentType } from 'react';
import {
  IconAdjustments, IconArrowsExchange, IconChartBar, IconCashBanknote, IconFileText, IconTruckLoading, IconBuildingStore, IconBuildingWarehouse, IconCash, IconCategory, IconCoin, IconCreditCard,
  IconFileInvoice, IconHome, IconPackage, IconPackageImport, IconPercentage, IconRuler2, IconSettings, IconShieldLock,
  IconShoppingCart, IconStack2, IconTruckDelivery, IconUser, IconUsers,
} from '@tabler/icons-react';
import type { PermissionGated } from '@/shared/lib/permissions';

export type NavGroupId = 'home' | 'sales' | 'purchases' | 'inventory' | 'masters' | 'reports' | 'settings';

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
  { id: 'sales', labelKey: 'nav.groups.sales' },
  { id: 'purchases', labelKey: 'nav.groups.purchases' },
  { id: 'inventory', labelKey: 'nav.groups.inventory' },
  { id: 'masters', labelKey: 'nav.groups.masters' },
  { id: 'reports', labelKey: 'nav.groups.reports' },
  { id: 'settings', labelKey: 'nav.groups.settings' },
];

/** Navegación implementada (docs/07 §4.3 filtrada a lo construido en la Fase A). */
export const NAV_ITEMS: NavItem[] = [
  { id: 'dashboard', labelKey: 'nav.dashboard', to: '/', group: 'home', icon: IconHome },
  { id: 'quotes', labelKey: 'nav.quotes', to: '/sales/quotes', group: 'sales', icon: IconFileText, permission: 'sales.quote.view', keywords: ['presupuesto', 'ventas'] },
  { id: 'salesOrders', labelKey: 'nav.salesOrders', to: '/sales/orders', group: 'sales', icon: IconShoppingCart, permission: 'sales.order.view', keywords: ['pedido', 'ventas'] },
  { id: 'deliveries', labelKey: 'nav.deliveries', to: '/sales/deliveries', group: 'sales', icon: IconTruckLoading, permission: 'sales.delivery.view', keywords: ['albaran', 'entrega'] },
  { id: 'salesInvoices', labelKey: 'nav.salesInvoices', to: '/sales/invoices', group: 'sales', icon: IconFileInvoice, permission: 'sales.invoice.view', keywords: ['factura', 'rectificativa'] },
  { id: 'receivables', labelKey: 'nav.receivables', to: '/treasury/payments?direction=inbound', group: 'sales', icon: IconCashBanknote, permission: 'treasury.payment.view', keywords: ['cobro', 'tesoreria'] },
  { id: 'purchaseOrders', labelKey: 'nav.purchaseOrders', to: '/purchases/orders', group: 'purchases', icon: IconShoppingCart, permission: 'purchasing.order.view', keywords: ['oc', 'compras', 'orden'] },
  { id: 'receipts', labelKey: 'nav.receipts', to: '/purchases/receipts', group: 'purchases', icon: IconPackageImport, permission: 'purchasing.receipt.view', keywords: ['recepcion', 'mercancia'] },
  { id: 'supplierInvoices', labelKey: 'nav.supplierInvoices', to: '/purchases/invoices', group: 'purchases', icon: IconFileInvoice, permission: 'purchasing.invoice.view', keywords: ['factura', 'proveedor'] },
  { id: 'payments', labelKey: 'nav.payments', to: '/treasury/payments?direction=outbound', group: 'purchases', icon: IconCash, permission: 'treasury.payment.view', keywords: ['pago', 'tesoreria'] },
  { id: 'stock', labelKey: 'nav.stock', to: '/inventory/stock', group: 'inventory', icon: IconStack2, permission: 'inventory.stock.view', keywords: ['existencias', 'kardex'] },
  { id: 'moves', labelKey: 'nav.moves', to: '/inventory/moves', group: 'inventory', icon: IconArrowsExchange, permission: 'inventory.stock.view', keywords: ['movimientos'] },
  { id: 'adjustments', labelKey: 'nav.adjustments', to: '/inventory/adjustments', group: 'inventory', icon: IconAdjustments, permission: 'inventory.adjustment.view', keywords: ['ajuste', 'inventario'] },
  { id: 'warehouses', labelKey: 'nav.warehouses', to: '/inventory/warehouses', group: 'inventory', icon: IconBuildingWarehouse, permission: 'inventory.warehouse.view' },
  { id: 'customers', labelKey: 'nav.customers', to: '/masters/customers', group: 'masters', icon: IconUser, permission: 'masterdata.customer.view' },
  { id: 'suppliers', labelKey: 'nav.suppliers', to: '/masters/suppliers', group: 'masters', icon: IconTruckDelivery, permission: 'masterdata.supplier.view' },
  { id: 'products', labelKey: 'nav.products', to: '/masters/products', group: 'masters', icon: IconPackage, permission: 'masterdata.product.view' },
  { id: 'categories', labelKey: 'nav.categories', to: '/masters/categories', group: 'masters', icon: IconCategory, permission: 'masterdata.product.view' },
  { id: 'uoms', labelKey: 'nav.uoms', to: '/masters/uoms', group: 'masters', icon: IconRuler2, permission: 'masterdata.uom.view' },
  { id: 'taxes', labelKey: 'nav.taxes', to: '/masters/taxes', group: 'masters', icon: IconPercentage, permission: 'masterdata.tax.view' },
  { id: 'currencies', labelKey: 'nav.currencies', to: '/masters/currencies', group: 'masters', icon: IconCoin, permission: 'masterdata.currency.view' },
  { id: 'paymentTerms', labelKey: 'nav.paymentTerms', to: '/masters/payment-terms', group: 'masters', icon: IconCreditCard, permission: 'masterdata.payment_term.view' },
  { id: 'salesReport', labelKey: 'nav.salesReport', to: '/reports/sales', group: 'reports', icon: IconChartBar, permission: ['reporting.sales.view', 'sales.invoice.view'], keywords: ['informe', 'ventas', 'antiguedad'] },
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
  { id: 'new-quote', labelKey: 'nav.create.quote', to: '/sales/quotes/new', icon: IconFileText, permission: 'sales.quote.create' },
  { id: 'new-sales-invoice', labelKey: 'nav.create.salesInvoice', to: '/sales/invoices/new', icon: IconFileInvoice, permission: 'sales.invoice.create' },
  { id: 'new-order', labelKey: 'nav.create.order', to: '/purchases/orders/new', icon: IconShoppingCart, permission: 'purchasing.order.create' },
  { id: 'new-supplier-invoice', labelKey: 'nav.create.supplierInvoice', to: '/purchases/invoices/new', icon: IconFileInvoice, permission: 'purchasing.invoice.create' },
  { id: 'new-adjustment', labelKey: 'nav.create.adjustment', to: '/inventory/adjustments/new', icon: IconAdjustments, permission: 'inventory.adjustment.create' },
  { id: 'new-user', labelKey: 'nav.create.user', to: '/settings/users/new', icon: IconUsers, permission: 'core.user.create' },
  { id: 'new-role', labelKey: 'nav.create.role', to: '/settings/roles/new', icon: IconSettings, permission: 'core.role.create' },
];
