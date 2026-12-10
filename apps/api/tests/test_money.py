"""Calculo de importes (ADR-012): tabla de casos, redondeo ROUND_HALF_UP y modos de impuestos."""

import random
import uuid
from decimal import Decimal as D

import pytest

from erp.shared.money import LineInput, TaxRef, compute_totals, gross_of, net_unit_price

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


# ---------------------------------------------------------------- propiedades (R8)
RATES = [D("0"), D("4"), D("5.2"), D("10"), D("21"), D("-15")]


def _random_lines(rnd: random.Random) -> list[LineInput]:
    out: list[LineInput] = []
    for _ in range(rnd.randint(1, 8)):
        taxes = tuple(
            TaxRef(uuid.UUID(int=rnd.randrange(len(RATES) * 3)), f"T{r}", RATES[r % len(RATES)])
            for r in {rnd.randrange(len(RATES)) for _ in range(rnd.randint(0, 2))}
        )
        # un mismo id debe llevar siempre la misma tasa
        taxes = tuple(TaxRef(uuid.UUID(int=int(t.rate * 10) + 1000), t.name, t.rate) for t in taxes)
        out.append(
            LineInput(
                D(rnd.randint(1, 5000)) / D(rnd.choice([1, 10, 100])),
                D(rnd.randint(1, 200000)) / D(100) + D(rnd.choice([0, 0, "0.005", "0.0049"])),
                D(rnd.choice([0, 0, 5, 10, "12.5", 33, 100])),
                taxes,
            )
        )
    return out


@pytest.mark.parametrize("include", [False, True])
@pytest.mark.parametrize("mode", ["document", "line"])
def test_propiedades_del_calculo_de_dinero(include: bool, mode: str) -> None:
    """Bucle con semilla fija sobre los 4 modos (impuestos incluidos o no x redondeo por documento o por linea)."""
    rnd = random.Random(20260101)
    for n in range(1500):
        lines = _random_lines(rnd)
        t = compute_totals(lines, prices_include_tax=include, tax_rounding=mode)
        ctx = f"caso {n}: {lines}"
        assert t.total == t.net + t.tax, ctx
        assert sum((r.net for r in t.lines), D(0)) == t.net, ctx
        assert sum((b.amount for b in t.breakdown), D(0)) == t.tax, ctx
        if include:
            # con IVA incluido el total es exactamente la suma de los importes introducidos
            assert t.total == sum((gross_of(ln_) for ln_ in lines), D(0)), ctx
        if mode == "line":
            assert t.total == sum((r.total for r in t.lines), D(0)), ctx
        for r in t.lines:
            assert r.total == r.net + sum((a for _, a in r.taxes), D(0)), ctx


def test_b1_line_total_informativo_puede_diferir_un_centimo_en_modo_documento() -> None:
    """Decision (R9/B1): con tax_rounding='document' manda el total del documento; `line_total` es informativo."""
    t = compute_totals([ln("1", "0.25", "0", IVA21)] * 3, prices_include_tax=False, tax_rounding="document")
    assert t.total == D("0.91") and sum((r.total for r in t.lines), D(0)) == D("0.90")
    t = compute_totals([ln("1", "0.25", "0", IVA21)] * 3, prices_include_tax=False, tax_rounding="line")
    assert t.total == sum((r.total for r in t.lines), D(0)) == D("0.90")  # por linea si cuadra
