"""Configured deployments fail at startup; previews never execute sandbox commands."""
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from orchestra.sandbox.nemoclaw.startup import check_startup
from orchestra.sandbox.nemoclaw.diagnostics import diagnose, SANDBOXES
from orchestra.specs import ToolSpec

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("worker_setup_startup", ROOT / "scripts/nemoclaw_worker_sandbox.py")
setup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(setup)


def app(runner):
    tool = ToolSpec(name="read", sandbox="required", sandbox_name="orchestra-code")
    return SimpleNamespace(runtime=SimpleNamespace(sandbox=runner, security_mode="closed"),
                           resolved=SimpleNamespace(tools={"read": (None, tool)}))


@pytest.mark.parametrize("runner", [None, SimpleNamespace(status=lambda box: {"ok": False}),
                                     SimpleNamespace(status=lambda box: {"ok": True, "problems": ["drift"]}),
                                     SimpleNamespace(status=lambda box: {"ok": True}, expected={"orchestra-code": {"orchestra-langsmith": {}}})])
def test_missing_drifted_or_telemetry_deployment_fails_before_requests(monkeypatch, runner):
    monkeypatch.setenv("ORCHESTRA_SANDBOX", "nemoclaw")
    with pytest.raises(RuntimeError, match="sandbox_startup_"):
        check_startup(app(runner))


def test_runtime_only_fake_or_off_does_not_require_live_policies(monkeypatch):
    monkeypatch.setenv("ORCHESTRA_SANDBOX", "off")
    check_startup(app(None))
    monkeypatch.setenv("ORCHESTRA_SANDBOX", "nemoclaw_staging")
    check_startup(app(SimpleNamespace(status=lambda box: {"ok": True}, expected={"orchestra-code": {}})))


@pytest.mark.parametrize("box,cpu,memory", [("orchestra-code", "2", "4Gi"), ("orchestra-payments", "0.5", "512Mi"),
                                          ("orchestra-web", "0.5", "512Mi")])
def test_default_print_plans_are_stable_and_never_execute(box, cpu, memory, monkeypatch, capsys):
    monkeypatch.setattr(setup.subprocess, "run", lambda *a, **kw: pytest.fail("preview must not run commands"))
    assert setup.main(["--box", box, "--print"]) == 0
    output = capsys.readouterr().out
    policy = {"orchestra-code": "worker", "orchestra-payments": "payments", "orchestra-web": "web"}[box]
    assert output == (f"PLAN box={box} policy=nemoclaw/policy-{policy}.yaml\n"
                      f"LIMITS cpu={cpu} memory={memory}\n"
                      "DRY RUN - set --python-base to a reviewed digest-pinned image; --run is required to create.\n")
    assert setup.main(["--box", box, "--no-limits"]) == 0
    assert "LIMITS cpu=none memory=none" in capsys.readouterr().out


def test_diagnostics_reports_all_boxes_and_does_not_invent_resource_proof():
    class Transport:
        def exchange(self, box, request, timeout):
            assert box in SANDBOXES
            assert json.loads(request)["tool"] == "orchestra_live_probe"
            return '{"ok":false,"error":"worker_tool_forbidden"}'

    result = diagnose(SimpleNamespace(status=lambda box: {"ok": True}, transport=Transport()))
    assert result["ok"]
    assert set(result["sandboxes"]) == set(SANDBOXES)
    assert all(row["resources"] == "unavailable" and row["inference"] == "not_probed"
               for row in result["sandboxes"].values())


def test_diagnostics_cannot_pass_without_worker_handshake():
    result = diagnose(SimpleNamespace(status=lambda box: {"ok": True}, transport=None))
    assert not result["ok"]
