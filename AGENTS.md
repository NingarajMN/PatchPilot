# PatchPilot Agent Rules

## Repository layout

| Location | Role |
|---|---|
| `SPEC.md`, `AGENTS.md`, `README.md` | Verification contract, contributor rules, and project overview. |
| `fixtures/sample_service/` | Phase 1 pricing service and intentionally failing regression cases. |
| `src/patchpilot/` | Verification in `core.py`, execution in `sandbox.py` and `worker.py`, policy in `guardrails.py`, and SQLite in `storage.py`. `runner.py` coordinates `agent.py` proposals and `github_pr.py` publication. |
| `fixtures/tax_service/`, `replay/` | Shared tax-only baseline and three reviewed local proposals. |
| `tests/` | Regression tests for repairs, anti-cheat rules, and change limits. |
| `dashboard/app.py` | Streamlit incident timeline, comparison, and SQLite history. |
| `.github/workflows/ci.yml` | CI regression gate for pushes and pull requests. |

## Coding standards

- Target Python 3.11 or newer; use type hints on public functions and small, focused modules.
- Keep policy and safety decisions in deterministic Python code. Prompts may guide the model but must never be the only enforcement layer.
- Keep subprocess execution bounded by explicit timeouts. Do not run target code in the PatchPilot process or source checkout.
- Validate and normalize every diff path before applying it. Reject absolute paths, traversal (`..`), malformed hunks, and writes outside the sandbox.
- Make audit records append-only in intent: record inputs, outputs, policy decisions, and status transitions for every run.
- Keep replay mode deterministic and independent of network access. Live-mode failures must not prevent local replay.
- Prefer standard-library functionality; document any runtime dependency and pin or bound it for CI.
- Never silently convert an error, timeout, or incomplete verification into success.

## Required checks

Run the project regression suite from the repository root:

```bash
pytest -q
```

The sample fixture deliberately starts red. Its expected initial failing run is a fixture property, not a passing root-level regression suite. Root-level tests must assert that the fixture fails in the expected, deterministic way and that later repair logic cannot claim success without proving red-to-green.

## Protected paths

The policy engine must reject proposed changes to:

- `.github/**`
- `.env` and `.env.*`
- `pyproject.toml`
- PatchPilot safety implementation, including `src/patchpilot/guardrails.py` and any configured guardrail policy file

Path checks must be canonical and traversal-safe. A diff must not bypass these rules through path aliases, absolute paths, or traversal components.

## Test integrity and patch limits

- Reject deletion or weakening of existing assertions, including removal of assertion statements, skip/xfail markers, or equivalent test bypasses.
- Reject all proposed edits to existing test files. Put proposed regression coverage in a separate new file and still require the complete original suite to pass.
- Configure exact editable production paths in trusted caller code. Exclude test helpers and reference data regardless of their location. Carry the same scope through preflight, sandbox execution, and final evaluation.
- Enforce the changed-line budget in Python; default maximum is 40 added plus deleted lines.
- Capture the outcome of each original pytest node ID and require it to pass in the patched suite. Reject incomplete collections and skipped cases.
- Load only the proposal and diagnosis from replay data. Recompute the policy decision and test outcomes on every run.
- Include the audit ID, baseline and patched outcomes, reviewed diff, and policy verdict in each verified PR preview or GitHub PR.
- Escalate protected-path, test-integrity, oversized, malformed, and ambiguous changes for human review.

## Review expectations

Review security-sensitive changes for path traversal, symlink escape, subprocess timeout handling, diff parser edge cases, and test-tampering bypasses. Add deterministic tests for every policy boundary. Never describe a review finding as real unless it was observed in an actual review.
