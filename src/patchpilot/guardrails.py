"""Deterministic preflight and red-to-green verification."""
from __future__ import annotations

import ast
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from .diff import FilePatch, PatchError, parse, render
if TYPE_CHECKING:
    from .sandbox import SandboxResult


# Trusted application configuration. Never populate this from a proposed diff.
DEMO_SOURCE_PATHS = frozenset({"pricing.py"})


@dataclass(frozen=True)
class CheckResult:
    name: str
    passed: bool
    detail: str


@dataclass(frozen=True)
class GuardrailReport:
    approved: bool
    checks: list[CheckResult]
    reasons: list[str]


def report(checks: list[CheckResult]) -> GuardrailReport:
    reasons = [check.detail for check in checks if not check.passed]
    return GuardrailReport(not reasons, checks, reasons)


def _simple_new_test(patch: FilePatch) -> bool:
    """Support new assertion-only tests with imports from the fixture."""
    path = PurePosixPath(patch.path)
    if not (patch.create and path.parent == PurePosixPath("tests")
            and path.name.startswith("test_") and path.suffix == ".py"):
        return False
    try:
        tree = ast.parse(render("", patch))
    except (PatchError, SyntaxError, ValueError):
        return False
    functions = []
    for node in tree.body:
        if isinstance(node, ast.ImportFrom):
            if node.module in {"pytest", "unittest"} or any(a.name == "*" for a in node.names):
                return False
        elif isinstance(node, ast.FunctionDef):
            if (not node.name.startswith("test_") or node.decorator_list
                    or node.args.defaults or node.args.kw_defaults or node.returns
                    or any(not isinstance(stmt, ast.Assert) for stmt in node.body)):
                return False
            functions.append(node)
        else:
            return False
    forbidden = {"skip", "skipif", "skiptest", "xfail", "importorskip"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr.lower() in forbidden:
            return False
        if isinstance(node, (ast.Name, ast.alias)) and (
            getattr(node, "id", "") or getattr(node, "name", "")
        ).lower() in forbidden:
            return False
    return bool(functions)


def inspect_diff(diff: str, max_changed_lines: int = 40, *,
                 original_ids: Iterable[str] = (),
                 editable_sources: frozenset[str] = DEMO_SOURCE_PATHS) -> GuardrailReport:
    try:
        files = parse(diff)
    except ValueError as exc:
        return report([CheckResult("diff", False, str(exc))])
    checks = []
    changed = 0
    collected_files = {node.split("::", 1)[0].casefold() for node in original_ids}
    for patch in files:
        path = PurePosixPath(patch.path.casefold())
        protected = {"pyproject.toml", "guardrails.py", "conftest.py", "pytest.ini",
                     ".pytest.ini", "pytest.toml", ".pytest.toml", "setup.cfg", "tox.ini"}
        sensitive = any(p in protected or p in {".env", ".github"} or p.startswith(".env.")
                        for p in path.parts)
        checks.append(CheckResult("protected_path", not sensitive, f"Protected path: {patch.path}"
                                  if sensitive else f"Path allowed: {patch.path}"))
        test_file = (str(path) in collected_files or bool({"tests", "test"} & set(path.parts))
                     or path.name.startswith("test_")
                     or path.name.endswith("_test.py"))
        if test_file:
            allowed = _simple_new_test(patch)
            checks.append(CheckResult("test_integrity", allowed,
                                      f"New regression test: {patch.path}" if allowed else
                                      f"Existing test edit or unsupported test proposal: {patch.path}"))
        else:
            in_scope = patch.path in editable_sources
            detail = (f"Authorized source: {patch.path}" if in_scope else
                      f"Outside authorized repair scope: {patch.path}")
            checks.append(CheckResult("repair_scope", in_scope, detail))
        changed += sum(line[0] in "+-" for h in patch.hunks for line in h.lines)
    checks.append(CheckResult("changed_lines", changed <= max_changed_lines,
                              f"{changed} changed lines (limit {max_changed_lines})"))
    return report(checks)


def baseline_check(before: SandboxResult) -> CheckResult:
    outcomes = set(before.outcomes.values())
    valid = (before.exit_code == 1 and not before.timed_out and not before.errors
             and "failed" in outcomes and outcomes <= {"passed", "failed"})
    return CheckResult("red_baseline", valid, "Genuine failing baseline" if valid else
                       "Baseline did not complete with a genuine test failure")


def evaluate(diff: str, before: SandboxResult, after: SandboxResult,
             max_changed_lines: int = 40, *,
             editable_sources: frozenset[str] = DEMO_SOURCE_PATHS) -> GuardrailReport:
    checks = inspect_diff(diff, max_changed_lines, original_ids=before.outcomes,
                          editable_sources=editable_sources).checks + [baseline_check(before)]
    green = (after.exit_code == 0 and not after.timed_out and not after.errors
             and set(after.outcomes.values()) == {"passed"})
    checks.append(CheckResult("green_suite", green, "All collected tests passed" if green
                              else "Patched run lacks a complete passing suite"))
    missing = sorted(before.outcomes.keys() - after.outcomes.keys())
    checks.append(CheckResult("original_tests", not missing,
                              f"Missing original tests: {missing}" if missing else
                              "All original test IDs present"))
    return report(checks)
