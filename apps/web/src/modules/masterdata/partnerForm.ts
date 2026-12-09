import { z } from 'zod';
import type { PartnerIn, PartnerOut } from '@/api/types';
import { isValidIban, normalizeIban } from '@/shared/lib/iban';
import { blankToNull, decimalString, optionalEmail, optionalText, requiredText } from '@/shared/lib/forms';

const address = z.object({
  server_id: z.string().optional(),
  type: z.enum(['billing', 'delivery']),
  label: optionalText(80),
  is_default: z.boolean(),
  street: requiredText(200), street2: optionalText(200), city: requiredText(100), postal_code: requiredText(20),
  province: optionalText(100), country_code: z.string().length(2, 'validation.required'),
});
const contact = z.object({
  server_id: z.string().optional(), name: requiredText(120), role: optionalText(80), email: optionalEmail(), phone: optionalText(40), is_primary: z.boolean(),
});
const bank = z.object({
  server_id: z.string().optional(),
  iban: z.string().min(1, 'validation.required').refine((v) => isValidIban(v), 'validation.iban'),
  bic: optionalText(11), holder: optionalText(120), is_default: z.boolean(),
});

/** Exactamente una dirección fiscal (billing) principal. */
export function hasSingleDefaultBilling(addresses: { type: string; is_default: boolean }[]): boolean {
  return addresses.filter((a) => a.type === 'billing' && a.is_default).length === 1;
}

export const partnerSchema = z
  .object({
    code: optionalText(30), name: requiredText(200), trade_name: optionalText(200), tax_id: optionalText(40),
    email: optionalEmail(), phone: optionalText(40), website: optionalText(200), notes: optionalText(2000),
    payment_term_id: z.string(), payment_method_id: z.string(), credit_limit: decimalString({ min: '0' }),
    addresses: z.array(address), contacts: z.array(contact), bank_accounts: z.array(bank),
  })
  .refine((v) => hasSingleDefaultBilling(v.addresses), { path: ['addresses'], message: 'validation.oneBilling' })
  .refine((v) => v.contacts.filter((c) => c.is_primary).length <= 1, { path: ['contacts'], message: 'validation.onePrimary' });
export type PartnerValues = z.infer<typeof partnerSchema>;

export function emptyPartner(): PartnerValues {
  return {
    code: '', name: '', trade_name: '', tax_id: '', email: '', phone: '', website: '', notes: '',
    payment_term_id: '', payment_method_id: '', credit_limit: '',
    addresses: [{ type: 'billing', label: '', is_default: true, street: '', street2: '', city: '', postal_code: '', province: '', country_code: 'ES' }],
    contacts: [], bank_accounts: [],
  };
}

export function toValues(p: PartnerOut, kind: 'customers' | 'suppliers'): PartnerValues {
  const c = kind === 'customers';
  return {
    code: p.code, name: p.name, trade_name: p.trade_name ?? '', tax_id: p.tax_id ?? '', email: p.email ?? '', phone: p.phone ?? '', website: p.website ?? '', notes: p.notes ?? '',
    payment_term_id: (c ? p.customer_payment_term_id : p.supplier_payment_term_id) ?? '',
    payment_method_id: (c ? p.customer_payment_method_id : p.supplier_payment_method_id) ?? '',
    credit_limit: p.credit_limit ?? '',
    addresses: p.addresses.map((a) => ({ server_id: a.id, type: a.type === 'delivery' ? 'delivery' : 'billing', label: a.label ?? '', is_default: a.is_default, street: a.street, street2: a.street2 ?? '', city: a.city, postal_code: a.postal_code ?? '', province: a.province ?? '', country_code: a.country_code })),
    contacts: p.contacts.map((x) => ({ server_id: x.id, name: x.name, role: x.role ?? '', email: x.email ?? '', phone: x.phone ?? '', is_primary: x.is_primary })),
    bank_accounts: p.bank_accounts.map((b) => ({ server_id: b.id, iban: b.iban, bic: b.bic ?? '', holder: b.holder ?? '', is_default: b.is_default })),
  };
}

export function toPayload(v: PartnerValues, kind: 'customers' | 'suppliers'): PartnerIn {
  const c = kind === 'customers';
  return {
    ...(v.code.trim() ? { code: v.code.trim() } : {}),
    name: v.name.trim(), trade_name: blankToNull(v.trade_name), tax_id: blankToNull(v.tax_id), email: blankToNull(v.email), phone: blankToNull(v.phone),
    website: blankToNull(v.website), notes: blankToNull(v.notes),
    ...(c
      ? { customer_payment_term_id: v.payment_term_id || null, customer_payment_method_id: v.payment_method_id || null, credit_limit: v.credit_limit || null }
      : { supplier_payment_term_id: v.payment_term_id || null, supplier_payment_method_id: v.payment_method_id || null }),
    addresses: v.addresses.map((a) => ({ id: a.server_id, type: a.type, label: blankToNull(a.label), is_default: a.is_default, street: a.street.trim(), street2: blankToNull(a.street2), city: a.city.trim(), postal_code: a.postal_code.trim(), province: blankToNull(a.province), country_code: a.country_code.toUpperCase() })),
    contacts: v.contacts.map((x) => ({ id: x.server_id, name: x.name.trim(), role: blankToNull(x.role), email: blankToNull(x.email), phone: blankToNull(x.phone), is_primary: x.is_primary })),
    bank_accounts: v.bank_accounts.map((b) => ({ id: b.server_id, iban: normalizeIban(b.iban), bic: blankToNull(b.bic), holder: blankToNull(b.holder), is_default: b.is_default })),
  };
}
