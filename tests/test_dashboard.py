from pathlib import Path

from streamlit.testing.v1 import AppTest

from patchpilot.storage import Ledger


APP = Path(__file__).resolve().parents[1] / "dashboard/app.py"


def click(app, label):
    return next(button for button in app.button if button.label == label).click().run()


def test_judge_walkthrough(tmp_path, monkeypatch):
    monkeypatch.setenv("PATCHPILOT_ARTIFACTS", str(tmp_path))
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    app = AppTest.from_file(str(APP), default_timeout=45).run()
    assert not app.exception
    assert [tab.label for tab in app.tabs] == [
        "Incident Timeline", "Side-by-Side Comparison", "Run History"]
    click(app, "Run Crash-Test")
    assert not app.exception
    headings = [m.value for m in app.markdown]
    for step in ["Broken Commit ", "Root Cause", "Proposed Diff", "Guardrail Scorecard",
                 "Sandbox Verification", "PR Preview"]:
        assert any(m.startswith(f"#### {step}") for m in headings), headings
    assert any('>RED<' in m or '>RED</span>' in m for m in headings)
    click(app, "Run both offline replays")
    assert not app.exception
    assert any("BLOCKED" in m.value for m in app.markdown)
    assert any("APPROVED &amp; PR READY" in m.value for m in app.markdown)
    ledger = Ledger(tmp_path / "runs.sqlite")
    assert len(ledger.history()) == 3
    app.sidebar.selectbox[0].select("Protected File Escalation").run()
    click(app, "Run Crash-Test")
    assert not app.exception
    assert ledger.history()[0]["final_status"] == "blocked"
    assert "#### PR Preview" not in [m.value for m in app.markdown]
    assert any(d.label == "Export JSON trace" for d in app.get("download_button"))
    assert any(b.label == "Load in Incident Timeline" for b in app.button)
    reopened = AppTest.from_file(str(APP), default_timeout=45).run()
    assert not reopened.exception
    assert len(reopened.selectbox(key="history_run").options) == 4
    reopened.sidebar.radio[0].set_value("Live OpenAI Mode").run()
    assert reopened.sidebar.button[0].disabled


def test_interrupted_run_has_no_false_red_or_green(tmp_path, monkeypatch):
    monkeypatch.setenv("PATCHPILOT_ARTIFACTS", str(tmp_path))
    ledger = Ledger(tmp_path / "runs.sqlite")
    run_id = ledger.start("Tax Bug Auto-Heal", "live", "")
    ledger.record(run_id, "baseline", {"exit_code": None, "stdout": "", "stderr": "",
                                      "timed_out": True, "outcomes": {}, "errors": []})
    ledger.record(run_id, "completion", {"error": {"stage": "baseline",
                                                   "message": "Worker timed out"}}, "failed")
    app = AppTest.from_file(str(APP), default_timeout=45).run()
    assert not app.exception
    assert any("Worker timed out" in e.value for e in app.error)
    headings = [m.value for m in app.markdown]
    assert "#### Baseline" in headings
    assert "#### Broken Commit RED" not in headings and "#### PR Preview" not in headings
