"""Build a review artifact and publish its verified change to a matching Git tree."""
import hashlib
from pathlib import Path
import re
from urllib.parse import quote

from .api import request_json
from .diff import parse, render


def pr_body(row: dict) -> str:
    events = {event["stage"]: event["payload"] for event in row["events"]}
    if not events["verdict"]["approved"]:
        raise ValueError("PR preparation requires a verified repair")
    lines = [f"# PatchPilot · {row['scenario']}", "", f"Audit ID: {row['id']}",
             "", "## Root Cause", "", events["proposal"]["root_cause"],
             "", "## Minimal Diff", "", "```diff", row["proposed_diff"].rstrip(), "```",
             "", "## Guardrail Scorecard", ""]
    for check in events["verdict"]["checks"]:
        lines.append(f"- {'PASS' if check['passed'] else 'FAIL'} · {check['detail']}")
    lines.extend(["", "## Sandbox Proof", "",
                  f"Snapshot SHA-256: {events['snapshot']['sha256']}", "",
                  "| Test | Before | After |", "|---|---|---|"])
    before = events["baseline"]["outcomes"]
    for node, outcome in sorted(events["patched"]["outcomes"].items()):
        lines.append(f"| {node} | {before.get(node, 'new test')} | {outcome} |")
    return "\n".join(lines) + "\n"


def _blob_id(data: bytes) -> str:
    return hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()


def publish(row: dict, snapshot: Path, body: str, repo: str, token: str) -> dict:
    """Branch from the exact checked base. Support the bundled subtree or standalone fixture."""
    events = {e["stage"]: e["payload"] for e in row["events"]}
    from .core import _fingerprint
    if not events["verdict"]["approved"] or _fingerprint(snapshot) != events["snapshot"]["sha256"]:
        raise ValueError("Snapshot differs from the verified run")
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo) or any(p in {".", ".."} for p in repo.split("/")):
        raise ValueError("GITHUB_REPO must be owner/repository")
    url = f"https://api.github.com/repos/{repo}"

    def api(method: str, path: str, data: dict | None = None) -> dict:
        return request_json(method, url + path, token, data)

    branch = api("GET", "")["default_branch"]
    head = api("GET", "/git/ref/heads/" + quote(branch, safe="/"))["object"]["sha"]
    base_tree = api("GET", f"/git/commits/{head}")["tree"]["sha"]
    tree = api("GET", f"/git/trees/{base_tree}?recursive=1")
    if tree["truncated"]:
        raise ValueError("GitHub tree is incomplete")
    blobs = {obj["path"]: obj for obj in tree["tree"] if obj["type"] != "tree"}
    prefix = "fixtures/tax_service/" if "fixtures/tax_service/pricing.py" in blobs else ""
    entries = {p[len(prefix):]: obj for p, obj in blobs.items() if p.startswith(prefix)}
    local = {p.relative_to(snapshot).as_posix(): p for p in snapshot.rglob("*") if p.is_file()}
    if entries.keys() != local.keys():
        raise ValueError("GitHub fixture file list differs from the tested snapshot")
    for name, path in local.items():
        raw = path.read_bytes()
        if (entries[name]["mode"] != "100644" or entries[name]["sha"] not in
                {_blob_id(raw), _blob_id(raw.replace(b"\r\n", b"\n"))}):
            raise ValueError(f"GitHub base differs from the tested snapshot: {name}")
    changes = []
    for patch in parse(row["proposed_diff"]):
        entry = {"path": prefix + patch.path, "mode": "100644", "type": "blob"}
        if patch.delete:
            entry["sha"] = None
        else:
            old = "" if patch.create else local[patch.path].read_text(encoding="utf-8")
            entry["content"] = render(old, patch)
        changes.append(entry)
    title = f"PatchPilot: {row['scenario']}"
    new_tree = api("POST", "/git/trees", {"base_tree": base_tree, "tree": changes})["sha"]
    commit = api("POST", "/git/commits", {"message": title, "tree": new_tree, "parents": [head]})["sha"]
    topic = "patchpilot/" + row["id"]
    api("POST", "/git/refs", {"ref": f"refs/heads/{topic}", "sha": commit})
    result = api("POST", "/pulls", {"title": title, "body": body, "head": topic, "base": branch})
    return {"url": result["html_url"], "branch": topic, "base_sha": head, "commit": commit}
