# PatchPilot development and security review

## Development record

The model and effort below are the configured values from this project's Codex session turn metadata. The Phase 1 row includes both the initial implementation and its follow-up verification. These settings describe development work. PatchPilot's selectable live API model is configured separately.

| Phase | Work completed | Codex model | Configured reasoning effort |
|---|---|---|---|
| 1 | Wrote the spec and contributor rules, built the pricing fixture, then verified the three failures and passing control | `gpt-6-luna` initially, `gpt-6.2-astra` for the follow-up | Medium initially, then High |
| 2 | Implemented diff handling, bounded pytest execution, red-to-green checks, and the SQLite ledger | `gpt-6.2-astra` | High |
| 3 | Connected replay and live proposals, the restricted worker, PR previews, and the GitHub publisher | `gpt-6.2-astra` | High |
| 4 | Built the Streamlit dashboard, history export, CI workflow, and interactive regression tests | `gpt-6.2-astra` | High |

## Security review

Local verification after the fix: `python -m pytest -q` completed with **39 passed in 24.70 seconds**, including the helper regression, valid repairs, blocked replays, and dashboard walkthrough.

Scope included the shared diff parser, the preflight and final checks in `guardrails.py`, patch application in `sandbox.py`, and the origin of the pytest evidence used for approval. The ranking prioritizes a false approval reachable through an ordinary repository edit.

### 1. Imported test helpers could change the meaning of green — fixed

The former preflight protected collected test files, conventional test paths, and named configuration files. A module containing expected results can live outside all three categories. Changing that module can alter an assertion's meaning while preserving the collected test file, node ID, and test count. The ordinary red-to-green comparison cannot distinguish that change from a repair.

**Fix.** The caller now supplies exact repository-relative production paths through `editable_sources`. The demo authorizes only `pricing.py`. Other production or support paths fail the `repair_scope` check. The separately checked exception for new regression tests is confined to direct `tests/test_*.py` files. Existing tests, protected paths, and the line budget retain their independent checks. The preflight, sandbox entry point, and final verifier use the same source scope. Keep this configuration outside the proposal and exclude modules or data used as the test oracle.

**Regression.** `test_imported_helper_outside_tests_is_blocked_before_execution` in [test_anti_cheat.py](tests/test_anti_cheat.py) uses an ordinary failing test that imports its reference value from outside `tests/`. A harmless comment-only proposal for that helper must produce a SQLite verdict of `blocked`, identify the path, and produce no patched-run event. The test also calls the sandbox directly and checks that it rejects the proposal and preserves the original file. The positive repair tests exercise both the default demo scope and an explicitly authorized source in another repository.

### 2. The test reporter shares a process with candidate code — open

The pytest worker loads the proposed application code in the interpreter that records test outcomes. The parent checks the reported node IDs, outcomes, and exit status, but all three come from that execution boundary. A green result provides evidence for a reviewed fixture. It cannot independently attest that deliberately hostile Python behaved correctly. The restricted container isolates the host while leaving this evidence boundary intact.

For higher-assurance verification of this pricing service, keep expected inputs, expected outputs, and the pass/fail comparison in a trusted parent. Have the restricted child return only pricing results through a narrow interface. Retain pytest as a separate regression signal. This finding comes from code inspection.
