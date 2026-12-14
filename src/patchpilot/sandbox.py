"""Temporary checkouts and bounded pytest execution for trusted local fixtures."""

from contextlib import contextmanager
from dataclasses import dataclass, field
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
from collections.abc import Iterator
import json

from .diff import PatchError, parse, render
from .guardrails import DEMO_SOURCE_PATHS, inspect_diff


@dataclass
class SandboxResult:
    exit_code: int | None
    stdout: str
    stderr: str
    timed_out: bool
    outcomes: dict[str, str] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)


def _linked(path: Path) -> bool:
    info = path.lstat()
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def _copy_filter(directory: str, names: list[str]) -> set[str]:
    ignored = set(names) & {".git", "__pycache__", ".pytest_cache", ".venv"}
    for name in set(names) - ignored:
        path = Path(directory, name)
        if _linked(path) or not (path.is_dir() or path.is_file()):
            raise PatchError(f"Unsupported repository entry: {name}")
    return ignored


@contextmanager
def workspace(target: Path) -> Iterator[Path]:
    """Copy a reviewed target. Discard the entire copy on exit, including errors."""
    if _linked(target):
        raise PatchError("Target root must be an ordinary directory")
    with TemporaryDirectory(prefix="patchpilot-") as temporary:
        root = Path(temporary, "repo")
        if root.resolve().is_relative_to(target.resolve()):
            raise PatchError("Temporary directory is inside the target")
        shutil.copytree(target, root, ignore=_copy_filter)
        yield root


def _apply(root: Path, diff: str, omit_new_tests: bool) -> None:
    # Stage every edit in memory before writing any file in this disposable copy.
    changes = []
    for patch in parse(diff):
        if omit_new_tests and patch.create and patch.path.startswith("tests/test_"):
            continue
        path = root / patch.path
        if not path.resolve().is_relative_to(root.resolve()):
            raise PatchError("Destination outside workspace")
        if path.exists() == patch.create:
            raise PatchError(f"Unexpected base file state: {patch.path}")
        original = "" if patch.create else path.read_text(encoding="utf-8")
        changes.append((path, patch.delete, render(original, patch)))
    for path, delete, contents in changes:
        if delete:
            path.unlink()
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(contents, encoding="utf-8")


def _output(data: str | bytes | None) -> str:
    return data.decode("utf-8", "replace") if isinstance(data, bytes) else data or ""


def run_pytest(target: Path, diff: str | None = None, *, omit_new_tests: bool = False,
               restricted: bool = False,
               editable_sources: frozenset[str] = DEMO_SOURCE_PATHS) -> SandboxResult:
    """Apply only a statically accepted diff, then run pytest in a fresh copy."""
    if diff is not None:
        report = inspect_diff(diff, editable_sources=editable_sources)
        if not report.approved:
            raise PatchError("; ".join(report.reasons))
    with workspace(target) as root:
        if diff is not None:
            _apply(root, diff, omit_new_tests)
        if restricted:
            from .worker import run_restricted
            return run_restricted(root)
        evidence = root.parent / "pytest.json"
        env = {k: v for k, v in os.environ.items() if k.upper() in
               {"SYSTEMROOT", "WINDIR", "COMSPEC", "PATH", "TEMP", "TMP", "TMPDIR",
                "LANG", "LC_ALL"}}
        env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
        command = [sys.executable, "-I", str(Path(__file__).with_name("_pytest_worker.py")),
                   str(evidence)]
        try:
            proc = subprocess.run(command, cwd=root, env=env, capture_output=True,
                                  encoding="utf-8", errors="replace", timeout=15)
        except subprocess.TimeoutExpired as exc:
            return SandboxResult(None, _output(exc.stdout), _output(exc.stderr), True)
        except OSError as exc:
            return SandboxResult(None, "", str(exc), False, errors=["Pytest did not start"])
        result = SandboxResult(proc.returncode, proc.stdout, proc.stderr, False)
        try:
            data = json.loads(evidence.read_text(encoding="utf-8"))
            result.outcomes = data["outcomes"]
            result.errors = data["errors"]
        except (OSError, ValueError, KeyError, TypeError):
            result.errors.append("Missing or invalid pytest evidence")
        return result
