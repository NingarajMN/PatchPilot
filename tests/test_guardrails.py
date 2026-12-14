import pytest

from patchpilot.guardrails import evaluate, inspect_diff
from patchpilot.sandbox import SandboxResult


def addition(path, count=1):
    return (f"--- /dev/null\n+++ b/{path}\n@@ -0,0 +1,{count} @@\n" + "+value\n" * count)


@pytest.mark.parametrize("path", [".github/workflows/build.yml", ".env", ".env.local",
                                   "pyproject.toml", "src/patchpilot/guardrails.py",
                                   "../price.py", "conftest.py", "pytest.ini"])
def test_path_policy(path):
    assert not inspect_diff(addition(path)).approved


@pytest.mark.parametrize(("count", "allowed"), [(40, True), (41, False)])
def test_change_budget(count, allowed):
    assert inspect_diff(addition("pricing.py", count)).approved is allowed


def test_combined_file_budget():
    verdict = inspect_diff(addition("a.py", 20) + addition("b.py", 21),
                           editable_sources=frozenset({"a.py", "b.py"}))
    assert [c.name for c in verdict.checks if not c.passed] == ["changed_lines"]


def test_malformed_diff():
    assert not inspect_diff(addition("a.py").replace("+1,1", "+1,2")).approved


@pytest.mark.parametrize(("code", "outcomes", "timeout"), [
    (1, {"one": "failed"}, False), (0, {}, False), (0, {"two": "passed"}, False),
    (0, {"one": "skipped"}, False), (0, {"one": "passed"}, True),
])
def test_patched_proof_requires_every_baseline_test(code, outcomes, timeout):
    before = SandboxResult(1, "", "", False, {"one": "failed"})
    after = SandboxResult(code, "", "", timeout, outcomes)
    assert not evaluate(addition("pricing.py"), before, after).approved


@pytest.mark.parametrize(("code", "outcome"), [(0, "passed"), (2, "failed"), (1, "error")])
def test_baseline_must_be_a_test_failure(code, outcome):
    before = SandboxResult(code, "", "", False, {"one": outcome})
    after = SandboxResult(0, "", "", False, {"one": "passed"})
    assert not evaluate(addition("pricing.py"), before, after).approved
