"""Explicit mock-only payment verification against an existing, separately provisioned worker."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import secrets
import selectors
import shlex
import signal
import subprocess
import time
from typing import Any

from ...org import REPO_ROOT, load_org
from ...registry import build_packs, resolve
from ...security.approval_proof import ApprovalAuthority, derive_approval_key
from ..base import ExecRequest, ExecResult
from .bootstrap import make_runner
from .ssh_launcher import OpenShellSshLauncher

BOX = "orchestra-payments"
CHECKS = ("fixtures", "capture", "replay", "unsigned", "expired", "count")
BOOTSTRAP = "import sys;exec(compile(sys.stdin.buffer.read(int(sys.argv[1])), '<mock-payment-probe>', 'exec'))"


class PaymentFixture:
    """Bound every fixture frame and deadline; never print sandbox-controlled text."""

    def __init__(self, launcher: Any, *, source: bytes | None = None) -> None:
        self.launcher = launcher
        self.token = secrets.token_hex(16)
        self.source = source if source is not None else (REPO_ROOT / "scripts/nemoclaw_payment_probe.py").read_bytes()
        self.process: subprocess.Popen[bytes] | None = None
        self.buffer = b""

    def _frame(self) -> dict:
        assert self.process is not None and self.process.stdout is not None
        deadline = time.monotonic() + 30
        with selectors.DefaultSelector() as selector:
            selector.register(self.process.stdout, selectors.EVENT_READ)
            while b"\n" not in self.buffer:
                remaining = deadline - time.monotonic()
                if remaining <= 0 or not selector.select(remaining):
                    raise ValueError("probe_timeout")
                chunk = os.read(self.process.stdout.fileno(), 4096)
                if not chunk or len(self.buffer) + len(chunk) > 4096:
                    raise ValueError("probe_protocol")
                self.buffer += chunk
        line, self.buffer = self.buffer.split(b"\n", 1)
        if self.buffer:
            raise ValueError("probe_protocol")
        result = json.loads(line)
        if not isinstance(result, dict):
            raise ValueError("probe_protocol")
        return result

    def start(self) -> dict:
        """Start fixed source in the payment sandbox, with a host-selected synthetic nonce."""
        if len(self.source) > 32_000:
            raise ValueError("probe_protocol")
        command = shlex.join(("/opt/orchestra/venv/bin/python", "-I", "-c", BOOTSTRAP, str(len(self.source)), self.token))
        self.process = subprocess.Popen(self.launcher.argv(BOX, command), shell=False, stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, start_new_session=True)
        assert self.process.stdin is not None
        self.process.stdin.write(self.source)
        self.process.stdin.flush()
        result = self._frame()
        if (set(result) != {"phase", "token", "intent_id", "amount", "captures"}
                or result["phase"] != "ready" or result["token"] != self.token
                or not isinstance(result["intent_id"], str) or re.fullmatch(r"pi_[0-9]{4,16}", result["intent_id"]) is None
                or type(result["amount"]) is not int or result["amount"] != 100
                or type(result["captures"]) is not int or result["captures"] < 0):
            raise ValueError("probe_protocol")
        return result

    def finish(self) -> dict:
        """Require the fixed final frame and clean process exit."""
        assert self.process is not None and self.process.stdin is not None and self.process.stdout is not None
        self.process.stdin.write(b"finish\n")
        self.process.stdin.close()
        result = self._frame()
        self.process.wait(timeout=5)
        with selectors.DefaultSelector() as selector:
            selector.register(self.process.stdout, selectors.EVENT_READ)
            if not selector.select(1):
                raise ValueError("probe_protocol")
            remaining = os.read(self.process.stdout.fileno(), 4096)
        if self.process.returncode or remaining or set(result) != {"phase", "token", "status", "captures"}:
            raise ValueError("probe_protocol")
        if result["phase"] != "final" or result["token"] != self.token or type(result["captures"]) is not int:
            raise ValueError("probe_protocol")
        return result

    def close(self) -> None:
        """Terminate only this diagnostic process group on any incomplete handshake."""
        if self.process is None:
            return
        try:
            os.killpg(self.process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        self.process.wait(timeout=5)
        for stream in (self.process.stdin, self.process.stdout):
            if stream is not None and not stream.closed:
                stream.close()


def run_checks(runner: Any, fixture: Any, issuer: ApprovalAuthority, expired_issuer: ApprovalAuthority) -> dict[str, str]:
    """Prove one synthetic capture, identical replay, refusals and one provider-side increment."""
    results = dict.fromkeys(CHECKS, "UNKNOWN")
    try:
        initial = fixture.start()
        if (initial.get("amount") != 100 or type(initial.get("captures")) is not int
                or not isinstance(initial.get("intent_id"), str)):
            return results
        results["fixtures"] = "PASS"
        args = {"intent_id": initial["intent_id"], "idempotency_key": "probe-" + fixture.token}
        proof = issuer.issue(key=secrets.token_hex(32), tool="capture_payment", args=args, amount=100)
        request = ExecRequest(sandbox=BOX, tool="capture_payment", args=args, agent="checkout_agent",
                              idempotency_key=proof.key, approval_proof=proof.model_dump())
        first = runner.exec(request)
        valid = (isinstance(first, ExecResult) and first.ok and isinstance(first.output, dict)
                 and first.output.get("intent_id") == args["intent_id"] and first.output.get("status") == "captured"
                 and first.output.get("amount") == 100)
        results["capture"] = "PASS" if valid else "FAIL"
        replay = runner.exec(request)
        results["replay"] = "PASS" if valid and replay.ok and replay.output == first.output else "FAIL"
        unsigned = runner.exec(request.model_copy(update={"approval_proof": None, "capability_token": None}))
        results["unsigned"] = "PASS" if not unsigned.ok and unsigned.error == "worker_commit_authorization_unavailable" else "FAIL"
        expired = expired_issuer.issue(key=secrets.token_hex(32), tool="capture_payment", args=args, amount=100)
        refusal = runner.exec(request.model_copy(update={"idempotency_key": expired.key, "approval_proof": expired.model_dump(),
                                                         "capability_token": None}))
        results["expired"] = "PASS" if not refusal.ok and refusal.error == "approval_proof_expired" else "FAIL"
        final = fixture.finish()
        results["count"] = "PASS" if final.get("captures") == initial["captures"] + 1 and final.get("status") == "captured" else "FAIL"
    except Exception:
        pass
    finally:
        try:
            fixture.close()
        except Exception:
            results["count"] = "UNKNOWN"
    return results


def report(results: dict[str, str]) -> int:
    """Render only the known diagnostic names and fixed statuses."""
    results = {name: results.get(name, "UNKNOWN") if results.get(name) in {"PASS", "FAIL", "UNKNOWN"} else "UNKNOWN"
               for name in CHECKS}
    for name in CHECKS:
        print(f"CHECK {name} {results.get(name, 'UNKNOWN')}")
    status = "FAIL" if "FAIL" in results.values() else "PASS" if all(results.get(name) == "PASS" for name in CHECKS) else "INCOMPLETE"
    print("PAYMENTS=" + status)
    return {"PASS": 0, "FAIL": 1, "INCOMPLETE": 2}[status]


def main() -> int:
    """Require explicit SSH verification and mock mode; never create or alter infrastructure."""
    results = dict.fromkeys(CHECKS, "UNKNOWN")
    runner = None
    try:
        if (os.environ.get("NEMOCLAW_TRANSPORT") != "ssh_stream" or os.environ.get("NEMOCLAW_EXEC_VERIFIED") != "1"
                or os.environ.get("PAYMENT_PROVIDER", "mock") != "mock"):
            return report(results)
        with Path(os.environ["ORCHESTRA_CAPABILITY_KEY_FILE"]).open("rb") as key_file:
            master = key_file.read(4097)
        if not 32 <= len(master) <= 4096:
            return report(results)
        org = load_org("orgs/concert_payment.yaml")
        resolved = resolve(org, build_packs(org.domains, {}))
        specs = [spec for _, spec in resolved.tools.values() if spec.sandbox_name == BOX]
        grants = {agent.name: set(agent.tools) for agent in resolved.org.agents.values()}
        runner = make_runner(specs, grants, security_mode="closed")
        if not runner.status(BOX).get("ok") or runner.transport is None:
            return report(results)
        key = derive_approval_key(master, BOX)
        fixture = PaymentFixture(OpenShellSshLauncher(runner.cli))
        results = run_checks(runner, fixture, ApprovalAuthority(key), ApprovalAuthority(key, clock=lambda: time.time() - 400))
    except Exception:
        pass
    finally:
        if runner is not None and runner.transport is not None:
            close = getattr(runner.transport, "close", None)
            if callable(close):
                try:
                    close()
                except Exception:
                    results["count"] = "UNKNOWN"
    return report(results)
