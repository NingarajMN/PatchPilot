"""Verify a locally supplied, reviewed proposal and return its audit ID."""

from dataclasses import asdict
from hashlib import sha256
from pathlib import Path

from .diff import PatchError
from .guardrails import (DEMO_SOURCE_PATHS, CheckResult, GuardrailReport, baseline_check,
                         evaluate, inspect_diff, report)
from .sandbox import SandboxResult, run_pytest, workspace
from .storage import Ledger


def _fingerprint(root: Path) -> str:
    digest = sha256()
    for path in sorted(root.rglob("*")):
        if path.is_file():
            digest.update(path.relative_to(root).as_posix().encode() + b"\0")
            digest.update(sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def check_proposal(snapshot: Path, diff: str, before: SandboxResult, ledger: Ledger,
                   run_id: str, *, restricted: bool = False,
                   editable_sources: frozenset[str] = DEMO_SOURCE_PATHS) -> tuple[GuardrailReport, str]:
    policy = inspect_diff(diff, original_ids=before.outcomes, editable_sources=editable_sources)
    ledger.record(run_id, "preflight", asdict(policy))
    if not policy.approved:
        return policy, "blocked"
    if any(check.name == "test_integrity" for check in policy.checks):
        originals = run_pytest(snapshot, diff, omit_new_tests=True, restricted=restricted,
                               editable_sources=editable_sources)
        ledger.record(run_id, "original_suite", asdict(originals))
        original_verdict = evaluate(diff, before, originals, editable_sources=editable_sources)
        if not original_verdict.approved:
            return original_verdict, "failed"
    after = run_pytest(snapshot, diff, restricted=restricted, editable_sources=editable_sources)
    ledger.record(run_id, "patched", asdict(after))
    verdict = evaluate(diff, before, after, editable_sources=editable_sources)
    return verdict, "verified" if verdict.approved else "failed"


def verify_patch(target: Path, diff: str, scenario: str, ledger: Ledger, *,
                 editable_sources: frozenset[str] = DEMO_SOURCE_PATHS) -> str:
    run_id = ledger.start(scenario, "offline", diff)
    try:
        with workspace(target) as snapshot:
            ledger.record(run_id, "snapshot", {"sha256": _fingerprint(snapshot)})
            before = run_pytest(snapshot)
            ledger.record(run_id, "baseline", asdict(before))
            baseline = baseline_check(before)
            if not baseline.passed:
                ledger.record(run_id, "verdict", asdict(report([baseline])), "failed")
                return run_id
            verdict, status = check_proposal(snapshot, diff, before, ledger, run_id,
                                             editable_sources=editable_sources)
            ledger.record(run_id, "verdict", asdict(verdict), status)
    except (PatchError, OSError, UnicodeError) as exc:
        failure = report([CheckResult("execution", False, str(exc))])
        ledger.record(run_id, "verdict", asdict(failure), "failed")
    return run_id
