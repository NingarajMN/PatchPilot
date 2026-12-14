"""Child process entry point for reviewed fixtures. Record pytest events directly."""

import json
from pathlib import Path
import sys

import pytest


class Recorder:
    def __init__(self) -> None:
        self.outcomes: dict[str, str] = {}
        self.errors: list[str] = []

    def pytest_collection_finish(self, session):
        for item in session.items:
            if item.nodeid in self.outcomes:
                self.errors.append(f"Duplicate node ID: {item.nodeid}")
            self.outcomes[item.nodeid] = "incomplete"

    def pytest_collectreport(self, report):
        if not report.passed:
            self.errors.append(f"Collection {report.outcome}: {report.nodeid}")

    def pytest_runtest_logreport(self, report):
        if report.when == "call" or not report.passed:
            outcome = report.outcome
            if hasattr(report, "wasxfail"):
                outcome = "xfail"
            elif report.failed and report.when != "call":
                outcome = "error"
            self.outcomes[report.nodeid] = outcome


if __name__ == "__main__":
    evidence = Path(sys.argv[1])
    sys.path.insert(0, str(Path.cwd()))
    recorder = Recorder()
    code = pytest.main(["-q", "--rootdir=.", "--confcutdir=.", "."], plugins=[recorder])
    summary = json.dumps({"outcomes": recorder.outcomes, "errors": recorder.errors})
    if sys.argv[1] == "--stdout":
        print("PATCHPILOT_REPORT " + summary, flush=True)
    else:
        evidence.write_text(summary, encoding="utf-8")
    sys.exit(code)
