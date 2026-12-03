"""Signed bindings, durable provider state and crash-safe payment-worker execution."""
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import time

import pytest
from langchain_core.tools import tool

from domains.common.holds import HoldStore
from domains.payment.providers import PersistentMockPaymentProvider, HttpPaymentProvider
from domains.payment.tools import make_tools
from orchestra.filters.chain import FilterChain
from orchestra.security.approval_proof import ApprovalAuthority, derive_approval_key
from orchestra.security.capability import CapabilityAuthority, derive_sandbox_key
from orchestra.sandbox.base import ExecRequest, ExecResult
from orchestra.sandbox.nemoclaw.worker import Worker
from orchestra.specs import SideEffect, ToolSpec

BOX = "orchestra-payments"
AGENT = "checkout_agent"
ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def payment(tmp_path):
    master = secrets.token_bytes(32)
    approval_key = derive_approval_key(master, BOX)
    holds = HoldStore(time.time)
    hold = holds.create("seat", "synthetic-seat", "synthetic booking", 100)
    provider = PersistentMockPaymentProvider(holds, tmp_path / "provider.sqlite", approval_key)
    intent = provider.create_intent([hold.hold_id], "seed-intent")
    grants = {AGENT: {"capture_payment"}}
    cap = CapabilityAuthority(derive_sandbox_key(master, BOX), grants)
    issuer = ApprovalAuthority(approval_key)
    tools = {"capture_payment": (make_tools(provider)["capture_payment"],
                                 ToolSpec(name="capture_payment", side_effect=SideEffect.COMMIT,
                                          sandbox="required", sandbox_name=BOX))}
    worker = Worker(BOX, tools, FilterChain([]), journal=tmp_path / "worker.sqlite", grants=grants,
                    authority=cap, approval_authority=issuer)
    return master, issuer, cap, provider, intent["intent_id"], worker, tmp_path


def request(payment, *, issuer=None, amount=100, args=None):
    _, authority, cap, _, intent, _, _ = payment
    args = args or {"intent_id": intent, "idempotency_key": "host-operation"}
    proof = (issuer or authority).issue(key=secrets.token_hex(32), tool="capture_payment", args=args, amount=amount)
    req = ExecRequest(sandbox=BOX, tool="capture_payment", args=args, agent=AGENT,
                      idempotency_key=proof.key, approval_proof=proof.model_dump())
    return sign(req, cap)


def sign(req, cap):
    req.capability_token = cap.issue(req.model_dump())
    return req


def send(worker, req):
    return ExecResult.model_validate_json(worker.handle(req.model_dump_json()))


def test_valid_proof_replay_is_identical_and_provider_captures_once(payment):
    _, _, cap, provider, _, worker, _ = payment
    req = request(payment)
    first = send(worker, req)
    assert first.ok and first.output["status"] == "captured"
    assert send(worker, req) == first
    # A caller cannot select a fresh journal key to bypass approval-key idempotency.
    req.idempotency_key = secrets.token_hex(32)
    assert send(worker, sign(req, cap)) == first
    assert provider.captures == 1


@pytest.mark.parametrize("attack,code", [
    ("missing", "worker_commit_authorization_unavailable"),
    ("forged", "approval_proof_invalid"),
    ("capability_key", "approval_proof_invalid"),
    ("args", "approval_proof_mismatch"),
    ("expired", "approval_proof_expired"),
    ("amount", "approval_proof_mismatch"),
])
def test_invalid_bindings_never_reach_provider(payment, attack, code):
    master, issuer, cap, provider, intent, worker, _ = payment
    if attack == "expired":
        req = request(payment, issuer=ApprovalAuthority(derive_approval_key(master, BOX), clock=lambda: time.time() - 400))
    elif attack == "capability_key":
        req = request(payment, issuer=ApprovalAuthority(derive_sandbox_key(master, BOX)))
    else:
        req = request(payment, amount=101 if attack == "amount" else 100)
        if attack == "missing":
            req.approval_proof = None
        elif attack == "forged":
            req.approval_proof["signature"] = "0" * 64
        elif attack == "args":
            req.args["intent_id"] = "pi_other"
        sign(req, cap)
    result = send(worker, req)
    assert not result.ok and result.error == code
    assert provider.captures == 0 and provider.intents[intent].status == "created"


def test_capability_covers_the_entire_approval_proof(payment):
    _, _, _, provider, _, worker, _ = payment
    req = request(payment)
    req.approval_proof["amount"] = 101
    assert send(worker, req).error == "worker_capability_invalid"
    assert provider.captures == 0


def test_other_sandbox_cannot_honor_payment_authorization(payment):
    master, issuer, _, provider, _, _, tmp_path = payment
    box = "orchestra-code"
    cap = CapabilityAuthority(derive_sandbox_key(master, box), {AGENT: {"capture_payment"}})
    tools = {"capture_payment": (make_tools(provider)["capture_payment"], ToolSpec(name="capture_payment",
             side_effect=SideEffect.COMMIT, sandbox="required", sandbox_name=box))}
    worker = Worker(box, tools, FilterChain([]), journal=tmp_path / "code-worker.sqlite",
                    grants={AGENT: {"capture_payment"}}, authority=cap, approval_authority=issuer)
    req = request(payment)
    req.sandbox = box
    assert send(worker, sign(req, cap)).error == "worker_commit_authorization_unavailable"
    assert provider.captures == 0


def test_crash_after_provider_commit_is_never_retried(payment):
    master, issuer, cap, provider, intent, _, tmp_path = payment
    req = request(payment)
    payload = {"request": req.model_dump(), "master": master.hex(), "directory": str(tmp_path)}
    source = '''
import json,os,sys,time
from pathlib import Path
from langchain_core.tools import tool
from domains.common.holds import HoldStore
from domains.payment.providers import PersistentMockPaymentProvider
from orchestra.filters.chain import FilterChain
from orchestra.security.approval_proof import ApprovalAuthority,derive_approval_key
from orchestra.security.capability import CapabilityAuthority,derive_sandbox_key
from orchestra.sandbox.nemoclaw.worker import Worker
from orchestra.specs import ToolSpec,SideEffect
data=json.load(sys.stdin); root=Path(data["directory"]); master=bytes.fromhex(data["master"])
approval_key=derive_approval_key(master,"orchestra-payments")
provider=PersistentMockPaymentProvider(HoldStore(time.time),root/"provider.sqlite",approval_key)
@tool
def capture_payment(intent_id:str,idempotency_key:str="")->dict:
    """Commit the synthetic provider transaction and simulate worker power loss before replying."""
    provider.capture(intent_id,idempotency_key)
    os._exit(23)
grants={"checkout_agent":{"capture_payment"}}
worker=Worker("orchestra-payments",{"capture_payment":(capture_payment,ToolSpec(name="capture_payment",side_effect=SideEffect.COMMIT,sandbox="required",sandbox_name="orchestra-payments"))},FilterChain([]),journal=root/"crash.sqlite",grants=grants,authority=CapabilityAuthority(derive_sandbox_key(master,"orchestra-payments"),grants),approval_authority=ApprovalAuthority(approval_key))
worker.handle(json.dumps(data["request"]))
'''
    crashed = subprocess.run([sys.executable, "-I", "-c", source], input=json.dumps(payload).encode(),
                             capture_output=True, timeout=15, shell=False)
    assert crashed.returncode == 23, crashed.stderr
    reopened = PersistentMockPaymentProvider(HoldStore(time.time), tmp_path / "provider.sqlite", derive_approval_key(master, BOX))
    tools = {"capture_payment": (make_tools(reopened)["capture_payment"], ToolSpec(name="capture_payment",
             side_effect=SideEffect.COMMIT, sandbox="required", sandbox_name=BOX))}
    restarted = Worker(BOX, tools, FilterChain([]), journal=tmp_path / "crash.sqlite", grants={AGENT: {"capture_payment"}},
                       authority=cap, approval_authority=issuer)
    assert send(restarted, req).error == "worker_execution_indeterminate"
    assert reopened.intents[intent].status == "captured" and reopened.captures == 1


@pytest.mark.parametrize("prefix", ["sk_live_", "rk_live_"])
def test_live_keys_are_rejected_before_network(tmp_path, prefix):
    key_file = tmp_path / "test-key"
    key_file.write_text(prefix + secrets.token_hex(16))
    with pytest.raises(ValueError, match="live_payment_keys_forbidden"):
        HttpPaymentProvider(HoldStore(time.time), host="provider.example.invalid", key_file=key_file)


def test_sqlite_provider_key_injection_does_not_require_secret_environment(payment, monkeypatch):
    master, _, _, _, intent, _, tmp_path = payment
    monkeypatch.delenv("ORCHESTRA_LEDGER_HMAC_KEY", raising=False)
    provider = PersistentMockPaymentProvider(HoldStore(time.time), tmp_path / "provider.sqlite", derive_approval_key(master, BOX))
    assert provider.intents[intent].amount == 100
