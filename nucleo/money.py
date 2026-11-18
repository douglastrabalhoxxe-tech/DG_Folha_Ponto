"""Conversões monetárias exatas nas fronteiras do domínio."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

CENT = Decimal("0.01")
MoneyInput = Decimal | int | float | str | None


def as_decimal(value: MoneyInput) -> Decimal:
    if value in (None, ""):
        return Decimal("0.00")
    text = str(value).strip().replace("R$", "").replace(" ", "")
    if "," in text:
        text = text.replace(".", "").replace(",", ".")
    try:
        return Decimal(text).quantize(CENT, rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        raise ValueError("Valor monetário inválido.") from None


def to_cents(value: MoneyInput) -> int:
    return int(as_decimal(value) * 100)


def from_cents(value: MoneyInput) -> Decimal:
    return (Decimal(int(value or 0)) / 100).quantize(CENT)


def legacy_real(value: MoneyInput) -> float:
    """Compatibilidade de leitura; cálculos devem permanecer em centavos/Decimal."""
    return float(from_cents(value))
