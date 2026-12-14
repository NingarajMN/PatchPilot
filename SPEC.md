# PatchPilot Specification

## Purpose

PatchPilot is a self-healing CI/CD incident agent. It diagnoses a failing test suite, proposes a minimal source patch, checks the patch with deterministic policy code, reruns the suite in an isolated workspace, and prepares a pull request only after verification. The system is designed to preserve the integrity of the tests that establish whether a repair is correct.

## Planned architecture

| Component | Responsibility |
|---|---|
| Sandbox runner | Copy a pinned revision with `tempfile`, apply an approved unified diff in the copy, and run pytest through `subprocess` with a 15-second timeout. Return the exit code, node IDs, outcomes, and traceback. |
| Python guardrails | Validate paths and line counts before applying a proposal. After execution, compare the baseline and patched test records to decide whether the repair qualifies for a PR. |
| Dual-mode patch agent | Offline Replay Mode loads a saved diagnosis and candidate diff without credentials. Live OpenAI Mode uses the failure trace and relevant source to request a diagnosis, a minimal diff, and a regression test. Both feed the same verification pipeline. |
| Incident runner | Coordinate the baseline, proposal, policy decision, rerun, and PR handoff. Stop at the first failed gate and record its reason. |
| SQLite audit store | Allocate a run ID before the baseline. Persist the revision, mode, traceback, proposed diff, policy decisions, test results, and final status under that ID. |
| GitHub PR publisher | Render a local Markdown preview with audit JSON by default. When publication is enabled, use the GitHub REST API to open a reviewable PR against the verified base revision. |
| Streamlit dashboard | Select a scenario and mode, start a run, and display the recorded timeline. Compare a blocked proposal and a verified repair against the same incident. |

## Incident lifecycle

1. **Broken commit:** identify the target repository revision and incident scenario. The original checkout is treated as read-only input.
2. **Sandbox FAIL:** copy the target into a fresh temporary workspace and run `pytest` with a hard timeout. A run is eligible for repair only when the baseline has at least one failing test and the command completed (it did not time out or fail to start).
3. **Diagnosis and patch:** the selected agent mode (deterministic replay or live model) records a root-cause explanation and proposes a unified diff. The proposal may include a regression test, but may not weaken existing tests.
4. **Guardrail check:** apply static policy to the diff before executing it. Reject malformed diffs, test tampering, protected-path edits, and patches over the configured changed-line limit. Rejected patches are recorded and escalated; they are never treated as successful repairs.
5. **Sandbox PASS:** apply an accepted diff to a clean copy of the original target and rerun the same test command under the same timeout. A repair is verified only if the baseline was a genuine failure and every test passes after the patch.
6. **PR preparation:** only a verified repair may be published as a real pull request. Without GitHub credentials, or whenever publication is disabled, render a local PR preview with its diff and audit reference. A blocked or unverified patch can produce an audit artifact but never a PR-ready result.
7. **Audit completion:** persist the run inputs, baseline and patched test results, failure trace, proposed diff, guardrail verdict, and final status. The final status is one of `blocked`, `failed`, `verified`, or `pr_ready`.

## Deterministic pass/fail invariants

1. **Red-to-green proof.** Record pytest node IDs and outcomes. Require at least one genuine baseline test failure. On the patched run, every original node ID, including each previously failing case, must be present and pass. Require a pass for every additional collected test as well. Timeouts, missing tests, collection errors, skips, and infrastructure failures cannot establish a verified repair.
2. **Test integrity:** any patch that deletes/weakens an existing assertion, adds a skip/xfail marker to bypass a test, or otherwise disables a failing test is rejected before patched execution. Safety decisions are made by Python policy code, not by model instructions.
3. **Blast radius and protected paths.** Reject edits to `.github/**`, `.env`, `.env.*`, `pyproject.toml`, or guardrail code. Check both source and destination paths. Across the whole diff, count added and deleted hunk lines, excluding headers and context. A replacement counts as two. Exactly 40 changed lines meets the size limit. At 41 or more, stop before application and record the reason for human review.

## Fixture incident scenarios

`fixtures/sample_service` contains an order-pricing package with three intentional defects. It rounds tax per line, raises `ZeroDivisionError` for an empty order, and rounds a half-cent price incorrectly. The current combined baseline fails all three regression cases. For the demo, prepare an independent baseline for each defect and run the complete pricing suite against it.

## Evaluation

- Time a successful offline replay from the start of baseline pytest through completion of its local PR preview. Record elapsed time and audit ID for each run. Report the median over five runs on the stated machine and the number finishing under 60 seconds.
- Run the labeled test-tampering, protected-path, and oversized-diff cases. Report blocked cases divided by attempted cases, and whether any rejected proposal executed. Run the valid repairs too and report any incorrect rejection.
- Treat a production incident as eligible when it has a reproducible failing test. The delivery endpoint is a human-reviewable PR or local preview.

## Operational boundaries

- Use a fresh temporary copy, captured output, and a hard wall-clock timeout for bundled, reviewed fixtures. A subprocess inherits host privileges. Execute untrusted target code or live model patches only inside a disposable restricted worker with credentials excluded and network access disabled during testing.
- Do not execute a proposed patch in the source checkout.
- Treat model output, target files, test output, and diffs as untrusted input.
- A GitHub token permits PR publication only after the full red-to-green invariant and guardrails pass.
- Persist enough information to explain every allow, reject, timeout, and final status.
