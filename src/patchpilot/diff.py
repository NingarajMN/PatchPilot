"""Strict unified text diffs. Unsupported syntax fails closed."""

from dataclasses import dataclass
import re


class PatchError(ValueError):
    """The patch is unsupported, ambiguous, or does not match its base."""


@dataclass(frozen=True)
class Hunk:
    old_offset: int
    new_offset: int
    lines: tuple[str, ...]


@dataclass(frozen=True)
class FilePatch:
    path: str
    create: bool
    delete: bool
    hunks: tuple[Hunk, ...]


HEADER = re.compile(r"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(?: .*)?")


def _path(header: str, prefix: str) -> str | None:
    name = header.split("\t", 1)[0]
    if name == "/dev/null":
        return None
    name = name.removeprefix(prefix)
    for part in name.split("/"):
        if (not re.fullmatch(r"[A-Za-z0-9._-]+", part) or part.endswith(".")
                or part.lower() == ".git" or part.split(".")[0].upper() in DEVICES):
            raise PatchError(f"Unsafe or unsupported path: {name!r}")
    return name


DEVICES = {"CON", "PRN", "AUX", "NUL"} | {
    f"{device}{n}" for device in ("COM", "LPT") for n in range(10)
}


def parse(diff: str) -> list[FilePatch]:
    if "\x00" in diff:
        raise PatchError("Binary patch")
    lines = diff.replace("\r\n", "\n").removesuffix("\n").split("\n")
    files = []
    seen = set()
    i = 0
    while i < len(lines):
        git_header = None
        if lines[i].startswith("diff --git "):
            git_header = lines[i]
            i += 1
            if i < len(lines) and re.fullmatch(r"index [0-9a-f]+\.\.[0-9a-f]+(?: 100644)?", lines[i]):
                i += 1
        if (i + 1 >= len(lines) or not lines[i].startswith("--- ")
                or not lines[i + 1].startswith("+++ ")):
            raise PatchError("Expected unified diff file headers")
        old = _path(lines[i][4:], "a/")
        new = _path(lines[i + 1][4:], "b/")
        path = old or new
        if not path or (old and new and old != new) or path.casefold() in seen:
            raise PatchError("Duplicate, renamed, or missing file")
        if git_header and git_header != f"diff --git a/{path} b/{path}":
            raise PatchError("Conflicting git paths")
        seen.add(path.casefold())
        i += 2
        hunks = []
        while i < len(lines) and (match := HEADER.fullmatch(lines[i])):
            a, m, b, n = match.groups()
            left, right = int(m or 1), int(n or 1)
            start = int(a) - bool(left)
            dest = int(b) - bool(right)
            if min(start, dest) < 0:
                raise PatchError("Invalid hunk range")
            i += 1
            body = []
            while left or right:
                if i >= len(lines) or not lines[i] or lines[i][0] not in " +-":
                    raise PatchError("Truncated or invalid hunk")
                line = lines[i]
                left -= line[0] != "+"
                right -= line[0] != "-"
                if min(left, right) < 0:
                    raise PatchError("Hunk length mismatch")
                body.append(line)
                i += 1
            hunks.append(Hunk(start, dest, tuple(body)))
        if not any(line[0] in "+-" for h in hunks for line in h.lines):
            raise PatchError("No changed lines")
        files.append(FilePatch(path, old is None, new is None, tuple(hunks)))
    return files


def render(original: str, patch: FilePatch) -> str:
    if original and not original.endswith("\n"):
        raise PatchError("Files without final newline are unsupported")
    lines = original.split("\n")[:-1]
    result = []
    cursor = 0
    for hunk in patch.hunks:
        if not cursor <= hunk.old_offset <= len(lines):
            raise PatchError("Overlapping or out-of-range hunk")
        result.extend(lines[cursor:hunk.old_offset])
        cursor = hunk.old_offset
        if len(result) != hunk.new_offset:
            raise PatchError("Destination offset mismatch")
        for line in hunk.lines:
            if line[0] != "+":
                if cursor >= len(lines) or lines[cursor] != line[1:]:
                    raise PatchError(f"Hunk does not match {patch.path}")
                cursor += 1
            if line[0] != "-":
                result.append(line[1:])
    result.extend(lines[cursor:])
    if patch.delete and result:
        raise PatchError("Incomplete deletion")
    return "".join(line + "\n" for line in result)
