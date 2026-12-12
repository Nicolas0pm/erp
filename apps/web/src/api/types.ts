/**
 * Tipos del contrato de API. Los modelos vienen del cliente generado por Orval
 * (`npm run api:generate`, fuente: apps/api/openapi.json); aquí solo se reexportan con los
 * nombres usados en la app y se añaden los tipos de apoyo del frontend (parámetros de listado, etc.).
 */
export type {
  AddressOut,
  AssignmentIn as UserAssignmentIn,
  AssignmentOut as UserAssignment,
  BankAccountIn as PartnerBankAccount,
  CategoryOut,
  CompanyOut,
  CurrencyOut,
  FiscalYearOut,
  PartnerContactIn as PartnerContact,
  PartnerIn,
  PartnerListItem,
  PartnerOut,
  PaymentMethodOut,
  PaymentTermLineIn as PaymentTermLine,
  PaymentTermOut,
  PermissionOut,
  ProductIn,
  ProductListItem,
  ProductOut,
  RateOut,
  RoleOut,
  SeriesOut,
  SettingsOut,
  TaxIdMatch,
  TaxIn,
  TaxOut,
  UomCategoryOut,
  UomOut,
  UserCreate,
  UserOut,
  UserRef,
  WarehouseOut,
} from './generated/model';
export type { MeOut } from './generated/model';
export type { PartnerAddressIn as PartnerAddress } from './generated/model';
export type { AddressIn } from './generated/model';

export type UUID = string;
export type Decimal = string;
export type ISODate = string;
export type ISODateTime = string;

export type ProductType = 'storable' | 'consumable' | 'service';
export type PaymentMethodKind = 'cash' | 'transfer' | 'card' | 'promissory_note' | 'other';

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

/** Referencia a un documento relacionado (origen/destino) con su estado. */
export interface RelatedDocRef {
  type: string;
  id: UUID;
  number: string | null;
  status: string;
  date: ISODate;
}
