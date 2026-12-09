/**
 * Tipos del contrato de API escritos a mano a partir de docs/03-api.md (núcleo y maestros).
 * Decimal/fecha viajan como string. Sustituibles por los generados por Orval (npm run api:generate).
 */
export type UUID = string;
export type Decimal = string;
export type ISODate = string;
export type ISODateTime = string;

export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export interface ListParams {
  page: number;
  page_size: number;
  sort?: string;
  q?: string;
  filters: Record<string, string>;
}

export interface UserRef {
  id: UUID;
  name: string;
}
export interface AuditStamp {
  created_at: ISODateTime;
  created_by: UserRef;
  updated_at: ISODateTime;
  updated_by: UserRef;
}

export interface AddressIn {
  street: string;
  street2?: string | null;
  city: string;
  postal_code: string;
  province?: string | null;
  country_code: string;
}

// ----- Auth -----
export interface MeOut {
  user: { id: UUID; email: string; name: string; locale: string | null };
  active_company: {
    id: UUID;
    name: string;
    base_currency: string;
    locale: string;
    timezone: string;
    date_format: string;
    logo_url: string | null;
  };
  companies: { id: UUID; name: string }[];
  permissions: string[];
  session: { idle_timeout_minutes: number; idle_expires_at: ISODateTime; expires_at: ISODateTime };
}

// ----- Usuarios y roles -----
export interface UserAssignment {
  company_id: UUID;
  company_name: string;
  roles: { id: UUID; name: string }[];
  is_default: boolean;
}
export interface UserOut {
  id: UUID;
  email: string;
  name: string;
  is_active: boolean;
  locked_until: ISODateTime | null;
  last_login_at: ISODateTime | null;
  assignments: UserAssignment[];
  version: number;
}
export interface UserCreate {
  email: string;
  name: string;
  password?: string;
  assignments: { company_id: UUID; role_ids: UUID[]; is_default: boolean }[];
}
export interface PermissionOut {
  module: string;
  resource: string;
  action: string;
  code: string;
  label_key: string;
}
export interface RoleOut {
  id: UUID;
  name: string;
  description: string | null;
  is_system: boolean;
  permission_codes: string[];
  user_count: number;
  version: number;
}

// ----- Empresa -----
export interface AddressOut extends AddressIn {
  id?: UUID;
}
export interface CompanyOut {
  id: UUID;
  legal_name: string;
  trade_name: string | null;
  tax_id: string;
  address: AddressOut;
  base_currency: string;
  fiscal_year_start_month: number;
  logo_url: string | null;
  version: number;
}
export interface SettingsOut {
  locale: string;
  timezone: string;
  date_format: string;
  session_idle_minutes: number;
  default_prices_include_tax: boolean;
  tax_id_uniqueness: 'warn' | 'block';
  default_warehouse_id: UUID | null;
  default_payment_term_id: UUID | null;
  version: number;
}
export interface FiscalYearOut {
  id: UUID;
  code: string;
  start_date: ISODate;
  end_date: ISODate;
  status: 'open' | 'closed';
}
export interface SeriesOut {
  id: UUID;
  document_type: string;
  code: string;
  prefix: string;
  padding: number;
  is_default: boolean;
  is_active: boolean;
  next_numbers: { fiscal_year_code: string; next_number: number }[];
  version: number;
}

// ----- Terceros -----
export interface PartnerAddress extends AddressIn {
  id?: UUID;
  type: 'billing' | 'delivery';
  label?: string | null;
  is_default: boolean;
}
export interface PartnerContact {
  id?: UUID;
  name: string;
  role?: string | null;
  email?: string | null;
  phone?: string | null;
  is_primary: boolean;
}
export interface PartnerBankAccount {
  id?: UUID;
  iban: string;
  bic?: string | null;
  holder?: string | null;
  is_default: boolean;
}
export interface PartnerIn {
  code?: string;
  name: string;
  trade_name?: string | null;
  tax_id?: string | null;
  email?: string | null;
  phone?: string | null;
  website?: string | null;
  currency_code?: string;
  customer_payment_term_id?: UUID | null;
  customer_payment_method_id?: UUID | null;
  credit_limit?: Decimal | null;
  salesperson_id?: UUID | null;
  supplier_payment_term_id?: UUID | null;
  supplier_payment_method_id?: UUID | null;
  addresses: PartnerAddress[];
  contacts: PartnerContact[];
  bank_accounts: PartnerBankAccount[];
  notes?: string | null;
}
export interface PartnerOut extends PartnerIn, AuditStamp {
  id: UUID;
  code: string;
  is_customer: boolean;
  is_supplier: boolean;
  is_active: boolean;
  version: number;
  warnings?: { code: 'DUPLICATE_TAX_ID'; matches: TaxIdMatch[] }[];
}
export interface TaxIdMatch {
  id: UUID;
  code: string;
  name: string;
  is_customer: boolean;
  is_supplier: boolean;
}
export interface PartnerListItem {
  id: UUID;
  code: string;
  name: string;
  tax_id: string | null;
  city: string | null;
  email: string | null;
  phone: string | null;
  is_active: boolean;
}

// ----- Productos -----
export type ProductType = 'storable' | 'consumable' | 'service';
export interface ProductIn {
  sku: string;
  name: string;
  description?: string | null;
  type: ProductType;
  category_id?: UUID | null;
  uom_id: UUID;
  purchase_uom_id?: UUID | null;
  sale_price: Decimal;
  standard_cost: Decimal;
  barcode?: string | null;
  sale_tax_ids: UUID[];
  purchase_tax_ids: UUID[];
  notes?: string | null;
}
export interface ProductOut extends ProductIn, AuditStamp {
  id: UUID;
  is_active: boolean;
  image_url: string | null;
  avg_cost?: Decimal;
  stock_summary?: { on_hand: Decimal; reserved: Decimal; available: Decimal; incoming: Decimal };
  version: number;
}
export interface ProductListItem {
  id: UUID;
  sku: string;
  name: string;
  type: ProductType;
  category_name: string | null;
  uom_code: string;
  sale_price: Decimal;
  is_active: boolean;
}
export interface CategoryOut {
  id: UUID;
  name: string;
  parent_id: UUID | null;
  path: string;
  depth: number;
  version: number;
}

// ----- Maestros simples -----
export interface UomOut {
  id: UUID;
  category_id: UUID;
  code: string;
  name: string;
  ratio: Decimal;
  rounding: Decimal;
  is_reference: boolean;
  is_active: boolean;
  version: number;
}
export interface UomCategoryOut {
  id: UUID;
  name: string;
  uoms: UomOut[];
}
export interface TaxIn {
  name: string;
  code: string;
  rate: Decimal;
  scope: 'sale' | 'purchase';
  ledger_account_code?: string | null;
  valid_from?: ISODate | null;
  valid_to?: ISODate | null;
}
export interface TaxOut extends TaxIn {
  id: UUID;
  is_active: boolean;
  version: number;
}
export interface CurrencyOut {
  code: string;
  name: string;
  symbol: string;
  decimals: number;
  enabled: boolean;
}
export interface RateOut {
  id: UUID;
  date: ISODate;
  rate: Decimal;
}
export interface PaymentTermLine {
  percent: Decimal;
  days: number;
  end_of_month: boolean;
}
export interface PaymentTermOut {
  id: UUID;
  name: string;
  lines: PaymentTermLine[];
  version: number;
}
export type PaymentMethodKind = 'cash' | 'transfer' | 'card' | 'promissory_note' | 'other';
export interface PaymentMethodOut {
  id: UUID;
  name: string;
  code: string;
  kind: PaymentMethodKind;
  version?: number;
}
export interface WarehouseOut {
  id: UUID;
  code: string;
  name: string;
  address?: AddressIn | null;
  allow_negative_stock: boolean;
  is_active: boolean;
  version: number;
}
