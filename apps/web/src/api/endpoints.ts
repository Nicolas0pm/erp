/**
 * Funciones de API tipadas a mano (núcleo y maestros), según docs/03-api.md.
 * Sustituibles por las generadas con Orval cuando exista apps/api/openapi.json.
 */
import { apiFetch, downloadUrl, type QueryValue } from './http';
import type {
  CategoryOut, CompanyOut, CurrencyOut, FiscalYearOut, ListParams, MeOut, Page, PartnerIn, PartnerListItem,
  PartnerOut, PaymentMethodOut, PaymentMethodKind, PaymentTermLine, PaymentTermOut, PermissionOut, ProductIn,
  ProductListItem, ProductOut, RateOut, RoleOut, SeriesOut, SettingsOut, TaxIn, TaxOut, TaxIdMatch, UomCategoryOut,
  UomOut, UserCreate, UserOut, UUID, WarehouseOut,
} from './types';

type Q = Record<string, QueryValue>;

export function listQuery(p: ListParams): Q {
  const q: Q = { page: p.page, page_size: p.page_size, sort: p.sort, q: p.q };
  for (const [k, v] of Object.entries(p.filters)) q[k] = v;
  return q;
}
export const exportHref = (path: string, p?: ListParams) =>
  downloadUrl(`${path}/export`, p ? { ...listQuery(p), page: undefined, page_size: undefined } : undefined);

// ----- Auth -----
export const authApi = {
  login: (email: string, password: string) =>
    apiFetch<MeOut>('/auth/login', { method: 'POST', body: { email, password } }),
  logout: () => apiFetch<void>('/auth/logout', { method: 'POST' }),
  me: (signal?: AbortSignal) => apiFetch<MeOut>('/auth/me', { signal }),
  switchCompany: (company_id: UUID) =>
    apiFetch<MeOut>('/auth/session/company', { method: 'POST', body: { company_id } }),
  changePassword: (current_password: string, new_password: string) =>
    apiFetch<void>('/auth/password/change', { method: 'POST', body: { current_password, new_password } }),
  forgot: (email: string) => apiFetch<void>('/auth/password/forgot', { method: 'POST', body: { email } }),
  reset: (token: string, new_password: string) =>
    apiFetch<void>('/auth/password/reset', { method: 'POST', body: { token, new_password } }),
  health: () => apiFetch<{ status: string; version: string }>('/health'),
};

// ----- Usuarios, roles -----
export const usersApi = {
  list: (p: ListParams) => apiFetch<Page<UserOut>>('/users', { query: listQuery(p) }),
  get: (id: UUID) => apiFetch<UserOut>(`/users/${id}`),
  create: (body: UserCreate) => apiFetch<UserOut>('/users', { method: 'POST', body }),
  update: (id: UUID, body: { version: number; name?: string; email?: string; locale?: string }) =>
    apiFetch<UserOut>(`/users/${id}`, { method: 'PATCH', body }),
  activate: (id: UUID, version: number) => apiFetch<UserOut>(`/users/${id}/activate`, { method: 'POST', body: { version } }),
  deactivate: (id: UUID, version: number) =>
    apiFetch<UserOut>(`/users/${id}/deactivate`, { method: 'POST', body: { version } }),
  unlock: (id: UUID) => apiFetch<void>(`/users/${id}/unlock`, { method: 'POST' }),
  passwordReset: (id: UUID, send_email: boolean) =>
    apiFetch<{ reset_url: string | null }>(`/users/${id}/password-reset`, { method: 'POST', body: { send_email } }),
  setRoles: (id: UUID, assignments: { company_id: UUID; role_ids: UUID[]; is_default: boolean }[]) =>
    apiFetch<UserOut>(`/users/${id}/company-roles`, { method: 'PUT', body: { assignments } }),
  remove: (id: UUID) => apiFetch<void>(`/users/${id}`, { method: 'DELETE' }),
};
export const rolesApi = {
  permissions: () => apiFetch<PermissionOut[]>('/permissions'),
  list: () => apiFetch<RoleOut[]>('/roles'),
  get: (id: UUID) => apiFetch<RoleOut>(`/roles/${id}`),
  create: (body: { name: string; description?: string; permission_codes: string[]; copy_from_role_id?: UUID }) =>
    apiFetch<RoleOut>('/roles', { method: 'POST', body }),
  update: (id: UUID, body: { version: number; name?: string; description?: string; permission_codes?: string[] }) =>
    apiFetch<RoleOut>(`/roles/${id}`, { method: 'PATCH', body }),
  remove: (id: UUID) => apiFetch<void>(`/roles/${id}`, { method: 'DELETE' }),
};

// ----- Empresa -----
export const companyApi = {
  get: () => apiFetch<CompanyOut>('/companies/current'),
  update: (body: Partial<Omit<CompanyOut, 'id' | 'logo_url'>> & { version: number }) =>
    apiFetch<CompanyOut>('/companies/current', { method: 'PATCH', body }),
  uploadLogo: (file: File) => {
    const fd = new FormData();
    fd.append('file', file);
    return apiFetch<{ logo_url: string }>('/companies/current/logo', { method: 'PUT', formData: fd });
  },
  settings: () => apiFetch<SettingsOut>('/companies/current/settings'),
  updateSettings: (body: Partial<SettingsOut> & { version: number }) =>
    apiFetch<SettingsOut>('/companies/current/settings', { method: 'PATCH', body }),
  fiscalYears: () => apiFetch<FiscalYearOut[]>('/fiscal-years'),
  createFiscalYear: (body: { code: string; start_date: string; end_date: string }) =>
    apiFetch<FiscalYearOut>('/fiscal-years', { method: 'POST', body }),
  series: () => apiFetch<SeriesOut[]>('/document-series'),
};

// ----- Terceros -----
export type PartnerKind = 'customers' | 'suppliers';
export const partnersApi = (kind: PartnerKind) => ({
  list: (p: ListParams) => apiFetch<Page<PartnerListItem>>(`/${kind}`, { query: listQuery(p) }),
  get: (id: UUID) => apiFetch<PartnerOut>(`/${kind}/${id}`),
  create: (body: PartnerIn) => apiFetch<PartnerOut>(`/${kind}`, { method: 'POST', body }),
  update: (id: UUID, body: Partial<PartnerIn> & { version: number }) =>
    apiFetch<PartnerOut>(`/${kind}/${id}`, { method: 'PATCH', body }),
  activate: (id: UUID, version: number) => apiFetch<PartnerOut>(`/${kind}/${id}/activate`, { method: 'POST', body: { version } }),
  deactivate: (id: UUID, version: number) =>
    apiFetch<PartnerOut>(`/${kind}/${id}/deactivate`, { method: 'POST', body: { version } }),
  remove: (id: UUID) => apiFetch<void>(`/${kind}/${id}`, { method: 'DELETE' }),
  enableOther: (id: UUID) =>
    apiFetch<PartnerOut>(kind === 'customers' ? `/customers/${id}/enable-supplier` : `/suppliers/${id}/enable-customer`, {
      method: 'POST',
    }),
  exportPath: `/${kind}`,
});
export const taxIdCheck = (tax_id: string, exclude_id?: UUID) =>
  apiFetch<{ matches: TaxIdMatch[] }>('/partners/tax-id-check', { query: { tax_id, exclude_id } });

// ----- Productos y categorías -----
export const productsApi = {
  list: (p: ListParams) => apiFetch<Page<ProductListItem>>('/products', { query: listQuery(p) }),
  lookup: (code: string) => apiFetch<ProductOut>('/products/lookup', { query: { code } }),
  get: (id: UUID) => apiFetch<ProductOut>(`/products/${id}`),
  create: (body: ProductIn) => apiFetch<ProductOut>('/products', { method: 'POST', body }),
  update: (id: UUID, body: Partial<ProductIn> & { version: number }) =>
    apiFetch<ProductOut>(`/products/${id}`, { method: 'PATCH', body }),
  activate: (id: UUID, version: number) => apiFetch<ProductOut>(`/products/${id}/activate`, { method: 'POST', body: { version } }),
  deactivate: (id: UUID, version: number) =>
    apiFetch<ProductOut>(`/products/${id}/deactivate`, { method: 'POST', body: { version } }),
  remove: (id: UUID) => apiFetch<void>(`/products/${id}`, { method: 'DELETE' }),
  uploadImage: (id: UUID, file: File) => {
    const fd = new FormData();
    fd.append('file', file);
    return apiFetch<{ image_url: string }>(`/products/${id}/image`, { method: 'PUT', formData: fd });
  },
};
export const categoriesApi = {
  list: () => apiFetch<CategoryOut[]>('/product-categories'),
  create: (body: { name: string; parent_id?: UUID | null }) =>
    apiFetch<CategoryOut>('/product-categories', { method: 'POST', body }),
  update: (id: UUID, body: { version: number; name?: string; parent_id?: UUID | null }) =>
    apiFetch<CategoryOut>(`/product-categories/${id}`, { method: 'PATCH', body }),
  remove: (id: UUID) => apiFetch<void>(`/product-categories/${id}`, { method: 'DELETE' }),
};

// ----- Unidades, impuestos, monedas, pagos -----
export const uomsApi = {
  categories: () => apiFetch<UomCategoryOut[]>('/uom-categories'),
  createCategory: (body: { name: string; reference_uom: { code: string; name: string; rounding: string } }) =>
    apiFetch<UomCategoryOut>('/uom-categories', { method: 'POST', body }),
  create: (body: { category_id: UUID; code: string; name: string; ratio: string; rounding: string }) =>
    apiFetch<UomOut>('/uoms', { method: 'POST', body }),
  update: (id: UUID, body: { version: number; name?: string; rounding?: string; ratio?: string }) =>
    apiFetch<UomOut>(`/uoms/${id}`, { method: 'PATCH', body }),
  remove: (id: UUID) => apiFetch<void>(`/uoms/${id}`, { method: 'DELETE' }),
};
export const taxesApi = {
  list: (q?: { scope?: string; is_active?: boolean }) => apiFetch<TaxOut[]>('/taxes', { query: q }),
  create: (body: TaxIn) => apiFetch<TaxOut>('/taxes', { method: 'POST', body }),
  update: (id: UUID, body: Partial<TaxIn> & { version: number }) => apiFetch<TaxOut>(`/taxes/${id}`, { method: 'PATCH', body }),
  activate: (id: UUID, version: number) => apiFetch<TaxOut>(`/taxes/${id}/activate`, { method: 'POST', body: { version } }),
  deactivate: (id: UUID, version: number) => apiFetch<TaxOut>(`/taxes/${id}/deactivate`, { method: 'POST', body: { version } }),
};
export const currenciesApi = {
  list: (enabled_only?: boolean) => apiFetch<CurrencyOut[]>('/currencies', { query: { enabled_only } }),
  setEnabled: (code: string, enabled: boolean) =>
    apiFetch<void>(`/currencies/${code}/enabled`, { method: 'PUT', body: { enabled } }),
  rates: (code: string, date_from?: string, date_to?: string, page = 1) =>
    apiFetch<Page<RateOut>>(`/currencies/${code}/rates`, { query: { date_from, date_to, page, page_size: 50 } }),
  addRate: (code: string, body: { date: string; rate: string }) =>
    apiFetch<RateOut>(`/currencies/${code}/rates`, { method: 'POST', body }),
};
export const paymentTermsApi = {
  list: () => apiFetch<PaymentTermOut[]>('/payment-terms'),
  create: (body: { name: string; lines: PaymentTermLine[] }) =>
    apiFetch<PaymentTermOut>('/payment-terms', { method: 'POST', body }),
  update: (id: UUID, body: { version: number; name?: string; lines?: PaymentTermLine[] }) =>
    apiFetch<PaymentTermOut>(`/payment-terms/${id}`, { method: 'PATCH', body }),
  remove: (id: UUID) => apiFetch<void>(`/payment-terms/${id}`, { method: 'DELETE' }),
  simulate: (id: UUID, date: string, amount: string) =>
    apiFetch<{ due_date: string; amount: string }[]>(`/payment-terms/${id}/simulate`, { query: { date, amount } }),
};
export const paymentMethodsApi = {
  list: () => apiFetch<PaymentMethodOut[]>('/payment-methods'),
  create: (body: { name: string; code: string; kind: PaymentMethodKind }) =>
    apiFetch<PaymentMethodOut>('/payment-methods', { method: 'POST', body }),
  update: (id: UUID, body: { name?: string; code?: string; kind?: PaymentMethodKind; version?: number }) =>
    apiFetch<PaymentMethodOut>(`/payment-methods/${id}`, { method: 'PATCH', body }),
  remove: (id: UUID) => apiFetch<void>(`/payment-methods/${id}`, { method: 'DELETE' }),
};

// ----- Almacenes -----
export const warehousesApi = {
  list: (is_active?: boolean) => apiFetch<WarehouseOut[]>('/inventory/warehouses', { query: { is_active } }),
  create: (body: { code: string; name: string; allow_negative_stock: boolean }) =>
    apiFetch<WarehouseOut>('/inventory/warehouses', { method: 'POST', body }),
  update: (id: UUID, body: { version: number; code?: string; name?: string; allow_negative_stock?: boolean }) =>
    apiFetch<WarehouseOut>(`/inventory/warehouses/${id}`, { method: 'PATCH', body }),
  deactivate: (id: UUID, version: number) =>
    apiFetch<WarehouseOut>(`/inventory/warehouses/${id}/deactivate`, { method: 'POST', body: { version } }),
};
