"""Run a PatchPilot incident from a source checkout."""
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
    from patchpilot.runner import main
    raise SystemExit(main())
