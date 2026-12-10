"""Esquemas de informes y dashboard (docs/03-api.md §7)."""

import uuid
from datetime import date, datetime
from typing import Literal

from erp.shared.schemas import ApiModel, DecimalStr


class KpiOut(ApiModel):
    key: Literal["sales_month", "overdue_receivables", "orders_pending_delivery", "products_below_min"]
    value: DecimalStr
    previous_value: DecimalStr | None = None
    unit: Literal["currency", "count"]
    currency_code: str | None = None
    computed_at: datetime
    definition_key: str
    link: str | None = None


class DashboardOut(ApiModel):
    kpis: list[KpiOut]


class SalesReportRow(ApiModel):
    key_id: str | None
    key_code: str | None
    key_name: str
    quantity: DecimalStr | None = None
    invoice_count: int
    net_amount: DecimalStr


class SalesReportTotals(ApiModel):
    net_amount: DecimalStr
    invoice_count: int


class SalesReportOut(ApiModel):
    rows: list[SalesReportRow]
    totals: SalesReportTotals
    currency_code: str
    generated_at: datetime


class AgingRow(ApiModel):
    partner_id: uuid.UUID
    partner_code: str
    partner_name: str
    not_due: DecimalStr
    d1_30: DecimalStr
    d31_60: DecimalStr
    d61_90: DecimalStr
    d90_plus: DecimalStr
    total: DecimalStr


class AgingOut(ApiModel):
    as_of: date
    rows: list[AgingRow]
    totals: AgingRow | None
    currency_code: str
    generated_at: datetime


class CustomerSummaryOut(ApiModel):
    customer_id: uuid.UUID
    currency_code: str
    pending_balance: DecimalStr  # suma del pendiente de cobro de facturas confirmadas
    overdue_amount: DecimalStr  # parte del pendiente con vencimientos pasados
    credit_balance: DecimalStr  # saldo a favor: pendiente de rectificativas confirmadas sin aplicar
    credit_limit: DecimalStr | None
    credit_used: DecimalStr  # = pending_balance (F1; los pedidos aun sin facturar no consumen credito hasta F2)
    credit_available: DecimalStr | None
    invoiced_ytd: DecimalStr  # base facturada en el ejercicio en curso (rectificativas restan)
    last_invoice_date: date | None
    open_quotes: int
    open_orders: int  # confirmados pendientes de entrega o facturacion
    invoices: int
    overdue_invoices: int
    credit_notes: int
    payments: int
