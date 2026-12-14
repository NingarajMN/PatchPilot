"""Live execution in a disposable Linux container with a read-only fixture mount."""
import json
from pathlib import Path
import subprocess
from uuid import uuid4

from .sandbox import SandboxResult, _output


def run_restricted(root: Path) -> SandboxResult:
    name = f"patchpilot-{uuid4().hex}"
    command = ["docker", "run", "--rm", "--pull=never", "--name", name,
               "--network=none", "--read-only", "--cap-drop=ALL",
               "--security-opt=no-new-privileges", "--user=65534:65534",
               "--pids-limit=64", "--memory=256m", "--cpus=1",
               "--tmpfs=/tmp:rw,noexec,nosuid,size=32m,mode=1777",
               "--mount", f"type=bind,src={root},dst=/repo,readonly",
               "patchpilot-worker:phase3"]
    # TemporaryDirectory uses a private parent. The bind source itself must be readable.
    try:
        proc = subprocess.run(command, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=15)
    except subprocess.TimeoutExpired as exc:
        subprocess.run(["docker", "rm", "-f", name], capture_output=True, timeout=10)
        return SandboxResult(None, _output(exc.stdout), _output(exc.stderr), True)
    except FileNotFoundError as exc:
        raise ValueError("Live verification requires Docker and patchpilot-worker:phase3") from exc
    stdout, marker, raw = proc.stdout.rstrip().rpartition("\nPATCHPILOT_REPORT ")
    if marker:
        evidence = json.loads(raw)
        if isinstance(evidence, dict):
            outcomes, errors = evidence.get("outcomes"), evidence.get("errors")
            if (isinstance(outcomes, dict) and isinstance(errors, list)
                    and all(isinstance(v, str) for v in outcomes.values())
                    and all(isinstance(v, str) for v in errors)):
                return SandboxResult(proc.returncode, stdout, proc.stderr, False, outcomes, errors)
    return SandboxResult(proc.returncode, proc.stdout, proc.stderr, False,
                         errors=["Restricted worker returned no evidence. Check Docker and the image."])
