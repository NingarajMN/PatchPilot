from pathlib import Path
import subprocess

from patchpilot.core import verify_patch
from patchpilot.sandbox import run_pytest
from patchpilot.storage import Ledger


def test_local_fix_and_persistent_evidence(service, proposal, tmp_path):
    diff = proposal(service, "price.py", "def price():\n    return 10\n")
    path = tmp_path / "audit.sqlite"
    run_id = verify_patch(service, diff, "incorrect price", Ledger(path),
                          editable_sources=frozenset({"price.py"}))
    row = Ledger(path).read(run_id)
    assert row["final_status"] == "verified"
    assert row["proposed_diff"] == diff
    assert row["timestamp"] and row["scenario"] == "incorrect price" and row["mode"] == "offline"
    evidence = {event["stage"]: event["payload"] for event in row["events"]}
    assert evidence["baseline"]["exit_code"] == 1
    assert "assert 9 == 10" in evidence["baseline"]["stdout"]
    assert evidence["baseline"]["outcomes"]["tests/test_price.py::test_price"] == "failed"
    assert evidence["patched"]["exit_code"] == 0
    assert set(evidence["patched"]["outcomes"].values()) == {"passed"}
    assert evidence["verdict"]["approved"]
    assert (service / "price.py").read_text().endswith("return 9\n")


def test_pricing_fixture_baseline():
    fixture = Path(__file__).resolve().parents[1] / "fixtures/sample_service"
    result = run_pytest(fixture)
    assert result.exit_code == 1 and not result.errors
    assert result.outcomes == {
        "test_pricing.py::test_standard_order_with_quantity": "passed",
        "test_pricing.py::test_tax_is_rounded_once_on_order_subtotal": "failed",
        "test_pricing.py::test_empty_order_has_zero_total": "failed",
        "test_pricing.py::test_half_cent_currency_rounds_half_up": "failed",
    }


def test_timeout_is_recorded(service, monkeypatch):
    def timeout(command, **options):
        assert options["timeout"] == 15
        raise subprocess.TimeoutExpired(command, 15, output=b"partial output")
    monkeypatch.setattr(subprocess, "run", timeout)
    result = run_pytest(service)
    assert result.timed_out and result.exit_code is None and result.stdout == "partial output"


def test_pricing_repair_with_new_regression(proposal, tmp_path):
    fixture = Path(__file__).resolve().parents[1] / "fixtures/sample_service"
    source = (fixture / "pricing.py").read_text()
    header = source[:source.index("    subtotal =")].replace(
        "from dataclasses import dataclass",
        "from dataclasses import dataclass\nfrom decimal import Decimal, ROUND_HALF_UP",
    )
    repaired = header + (
        '    cent = Decimal("0.01")\n'
        '    subtotal = sum((Decimal(str(i.unit_price)) * i.quantity for i in items), Decimal(0))\n'
        '    tax = (subtotal * Decimal(str(tax_rate))).quantize(cent, rounding=ROUND_HALF_UP)\n'
        '    return float((subtotal + tax).quantize(cent, rounding=ROUND_HALF_UP))\n'
    )
    patch = proposal(fixture, "pricing.py", repaired) + (
        "--- /dev/null\n+++ b/tests/test_bulk.py\n@@ -0,0 +1,4 @@\n"
        "+from pricing import LineItem, calculate_total\n+\n"
        "+def test_bulk():\n+    assert calculate_total([LineItem(10, 2)], 0.1) == 22\n"
    )
    ledger = Ledger(tmp_path / "pricing.sqlite")
    row = ledger.read(verify_patch(fixture, patch, "pricing repair", ledger))
    assert row["final_status"] == "verified", row["events"][-1]
    events = {e["stage"]: e["payload"] for e in row["events"]}
    assert len(events["original_suite"]["outcomes"]) == 4
    assert len(events["patched"]["outcomes"]) == 5
    assert (fixture / "pricing.py").read_text() == source


def test_unapplicable_patch_is_audited(service, proposal, tmp_path):
    patch = proposal(service, "price.py", "def price():\n    return 10\n")
    ledger = Ledger(tmp_path / "db")
    row = ledger.read(verify_patch(service, patch.replace("-    return 9", "-    return 8"),
                                   "stale source", ledger, editable_sources=frozenset({"price.py"})))
    assert row["final_status"] == "failed"
    assert "does not match" in row["events"][-1]["payload"]["reasons"][0]
