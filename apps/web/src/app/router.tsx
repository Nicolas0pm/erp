import type { ComponentType } from 'react';
import { createBrowserRouter, Outlet, RouterProvider, type RouteObject } from 'react-router';
import { Center, Loader } from '@mantine/core';
import { ForbiddenPage, NotFoundPage, PermissionRoute } from './ErrorPages';
import { SessionProvider } from './session';
import { Shell } from './Shell';

/** Ruta con carga diferida y guard de permiso opcional. */
type LazyRoute = Pick<RouteObject, 'lazy'>;

function page<M>(load: () => Promise<M>, pick: (m: M) => ComponentType, perm?: string | readonly string[]): LazyRoute {
  return {
    lazy: async () => {
      const C = pick(await load());
      return { Component: () => (perm ? <PermissionRoute perm={perm}><C /></PermissionRoute> : <C />) };
    },
  };
}
const pub = <M,>(load: () => Promise<M>, pick: (m: M) => ComponentType): LazyRoute => page(load, pick);

function Fallback() {
  return (
    <Center mih="100vh">
      <Loader />
    </Center>
  );
}

const children: RouteObject[] = [
  { path: '/login', ...pub(() => import('@/modules/auth/LoginPage'), (m) => m.LoginPage) },
  { path: '/forgot-password', ...pub(() => import('@/modules/auth/ForgotPasswordPage'), (m) => m.ForgotPasswordPage) },
  { path: '/reset-password', ...pub(() => import('@/modules/auth/ResetPasswordPage'), (m) => m.ResetPasswordPage) },
  {
    element: (
      <SessionProvider>
        <Shell />
      </SessionProvider>
    ),
    children: [
      { index: true, ...page(() => import('@/modules/dashboard/DashboardPage'), (m) => m.DashboardPage) },
      { path: 'account/password', ...page(() => import('@/modules/auth/ChangePasswordPage'), (m) => m.ChangePasswordPage) },

      { path: 'masters/customers', ...page(() => import('@/modules/masterdata/PartnersPage'), (m) => m.CustomersPage, 'masterdata.customer.view') },
      { path: 'masters/customers/new', ...page(() => import('@/modules/masterdata/PartnerDetailPage'), (m) => m.CustomerDetailPage, 'masterdata.customer.create') },
      { path: 'masters/customers/:id', ...page(() => import('@/modules/masterdata/PartnerDetailPage'), (m) => m.CustomerDetailPage, 'masterdata.customer.view') },
      { path: 'masters/suppliers', ...page(() => import('@/modules/masterdata/PartnersPage'), (m) => m.SuppliersPage, 'masterdata.supplier.view') },
      { path: 'masters/suppliers/new', ...page(() => import('@/modules/masterdata/PartnerDetailPage'), (m) => m.SupplierDetailPage, 'masterdata.supplier.create') },
      { path: 'masters/suppliers/:id', ...page(() => import('@/modules/masterdata/PartnerDetailPage'), (m) => m.SupplierDetailPage, 'masterdata.supplier.view') },
      { path: 'masters/products', ...page(() => import('@/modules/masterdata/ProductsPage'), (m) => m.ProductsPage, 'masterdata.product.view') },
      { path: 'masters/products/new', ...page(() => import('@/modules/masterdata/ProductDetailPage'), (m) => m.ProductDetailPage, 'masterdata.product.create') },
      { path: 'masters/products/:id', ...page(() => import('@/modules/masterdata/ProductDetailPage'), (m) => m.ProductDetailPage, 'masterdata.product.view') },
      { path: 'masters/categories', ...page(() => import('@/modules/masterdata/CategoriesPage'), (m) => m.CategoriesPage, 'masterdata.product.view') },
      { path: 'masters/uoms', ...page(() => import('@/modules/masterdata/UomsPage'), (m) => m.UomsPage, 'masterdata.uom.view') },
      { path: 'masters/taxes', ...page(() => import('@/modules/masterdata/TaxesPage'), (m) => m.TaxesPage, 'masterdata.tax.view') },
      { path: 'masters/currencies', ...page(() => import('@/modules/masterdata/CurrenciesPage'), (m) => m.CurrenciesPage, 'masterdata.currency.view') },
      { path: 'masters/currencies/:code', ...page(() => import('@/modules/masterdata/CurrencyRatesPage'), (m) => m.CurrencyRatesPage, 'masterdata.currency.view') },
      { path: 'masters/payment-terms', ...page(() => import('@/modules/masterdata/PaymentTermsPage'), (m) => m.PaymentTermsPage, 'masterdata.payment_term.view') },
      { path: 'sales/quotes', ...page(() => import('@/modules/sales/QuotesPage'), (m) => m.QuotesPage, 'sales.quote.view') },
      { path: 'sales/quotes/new', ...page(() => import('@/modules/sales/QuoteDetailPage'), (m) => m.QuoteDetailPage, 'sales.quote.create') },
      { path: 'sales/quotes/:id', ...page(() => import('@/modules/sales/QuoteDetailPage'), (m) => m.QuoteDetailPage, 'sales.quote.view') },
      { path: 'sales/orders', ...page(() => import('@/modules/sales/SalesOrdersPage'), (m) => m.SalesOrdersPage, 'sales.order.view') },
      { path: 'sales/orders/new', ...page(() => import('@/modules/sales/SalesOrderDetailPage'), (m) => m.SalesOrderDetailPage, 'sales.order.create') },
      { path: 'sales/orders/:id', ...page(() => import('@/modules/sales/SalesOrderDetailPage'), (m) => m.SalesOrderDetailPage, 'sales.order.view') },
      { path: 'sales/deliveries', ...page(() => import('@/modules/sales/DeliveriesPage'), (m) => m.DeliveriesPage, 'sales.delivery.view') },
      { path: 'sales/deliveries/:id', ...page(() => import('@/modules/sales/DeliveryDetailPage'), (m) => m.DeliveryDetailPage, 'sales.delivery.view') },
      { path: 'sales/invoices', ...page(() => import('@/modules/sales/SalesInvoicesPage'), (m) => m.SalesInvoicesPage, 'sales.invoice.view') },
      { path: 'sales/invoices/new', ...page(() => import('@/modules/sales/SalesInvoiceDetailPage'), (m) => m.SalesInvoiceDetailPage, 'sales.invoice.create') },
      { path: 'sales/invoices/:id', ...page(() => import('@/modules/sales/SalesInvoiceDetailPage'), (m) => m.SalesInvoiceDetailPage, 'sales.invoice.view') },
      { path: 'reports/sales', ...page(() => import('@/modules/reports/SalesReportPage'), (m) => m.SalesReportPage, ['reporting.sales.view', 'sales.invoice.view']) },
      { path: 'purchases/orders', ...page(() => import('@/modules/purchases/OrdersPage'), (m) => m.OrdersPage, 'purchasing.order.view') },
      { path: 'purchases/orders/new', ...page(() => import('@/modules/purchases/OrderDetailPage'), (m) => m.OrderDetailPage, 'purchasing.order.create') },
      { path: 'purchases/orders/:id', ...page(() => import('@/modules/purchases/OrderDetailPage'), (m) => m.OrderDetailPage, 'purchasing.order.view') },
      { path: 'purchases/receipts', ...page(() => import('@/modules/purchases/ReceiptsPage'), (m) => m.ReceiptsPage, 'purchasing.receipt.view') },
      { path: 'purchases/receipts/:id', ...page(() => import('@/modules/purchases/ReceiptDetailPage'), (m) => m.ReceiptDetailPage, 'purchasing.receipt.view') },
      { path: 'purchases/invoices', ...page(() => import('@/modules/purchases/InvoicesPage'), (m) => m.InvoicesPage, 'purchasing.invoice.view') },
      { path: 'purchases/invoices/new', ...page(() => import('@/modules/purchases/InvoiceDetailPage'), (m) => m.InvoiceDetailPage, 'purchasing.invoice.create') },
      { path: 'purchases/invoices/:id', ...page(() => import('@/modules/purchases/InvoiceDetailPage'), (m) => m.InvoiceDetailPage, 'purchasing.invoice.view') },
      { path: 'treasury/payments', ...page(() => import('@/modules/treasury/PaymentsPage'), (m) => m.PaymentsPage, 'treasury.payment.view') },
      { path: 'treasury/payments/new', ...page(() => import('@/modules/treasury/PaymentFormPage'), (m) => m.PaymentFormPage, ['treasury.payment.create', 'treasury.payment.create_outbound', 'treasury.payment.create_inbound']) },
      { path: 'treasury/payments/:id', ...page(() => import('@/modules/treasury/PaymentDetailPage'), (m) => m.PaymentDetailPage, 'treasury.payment.view') },
      { path: 'inventory/stock', ...page(() => import('@/modules/inventory/StockPage'), (m) => m.StockPage, 'inventory.stock.view') },
      { path: 'inventory/stock/:productId/kardex', ...page(() => import('@/modules/inventory/KardexPage'), (m) => m.KardexPage, 'inventory.stock.view') },
      { path: 'inventory/moves', ...page(() => import('@/modules/inventory/MovesPage'), (m) => m.MovesPage, 'inventory.stock.view') },
      { path: 'inventory/adjustments', ...page(() => import('@/modules/inventory/AdjustmentsPage'), (m) => m.AdjustmentsPage, 'inventory.adjustment.view') },
      { path: 'inventory/adjustments/new', ...page(() => import('@/modules/inventory/AdjustmentDetailPage'), (m) => m.AdjustmentDetailPage, 'inventory.adjustment.create') },
      { path: 'inventory/adjustments/:id', ...page(() => import('@/modules/inventory/AdjustmentDetailPage'), (m) => m.AdjustmentDetailPage, 'inventory.adjustment.view') },
      { path: 'inventory/warehouses', ...page(() => import('@/modules/masterdata/WarehousesPage'), (m) => m.WarehousesPage, 'inventory.warehouse.view') },

      { path: 'settings/company', ...page(() => import('@/modules/settings/CompanyPage'), (m) => m.CompanyPage, 'core.company.view') },
      { path: 'settings/users', ...page(() => import('@/modules/settings/UsersPage'), (m) => m.UsersPage, 'core.user.view') },
      { path: 'settings/users/new', ...page(() => import('@/modules/settings/UserDetailPage'), (m) => m.UserDetailPage, 'core.user.create') },
      { path: 'settings/users/:id', ...page(() => import('@/modules/settings/UserDetailPage'), (m) => m.UserDetailPage, 'core.user.view') },
      { path: 'settings/roles', ...page(() => import('@/modules/settings/RolesPage'), (m) => m.RolesPage, 'core.role.view') },
      { path: 'settings/roles/new', ...page(() => import('@/modules/settings/RoleDetailPage'), (m) => m.RoleDetailPage, 'core.role.create') },
      { path: 'settings/roles/:id', ...page(() => import('@/modules/settings/RoleDetailPage'), (m) => m.RoleDetailPage, 'core.role.view') },

      { path: '403', element: <ForbiddenPage /> },
      { path: '404', element: <NotFoundPage /> },
      { path: '*', element: <NotFoundPage /> },
    ],
  },
];

export const routes: RouteObject[] = [{ Component: Outlet, HydrateFallback: Fallback, children }];

export const router = createBrowserRouter(routes);

export function AppRouter() {
  return <RouterProvider router={router} />;
}
