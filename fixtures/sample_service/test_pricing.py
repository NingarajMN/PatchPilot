import pytest

from pricing import LineItem, calculate_total


def test_standard_order_with_quantity():
    assert calculate_total([LineItem(2.00, 3)], 0.10) == 6.60


def test_tax_is_rounded_once_on_order_subtotal():
    items = [LineItem(0.05, 1), LineItem(0.05, 1), LineItem(0.05, 1)]
    assert calculate_total(items, 0.10) == pytest.approx(0.17)


def test_empty_order_has_zero_total():
    assert calculate_total([], 0.10) == 0.0


def test_half_cent_currency_rounds_half_up():
    assert calculate_total([LineItem(1.005, 1)], 0.0) == pytest.approx(1.01, abs=1e-9)
