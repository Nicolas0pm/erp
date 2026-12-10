"""Dashboard (RF-INF-001), informe de ventas (RF-INF-003) y antiguedad de saldos de cobros.

Consultas agregadas en SQL (sin cargar documentos). Las rectificativas restan (signo semantico, §8.4).
"""

import uuid
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import Date, Select, case, distinct, exists, func, literal, null, select
from sqlalchemy.orm import Session

from erp.modules.core.models import User
from erp.modules.inventory.models import StockLevel
from erp.modules.masterdata.models import Partner, Product, ProductCategory
from erp.modules.reporting.schemas import (
    AgingOut,
    AgingRow,
    CustomerSummaryOut,
    DashboardOut,
    KpiOut,
    SalesReportOut,
    SalesReportRow,
    SalesReportTotals,
)
from erp.modules.sales.models import SalesInvoice, SalesInvoiceInstallment, SalesInvoiceLine, SalesOrder, SalesQuote
from erp.modules.treasury.models import Payment
from erp.shared.clock import utcnow
from erp.shared.commercial import doc_context, today
from erp.shared.errors import AppError, not_found
from erp.shared.security import Principal

ZERO = Decimal(0)
SIGN = case((SalesInvoice.invoice_type == "credit_note", -1), else_=1)


def _month_range(d: date) -> tuple[date, date]:
    start = d.replace(day=1)
    nxt = (start + timedelta(days=32)).replace(day=1)
    return start, nxt


def _net_between(db: Session, start: date, end: date) -> Decimal:
    v = db.execute(
        select(func.coalesce(func.sum(SalesInvoice.amount_net * SIGN), 0)).where(
            SalesInvoice.status == "confirmed", SalesInvoice.invoice_date >= start, SalesInvoice.invoice_date < end
        )
    ).scalar_one()
    return Decimal(v)


def dashboard(p: Principal) -> DashboardOut:
    db = p.db
    cur = doc_context(db).base_currency
    now = utcnow()
    t = today(db)
    kpis: list[KpiOut] = []
    if p.has("sales.invoice.view"):
        start, end = _month_range(t)
        pstart, _ = _month_range(start - timedelta(days=1))
        kpis.append(
            KpiOut(
                key="sales_month",
                value=_net_between(db, start, end),
                previous_value=_net_between(db, pstart, start),
                unit="currency",
                currency_code=cur,
                computed_at=now,
                definition_key="kpi.sales_month",
                link="/sales/invoices",
            )
        )
        # Solo lo vencido: suma del pendiente de los vencimientos pasados (igual que customer_summary y aging)
        total = db.execute(
            select(func.coalesce(func.sum(SalesInvoiceInstallment.amount_residual), 0))
            .join(SalesInvoice, SalesInvoice.id == SalesInvoiceInstallment.invoice_id)
            .where(
                SalesInvoice.status == "confirmed",
                SalesInvoice.invoice_type == "invoice",
                SalesInvoiceInstallment.due_date < t,
                SalesInvoiceInstallment.amount_residual > 0,
            )
        ).scalar_one()
        kpis.append(
            KpiOut(
                key="overdue_receivables",
                value=Decimal(total),
                unit="currency",
                currency_code=cur,
                computed_at=now,
                definition_key="kpi.overdue_receivables",
                link="/sales/invoices?payment_status=overdue",
            )
        )
    if p.has("sales.order.view") or p.has("inventory.stock.view"):
        n = db.execute(
            select(func.count())
            .select_from(SalesOrder)
            .where(SalesOrder.status == "confirmed", SalesOrder.delivery_status != "delivered")
        ).scalar_one()
        kpis.append(
            KpiOut(
                key="orders_pending_delivery",
                value=Decimal(n),
                unit="count",
                computed_at=now,
                definition_key="kpi.orders_pending_delivery",
                link="/sales/orders?status=confirmed",
            )
        )
    if p.has("inventory.stock.view"):
        n2 = db.execute(
            select(func.count(distinct(StockLevel.product_id)))
            .join(Product, Product.id == StockLevel.product_id)
            .where(
                Product.type == "storable",
                Product.is_active.is_(True),
                StockLevel.qty_on_hand - StockLevel.qty_reserved <= 0,
            )
        ).scalar_one()
        kpis.append(
            KpiOut(
                key="products_below_min",
                value=Decimal(n2),
                unit="count",
                computed_at=now,
                definition_key="kpi.products_without_stock",
                link="/inventory/stock",
            )
        )
    return DashboardOut(kpis=kpis)


# ------------------------------------------------------------------------------ informe de ventas
def sales_report_where(
    *,
    group_by: str,
    date_from: date,
    date_to: date,
    customer_id: uuid.UUID | None,
    category_id: uuid.UUID | None,
    salesperson_id: uuid.UUID | None,
    include_credit_notes: bool,
) -> list[Any]:
    w: list[Any] = [
        SalesInvoice.status == "confirmed",
        SalesInvoice.invoice_date >= date_from,
        SalesInvoice.invoice_date <= date_to,
    ]
    if not include_credit_notes:
        w.append(SalesInvoice.invoice_type == "invoice")
    if customer_id:
        w.append(SalesInvoice.partner_id == customer_id)
    if salesperson_id:
        w.append(SalesInvoice.salesperson_id == salesperson_id)
    if category_id and group_by not in ("product", "category"):
        w.append(
            exists().where(
                SalesInvoiceLine.invoice_id == SalesInvoice.id,
                SalesInvoiceLine.product_id == Product.id,
                Product.category_id == category_id,
            )
        )
    return w


def sales_report_stmt(
    db: Session,
    *,
    group_by: str,
    date_from: date,
    date_to: date,
    customer_id: uuid.UUID | None,
    category_id: uuid.UUID | None,
    salesperson_id: uuid.UUID | None,
    include_credit_notes: bool,
) -> Select[Any]:
    if (date_to - date_from).days > 365:
        raise AppError(422, "RANGE_TOO_LARGE", "El rango maximo es de 366 dias")
    if date_to < date_from:
        raise AppError(422, "VALIDATION_ERROR", "date_to es anterior a date_from")
    sign = SIGN if include_credit_notes else 1
    base_where = sales_report_where(
        group_by=group_by,
        date_from=date_from,
        date_to=date_to,
        customer_id=customer_id,
        category_id=category_id,
        salesperson_id=salesperson_id,
        include_credit_notes=include_credit_notes,
    )
    if group_by in ("product", "category"):
        stmt = (
            select(
                (Product.id if group_by == "product" else ProductCategory.id).label("key_id"),
                (Product.sku if group_by == "product" else ProductCategory.name).label("key_code"),
                (Product.name if group_by == "product" else ProductCategory.name).label("key_name"),
                func.sum(SalesInvoiceLine.quantity * sign).label("quantity"),
                func.count(distinct(SalesInvoice.id)).label("invoice_count"),
                func.sum(SalesInvoiceLine.line_net * sign).label("net_amount"),
            )
            .select_from(SalesInvoiceLine)
            .join(SalesInvoice, SalesInvoice.id == SalesInvoiceLine.invoice_id)
            .join(Product, Product.id == SalesInvoiceLine.product_id)
        )
        if group_by == "category":
            stmt = stmt.join(ProductCategory, ProductCategory.id == Product.category_id)
            if category_id:
                stmt = stmt.where(Product.category_id == category_id)
            stmt = stmt.group_by(ProductCategory.id, ProductCategory.name)
        else:
            if category_id:
                stmt = stmt.where(Product.category_id == category_id)
            stmt = stmt.group_by(Product.id, Product.sku, Product.name)
        ordered: Any = stmt.where(*base_where).order_by(func.sum(SalesInvoiceLine.line_net * sign).desc(), "key_name")
        return ordered  # type: ignore[no-any-return]
    keys: tuple[Any, ...]
    if group_by == "customer":
        keys = (Partner.id, Partner.code, Partner.name)
        key_cols: list[Any] = [
            Partner.id.label("key_id"),
            Partner.code.label("key_code"),
            Partner.name.label("key_name"),
        ]
    elif group_by == "month":
        m = func.to_char(SalesInvoice.invoice_date, "YYYY-MM")
        key_cols = [m.label("key_id"), m.label("key_code"), m.label("key_name")]
        keys = (m,)
    else:  # salesperson
        keys = (User.id, User.email, User.name)
        key_cols = [User.id.label("key_id"), User.email.label("key_code"), User.name.label("key_name")]
    hdr: Select[Any] = select(
        *key_cols,
        null().label("quantity"),
        func.count(distinct(SalesInvoice.id)).label("invoice_count"),
        func.sum(SalesInvoice.amount_net * sign).label("net_amount"),
    ).select_from(SalesInvoice)
    if group_by == "customer":
        hdr = hdr.join(Partner, Partner.id == SalesInvoice.partner_id)
    elif group_by == "salesperson":
        hdr = hdr.outerjoin(User, User.id == SalesInvoice.salesperson_id)
    return hdr.where(*base_where).group_by(*keys).order_by(func.sum(SalesInvoice.amount_net * sign).desc(), "key_name")


def sales_report(
    p: Principal,
    *,
    group_by: str,
    date_from: date,
    date_to: date,
    customer_id: uuid.UUID | None,
    category_id: uuid.UUID | None,
    salesperson_id: uuid.UUID | None,
    include_credit_notes: bool,
) -> SalesReportOut:
    db = p.db
    stmt = sales_report_stmt(
        db,
        group_by=group_by,
        date_from=date_from,
        date_to=date_to,
        customer_id=customer_id,
        category_id=category_id,
        salesperson_id=salesperson_id,
        include_credit_notes=include_credit_notes,
    )
    rows = db.execute(stmt).all()
    with_qty = group_by in ("product", "category")
    out = [
        SalesReportRow(
            key_id=str(r.key_id) if r.key_id is not None else None,
            key_code=r.key_code,
            key_name=r.key_name or "(sin asignar)",
            quantity=Decimal(r.quantity) if with_qty else None,
            invoice_count=int(r.invoice_count),
            net_amount=Decimal(r.net_amount),
        )
        for r in rows
    ]
    tot_net = sum((r.net_amount for r in out), ZERO)
    # facturas distintas del periodo (una factura puede aparecer en varias filas de producto o categoria)
    count_q = select(func.count(distinct(SalesInvoice.id))).where(
        *sales_report_where(
            group_by="customer",
            date_from=date_from,
            date_to=date_to,
            customer_id=customer_id,
            category_id=category_id,
            salesperson_id=salesperson_id,
            include_credit_notes=include_credit_notes,
        )
    )
    n = db.execute(count_q).scalar_one()
    return SalesReportOut(
        rows=out,
        totals=SalesReportTotals(net_amount=tot_net, invoice_count=int(n)),
        currency_code=doc_context(db).base_currency,
        generated_at=utcnow(),
    )


# ------------------------------------------------------------------------------ antiguedad de saldos
def receivables_aging(p: Principal, as_of: date | None) -> AgingOut:
    db = p.db
    d = as_of or today(db)
    days = literal(d, Date) - SalesInvoiceInstallment.due_date
    res = SalesInvoiceInstallment.amount_residual
    stmt = (
        select(
            Partner.id,
            Partner.code,
            Partner.name,
            func.coalesce(func.sum(case((days <= 0, res), else_=0)), 0).label("not_due"),
            func.coalesce(func.sum(case(((days >= 1) & (days <= 30), res), else_=0)), 0).label("d1_30"),
            func.coalesce(func.sum(case(((days >= 31) & (days <= 60), res), else_=0)), 0).label("d31_60"),
            func.coalesce(func.sum(case(((days >= 61) & (days <= 90), res), else_=0)), 0).label("d61_90"),
            func.coalesce(func.sum(case((days > 90, res), else_=0)), 0).label("d90_plus"),
            func.sum(res).label("total"),
        )
        .select_from(SalesInvoiceInstallment)
        .join(SalesInvoice, SalesInvoice.id == SalesInvoiceInstallment.invoice_id)
        .join(Partner, Partner.id == SalesInvoice.partner_id)
        .where(SalesInvoice.status == "confirmed", SalesInvoice.invoice_type == "invoice", res > 0)
        .group_by(Partner.id, Partner.code, Partner.name)
        .order_by(Partner.code)
    )
    rows = [
        AgingRow(
            partner_id=r[0],
            partner_code=r[1],
            partner_name=r[2],
            not_due=r.not_due,
            d1_30=r.d1_30,
            d31_60=r.d31_60,
            d61_90=r.d61_90,
            d90_plus=r.d90_plus,
            total=r.total,
        )
        for r in db.execute(stmt).all()
    ]
    totals = None
    if rows:
        z = uuid.UUID(int=0)
        totals = AgingRow(
            partner_id=z,
            partner_code="",
            partner_name="TOTAL",
            not_due=sum((r.not_due for r in rows), ZERO),
            d1_30=sum((r.d1_30 for r in rows), ZERO),
            d31_60=sum((r.d31_60 for r in rows), ZERO),
            d61_90=sum((r.d61_90 for r in rows), ZERO),
            d90_plus=sum((r.d90_plus for r in rows), ZERO),
            total=sum((r.total for r in rows), ZERO),
        )
    return AgingOut(
        as_of=d, rows=rows, totals=totals, currency_code=doc_context(db).base_currency, generated_at=utcnow()
    )


def customer_summary(p: Principal, customer_id: uuid.UUID) -> CustomerSummaryOut:
    db = p.db
    c = db.execute(select(Partner).where(Partner.id == customer_id, Partner.is_customer.is_(True))).scalar_one_or_none()
    if c is None:
        raise not_found("Cliente")
    t = today(db)
    conf = [SalesInvoice.partner_id == customer_id, SalesInvoice.status == "confirmed"]
    inv_ = [*conf, SalesInvoice.invoice_type == "invoice"]
    pending = db.execute(select(func.coalesce(func.sum(SalesInvoice.amount_residual), 0)).where(*inv_)).scalar_one()
    overdue_exists = exists().where(
        SalesInvoiceInstallment.invoice_id == SalesInvoice.id,
        SalesInvoiceInstallment.due_date < t,
        SalesInvoiceInstallment.amount_residual > 0,
    )
    overdue = db.execute(
        select(func.coalesce(func.sum(SalesInvoiceInstallment.amount_residual), 0))
        .join(SalesInvoice, SalesInvoice.id == SalesInvoiceInstallment.invoice_id)
        .where(*inv_, SalesInvoiceInstallment.due_date < t)
    ).scalar_one()
    n_overdue = db.execute(select(func.count()).select_from(SalesInvoice).where(*inv_, overdue_exists)).scalar_one()
    credit = db.execute(
        select(func.coalesce(func.sum(SalesInvoice.amount_residual), 0)).where(
            *conf, SalesInvoice.invoice_type == "credit_note"
        )
    ).scalar_one()
    start = t.replace(month=1, day=1)
    ytd = db.execute(
        select(func.coalesce(func.sum(SalesInvoice.amount_net * SIGN), 0)).where(
            *conf, SalesInvoice.invoice_date >= start
        )
    ).scalar_one()
    counts = dict(
        db.execute(
            select(SalesInvoice.invoice_type, func.count()).where(*conf).group_by(SalesInvoice.invoice_type)
        ).all()
    )
    last = db.execute(select(func.max(SalesInvoice.invoice_date)).where(*conf)).scalar_one()
    quotes = db.execute(
        select(func.count())
        .select_from(SalesQuote)
        .where(SalesQuote.partner_id == customer_id, SalesQuote.status.in_(("draft", "sent")))
    ).scalar_one()
    orders = db.execute(
        select(func.count())
        .select_from(SalesOrder)
        .where(
            SalesOrder.partner_id == customer_id,
            SalesOrder.status == "confirmed",
            (SalesOrder.delivery_status != "delivered") | (SalesOrder.invoice_status != "invoiced"),
        )
    ).scalar_one()
    pays = db.execute(
        select(func.count())
        .select_from(Payment)
        .where(Payment.partner_id == customer_id, Payment.direction == "inbound", Payment.status == "posted")
    ).scalar_one()
    limit = c.credit_limit
    return CustomerSummaryOut(
        customer_id=c.id,
        currency_code=doc_context(db).base_currency,
        pending_balance=Decimal(pending),
        overdue_amount=Decimal(overdue),
        credit_balance=Decimal(credit),
        credit_limit=limit,
        credit_used=Decimal(pending),
        credit_available=(limit - Decimal(pending)) if limit is not None else None,
        invoiced_ytd=Decimal(ytd),
        last_invoice_date=last,
        open_quotes=int(quotes),
        open_orders=int(orders),
        invoices=int(counts.get("invoice", 0)),
        overdue_invoices=int(n_overdue),
        credit_notes=int(counts.get("credit_note", 0)),
        payments=int(pays),
    )
