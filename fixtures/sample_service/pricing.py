"""Order pricing helpers used as PatchPilot's intentionally broken target."""

from dataclasses import dataclass


@dataclass(frozen=True)
class LineItem:
    unit_price: float
    quantity: int


def calculate_total(items: list[LineItem], tax_rate: float) -> float:
    """Calculate an order total, including tax (contains demo defects)."""
    subtotal = 0.0
    tax = 0.0
    for item in items:
        # Rounding each line's tax can change the order total.
        subtotal += round(item.unit_price * item.quantity, 2)
        tax += round(item.unit_price * item.quantity * tax_rate, 2)

    # BUG: empty orders incorrectly take a division-by-zero path.
    _average_line = subtotal / len(items)
    total = subtotal + tax

    # BUG: binary float plus round() mishandles some half-cent cases.
    return round(total, 2)
