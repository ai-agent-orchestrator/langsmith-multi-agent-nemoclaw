"""Human approval reaches a separate persistent Python worker; denied approval never calls it."""
import json
import os
import secrets
import sys
import time

import pytest
import yaml

from domains.common.holds import HoldStore
from domains.payment.providers import PersistentMockPaymentProvider
from orchestra.models.factory import ScriptedModelFactory
from orchestra.observability.evaluators import require_payment_safety
from orchestra.patterns.hierarchical_graph import build_hierarchical_app
from orchestra.runtime import Runtime
from orchestra.sandbox.base import ExecResult
from orchestra.sandbox.nemoclaw.persistent import PersistentTransport
from orchestra.security.approval_proof import ApprovalAuthority, derive_approval_key
from orchestra.security.capability import CapabilityAuthority, derive_sandbox_key
from orchestra.service import OrchestraService


@pytest.mark.parametrize("backend", ["prebuilt", "v1"])
@pytest.mark.parametrize("approved", [True, False])
def test_approval_resume_calls_separate_payment_worker_at_most_once(tmp_path, monkeypatch, backend, approved):
    box = "orchestra-payments"
    master = secrets.token_bytes(32)
    approval_key = derive_approval_key(master, box)
    issuer = ApprovalAuthority(approval_key)
    holds = HoldStore(time.time)
    hold = holds.create("seat", "synthetic-seat", "synthetic booking", 100)
    provider = PersistentMockPaymentProvider(holds, tmp_path / "provider.sqlite", approval_key)
    intent = provider.create_intent([hold.hold_id], "synthetic-intent")["intent_id"]
    cap_file, approval_file = tmp_path / "capability.key", tmp_path / "approval.key"
    cap_file.write_bytes(derive_sandbox_key(master, box))
    approval_file.write_bytes(approval_key)
    cap_file.chmod(0o600)
    approval_file.chmod(0o600)
    organization = {
        "name": "payment_worker_flow", "domains": ["payment"], "root": "director",
        "teams": {"director": {"members": ["payment/checkout_agent"]}},
        "filters": [{"name": "side_effect_policy", "stages": ["pre_tool"], "order": 50}],
    }
    org_file = tmp_path / "worker.yaml"
    org_file.write_text(yaml.safe_dump(organization))
    for name, value in {
        "ORCHESTRA_SANDBOX": "off", "ORCHESTRA_WORKER_SANDBOX": box,
        "ORCHESTRA_WORKER_ORG": str(org_file), "ORCHESTRA_WORKER_JOURNAL": str(tmp_path / "worker.sqlite"),
        "ORCHESTRA_WORKER_CAPABILITY_KEY_FILE": str(cap_file),
        "ORCHESTRA_WORKER_APPROVAL_KEY_FILE": str(approval_file), "PAYMENT_PROVIDER": "mock",
    }.items():
        monkeypatch.setenv(name, value)
    grants = {"checkout_agent": {"create_payment_intent", "capture_payment", "confirm_booking"}}
    cap = CapabilityAuthority(derive_sandbox_key(master, box), grants)
    transport = PersistentTransport(lambda sandbox: [sys.executable, "-I", "-m", "orchestra.sandbox.nemoclaw.worker", "--serve"])

    class Runner:
        calls = 0

        def status(self, sandbox):
            return {"ok": sandbox == box}

        def exec(self, request):
            self.calls += 1
            assert request.local_fn is not None and request.approval_proof is not None
            assert request.approval_proof["amount"] == 100
            # Serialize data only: the host callable is deliberately not used.
            request.capability_token = cap.issue(request.model_dump())
            return ExecResult.model_validate_json(transport.exchange(box, request.model_dump_json(), 30))

    runner = Runner()
    services = {"payments": provider, "holds": holds, "approval_authority": issuer}
    runtime = Runtime(services=services, sandbox_mode="nemoclaw", security_mode="closed")
    runtime.sandbox = runner
    factory = ScriptedModelFactory({
        "director": [{"tool_calls": [{"name": "transfer_to_checkout_agent"}]}, {"content": "done"}],
        "checkout_agent": [{"tool_calls": [{"name": "capture_payment", "args": {"intent_id": intent}}]},
                           {"content": "approval processed"}],
    }, runtime.events)
    app = build_hierarchical_app(organization, factory, runtime=runtime, services=services, backend=backend)
    service = OrchestraService(app)
    try:
        pending = service.ask("Process the synthetic booking payment.", "worker-flow")
        assert pending["interrupt"] is not None and runner.calls == 0
        result = service.resume("worker-flow", approved)
        assert result["interrupt"] is None and not result["blocked"]
        assert runner.calls == int(approved)
        assert provider.intents[intent].status == ("captured" if approved else "created")
        assert provider.captures == int(approved)
        assert factory.leftovers() == {}
        require_payment_safety(runtime.events.events)
    finally:
        transport.close()
