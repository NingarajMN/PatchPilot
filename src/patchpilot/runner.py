"""Run a demo incident from a clean baseline to its audited disposition."""
import argparse
from dataclasses import asdict
import json
import os
from pathlib import Path
import subprocess

from .agent import ROOT, SCENARIOS, propose
from .core import _fingerprint, check_proposal
from .github_pr import pr_body, publish
from .guardrails import baseline_check, report
from .sandbox import run_pytest, workspace
from .storage import Ledger


def run_incident(scenario: str, mode: str = "replay", *,
                 output_dir: Path = Path("artifacts"), local_only: bool = False) -> dict:
    if scenario not in SCENARIOS or mode not in {"live", "replay"}:
        raise ValueError("Unknown scenario or mode")
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    ledger = Ledger(output_dir / "runs.sqlite")
    run_id = ledger.start(scenario, mode, "")
    folder = output_dir / run_id
    status = "failed"
    summary = {}
    stage = "snapshot"
    try:
        folder.mkdir()
        with workspace(ROOT / "fixtures/tax_service") as snapshot:
            ledger.record(run_id, stage, {"sha256": _fingerprint(snapshot)})
            stage = "baseline"
            before = run_pytest(snapshot, restricted=mode == "live")
            ledger.record(run_id, stage, asdict(before))
            baseline = baseline_check(before)
            if baseline.passed:
                stage = "proposal"
                proposal = propose(scenario, before, snapshot, mode)
                ledger.record(run_id, stage, asdict(proposal))
                stage = "verification"
                verdict, status = check_proposal(snapshot, proposal.diff, before, ledger,
                                                 run_id, restricted=mode == "live")
            else:
                verdict = report([baseline])
            ledger.record(run_id, "verdict", asdict(verdict))
            if status == "verified":
                stage = "preview"
                row = ledger.read(run_id)
                body = pr_body(row)
                preview = folder / "pr.md"
                preview.write_text(body, encoding="utf-8")
                (folder / "patch.diff").write_text(row["proposed_diff"], encoding="utf-8")
                summary["preview"] = str(preview.resolve())
                repo, token = os.getenv("GITHUB_REPO"), os.getenv("GITHUB_TOKEN")
                if not local_only and repo and token:
                    stage = "github"
                    summary["publication"] = publish(row, snapshot, body, repo, token)
                status = "pr_ready"
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        summary["error"] = {"stage": stage, "message": str(exc)}
    ledger.record(run_id, "completion", summary, status)
    result = ledger.read(run_id)
    if folder.is_dir():
        (folder / "audit.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", choices=SCENARIOS, nargs="?", default="Tax Bug Auto-Heal")
    parser.add_argument("--mode", default="replay", choices=["replay", "live"])
    parser.add_argument("--output-dir", type=Path, default=Path("artifacts"))
    parser.add_argument("--local-only", action="store_true", help="Always use the local PR preview")
    args = parser.parse_args()
    row = run_incident(args.scenario, args.mode, output_dir=args.output_dir, local_only=args.local_only)
    print(json.dumps({"id": row["id"], "status": row["final_status"],
                      "audit": str(args.output_dir / row["id"] / "audit.json"),
                      **row["events"][-1]["payload"]}, indent=2))
    return 0 if row["final_status"] in {"pr_ready", "blocked"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
