"""Facturas de proveedor (RF-COM-006/008/011): borrador -> confirmada (inmutable) -> anulada (sin pagos).

El numero interno se asigna al confirmar (03 §5.3). No se factura mas de lo recibido (lineas enlazadas a la orden).
"""

import uuid
from collections import defaultdict
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import Select, exists, func, or_, select
from sqlalchemy.orm import Session, selectinload

from erp.modules.core.models import DocumentSeries, FiscalYear
from erp.modules.masterdata.models import Partner, Product, Tax
from erp.modules.purchasing import related as rel
from erp.modules.purchasing.common import (
    INVOICEABLE_STATES,
    drafted_by_order_line,
    new_number,
    snapshot_for,
    stamps,
)
from erp.modules.purchasing.models import (
    PurchaseOrder,
    PurchaseOrderLine,
    PurchaseReceipt,
    PurchaseReceiptLine,
    SupplierInvoice,
    SupplierInvoiceInstallment,
    SupplierInvoiceLine,
    SupplierInvoiceLineTax,
    SupplierInvoiceTax,
)
from erp.modules.purchasing.schemas import (
    InstallmentOut,
    SeriesRef,
    SupplierInvoiceGenerateIn,
    SupplierInvoiceIn,
    SupplierInvoiceLineIn,
    SupplierInvoiceLineOut,
    SupplierInvoiceListItem,
    SupplierInvoiceOut,
    SupplierInvoicePatch,
)
from erp.modules.treasury.models import Payment, PaymentAllocation
from erp.shared.clock import utcnow
from erp.shared.commercial import (
    PartnerRef,
    ResolvedLine,
    TaxBreakdownOut,
    build_installments,
    check_address,
    check_currency,
    check_payment_refs,
    default_billing_address,
    doc_context,
    line_fields,
    load_supplier,
    partner_snapshot,
    resolve_lines,
    today,
    totals_for,
    totals_from_rows,
    totals_out,
)
from erp.shared.dbutil import check_version, flush_checked
from erp.shared.errors import AppError, FieldError, conflict, not_found
from erp.shared.events import emit
from erp.shared.ids import uuid7
from erp.shared.money import LineResult
from erp.shared.pagination import ListParams, apply_sort, ilike_any
from erp.shared.security import Principal

ZERO = Decimal(0)
DUP = conflict("DUPLICATE_SUPPLIER_INVOICE", "Ya existe una factura confirmada de este proveedor con ese numero")
SORTABLE = {
    "number": SupplierInvoice.number,
    "supplier_invoice_number": SupplierInvoice.supplier_invoice_number,
    "date": SupplierInvoice.invoice_date,
    "due_date": SupplierInvoice.due_date,
    "total": SupplierInvoice.amount_total,
    "status": SupplierInvoice.status,
    "created_at": SupplierInvoice.created_at,
}


def _err(status: int, code: str, field: str, detail: str) -> AppError:
    return AppError(status, code, detail, errors=[FieldError(field=field, code=code)])


# ------------------------------------------------------------------------------ carga y salida
def load_invoice(db: Session, iid: uuid.UUID) -> SupplierInvoice:
    i = db.execute(
        select(SupplierInvoice)
        .where(SupplierInvoice.id == iid)
        .options(
            selectinload(SupplierInvoice.lines).selectinload(SupplierInvoiceLine.taxes),
            selectinload(SupplierInvoice.taxes),
            selectinload(SupplierInvoice.installments),
        )
        .execution_options(populate_existing=True)
    ).scalar_one_or_none()
    if i is None:
        raise not_found("Factura de proveedor")
    return i


def effective_payment_status(db: Session, i: SupplierInvoice) -> str:
    if i.status == "confirmed" and i.amount_residual > 0:
        t = today(db)
        if any(x.due_date < t and x.amount_residual > 0 for x in i.installments):
            return "overdue"
    return i.payment_status


def invoice_out(db: Session, i: SupplierInvoice) -> SupplierInvoiceOut:
    t = totals_from_rows(db, i.lines, i.prices_include_tax)
    totals = totals_out(i.currency_code, t)
    totals.subtotal, totals.tax_total, totals.total = i.amount_net, i.amount_tax, i.amount_total
    if i.taxes:  # confirmada: el desglose guardado manda
        totals.tax_breakdown = [
            TaxBreakdownOut(tax_id=x.tax_id, name=x.tax_name, rate=x.tax_rate, base=x.base_amount, amount=x.tax_amount)
            for x in sorted(i.taxes, key=lambda x: x.tax_name)
        ]
    series = db.get(DocumentSeries, i.series_id) if i.series_id else None
    fy = db.get(FiscalYear, i.fiscal_year_id) if i.fiscal_year_id else None
    origin, targets = rel.related_of(db, "supplier_invoice", i.id)
    confirmed = i.status != "draft"
    return SupplierInvoiceOut(
        id=i.id,
        number=i.number,
        status=i.status,
        version=i.version,
        partner_id=i.partner_id,
        date=i.invoice_date,
        currency_code=i.currency_code,
        exchange_rate=i.exchange_rate,
        prices_include_tax=i.prices_include_tax,
        payment_term_id=i.payment_term_id,
        payment_method_id=i.payment_method_id,
        invoice_address_id=i.billing_address_id,
        delivery_address_id=i.delivery_address_id,
        notes=i.notes,
        internal_notes=i.internal_notes,
        partner=snapshot_for(db, i.partner_snapshot, i.partner_id, i.billing_address_id),
        totals=totals,
        related=origin + targets,
        supplier_invoice_number=i.supplier_invoice_number,
        internal_number=i.number,
        series=SeriesRef(id=series.id, code=series.code) if series else None,
        fiscal_year_code=fy.code if fy else None,
        due_date=i.due_date,
        confirmed_at=i.confirmed_at,
        cancelled_at=i.cancelled_at,
        cancel_reason=i.cancel_reason,
        installments=[
            InstallmentOut(due_date=x.due_date, amount=x.amount, amount_paid=x.amount - x.amount_residual)
            for x in i.installments
        ],
        amount_paid=(i.amount_total - i.amount_residual) if confirmed else ZERO,
        amount_residual=i.amount_residual,
        payment_status=effective_payment_status(db, i),
        lines=[
            SupplierInvoiceLineOut(
                **line_fields(ln, res), order_line_id=ln.order_line_id, receipt_line_id=ln.receipt_line_id
            )
            for ln, res in zip(i.lines, t.lines, strict=True)
        ],
        **stamps(db, i),
    )


def get_invoice(db: Session, iid: uuid.UUID) -> SupplierInvoiceOut:
    return invoice_out(db, load_invoice(db, iid))


# ------------------------------------------------------------------------------ validaciones
def _check_duplicate(db: Session, partner_id: uuid.UUID, number: str, exclude: uuid.UUID | None = None) -> None:
    q = select(SupplierInvoice.id).where(
        SupplierInvoice.partner_id == partner_id,
        SupplierInvoice.status == "confirmed",
        func.lower(func.btrim(SupplierInvoice.supplier_invoice_number)) == number.strip().lower(),
    )
    if exclude:
        q = q.where(SupplierInvoice.id != exclude)
    if db.execute(q.limit(1)).first() is not None:
        raise DUP


def _check_links(
    db: Session, partner_id: uuid.UUID, lines: list[SupplierInvoiceLineIn], resolved: list[ResolvedLine]
) -> None:
    """Las lineas enlazadas deben ser del mismo proveedor y de documentos facturables."""
    ol_ids = {ln.order_line_id for ln in lines if ln.order_line_id}
    rl_ids = {ln.receipt_line_id for ln in lines if ln.receipt_line_id}
    olines = (
        {
            ol.id: (ol, o)
            for ol, o in db.execute(
                select(PurchaseOrderLine, PurchaseOrder)
                .join(PurchaseOrder, PurchaseOrder.id == PurchaseOrderLine.order_id)
                .where(PurchaseOrderLine.id.in_(ol_ids))
            ).all()
        }
        if ol_ids
        else {}
    )
    rlines = (
        {
            rl.id: (rl, r)
            for rl, r in db.execute(
                select(PurchaseReceiptLine, PurchaseReceipt)
                .join(PurchaseReceipt, PurchaseReceipt.id == PurchaseReceiptLine.receipt_id)
                .where(PurchaseReceiptLine.id.in_(rl_ids))
            ).all()
        }
        if rl_ids
        else {}
    )
    for i, (ln, r) in enumerate(zip(lines, resolved, strict=True)):
        if ln.receipt_line_id:
            hit = rlines.get(ln.receipt_line_id)
            if hit is None or hit[1].partner_id != partner_id or hit[1].status != "validated":
                raise _err(
                    422, "INVALID_REFERENCE", f"lines[{i}].receipt_line_id", "La linea de recepcion no es valida"
                )
            if ln.order_line_id and ln.order_line_id != hit[0].order_line_id:
                raise _err(
                    422, "INVALID_REFERENCE", f"lines[{i}].order_line_id", "No coincide con la linea de la recepcion"
                )
            ln.order_line_id = hit[0].order_line_id
            if ln.order_line_id not in olines:
                olines[ln.order_line_id] = next(
                    (ol, o)
                    for ol, o in db.execute(
                        select(PurchaseOrderLine, PurchaseOrder)
                        .join(PurchaseOrder, PurchaseOrder.id == PurchaseOrderLine.order_id)
                        .where(PurchaseOrderLine.id == ln.order_line_id)
                    ).all()
                )
        if ln.order_line_id:
            hit_o = olines.get(ln.order_line_id)
            if hit_o is None or hit_o[1].partner_id != partner_id or hit_o[1].status not in INVOICEABLE_STATES:
                raise _err(
                    422, "INVALID_REFERENCE", f"lines[{i}].order_line_id", "La linea de la orden no es facturable"
                )
            if hit_o[0].uom_id != r.uom.id:
                raise _err(422, "UOM_MISMATCH", f"lines[{i}].uom_id", "La unidad debe coincidir con la de la orden")


def _set_installments(db: Session, inv_: SupplierInvoice, override: list[Any] | None) -> None:
    if override is None:
        return
    for x in list(inv_.installments):
        inv_.installments.remove(x)
    db.flush()
    for n, row in enumerate(sorted(override, key=lambda r: r.due_date), 1):
        inv_.installments.append(
            SupplierInvoiceInstallment(
                id=uuid7(),
                company_id=inv_.company_id,
                seq=n,
                due_date=row.due_date,
                amount=row.amount,
                amount_residual=row.amount,
            )
        )


# ------------------------------------------------------------------------------ lineas
def _apply_line(
    db: Session,
    inv_: SupplierInvoice,
    line: SupplierInvoiceLine,
    r: ResolvedLine,
    res: LineResult,
    idx: int,
    link: SupplierInvoiceLineIn,
) -> None:
    line.line_no = idx
    line.product_id = r.product.id if r.product else None
    line.description = r.description
    line.quantity = r.quantity
    line.uom_id = r.uom.id
    line.unit_price = r.unit_price
    line.discount_pct = r.discount_pct
    line.line_net = res.net
    line.order_line_id = link.order_line_id
    line.receipt_line_id = link.receipt_line_id
    line.taxes = [
        SupplierInvoiceLineTax(
            company_id=inv_.company_id, invoice_id=inv_.id, tax_id=t.id, tax_name=t.name, tax_rate=t.rate
        )
        for t in r.taxes
    ]


def _set_lines(
    db: Session, inv_: SupplierInvoice, lines_in: list[SupplierInvoiceLineIn], resolved: list[ResolvedLine]
) -> None:
    from erp.modules.purchasing.common import sync_lines

    _check_links(db, inv_.partner_id, lines_in, resolved)
    totals = totals_for(db, resolved, inv_.prices_include_tax)

    def create(r: ResolvedLine, res: LineResult, idx: int) -> SupplierInvoiceLine:
        ln = SupplierInvoiceLine(id=uuid7(), company_id=inv_.company_id, invoice_id=inv_.id)
        _apply_line(db, inv_, ln, r, res, idx, lines_in[idx - 1])
        return ln

    def update(ln: SupplierInvoiceLine, r: ResolvedLine, res: LineResult, idx: int) -> None:
        _apply_line(db, inv_, ln, r, res, idx, lines_in[idx - 1])

    sync_lines(db, inv_.lines, resolved, totals.lines, create=create, update=update)
    inv_.amount_net, inv_.amount_tax, inv_.amount_total = totals.net, totals.tax, totals.total


# ------------------------------------------------------------------------------ operaciones
def create_invoice(p: Principal, data: SupplierInvoiceIn) -> SupplierInvoiceOut:
    db = p.db
    check_currency(db, data.currency_code)
    partner = load_supplier(db, data.partner_id)
    _check_duplicate(db, partner.id, data.supplier_invoice_number)
    d = data.date or today(db)
    term = data.payment_term_id or partner.supplier_payment_term_id
    method = data.payment_method_id or partner.supplier_payment_method_id
    check_payment_refs(db, term, method)
    check_address(db, partner.id, data.invoice_address_id, "invoice_address_id")
    check_address(db, partner.id, data.delivery_address_id, "delivery_address_id")
    pit = data.prices_include_tax if data.prices_include_tax is not None else doc_context(db).default_prices_include_tax
    resolved = resolve_lines(db, data.lines)
    i = SupplierInvoice(
        id=uuid7(),
        company_id=p.active_company,
        supplier_invoice_number=data.supplier_invoice_number.strip(),
        partner_id=partner.id,
        invoice_date=d,
        status="draft",
        payment_status="pending",
        amount_residual=ZERO,
        currency_code=doc_context(db).base_currency,
        exchange_rate=Decimal(1),
        prices_include_tax=pit,
        payment_term_id=term,
        payment_method_id=method,
        billing_address_id=data.invoice_address_id or default_billing_address(db, partner.id),
        delivery_address_id=data.delivery_address_id,
        notes=data.notes,
        internal_notes=data.internal_notes,
    )
    i.lines, i.installments, i.taxes = [], [], []
    db.add(i)
    flush_checked(db)
    _set_lines(db, i, data.lines, resolved)
    _set_installments(db, i, data.due_dates_override)
    flush_checked(db)
    return invoice_out(db, load_invoice(db, i.id))


def _require_draft(i: SupplierInvoice) -> None:
    if i.status != "draft":
        raise conflict("INVOICE_IMMUTABLE", "La factura no esta en borrador: no se puede modificar")


def update_invoice(p: Principal, iid: uuid.UUID, data: SupplierInvoicePatch) -> SupplierInvoiceOut:
    db = p.db
    i = load_invoice(db, iid)
    check_version(i, data.version)
    _require_draft(i)
    sent = data.model_fields_set
    if "currency_code" in sent:
        check_currency(db, data.currency_code)
    partner = db.get(Partner, i.partner_id)
    assert partner is not None
    if data.partner_id is not None and data.partner_id != i.partner_id:
        partner = load_supplier(db, data.partner_id)
        i.partner_id = partner.id
        i.billing_address_id = default_billing_address(db, partner.id)
        i.delivery_address_id = None
    if data.supplier_invoice_number is not None:
        i.supplier_invoice_number = data.supplier_invoice_number.strip()
    _check_duplicate(db, i.partner_id, i.supplier_invoice_number, exclude=i.id)
    if data.date is not None:
        i.invoice_date = data.date
    if "payment_term_id" in sent or "payment_method_id" in sent:
        term = data.payment_term_id if "payment_term_id" in sent else i.payment_term_id
        method = data.payment_method_id if "payment_method_id" in sent else i.payment_method_id
        check_payment_refs(db, term, method)
        i.payment_term_id, i.payment_method_id = term, method
    if "invoice_address_id" in sent:
        check_address(db, partner.id, data.invoice_address_id, "invoice_address_id")
        i.billing_address_id = data.invoice_address_id
    if "delivery_address_id" in sent:
        check_address(db, partner.id, data.delivery_address_id, "delivery_address_id")
        i.delivery_address_id = data.delivery_address_id
    for f in ("notes", "internal_notes"):
        if f in sent:
            setattr(i, f, getattr(data, f))
    if data.prices_include_tax is not None:
        i.prices_include_tax = data.prices_include_tax
    if data.lines is not None:
        _set_lines(db, i, data.lines, resolve_lines(db, data.lines))
    elif data.prices_include_tax is not None:
        t = totals_from_rows(db, i.lines, i.prices_include_tax)
        i.amount_net, i.amount_tax, i.amount_total = t.net, t.tax, t.total
    if "due_dates_override" in sent:
        if data.due_dates_override is None:
            _set_installments(db, i, [])
        else:
            _set_installments(db, i, data.due_dates_override)
    flush_checked(db)
    return invoice_out(db, load_invoice(db, i.id))


def delete_invoice(p: Principal, iid: uuid.UUID) -> None:
    i = load_invoice(p.db, iid)
    _require_draft(i)
    p.db.delete(i)
    flush_checked(p.db)


# ------------------------------------------------------------------------------ confirmar
def _check_not_over_invoiced(db: Session, i: SupplierInvoice) -> dict[uuid.UUID, PurchaseOrderLine]:
    """No se factura mas de lo recibido (lineas almacenables) ni mas de lo pedido; bloquea las lineas de orden."""
    asked_ol: dict[uuid.UUID, Decimal] = defaultdict(lambda: ZERO)
    asked_rl: dict[uuid.UUID, Decimal] = defaultdict(lambda: ZERO)
    for ln in i.lines:
        if ln.order_line_id:
            asked_ol[ln.order_line_id] += ln.quantity
        if ln.receipt_line_id:
            asked_rl[ln.receipt_line_id] += ln.quantity
    locked: dict[uuid.UUID, PurchaseOrderLine] = {}
    if asked_ol:
        rows = db.execute(
            select(PurchaseOrderLine, Product.type)
            .outerjoin(Product, Product.id == PurchaseOrderLine.product_id)
            .where(PurchaseOrderLine.id.in_(list(asked_ol)))
            .order_by(PurchaseOrderLine.id)
            .with_for_update(of=PurchaseOrderLine)
            .execution_options(populate_existing=True)
        ).all()
        kinds = {ol.id: t for ol, t in rows}
        locked = {ol.id: ol for ol, _ in rows}
        for idx, ln in enumerate(i.lines):
            if not ln.order_line_id:
                continue
            ol = locked[ln.order_line_id]
            limit = ol.qty_received if kinds[ol.id] == "storable" else ol.quantity
            if ol.qty_invoiced + asked_ol[ol.id] > limit:
                raise AppError(
                    422,
                    "QUANTITY_EXCEEDS_RECEIVED" if kinds[ol.id] == "storable" else "QUANTITY_EXCEEDS_ORDERED",
                    "No se puede facturar mas de lo recibido"
                    if kinds[ol.id] == "storable"
                    else "No se puede facturar mas de lo pedido",
                    errors=[FieldError(field=f"lines[{idx}].quantity", code="QUANTITY_EXCEEDS_RECEIVED")],
                )
    if asked_rl:
        billed = dict(
            db.execute(
                select(SupplierInvoiceLine.receipt_line_id, func.sum(SupplierInvoiceLine.quantity))
                .join(SupplierInvoice, SupplierInvoice.id == SupplierInvoiceLine.invoice_id)
                .where(
                    SupplierInvoiceLine.receipt_line_id.in_(list(asked_rl)),
                    SupplierInvoice.status == "confirmed",
                    SupplierInvoice.id != i.id,
                )
                .group_by(SupplierInvoiceLine.receipt_line_id)
            ).all()
        )
        rls = {
            r.id: r
            for r in db.execute(select(PurchaseReceiptLine).where(PurchaseReceiptLine.id.in_(list(asked_rl)))).scalars()
        }
        for idx, ln in enumerate(i.lines):
            if (
                ln.receipt_line_id
                and Decimal(billed.get(ln.receipt_line_id, 0)) + asked_rl[ln.receipt_line_id]
                > rls[ln.receipt_line_id].quantity
            ):
                raise _err(
                    422,
                    "QUANTITY_EXCEEDS_RECEIVED",
                    f"lines[{idx}].quantity",
                    "No se puede facturar mas de lo recibido",
                )
    return locked


def _payload(db: Session, i: SupplierInvoice, partner: Partner) -> dict[str, Any]:
    taxes = (
        {t.id: t for t in db.execute(select(Tax).where(Tax.id.in_([x.tax_id for x in i.taxes]))).scalars()}
        if i.taxes
        else {}
    )
    products = {
        p.id: p
        for p in db.execute(
            select(Product).where(Product.id.in_([ln.product_id for ln in i.lines if ln.product_id]))
        ).scalars()
    }
    rate = i.exchange_rate
    return {
        "invoice_id": i.id,
        "number": i.number,
        "supplier_invoice_number": i.supplier_invoice_number,
        "date": i.invoice_date,
        "due_date": i.due_date,
        "currency_code": i.currency_code,
        "exchange_rate": rate,
        "partner": {"id": partner.id, "code": partner.code, "name": partner.name, "tax_id": partner.tax_id},
        "amounts": {
            "document": {"net": i.amount_net, "tax": i.amount_tax, "total": i.amount_total},
            "base": {"net": i.amount_net * rate, "tax": i.amount_tax * rate, "total": i.amount_total * rate},
        },
        "tax_breakdown": [
            {
                "tax_id": x.tax_id,
                "name": x.tax_name,
                "rate": x.tax_rate,
                "ledger_account_code": taxes[x.tax_id].ledger_account_code if x.tax_id in taxes else None,
                "base": x.base_amount,
                "amount": x.tax_amount,
            }
            for x in i.taxes
        ],
        "lines": [
            {
                "line_id": ln.id,
                "product_id": ln.product_id,
                "sku": products[ln.product_id].sku if ln.product_id else None,
                "category_id": products[ln.product_id].category_id if ln.product_id else None,
                "description": ln.description,
                "quantity": ln.quantity,
                "net": ln.line_net,
                "order_line_id": ln.order_line_id,
                "receipt_line_id": ln.receipt_line_id,
            }
            for ln in i.lines
        ],
        "installments": [{"due_date": x.due_date, "amount": x.amount} for x in i.installments],
    }


def confirm_invoice(p: Principal, iid: uuid.UUID, version: int) -> SupplierInvoiceOut:
    db = p.db
    i = load_invoice(db, iid)
    check_version(i, version)
    if i.status != "draft":
        raise conflict("INVALID_STATE_TRANSITION", "Solo se puede confirmar una factura en borrador")
    if not i.lines:
        raise AppError(
            422, "EMPTY_INVOICE", "La factura no tiene lineas", errors=[FieldError(field="lines", code="REQUIRED")]
        )
    partner = load_supplier(db, i.partner_id)
    _check_duplicate(db, partner.id, i.supplier_invoice_number, exclude=i.id)
    locked = _check_not_over_invoiced(db, i)
    t = totals_from_rows(db, i.lines, i.prices_include_tax)
    if t.total < 0:
        raise _err(422, "NEGATIVE_TOTAL", "lines", "El total de la factura no puede ser negativo")
    # vencimientos: los manuales (due_dates_override) deben sumar el total; si no, los de la condicion de pago
    if i.installments:
        if sum((x.amount for x in i.installments), ZERO) != t.total:
            raise _err(422, "INSTALLMENTS_SUM_MISMATCH", "due_dates_override", "Los vencimientos no suman el total")
        if any(x.due_date < i.invoice_date for x in i.installments):
            raise _err(
                422, "INVALID_DUE_DATE", "due_dates_override", "Un vencimiento es anterior a la fecha de la factura"
            )
    else:
        for n, (due, amount) in enumerate(build_installments(db, i.payment_term_id, i.invoice_date, t.total), 1):
            i.installments.append(
                SupplierInvoiceInstallment(
                    id=uuid7(), company_id=i.company_id, seq=n, due_date=due, amount=amount, amount_residual=amount
                )
            )
    for b in t.breakdown:
        i.taxes.append(
            SupplierInvoiceTax(
                company_id=i.company_id,
                tax_id=b.tax.id,
                tax_name=b.tax.name,
                tax_rate=b.tax.rate,
                base_amount=b.base,
                tax_amount=b.amount,
            )
        )
    flush_checked(db)  # hijos (vencimientos, desglose) mientras sigue en borrador (fn_child_guard)
    num = new_number(db, "supplier_invoice", i.invoice_date)
    snapshot = partner_snapshot(db, partner, i.billing_address_id)  # consultas antes de tocar la cabecera (autoflush)
    i.series_id, i.fiscal_year_id, i.number_seq, i.number = (
        num.series_id,
        num.fiscal_year_id,
        num.number_seq,
        num.number,
    )
    i.partner_snapshot = snapshot
    i.amount_net, i.amount_tax, i.amount_total = t.net, t.tax, t.total
    i.due_date = max((x.due_date for x in i.installments), default=i.invoice_date)
    i.amount_residual = t.total
    i.payment_status = "pending" if t.total > 0 else "paid"
    i.status = "confirmed"
    i.confirmed_at = utcnow()
    i.confirmed_by = p.user.id
    for ln in i.lines:
        if ln.order_line_id:
            locked[ln.order_line_id].qty_invoiced += ln.quantity
    flush_checked(db, {"ux_supplier_invoices_number": DUP})
    emit(db, "SupplierInvoiceConfirmed", "supplier_invoice", i.id, _payload(db, i, partner))
    return invoice_out(db, load_invoice(db, i.id))


# ------------------------------------------------------------------------------ anular
def cancel_invoice(p: Principal, iid: uuid.UUID, version: int, reason: str) -> SupplierInvoiceOut:
    db = p.db
    i = load_invoice(db, iid)
    check_version(i, version)
    if i.status != "confirmed":
        raise conflict("INVALID_STATE_TRANSITION", "Solo se puede anular una factura confirmada (un borrador se borra)")
    paid = db.execute(
        select(PaymentAllocation.id)
        .join(Payment, Payment.id == PaymentAllocation.payment_id)
        .where(PaymentAllocation.supplier_invoice_id == i.id, Payment.status == "posted")
        .limit(1)
    ).first()
    if paid is not None or i.amount_residual != i.amount_total:
        raise conflict("INVOICE_HAS_PAYMENTS", "La factura tiene pagos: anula primero los pagos")
    ol_ids = [ln.order_line_id for ln in i.lines if ln.order_line_id]
    if ol_ids:
        locked = {
            ol.id: ol
            for ol in db.execute(
                select(PurchaseOrderLine)
                .where(PurchaseOrderLine.id.in_(ol_ids))
                .order_by(PurchaseOrderLine.id)
                .with_for_update()
                .execution_options(populate_existing=True)
            ).scalars()
        }
        for ln in i.lines:
            if ln.order_line_id:
                locked[ln.order_line_id].qty_invoiced -= ln.quantity
    i.status = "cancelled"
    i.cancelled_at = utcnow()
    i.cancelled_by = p.user.id
    i.cancel_reason = reason
    flush_checked(db)
    partner = db.get(Partner, i.partner_id)
    assert partner is not None
    payload = _payload(db, i, partner)
    payload.update({"reason": reason, "cancelled_at": i.cancelled_at})
    emit(db, "SupplierInvoiceCancelled", "supplier_invoice", i.id, payload)
    return invoice_out(db, load_invoice(db, i.id))


# ------------------------------------------------------------------------------ generar desde orden o recepcion
# (orden, linea de orden, linea de recepcion o None, cantidad pendiente)
Cand = tuple[PurchaseOrder, PurchaseOrderLine, uuid.UUID | None, Decimal]


def generate_invoice(p: Principal, data: SupplierInvoiceGenerateIn) -> SupplierInvoiceOut:
    db = p.db
    wanted_lines = {x.source_line_id: x.quantity for x in data.lines} if data.lines else None
    ids = list(dict.fromkeys(data.source_ids))
    cands: list[Cand] = []
    if data.source_type == "order":
        orders = list(
            db.execute(
                select(PurchaseOrder)
                .where(PurchaseOrder.id.in_(ids))
                .options(selectinload(PurchaseOrder.lines).selectinload(PurchaseOrderLine.taxes))
            ).scalars()
        )
        if len(orders) != len(ids):
            raise not_found("Orden de compra")
        for o in orders:
            if o.status not in INVOICEABLE_STATES:
                raise conflict("ORDER_NOT_CONFIRMED", "La orden no esta confirmada")
        products = {
            x.id: x
            for x in db.execute(
                select(Product).where(
                    Product.id.in_([ln.product_id for o in orders for ln in o.lines if ln.product_id])
                )
            ).scalars()
        }
        drafted = drafted_by_order_line(db, [ln.id for o in orders for ln in o.lines])
        for o in orders:
            for ln in o.lines:
                prod = products.get(ln.product_id) if ln.product_id else None
                limit = ln.qty_received if (prod is not None and prod.type == "storable") else ln.quantity
                cands.append((o, ln, None, max(limit - ln.qty_invoiced - drafted.get(ln.id, ZERO), ZERO)))

        def key(c: Cand) -> uuid.UUID | None:
            return c[1].id

    else:
        receipts = list(
            db.execute(
                select(PurchaseReceipt).where(PurchaseReceipt.id.in_(ids)).options(selectinload(PurchaseReceipt.lines))
            ).scalars()
        )
        if len(receipts) != len(ids):
            raise not_found("Recepcion")
        if any(r.status != "validated" for r in receipts):
            raise conflict("RECEIPT_NOT_VALIDATED", "Solo se factura desde recepciones validadas")
        order_map = {
            o.id: o
            for o in db.execute(
                select(PurchaseOrder)
                .where(PurchaseOrder.id.in_({r.order_id for r in receipts}))
                .options(selectinload(PurchaseOrder.lines).selectinload(PurchaseOrderLine.taxes))
            ).scalars()
        }
        rl_ids = [rl.id for r in receipts for rl in r.lines]
        billed = dict(
            db.execute(
                select(SupplierInvoiceLine.receipt_line_id, func.sum(SupplierInvoiceLine.quantity))
                .join(SupplierInvoice, SupplierInvoice.id == SupplierInvoiceLine.invoice_id)
                .where(SupplierInvoiceLine.receipt_line_id.in_(rl_ids), SupplierInvoice.status != "cancelled")
                .group_by(SupplierInvoiceLine.receipt_line_id)
            ).all()
        )
        for r in receipts:
            o = order_map[r.order_id]
            olines = {ln.id: ln for ln in o.lines}
            for rl in r.lines:
                cands.append(
                    (o, olines[rl.order_line_id], rl.id, max(rl.quantity - Decimal(billed.get(rl.id, 0)), ZERO))
                )

        def key(c: Cand) -> uuid.UUID | None:
            return c[2]

    suppliers = {c[0].partner_id for c in cands}
    if len(suppliers) > 1:
        raise _err(422, "MIXED_SUPPLIERS", "source_ids", "Los documentos son de proveedores distintos")
    first = cands[0][0]
    if len({c[0].prices_include_tax for c in cands}) > 1:
        raise _err(422, "MIXED_PRICE_MODE", "source_ids", "Los documentos mezclan precios con y sin impuestos")
    by_key = {key(c): c for c in cands}
    chosen: list[Cand] = []
    if wanted_lines is not None:
        for n, (src_id, qty) in enumerate(wanted_lines.items()):
            c = by_key.get(src_id)
            if c is None:
                raise _err(
                    422,
                    "INVALID_REFERENCE",
                    f"lines[{n}].source_line_id",
                    "La linea no pertenece a los documentos indicados",
                )
            if qty > c[3]:
                raise _err(
                    422,
                    "QUANTITY_EXCEEDS_PENDING",
                    f"lines[{n}].quantity",
                    "La cantidad supera lo pendiente de facturar",
                )
            chosen.append((c[0], c[1], c[2], qty))
    else:
        chosen = [c for c in cands if c[3] > 0]
    if not chosen:
        raise conflict("NOTHING_TO_INVOICE", "No hay nada pendiente de facturar")
    lines = [
        SupplierInvoiceLineIn(
            product_id=ol.product_id,
            description=ol.description,
            quantity=qty,
            uom_id=ol.uom_id,
            unit_price=ol.unit_price,
            discount_percent=ol.discount_pct,
            tax_ids=[t.tax_id for t in ol.taxes],
            sequence=n,
            order_line_id=ol.id,
            receipt_line_id=rl_id,
        )
        for n, (_o, ol, rl_id, qty) in enumerate(chosen, 1)
    ]
    body = SupplierInvoiceIn(
        partner_id=first.partner_id,
        date=data.date,
        prices_include_tax=first.prices_include_tax,
        payment_term_id=first.payment_term_id,
        payment_method_id=first.payment_method_id,
        invoice_address_id=first.billing_address_id,
        delivery_address_id=first.delivery_address_id,
        supplier_invoice_number=data.supplier_invoice_number,
        lines=lines,
    )
    return create_invoice(p, body)


# ------------------------------------------------------------------------------ listado
def list_stmt(
    params: ListParams,
    db: Session,
    *,
    status: str | None,
    payment_status: str | None,
    supplier_id: uuid.UUID | None,
    date_from: date | None,
    date_to: date | None,
    due_from: date | None,
    due_to: date | None,
    total_from: Decimal | None,
    total_to: Decimal | None,
) -> Select[Any]:
    stmt = select(SupplierInvoice, Partner.code.label("pcode"), Partner.name.label("pname")).join(
        Partner, Partner.id == SupplierInvoice.partner_id
    )
    if status:
        stmt = stmt.where(SupplierInvoice.status == status)
    if payment_status == "overdue":
        stmt = stmt.where(
            SupplierInvoice.status == "confirmed",
            exists().where(
                SupplierInvoiceInstallment.invoice_id == SupplierInvoice.id,
                SupplierInvoiceInstallment.due_date < today(db),
                SupplierInvoiceInstallment.amount_residual > 0,
            ),
        )
    elif payment_status:
        stmt = stmt.where(SupplierInvoice.status == "confirmed", SupplierInvoice.payment_status == payment_status)
        if payment_status in ("pending", "partial"):  # coherente con el estado efectivo: lo vencido es `overdue`
            stmt = stmt.where(
                ~exists().where(
                    SupplierInvoiceInstallment.invoice_id == SupplierInvoice.id,
                    SupplierInvoiceInstallment.due_date < today(db),
                    SupplierInvoiceInstallment.amount_residual > 0,
                )
            )
    if supplier_id:
        stmt = stmt.where(SupplierInvoice.partner_id == supplier_id)
    for col, lo, hi in (
        (SupplierInvoice.invoice_date, date_from, date_to),
        (SupplierInvoice.due_date, due_from, due_to),
        (SupplierInvoice.amount_total, total_from, total_to),
    ):
        if lo is not None:
            stmt = stmt.where(col >= lo)
        if hi is not None:
            stmt = stmt.where(col <= hi)
    if params.q:
        stmt = stmt.where(
            or_(
                ilike_any(
                    params.q,
                    SupplierInvoice.number,
                    SupplierInvoice.supplier_invoice_number,
                    Partner.name,
                    Partner.code,
                )
            )
        )
    return apply_sort(stmt, params, SORTABLE, ["-date", "-created_at"], SupplierInvoice.id)


def list_items(db: Session, rows: list[Any]) -> list[SupplierInvoiceListItem]:
    ids = [
        r.SupplierInvoice.id
        for r in rows
        if r.SupplierInvoice.status == "confirmed" and r.SupplierInvoice.amount_residual > 0
    ]
    overdue: set[uuid.UUID] = set()
    if ids:
        overdue = {
            x
            for (x,) in db.execute(
                select(SupplierInvoiceInstallment.invoice_id)
                .where(
                    SupplierInvoiceInstallment.invoice_id.in_(ids),
                    SupplierInvoiceInstallment.due_date < today(db),
                    SupplierInvoiceInstallment.amount_residual > 0,
                )
                .distinct()
            ).all()
        }
    out = []
    for r in rows:
        i = r.SupplierInvoice
        out.append(
            SupplierInvoiceListItem(
                id=i.id,
                number=i.number,
                status=i.status,
                date=i.invoice_date,
                partner=PartnerRef(id=i.partner_id, code=r.pcode, name=r.pname),
                total=i.amount_total,
                currency_code=i.currency_code,
                version=i.version,
                supplier_invoice_number=i.supplier_invoice_number,
                due_date=i.due_date,
                payment_status="overdue" if i.id in overdue else i.payment_status,
                amount_residual=i.amount_residual,
            )
        )
    return out
