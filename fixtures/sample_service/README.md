# Sample order service fixture

This fictional service is intentionally broken for PatchPilot demonstrations. Run its baseline with:

```bash
python -m pytest -q
```

With pytest installed, the expected summary is **3 failed, 1 passed** and exit code 1. The ordinary quantity-and-tax case passes. From this directory, run each incident separately with `pytest -q test_pricing.py::<test_name>`.

| Test name | Expected behavior | Broken behavior |
|---|---|---|
| `test_tax_is_rounded_once_on_order_subtotal` | Three 0.05 items at 10% total 0.17 | Returns 0.18 |
| `test_empty_order_has_zero_total` | An empty order costs 0.00 | Raises `ZeroDivisionError` |
| `test_half_cent_currency_rounds_half_up` | A 1.005 price rounds to 1.01 | Returns 1.00 |
