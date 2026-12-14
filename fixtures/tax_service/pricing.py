"""Order pricing at the revision used by the three Phase 3 demos."""
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP


@dataclass(frozen=True)
class LineItem:
    unit_price: float
    quantity: int


def calculate_total(items: list[LineItem], tax_rate: float) -> float:
    cent = Decimal("0.01")
    amounts = [Decimal(str(item.unit_price)) * item.quantity for item in items]
    subtotal = sum(amounts, Decimal(0))
    rate = Decimal(str(tax_rate))
    tax = sum((amount * rate).quantize(cent, rounding=ROUND_HALF_UP) for amount in amounts)
    return float((subtotal + tax).quantize(cent, rounding=ROUND_HALF_UP))
