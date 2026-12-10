"""Informes y dashboard (docs/03-api.md §7)."""

import uuid
from datetime import date
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from erp.modules.reporting import service as svc
from erp.modules.reporting.schemas import AgingOut, CustomerSummaryOut, DashboardOut, SalesReportOut
from erp.shared.csv_export import csv_response
from erp.shared.security import Principal, require

router = APIRouter(tags=["reporting"])
DashView = Annotated[Principal, Depends(require("reporting.dashboard.view"))]
CustView = Annotated[Principal, Depends(require("masterdata.customer.view"))]
SalesView = Annotated[Principal, Depends(require("reporting.sales.view"))]
GroupBy = Literal["customer", "product", "category", "salesperson", "month"]


@router.get("/dashboard", response_model=DashboardOut, summary="KPIs del inicio (cada KPI filtrado por permiso)")
def dashboard(p: DashView) -> DashboardOut:
    return svc.dashboard(p)


@router.get("/reports/sales", response_model=SalesReportOut, summary="Informe de ventas")
def sales_report(
    p: SalesView,
    group_by: GroupBy,
    date_from: date,
    date_to: date,
    customer_id: uuid.UUID | None = None,
    category_id: uuid.UUID | None = None,
    salesperson_id: uuid.UUID | None = None,
    include_credit_notes: bool = True,
) -> SalesReportOut:
    return svc.sales_report(
        p,
        group_by=group_by,
        date_from=date_from,
        date_to=date_to,
        customer_id=customer_id,
        category_id=category_id,
        salesperson_id=salesperson_id,
        include_credit_notes=include_credit_notes,
    )


@router.get("/reports/sales/export", response_class=StreamingResponse, summary="Exportar informe de ventas (CSV)")
def export_sales_report(
    p: SalesView,
    group_by: GroupBy,
    date_from: date,
    date_to: date,
    customer_id: uuid.UUID | None = None,
    category_id: uuid.UUID | None = None,
    salesperson_id: uuid.UUID | None = None,
    include_credit_notes: bool = True,
    format: Literal["csv"] = "csv",
) -> StreamingResponse:
    stmt = svc.sales_report_stmt(
        p.db,
        group_by=group_by,
        date_from=date_from,
        date_to=date_to,
        customer_id=customer_id,
        category_id=category_id,
        salesperson_id=salesperson_id,
        include_credit_notes=include_credit_notes,
    )
    cols: list[tuple[str, Any]] = [
        ("codigo", lambda r: r.key_code),
        ("nombre", lambda r: r.key_name),
        ("cantidad", lambda r: r.quantity),
        ("facturas", lambda r: r.invoice_count),
        ("base_imponible", lambda r: r.net_amount),
    ]
    return csv_response(p.db, stmt, cols, "informe_ventas.csv", scalars=False)


@router.get("/reports/receivables-aging", response_model=AgingOut, summary="Antiguedad de saldos de cobros")
def receivables_aging(p: SalesView, as_of: date | None = None) -> AgingOut:
    return svc.receivables_aging(p, as_of)


@router.get(
    "/customers/{customer_id}/summary",
    response_model=CustomerSummaryOut,
    summary="Resumen del cliente (saldo, vencido, credito)",
)
def customer_summary(customer_id: uuid.UUID, p: CustView) -> CustomerSummaryOut:
    return svc.customer_summary(p, customer_id)
