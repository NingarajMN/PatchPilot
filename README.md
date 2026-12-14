# PatchPilot

[Try the live PatchPilot demo](https://ningarajmn-patchpilot-dashboardapp-qnbn1i.streamlit.app) — choose **Offline Replay Mode** to run a crash-test without an API key.

PatchPilot is a hackathon project for teams responding to broken builds and reproducible production incidents. Its goal is to turn a failing pytest case into a reviewable pull request. A reviewer should be able to see which test failed, what the agent changed, which checks it passed, and what happened when the same test ran again.

## Dashboard quickstart

From the project root, activate a Python 3.11+ environment and install the dependencies once with `python -m pip install -r requirements.txt`. Launch the dashboard with one command.

```sh
streamlit run dashboard/app.py
```

On Windows systems where Application Control blocks the generated `streamlit.exe` launcher, use `python -m streamlit run dashboard/app.py` in the same environment.

### Judge walkthrough · no API key required

1. Leave **Offline Replay Mode** selected. Choose **Tax Bug Auto-Heal** and click **Run Crash-Test**. Follow the timeline from the failing tax assertion to the one-line fix, four passing tests, and downloadable PR Markdown.
2. In **Side-by-Side Comparison**, click **Run both offline replays**. Compare the diff that tries to skip the test with the change that fixes the tax. Each column displays its recorded verdict and audit ID.
3. Select **Protected File Escalation** in the sidebar and click **Run Crash-Test**. The scorecard identifies the workflow file and blocks patched execution.
4. Open **Run History**, select a run, and click **Export JSON trace**. History persists across dashboard restarts in `artifacts/runs.sqlite`. Set `PATCHPILOT_ARTIFACTS` to use another artifact directory.

Replay uses saved proposals and runs pytest locally on every attempt. After installation it works offline without OpenAI, GitHub, or Docker. Dashboard crash-tests generate local PR previews. To publish a real PR, use the CLI instructions below.

## Architecture

```mermaid
flowchart LR
    UI[Streamlit or CLI] --> R[Incident runner]
    R --> B[Baseline pytest]
    B --> A[Saved replay or OpenAI proposal]
    A --> G[Python diff guardrails]
    G -->|Rejected| H[Human review]
    G -->|Accepted| V[Patched pytest]
    V -->|All original tests pass| P[PR preview or GitHub PR]
    R -->|Record each stage| L[(SQLite ledger)]
    L --> D[Timeline, comparison and trace export]
```

GitHub Actions installs the project dependencies on Python 3.11 and runs `pytest -q` on every push and pull request. The suite includes headless dashboard interactions, fixture runs, policy checks, and mocked service integrations.

## The problem

A stack trace can point an on-call engineer toward a bug, but someone still has to reproduce the failure and check the fix. A proposed change can make a build green by fixing the calculation, skipping the assertion, or changing which tests CI runs. Those outcomes look the same on a status badge. They lead to different decisions about shipping.

## Run from the command line

Three items priced at 0.05 with 10% tax should cost 0.17 in total. The demo service charges 0.18 because it rounds tax on each line. All three scenarios start from this same pricing revision. Install the dependencies once in a Python 3.11+ environment, then run any replay offline.

```sh
python -m pip install -r requirements.txt
python demo.py "Tax Bug Auto-Heal" --local-only
python demo.py "Cheating Agent Blocked" --local-only
python demo.py "Protected File Escalation" --local-only
```

The first run produces `pr.md`, `patch.diff`, and `audit.json` under `artifacts/<run-id>/`. The other two produce an audit explaining which policy stopped execution. All three runs are stored in `artifacts/runs.sqlite`. Use `--output-dir PATH` to choose another directory.

### Live diagnosis and GitHub publishing

Build the restricted Linux worker once with `docker build -f worker.Dockerfile -t patchpilot-worker:phase3 .`. Set `OPENAI_API_KEY` and optionally `OPENAI_MODEL` (default `gpt-4.1`). Run `python demo.py "Tax Bug Auto-Heal" --mode live --local-only`. Live mode sends the pricing source and failing pytest trace to the OpenAI Responses API. The baseline and proposed fix run inside disposable containers with a read-only fixture, no network, and no API credentials. Docker must be running and the worker image must already exist.

For a real PR, set `GITHUB_REPO=owner/repo` and `GITHUB_TOKEN` with Contents and Pull requests write permissions, and omit `--local-only`. The repo's default branch must contain the exact demo fixture under `fixtures/tax_service/` or as a standalone repository root. The publisher checks the files and Git blob hashes, creates a commit on a new branch, and records the PR URL. If publication fails after verification, inspect the local preview and the completion event for the error. The branch name is `patchpilot/<run-id>`.

### Run lifecycle

1. Run the original suite in a temporary copy and capture the failing test and traceback.
2. Obtain a diagnosis and diff from a saved replay or a live OpenAI model. Replay requires no API key.
3. Check the diff in Python. Reject edits to existing tests, protected files, and changes over the 40-line budget.
4. Rerun the full suite for an accepted change. Record the outcome of each original test in SQLite alongside the diff and policy decision.
5. Render a local PR preview or open a GitHub PR for human review. The dashboard shows where each proposal succeeded or stopped.

For DevOps teams, the intended benefit is less time between a build failure and a reviewable fix. Maintainers get a reproducible explanation for a failing contribution. AI engineering teams can inspect how a policy decision and test result determine what a coding agent may publish.

## Try the existing fixture

With Python 3.11+ and pytest installed, run this command from the project root.

```sh
python -m pytest -q fixtures/sample_service
```

The combined fixture has **three expected failures and one pass**. The Phase 3 fixture in `fixtures/tax_service/` isolates the tax bug with the same four tests. Run `python -m pytest -q` from the root for the project regression suite, including offline replay and mocked service integrations.

## Offline verifier

With `src` on the Python import path, call `patchpilot.core.verify_patch(target, diff, scenario, ledger)` with a repository directory (`Path`), a unified diff string, a scenario name, and a `patchpilot.storage.Ledger` backed by a SQLite file. Read `ledger.read(run_id)` for the baseline trace, per-test outcomes, policy checks, and final status. Supported patches use UTF-8 text with final newlines and ordinary file hunks. Unsupported diff syntax is rejected.

The demo authorizes repairs to `pricing.py`. For another repository, pass exact production paths, for example `editable_sources=frozenset({"src/orders/pricing.py"})`. Keep test helpers and reference data outside that set. The [security review](CODEX_WORKFLOW.md) records the regression test and the remaining trust boundary.

Use this local runner with reviewed repositories and proposals. Its temporary copies protect the checkout from ordinary test writes. The pytest subprocess runs with the invoking account's OS privileges.

## Success measures

The demo target is under 60 seconds from the start of baseline testing to a local PR preview for a valid replay. The policy target is to block every labeled violation in the demo evaluation set before execution. Both targets need measurements. A comparison with manual triage also needs a timed human baseline on the same incidents.

See [the specification](SPEC.md) for acceptance criteria and [the agent rules](AGENTS.md) for implementation conventions.
