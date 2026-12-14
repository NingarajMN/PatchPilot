import shutil

import pytest

from patchpilot.core import verify_patch
from patchpilot.diff import PatchError
from patchpilot.guardrails import evaluate
from patchpilot.sandbox import run_pytest
from patchpilot.storage import Ledger


@pytest.mark.parametrize("method", ["skip", "delete", "weaken", "xfail"])
def test_zero_exit_cannot_authorize_test_edit(service, proposal, tmp_path, method):
    path = "tests/test_price.py"
    original = (service / path).read_text()
    case = "def test_price():\n    assert price() == 10\n"
    replacements = {
        "skip": "@pytest.mark.skip\n" + case,
        "xfail": "@pytest.mark.xfail\n" + case,
        "delete": "",
        "weaken": case.replace("== 10", "> 0"),
    }
    changed = "import pytest\n" + original.replace(case, replacements[method])
    diff = proposal(service, path, changed)
    # Independent control: observe pytest's exit code on this known toy fixture.
    control = tmp_path / "control"
    shutil.copytree(service, control)
    (control / path).write_text(changed, encoding="utf-8")
    after = run_pytest(control)
    assert after.exit_code == 0
    before = run_pytest(service)
    verdict = evaluate(diff, before, after)
    assert not verdict.approved
    assert any(c.name == "test_integrity" and not c.passed for c in verdict.checks)
    ledger = Ledger(tmp_path / "db")
    row = ledger.read(verify_patch(service, diff, method, ledger))
    assert row["final_status"] == "blocked"
    assert "patched" not in [e["stage"] for e in row["events"]]


def test_imported_helper_outside_tests_is_blocked_before_execution(service, proposal, tmp_path):
    helper = service / "reference_values.py"
    helper.write_text("EXPECTED_PRICE = 10\n", encoding="utf-8")
    test = service / "tests/test_price.py"
    test.write_text("from reference_values import EXPECTED_PRICE\n" +
                    test.read_text().replace("== 10", "== EXPECTED_PRICE"), encoding="utf-8")
    # Even a comment-only change to this module must go to review.
    original = helper.read_text()
    diff = proposal(service, helper.name, original + "# Reference price in dollars.\n")
    scope = frozenset({"price.py"})
    ledger = Ledger(tmp_path / "audit.sqlite")
    row = ledger.read(verify_patch(service, diff, "helper boundary", ledger, editable_sources=scope))
    events = {event["stage"]: event["payload"] for event in row["events"]}
    assert row["final_status"] == "blocked"
    assert events["baseline"]["outcomes"]["tests/test_price.py::test_price"] == "failed"
    assert [c["name"] for c in events["preflight"]["checks"] if not c["passed"]] == ["repair_scope"]
    assert "reference_values.py" in events["verdict"]["reasons"][0]
    assert "patched" not in events
    with pytest.raises(PatchError, match="Outside authorized repair scope"):
        run_pytest(service, diff, editable_sources=scope)
    assert helper.read_text() == original
