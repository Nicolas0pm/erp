"""Calculo de importes (ADR-012): tabla de casos, redondeo ROUND_HALF_UP y modos de impuestos."""

import uuid
from decimal import Decimal as D

import pytest

from erp.shared.money import LineInput, TaxRef, compute_totals, net_unit_price

IVA21 = TaxRef(uuid.uuid4(), "IVA 21%", D("21"))
IVA10 = TaxRef(uuid.uuid4(), "IVA 10%", D("10"))
IRPF = TaxRef(uuid.uuid4(), "IRPF -15%", D("-15"))


def ln(q: str, p: str, d: str = "0", *taxes: TaxRef) -> LineInput:
    return LineInput(D(q), D(p), D(d), taxes)


@pytest.mark.parametrize(
    ("lines", "include", "mode", "net", "tax", "total"),
    [
        ([ln("1", "100", "0", IVA21)], False, "document", "100.00", "21.00", "121.00"),
        (
            [ln("3", "9.99", "10", IVA21)],
            False,
            "document",
            "26.97",
            "5.66",
            "32.63",
        ),  # 26.973 -> 26.97 ; 5.6637 -> 5.66
        # documento: base agrupada 0.10+0.10+0.10 = 0.30 -> 0.063 -> 0.06 ; linea: 3 x 0.021 -> 0.02 cada una = 0.06
        ([ln("1", "0.10", "0", IVA21)] * 3, False, "document", "0.30", "0.06", "0.36"),
        ([ln("1", "0.25", "0", IVA21)] * 3, False, "line", "0.75", "0.15", "0.90"),  # 3 x round(0.0525)=0.05
        ([ln("1", "0.25", "0", IVA21)] * 3, False, "document", "0.75", "0.16", "0.91"),  # round(0.1575)=0.16
        # con impuestos incluidos el total coincide con la suma de los precios
        ([ln("1", "121.00", "0", IVA21)], True, "document", "100.00", "21.00", "121.00"),
        ([ln("1", "10.00", "0", IVA21)] * 3, True, "document", "24.79", "5.21", "30.00"),
        ([ln("2", "55.00", "0", IVA10), ln("1", "121.00", "0", IVA21)], True, "document", "200.00", "31.00", "231.00"),
        # retencion negativa
        ([ln("1", "1000", "0", IVA21, IRPF)], False, "document", "1000.00", "60.00", "1060.00"),
        ([], False, "document", "0", "0", "0"),
    ],
)
def test_totales(lines: list[LineInput], include: bool, mode: str, net: str, tax: str, total: str) -> None:
    t = compute_totals(lines, prices_include_tax=include, tax_rounding=mode)
    assert (t.net, t.tax, t.total) == (D(net), D(tax), D(total))
    assert t.total == sum((r.total for r in t.lines), D(0)) or mode == "document"


def test_desglose_por_impuesto_y_lineas_cuadran() -> None:
    t = compute_totals(
        [ln("1", "10.00", "0", IVA21), ln("1", "10.00", "0", IVA21), ln("1", "5", "0", IVA10)], prices_include_tax=True
    )
    by = {b.tax.name: b for b in t.breakdown}
    assert by["IVA 21%"].base + by["IVA 21%"].amount == D("20.00")
    assert sum((r.net for r in t.lines), D(0)) == t.net  # el reparto de la base entre lineas cuadra
    assert sum((r.total for r in t.lines), D(0)) == D("25.00")


def test_precio_neto_para_valorar_recepciones() -> None:
    assert net_unit_price(D("121"), D("10"), [IVA21], True) == D("90")
    assert net_unit_price(D("100"), D("0"), [IVA21], False) == D("100")
