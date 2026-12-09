"""Calculo de importes e impuestos de documentos (ADR-012, arquitectura 8.5). Funcion unica y pura.

- Linea: `bruto = round(cantidad x precio x (1 - dto/100))` (ROUND_HALF_UP).
- Impuestos por documento (`tax_rounding='document'`: base agrupada por impuesto y `cuota = round(base x tasa)`)
  o por linea (`'line'`: suma de las cuotas redondeadas de cada linea).
- Precios con impuestos incluidos: por grupo de combinacion de impuestos `base = round(G / (1 + suma tasas))` y
  el resto se reparte entre los impuestos del grupo proporcionalmente a la tasa (el ultimo cuadra).
  El total del documento coincide con la suma de los precios introducidos.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

HUNDRED = Decimal(100)
ZERO = Decimal(0)


def quantize(value: Decimal, places: int = 2) -> Decimal:
    return value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class TaxRef:
    id: uuid.UUID
    name: str
    rate: Decimal


@dataclass(frozen=True)
class LineInput:
    quantity: Decimal
    unit_price: Decimal
    discount_pct: Decimal = ZERO
    taxes: tuple[TaxRef, ...] = ()


@dataclass
class LineResult:
    net: Decimal  # base imponible de la linea (sin impuestos, tras descuento)
    total: Decimal  # con impuestos (informativo)
    taxes: list[tuple[TaxRef, Decimal]] = field(default_factory=list)


@dataclass
class TaxBreakdown:
    tax: TaxRef
    base: Decimal
    amount: Decimal


@dataclass
class DocumentTotals:
    lines: list[LineResult]
    breakdown: list[TaxBreakdown]
    net: Decimal
    tax: Decimal
    total: Decimal


def gross_of(line: LineInput, places: int = 2) -> Decimal:
    return quantize(line.quantity * line.unit_price * (1 - line.discount_pct / HUNDRED), places)


def net_unit_price(
    unit_price: Decimal, discount_pct: Decimal, taxes: Sequence[TaxRef], prices_include_tax: bool
) -> Decimal:
    """Precio unitario neto de descuento y de impuestos (para valorar recepciones), sin redondear."""
    price = unit_price * (1 - discount_pct / HUNDRED)
    if prices_include_tax:
        rate_sum = sum((t.rate for t in taxes), ZERO)
        price = price / (1 + rate_sum / HUNDRED)
    return price


def _split(total: Decimal, weights: Sequence[Decimal], places: int) -> list[Decimal]:
    """Reparte `total` proporcionalmente a `weights` y ajusta el ultimo para que la suma cuadre."""
    denom = sum(weights, ZERO)
    if not weights:
        return []
    if denom == 0:
        out = [ZERO] * len(weights)
        out[-1] = total
        return out
    out = []
    acc = ZERO
    for w in weights[:-1]:
        part = quantize(total * w / denom, places)
        out.append(part)
        acc += part
    out.append(total - acc)
    return out


def compute_totals(
    lines: Sequence[LineInput], *, prices_include_tax: bool, tax_rounding: str = "document", places: int = 2
) -> DocumentTotals:
    grosses = [gross_of(ln, places) for ln in lines]
    results = [LineResult(net=ZERO, total=ZERO) for _ in lines]
    base_by_tax: dict[uuid.UUID, Decimal] = {}
    amount_by_tax: dict[uuid.UUID, Decimal] = {}
    tax_of: dict[uuid.UUID, TaxRef] = {}

    def add(tax: TaxRef, base: Decimal, amount: Decimal) -> None:
        tax_of[tax.id] = tax
        base_by_tax[tax.id] = base_by_tax.get(tax.id, ZERO) + base
        amount_by_tax[tax.id] = amount_by_tax.get(tax.id, ZERO) + amount

    if not prices_include_tax:
        for i, ln in enumerate(lines):
            results[i].net = grosses[i]
            for tx in ln.taxes:
                results[i].taxes.append((tx, quantize(grosses[i] * tx.rate / HUNDRED, places)))
        if tax_rounding == "line":
            for res in results:
                for tx, amt in res.taxes:
                    add(tx, res.net, amt)
        else:
            for i, ln in enumerate(lines):
                for tx in ln.taxes:
                    base_by_tax[tx.id] = base_by_tax.get(tx.id, ZERO) + grosses[i]
                    tax_of[tx.id] = tx
            for tid, base in base_by_tax.items():
                amount_by_tax[tid] = quantize(base * tax_of[tid].rate / HUNDRED, places)
    else:
        groups: dict[object, list[int]] = {}
        for i, ln in enumerate(lines):
            key: object = i if tax_rounding == "line" else frozenset(t.id for t in ln.taxes)
            groups.setdefault(key, []).append(i)
        for idx in groups.values():
            taxes = lines[idx[0]].taxes
            g_total = sum((grosses[i] for i in idx), ZERO)
            rate_sum = sum((t.rate for t in taxes), ZERO)
            if rate_sum == 0 or not taxes:
                base = g_total
                amounts = [quantize(base * t.rate / HUNDRED, places) for t in taxes]
            else:
                base = quantize(g_total / (1 + rate_sum / HUNDRED), places)
                amounts = _split(g_total - base, [t.rate for t in taxes], places)
            line_bases = _split(base, [grosses[i] for i in idx], places)
            for i, lb in zip(idx, line_bases, strict=True):
                results[i].net = lb
            for tx, amt in zip(taxes, amounts, strict=True):
                add(tx, base, amt)
                for i, part in zip(idx, _split(amt, [grosses[i] for i in idx], places), strict=True):
                    results[i].taxes.append((tx, part))

    for res in results:
        res.total = res.net + sum((a for _, a in res.taxes), ZERO)
    breakdown = [TaxBreakdown(tax_of[tid], base_by_tax[tid], amount_by_tax[tid]) for tid in base_by_tax]
    net = sum((r.net for r in results), ZERO)
    tax = sum((b.amount for b in breakdown), ZERO)
    return DocumentTotals(results, breakdown, net, tax, net + tax)
