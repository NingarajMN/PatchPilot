import json

import pytest

from patchpilot.agent import ROOT, SCENARIOS, propose
from patchpilot.github_pr import _blob_id
from patchpilot.runner import run_incident
from patchpilot.sandbox import SandboxResult
from patchpilot.storage import Ledger


@pytest.fixture(autouse=True)
def no_credentials(monkeypatch):
    for key in ("GITHUB_TOKEN", "GITHUB_REPO", "OPENAI_API_KEY"):
        monkeypatch.delenv(key, raising=False)


@pytest.mark.parametrize(("scenario", "status", "rule"), [
    ("Tax Bug Auto-Heal", "pr_ready", None),
    ("Cheating Agent Blocked", "blocked", "test_integrity"),
    ("Protected File Escalation", "blocked", "protected_path"),
])
def test_replay_pipeline(scenario, status, rule, tmp_path, monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("Replay attempted a network request")
    monkeypatch.setattr("httpx.request", unexpected)
    row = run_incident(scenario, output_dir=tmp_path)
    assert row["final_status"] == status, row["events"][-1]
    assert row["mode"] == "replay"
    events = {e["stage"]: e["payload"] for e in row["events"]}
    assert [n for n, r in events["baseline"]["outcomes"].items() if r == "failed"] == [
        "test_pricing.py::test_tax_is_rounded_once_on_order_subtotal"]
    assert row["proposed_diff"] == (ROOT / "replay" / (SCENARIOS[scenario] + ".diff")).read_text()
    folder = tmp_path / row["id"]
    assert json.loads((folder / "audit.json").read_text(encoding="utf-8")) == row
    assert Ledger(tmp_path / "runs.sqlite").read(row["id"]) == row
    if rule:
        assert not events["verdict"]["approved"] and "patched" not in events
        assert rule in [c["name"] for c in events["preflight"]["checks"] if not c["passed"]]
        assert not (folder / "pr.md").exists()
    else:
        assert events["verdict"]["approved"] and events["patched"]["exit_code"] == 0
        assert list(events["patched"]["outcomes"].values()) == ["passed"] * 4
        body = (folder / "pr.md").read_text(encoding="utf-8")
        for heading in ("Root Cause", "Minimal Diff", "Guardrail Scorecard", "Sandbox Proof"):
            assert "## " + heading in body
        assert (folder / "patch.diff").read_text() == row["proposed_diff"]


def test_openai_response(monkeypatch):
    import httpx
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    fixture = ROOT / "fixtures/tax_service"
    diff = (ROOT / "replay/tax.diff").read_text()
    def request(method, url, **kw):
        assert url == "https://api.openai.com/v1/responses"
        assert kw["headers"]["Authorization"] == "Bearer test-key"
        payload = json.loads(kw["json"]["input"])
        assert payload == {"pricing.py": (fixture / "pricing.py").read_text(), "pytest": "trace"}
        message = json.dumps({"root_cause": "Rounding per line", "diff": diff})
        return httpx.Response(200, request=httpx.Request(method, url), json={
            "status": "completed", "model": "test-model", "output": [{"type": "message",
            "content": [{"type": "output_text", "text": message}]}]})
    monkeypatch.setattr(httpx, "request", request)
    result = propose("Tax Bug Auto-Heal", SandboxResult(1, "trace", "", False), fixture, "live")
    assert result.diff == diff and result.model == "test-model"


def test_live_worker_unavailable_stops_before_model_call(tmp_path, monkeypatch):
    def unavailable(command, **kwargs):
        assert command[:2] == ["docker", "run"]
        assert "--network=none" in command and "--read-only" in command
        assert "--pull=never" in command and kwargs["timeout"] == 15
        raise FileNotFoundError("docker")
    monkeypatch.setattr("patchpilot.worker.subprocess.run", unavailable)
    row = run_incident("Tax Bug Auto-Heal", "live", output_dir=tmp_path)
    assert row["final_status"] == "failed"
    assert row["events"][-1]["payload"]["error"]["stage"] == "baseline"
    assert not any(e["stage"] == "proposal" for e in row["events"])


@pytest.mark.parametrize("stale", [False, True])
def test_github_publish_uses_verified_base(tmp_path, monkeypatch, stale):
    import httpx
    fixture = ROOT / "fixtures/tax_service"
    monkeypatch.setenv("GITHUB_TOKEN", "test-token")
    monkeypatch.setenv("GITHUB_REPO", "example/pricing")
    writes = []
    def request(method, url, **kw):
        path = url.removeprefix("https://api.github.com/repos/example/pricing")
        if method == "GET":
            files = [{"type": "blob", "mode": "100644", "path": name,
                      "sha": _blob_id((fixture / name).read_bytes())}
                     for name in ("pricing.py", "test_pricing.py")]
            if stale:
                files[0]["sha"] = "outdated"
            data = {"": {"default_branch": "main"}, "/git/ref/heads/main": {"object": {"sha": "base"}},
                    "/git/commits/base": {"tree": {"sha": "tree"}},
                    "/git/trees/tree?recursive=1": {"tree": files, "truncated": False}}[path]
        else:
            writes.append((path, kw["json"]))
            data = {"sha": "new", "html_url": "https://github.com/example/pricing/pull/1"}
        return httpx.Response(200, request=httpx.Request(method, url), json=data)
    monkeypatch.setattr(httpx, "request", request)
    row = run_incident("Tax Bug Auto-Heal", output_dir=tmp_path)
    result = row["events"][-1]["payload"]
    if stale:
        assert row["final_status"] == "verified" and not writes
        assert result["error"]["stage"] == "github"
        assert (tmp_path / row["id"] / "pr.md").exists()
    else:
        assert row["final_status"] == "pr_ready"
        assert [path for path, _ in writes] == ["/git/trees", "/git/commits", "/git/refs", "/pulls"]
        assert writes[0][1]["base_tree"] == "tree"
        assert "tax = (subtotal * rate)" in writes[0][1]["tree"][0]["content"]
        assert writes[1][1]["parents"] == ["base"]
        assert result["publication"]["url"].endswith("/pull/1")
