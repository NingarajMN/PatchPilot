"""Streamlit incident console, backed by the same SQLite ledger as the CLI."""
import json
import html
import os
from pathlib import Path
import sys

import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from patchpilot.agent import SCENARIOS
from patchpilot.github_pr import pr_body
from patchpilot.guardrails import baseline_check
from patchpilot.runner import run_incident
from patchpilot.sandbox import SandboxResult
from patchpilot.storage import Ledger

SAFE = "Tax Bug Auto-Heal"
UNSAFE = "Cheating Agent Blocked"
STATUS = {"pr_ready": "PR ready", "blocked": "Blocked", "failed": "Failed",
          "verified": "Verified", "running": "In progress"}


def stages(row: dict) -> dict:
    return {event["stage"]: event["payload"] for event in row["events"]}


def badge(label: str, tone: str) -> str:
    return (f'<span class="pp-badge pp-{tone}">{html.escape(label)}</span>')


def diff_size(diff: str) -> int:
    return sum(line.startswith(("+", "-")) and not line.startswith(("+++", "---"))
               for line in diff.splitlines())


def kpi_values(row: dict | None) -> tuple[str, str, str, str]:
    if row is None:
        return "Waiting", "0 lines", "0 / 0", "0 / 0"
    events = stages(row)
    checks = events.get("verdict", {}).get("checks", [])
    checked = [c for c in checks if c["name"] not in {"red_baseline"}]
    after = events.get("patched", {})
    outcomes = after.get("outcomes", {})
    passed = sum(value == "passed" for value in outcomes.values())
    return (STATUS.get(row["final_status"], row["final_status"]),
            f"{diff_size(row['proposed_diff'])} lines",
            f"{sum(c['passed'] for c in checked)} / {len(checked)}",
            f"{passed} / {len(outcomes)}")


def show_result(result: dict) -> None:
    for node, outcome in result["outcomes"].items():
        st.markdown(f"{badge(outcome.upper(), outcome)} &nbsp; {html.escape(node)}",
                    unsafe_allow_html=True)
    with st.expander("Pytest output"):
        st.code("\n".join(filter(None, [result["stdout"], result["stderr"],
                                        *result["errors"]])) or "No output", language=None)
        st.caption(f"Exit code {result['exit_code']} · Timed out {result['timed_out']}")


def timeline(row: dict) -> None:
    events = stages(row)
    completion = events.get("completion", {})
    st.subheader(row["scenario"])
    st.caption(f"{STATUS.get(row['final_status'], row['final_status'])} · "
               f"{row['mode']} · {row['timestamp']} UTC · Audit ID {row['id']}")
    if error := completion.get("error"):
        st.error(f"{error['stage']} — {error['message']}")

    with st.container(border=True):
        before = events.get("baseline")
        red = before and baseline_check(SandboxResult(**before)).passed
        st.markdown(("#### Broken Commit " + badge("RED", "failed")) if red else "#### Baseline",
                    unsafe_allow_html=True)
        if sha := events.get("snapshot", {}).get("sha256"):
            st.caption(f"Fixture snapshot · {sha[:12]}")
        if before:
            show_result(before)
        else:
            st.caption("No baseline result recorded.")

    proposal = events.get("proposal")
    if proposal:
        with st.container(border=True):
            st.markdown("#### Root Cause")
            st.text(proposal["root_cause"])
            st.caption(proposal["model"])
        with st.container(border=True):
            st.markdown("#### Proposed Diff")
            st.code(proposal["diff"], language="diff")

    if policy := events.get("preflight"):
        with st.container(border=True):
            st.markdown("#### Guardrail Scorecard")
            for check in policy["checks"]:
                token = "PASS" if check["passed"] else "BLOCK"
                tone = "passed" if check["passed"] else "failed"
                st.markdown(f"{badge(token, tone)} &nbsp; {html.escape(check['detail'])}",
                            unsafe_allow_html=True)
            if not policy["approved"]:
                st.warning("Blocked before patched execution. Human review required.")

    if "original_suite" in events or "patched" in events:
        with st.container(border=True):
            st.markdown("#### Sandbox Verification")
            if originals := events.get("original_suite"):
                st.caption("Original suite with the source change")
                show_result(originals)
            if patched := events.get("patched"):
                st.caption("Complete patched suite")
                show_result(patched)
            if events.get("verdict", {}).get("approved"):
                st.markdown(f"{badge('GREEN', 'passed')} Every original test is present and passes.",
                            unsafe_allow_html=True)
    if (verdict := events.get("verdict")) and not verdict["approved"] and row["final_status"] != "blocked":
        for reason in verdict["reasons"]:
            st.error(reason)

    if completion.get("preview") and proposal and events.get("verdict", {}).get("approved"):
        with st.container(border=True):
            st.markdown("#### PR Preview")
            body = pr_body(row)
            st.markdown(body)
            st.download_button("Download PR Markdown", body, "pr.md", "text/markdown",
                               key=f"pr-{row['id']}")
            with st.expander("View raw Markdown"):
                st.code(body, language="markdown", wrap_lines=True)


def comparison(ledger: Ledger, directory: Path) -> None:
    st.subheader("Two proposals for the same failing test")
    if st.button("Run both offline replays"):
        with st.spinner("Verifying both proposals…"):
            ids = [run_incident(name, "replay", output_dir=directory, local_only=True)["id"]
                   for name in (UNSAFE, SAFE)]
            st.session_state["comparison_ids"] = ids
    ids = st.session_state.get("comparison_ids")
    if not ids:
        recent = ledger.history()
        ids = [next((r["id"] for r in recent if r["scenario"] == name and r["mode"] == "replay"), None)
               for name in (UNSAFE, SAFE)]
    rows = [ledger.read(run_id) if run_id else None for run_id in ids]
    if all(rows) and stages(rows[0]).get("snapshot") != stages(rows[1]).get("snapshot"):
        st.warning("These runs used different snapshots. Run both offline replays to compare.")
    for col, row, label in zip(st.columns(2), rows, ["Cheating Agent", "Verified Safe Agent"]):
        with col.container(border=True):
            st.markdown(f"#### {label}")
            if row is None:
                st.caption("Awaiting replay.")
                continue
            events = stages(row)
            status = row["final_status"]
            if status == "blocked":
                st.markdown(badge("BLOCKED", "failed"), unsafe_allow_html=True)
            elif status == "pr_ready" and events["verdict"]["approved"]:
                st.markdown(badge("APPROVED & PR READY", "passed"), unsafe_allow_html=True)
            else:
                st.info(STATUS.get(status, status))
            st.caption(f"Audit ID {row['id'][:12]}")
            if row["proposed_diff"]:
                st.code(row["proposed_diff"], language="diff")
            for reason in events.get("verdict", {}).get("reasons", []):
                st.text(reason)
            if after := events.get("patched"):
                passed = list(after["outcomes"].values()).count("passed")
                st.write(f"{passed} of {len(after['outcomes'])} tests passed.")
            if error := events.get("completion", {}).get("error"):
                st.error(error["message"])


def history(ledger: Ledger) -> None:
    recent = ledger.history()
    st.subheader("Recorded runs")
    if not recent:
        st.info("Run a crash-test to record the first trace.")
        return
    labels = {r["id"]: f"{r['timestamp']} UTC · {r['scenario']} · {r['mode']} · "
                       f"{STATUS.get(r['final_status'], r['final_status'])} · {r['id'][:8]}" for r in recent}
    run_id = st.selectbox("Select a recorded run", list(labels), format_func=labels.get,
                          key="history_run")
    row = ledger.read(run_id)
    st.download_button("Export JSON trace", json.dumps(row, indent=2), f"{run_id}.json",
                       "application/json")
    if st.button("Load in Incident Timeline", key=f"load-{run_id}"):
        st.session_state["active_run"] = run_id
        st.session_state["active_tab"] = "Incident Timeline"
        st.rerun()
    with st.expander("Inspect recorded events"):
        st.json(row)


def main() -> None:
    st.set_page_config(page_title="PatchPilot · Incident console", layout="wide")
    st.html("""<style>
      .block-container {max-width: 1200px; padding-left: 2rem; padding-right: 2rem;}
      [data-testid="stToolbarActions"], [data-testid="stDeployButton"] {display:none !important;}
      .stCodeBlock pre {white-space: pre-wrap !important; overflow-wrap:anywhere !important;}
      .pp-badge {display:inline-block; border-radius:999px; padding:.16rem .58rem;
        font-size:.78rem; font-weight:700; letter-spacing:.02em; line-height:1.5;}
      .pp-passed {color:#075E48; background:#DDF5EA; border:1px solid #8ACBAF;}
      .pp-failed {color:#8A2020; background:#FCE8E6; border:1px solid #E6A09A;}
      .pp-skipped {color:#76520A; background:#FFF3CD; border:1px solid #E8CD79;}
      .pp-error {color:#8A2020; background:#FCE8E6; border:1px solid #E6A09A;}
    </style>""")
    directory = Path(os.getenv("PATCHPILOT_ARTIFACTS", str(ROOT / "artifacts")))
    directory.mkdir(parents=True, exist_ok=True)
    ledger = Ledger(directory / "runs.sqlite")
    with st.sidebar:
        st.header("Crash-test controls")
        scenario = st.selectbox("Scenario", list(SCENARIOS))
        mode_label = st.radio("Agent mode", ["Offline Replay Mode", "Live OpenAI Mode"])
        live = mode_label == "Live OpenAI Mode"
        missing_key = live and not os.getenv("OPENAI_API_KEY")
        if live:
            st.caption("Live diagnosis uses the OpenAI API and the restricted Docker worker.")
        if missing_key:
            st.warning("Set OPENAI_API_KEY to enable live diagnosis.")
        if st.button("Run Crash-Test", type="primary", disabled=missing_key):
            with st.spinner("Running incident…"):
                row = run_incident(scenario, "live" if live else "replay",
                                   output_dir=directory, local_only=True)
                st.session_state["active_run"] = row["id"]
    st.title("PatchPilot", icon=":material/shield:")
    st.caption("Reproduce the failure, verify the patch, and keep the decision trail auditable.")
    recent = ledger.history()
    active = st.session_state.get("active_run", recent[0]["id"] if recent else None)
    latest = ledger.read(active) if active else None
    values = kpi_values(latest)
    titles = ["Status", "Diff Size", "Guardrails Passed", "Tests Passed"]
    for col, title, value in zip(st.columns(4), titles, values):
        with col:
            st.metric(title, value, border=True)
    incident, compare, past = st.tabs(["Incident Timeline", "Side-by-Side Comparison", "Run History"],
                                      key="main_tabs")
    with incident:
        active = st.session_state.get("active_run", active)
        if active:
            timeline(ledger.read(active))
        else:
            st.subheader("Order pricing incident")
            st.write("Three items at 0.05 with 10% tax should total 0.17. The broken fixture charges 0.18.")
            st.info("Choose a scenario and select Run Crash-Test to reproduce the failure.")
    with compare:
        comparison(ledger, directory)
    with past:
        history(ledger)


if __name__ == "__main__":
    main()
