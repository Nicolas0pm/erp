/**
 * Fachada fina sobre el cliente generado por Orval (`./generated`, fuente: apps/api/openapi.json).
 * Agrupa las funciones por recurso con la forma que usan las pantallas; no redefine contratos.
 * Los tipos viven en `./types` (reexportan los modelos generados).
 */
import { downloadUrl, type QueryValue } from './http';
import * as g from './generated';
import type * as m from './generated/model';
import type { ListParams, UUID } from './types';

type Q = Record<string, QueryValue>;

export function listQuery(p: ListParams): Q {
  const q: Q = { page: p.page, page_size: p.page_size, sort: p.sort, q: p.q };
  for (const [k, v] of Object.entries(p.filters)) q[k] = v;
  return q;
}
/** Parámetros de listado como objeto aceptado por las funciones generadas (se limpian en el mutator). */
const lq = (p: ListParams) => listQuery(p) as never;
export const exportHref = (path: string, p?: ListParams) =>
  downloadUrl(`${path}/export`, p ? { ...listQuery(p), page: undefined, page_size: undefined } : undefined);

// ----- Auth -----
export const authApi = {
  login: (email: string, password: string) => g.login({ email, password }),
  demo: () => g.demoLogin(),
  logout: () => g.logout(),
  me: () => g.me(),
  switchCompany: (company_id: UUID) => g.switchCompany({ company_id }),
  changePassword: (current_password: string, new_password: string) =>
    g.changePassword({ current_password, new_password }),
  forgot: (email: string) => g.forgotPassword({ email }),
  reset: (token: string, new_password: string) => g.resetPassword({ token, new_password }),
  health: () => g.health(),
};

// ----- Usuarios, roles -----
export const usersApi = {
  list: (p: ListParams) => g.listUsers(lq(p)),
  get: (id: UUID) => g.getUser(id),
  create: (body: m.UserCreate) => g.createUser(body),
  update: (id: UUID, body: m.UserUpdate) => g.updateUser(id, body),
  activate: (id: UUID, version: number) => g.activateUser(id, { version }),
  deactivate: (id: UUID, version: number) => g.deactivateUser(id, { version }),
  unlock: (id: UUID) => g.unlockUser(id),
  passwordReset: (id: UUID, send_email: boolean) => g.passwordReset(id, { send_email }),
  setRoles: (id: UUID, assignments: m.CompanyRolesIn['assignments']) => g.setCompanyRoles(id, { assignments }),
  remove: (id: UUID) => g.deleteUser(id),
};
export const rolesApi = {
  permissions: () => g.listPermissions(),
  list: () => g.listRoles(),
  get: (id: UUID) => g.getRole(id),
  create: (body: m.RoleCreate) => g.createRole(body),
  update: (id: UUID, body: m.RoleUpdate) => g.updateRole(id, body),
  remove: (id: UUID) => g.deleteRole(id),
};

// ----- Empresa -----
export const companyApi = {
  get: () => g.getCurrentCompany(),
  update: (body: m.CompanyUpdate) => g.updateCurrentCompany(body),
  uploadLogo: (file: File) => g.putLogo({ file }),
  settings: () => g.getCompanySettings(),
  updateSettings: (body: m.SettingsUpdate) => g.updateCompanySettings(body),
  fiscalYears: () => g.listFiscalYears(),
  createFiscalYear: (body: m.FiscalYearIn) => g.createFiscalYear(body),
  series: () => g.listDocumentSeries(),
};

// ----- Terceros -----
export type PartnerKind = 'customers' | 'suppliers';
export const partnersApi = (kind: PartnerKind) => {
  const c = kind === 'customers';
  return {
    list: (p: ListParams) => (c ? g.listClientes(lq(p)) : g.listProveedores(lq(p))),
    get: (id: UUID) => (c ? g.getCustomer(id) : g.getSupplier(id)),
    create: (body: m.PartnerIn) => (c ? g.createCustomer(body) : g.createSupplier(body)),
    update: (id: UUID, body: m.PartnerPatch) => (c ? g.updateCustomer(id, body) : g.updateSupplier(id, body)),
    activate: (id: UUID, version: number) => (c ? g.activateCustomer(id, { version }) : g.activateSupplier(id, { version })),
    deactivate: (id: UUID, version: number) =>
      c ? g.deactivateCustomer(id, { version }) : g.deactivateSupplier(id, { version }),
    remove: (id: UUID) => (c ? g.deleteCustomer(id) : g.deleteSupplier(id)),
    enableOther: (id: UUID) => (c ? g.enableSupplier(id) : g.enableCustomer(id)),
    exportPath: `/${kind}`,
  };
};
export const taxIdCheck = (tax_id: string, exclude_id?: UUID) => g.taxIdCheck({ tax_id, exclude_id });

// ----- Productos y categorías -----
export const productsApi = {
  list: (p: ListParams) => g.listProducts(lq(p)),
  lookup: (code: string) => g.lookupProduct({ code }),
  get: (id: UUID) => g.getProduct(id),
  create: (body: m.ProductIn) => g.createProduct(body),
  update: (id: UUID, body: m.ProductPatch) => g.updateProduct(id, body),
  activate: (id: UUID, version: number) => g.activateProduct(id, { version }),
  deactivate: (id: UUID, version: number) => g.deactivateProduct(id, { version }),
  remove: (id: UUID) => g.deleteProduct(id),
};
export const categoriesApi = {
  list: () => g.listProductCategories(),
  create: (body: m.CategoryCreate) => g.createProductCategory(body),
  update: (id: UUID, body: m.CategoryUpdate) => g.updateProductCategory(id, body),
  remove: (id: UUID) => g.deleteProductCategory(id),
};

// ----- Unidades, impuestos, monedas, pagos -----
export const uomsApi = {
  categories: () => g.listUomCategories(),
  createCategory: (body: m.UomCategoryCreate) => g.createUomCategory(body),
  create: (body: m.UomCreate) => g.createUom(body),
  update: (id: UUID, body: m.UomUpdate) => g.updateUom(id, body),
  remove: (id: UUID) => g.deleteUom(id),
};
export const taxesApi = {
  list: (q?: m.ListTaxesParams) => g.listTaxes(q),
  create: (body: m.TaxIn) => g.createTax(body),
  update: (id: UUID, body: m.TaxPatch) => g.updateTax(id, body),
  activate: (id: UUID, version: number) => g.activateTax(id, { version }),
  deactivate: (id: UUID, version: number) => g.deactivateTax(id, { version }),
};
export const currenciesApi = {
  list: (enabled_only?: boolean) => g.listCurrencies({ enabled_only }),
  setEnabled: (code: string, enabled: boolean) => g.setCurrencyEnabled(code, { enabled }),
  rates: (code: string, date_from?: string, date_to?: string, page = 1) =>
    g.listCurrencyRates(code, { date_from, date_to, page, page_size: 50 }),
  addRate: (code: string, body: m.RateIn) => g.createCurrencyRate(code, body),
};
export const paymentTermsApi = {
  list: () => g.listPaymentTerms(),
  create: (body: m.PaymentTermCreate) => g.createPaymentTerm(body),
  update: (id: UUID, body: m.PaymentTermPatch) => g.updatePaymentTerm(id, body),
  remove: (id: UUID) => g.deletePaymentTerm(id),
  simulate: (id: UUID, date: string, amount: string) => g.simulatePaymentTerm(id, { date, amount }),
};
export const paymentMethodsApi = {
  list: () => g.listPaymentMethods(),
  create: (body: m.PaymentMethodCreate) => g.createPaymentMethod(body),
  update: (id: UUID, body: m.PaymentMethodPatch) => g.updatePaymentMethod(id, body),
  remove: (id: UUID) => g.deletePaymentMethod(id),
};

// ----- Almacenes -----
export const warehousesApi = {
  list: (is_active?: boolean) => g.listWarehouses({ is_active }),
  create: (body: m.WarehouseCreate) => g.createWarehouse(body),
  update: (id: UUID, body: m.WarehousePatch) => g.updateWarehouse(id, body),
  activate: (id: UUID, version: number) => g.activateWarehouse(id, { version }),
  deactivate: (id: UUID, version: number) => g.deactivateWarehouse(id, { version }),
};
