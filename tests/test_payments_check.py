"""Mock payment checks use real local worker processes, never a provider network or live sandbox."""
import json
import secrets
import shlex
import sys
import time
from types import SimpleNamespace

import pytest
import yaml

from orchestra.sandbox.base import ExecResult
from orchestra.sandbox.nemoclaw.payments_check import PaymentFixture, run_checks, report, CHECKS, main
from orchestra.sandbox.nemoclaw.persistent import PersistentTransport
from orchestra.security.approval_proof import ApprovalAuthority, derive_approval_key
from orchestra.security.capability import CapabilityAuthority, derive_sandbox_key


def test_mock_check_roundtrip_with_local_fixture_and_worker_processes(tmp_path, monkeypatch):
    box = "orchestra-payments"
    master = secrets.token_bytes(32)
    key = derive_approval_key(master, box)
    cap_file, app_file = tmp_path / "cap.key", tmp_path / "app.key"
    cap_file.write_bytes(derive_sandbox_key(master, box))
    app_file.write_bytes(key)
    cap_file.chmod(0o600)
    app_file.chmod(0o600)
    organization = {"name": "payment_check", "domains": ["payment"], "root": "director",
                    "teams": {"director": {"members": ["payment/checkout_agent"]}},
                    "filters": [{"name": "side_effect_policy", "stages": ["pre_tool"], "order": 50}]}
    path = tmp_path / "worker.yaml"
    path.write_text(yaml.safe_dump(organization))
    for name, value in {"ORCHESTRA_WORKER_SANDBOX": box, "ORCHESTRA_WORKER_ORG": str(path),
                        "ORCHESTRA_WORKER_JOURNAL": str(tmp_path / "worker.sqlite"),
                        "ORCHESTRA_WORKER_CAPABILITY_KEY_FILE": str(cap_file),
                        "ORCHESTRA_WORKER_APPROVAL_KEY_FILE": str(app_file), "PAYMENT_PROVIDER": "mock"}.items():
        monkeypatch.setenv(name, value)
    cap = CapabilityAuthority(derive_sandbox_key(master, box), {"checkout_agent": {"capture_payment"}})
    transport = PersistentTransport(lambda sandbox: [sys.executable, "-I", "-m", "orchestra.sandbox.nemoclaw.worker", "--serve"])

    class Launcher:
        def argv(self, sandbox, command):
            assert sandbox == box
            return [sys.executable, *shlex.split(command)[1:]]

    class Runner:
        def exec(self, request):
            request.capability_token = cap.issue(request.model_dump())
            return ExecResult.model_validate_json(transport.exchange(box, request.model_dump_json(), 30))

    try:
        results = run_checks(Runner(), PaymentFixture(Launcher()), ApprovalAuthority(key),
                              ApprovalAuthority(key, clock=lambda: time.time() - 400))
        assert results == dict.fromkeys(CHECKS, "PASS")
    finally:
        transport.close()


@pytest.mark.parametrize("fault", ["duplicate", "unsigned", "expired", "count", "close"])
def test_injected_false_successes_never_pass(fault):
    key = secrets.token_bytes(32)
    issuer = ApprovalAuthority(key)
    expired = ApprovalAuthority(key, clock=lambda: time.time() - 400)

    class Fixture:
        token = "a" * 32
        def start(self):
            return {"intent_id": "pi_0001", "amount": 100, "captures": 0}
        def finish(self):
            return {"captures": 2 if fault in {"count", "duplicate"} else 1, "status": "captured"}
        def close(self):
            if fault == "close":
                raise RuntimeError("synthetic-private-error")

    class Runner:
        def exec(self, request):
            proof = request.approval_proof
            if proof is None and fault != "unsigned":
                return ExecResult(ok=False, error="worker_commit_authorization_unavailable")
            if proof is not None and proof["expires_at"] < time.time() and fault != "expired":
                return ExecResult(ok=False, error="approval_proof_expired")
            return ExecResult(ok=True, output={"intent_id": "pi_0001", "amount": 100, "status": "captured"})

    results = run_checks(Runner(), Fixture(), issuer, expired)
    assert not all(value == "PASS" for value in results.values())


def test_report_and_missing_prerequisites_never_echo_untrusted_text(monkeypatch, capsys):
    report({name: "synthetic-private-path" for name in CHECKS})
    assert "synthetic-private" not in capsys.readouterr().out
    for name in ("NEMOCLAW_TRANSPORT", "NEMOCLAW_EXEC_VERIFIED", "ORCHESTRA_CAPABILITY_KEY_FILE"):
        monkeypatch.delenv(name, raising=False)
    assert main() == 2
    assert capsys.readouterr().out.endswith("PAYMENTS=INCOMPLETE\n")


def test_three_sandbox_presets_are_disjoint_and_crossing_is_rejected():
    from orchestra.sandbox.nemoclaw.policy import build_presets, validate_presets
    from orchestra.specs import EgressRule, ToolSpec

    specs = [ToolSpec(name="payment", sandbox="required", sandbox_name="orchestra-payments",
                      egress=[EgressRule(host="pg.unit.test", rules=[{"method": "POST", "path": "/v1/**"}])]),
             ToolSpec(name="code", sandbox="required", sandbox_name="orchestra-code"),
             ToolSpec(name="web", sandbox="required", sandbox_name="orchestra-web",
                      egress=[EgressRule(host="docs.unit.test", rules=[{"method": "GET", "path": "/**"}])])]
    presets = build_presets(specs, security_mode="closed")
    assert not validate_presets(presets, tool_specs=specs)
    specs[2].egress = [EgressRule(host="pg.unit.test", rules=[{"method": "GET", "path": "/**"}])]
    assert validate_presets(build_presets(specs, security_mode="closed"), tool_specs=specs)
