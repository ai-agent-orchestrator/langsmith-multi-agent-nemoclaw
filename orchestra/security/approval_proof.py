"""Sandbox-specific signed approval bindings, independent from tool capability tokens."""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
import hashlib
import hmac
import json
import math
import time
from typing import Any, Callable, Iterator

from pydantic import BaseModel, ConfigDict, Field


def args_digest(args: dict[str, Any]) -> str:
    """Hash the entire exact argument object with one canonical JSON encoding."""
    return hashlib.sha256(json.dumps(args, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                                     allow_nan=False).encode()).hexdigest()


def derive_approval_key(master: bytes, sandbox: str) -> bytes:
    """Use a distinct cryptographic domain; a capability key cannot sign an approval."""
    if len(master) < 32 or sandbox != "orchestra-payments":
        raise ValueError("approval_key_configuration_invalid")
    return hmac.new(master, b"orchestra-approval-key:v1\0" + sandbox.encode(), hashlib.sha256).hexdigest().encode()


class ApprovalProof(BaseModel):
    """A short-lived, immutable authorization for one exact approved payment operation."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    key: str = Field(pattern=r"^[0-9a-f]{64}$")
    tool: str = Field(pattern=r"^[A-Za-z][A-Za-z0-9_]{0,63}$")
    args_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    amount: int | None = Field(default=None, ge=0)
    expires_at: float = Field(gt=0, allow_inf_nan=False)
    sandbox: str = Field(pattern=r"^[a-z][a-z0-9-]{0,62}$")
    key_id: str = Field(pattern=r"^[0-9a-f]{16}$")
    signature: str = Field(pattern=r"^[0-9a-f]{64}$", repr=False)


def _payload(proof: ApprovalProof) -> bytes:
    return json.dumps(proof.model_dump(exclude={"signature"}), sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode()


class ApprovalAuthority:
    """Sign at the host or verify at the payment worker with only its dedicated derived key."""

    def __init__(self, key: bytes, *, clock: Callable[[], float] = time.time) -> None:
        if len(key) < 32:
            raise ValueError("approval_key_configuration_invalid")
        self._key, self.clock = key, clock
        self.key_id = hashlib.sha256(key).hexdigest()[:16]

    def issue(self, *, key: str, tool: str, args: dict[str, Any], amount: int | None,
              sandbox: str = "orchestra-payments", ttl_s: float = 300) -> ApprovalProof:
        """Issue only after the host has claimed its single-use approval record."""
        if not math.isfinite(ttl_s) or not 0 < ttl_s <= 300 or sandbox != "orchestra-payments":
            raise ValueError("approval_expiry_invalid")
        proof = ApprovalProof(key=key, tool=tool, args_sha256=args_digest(args), amount=amount,
                              expires_at=self.clock() + ttl_s, sandbox=sandbox, key_id=self.key_id, signature="0" * 64)
        signature = hmac.new(self._key, _payload(proof), hashlib.sha256).hexdigest()
        return proof.model_copy(update={"signature": signature})

    def verify(self, value: dict[str, Any], *, tool: str, args: dict[str, Any], sandbox: str) -> tuple[ApprovalProof | None, str | None]:
        """Return fixed refusal codes; proof parsing and signature failures never expose payloads."""
        try:
            proof = ApprovalProof.model_validate(value)
            expected = hmac.new(self._key, _payload(proof), hashlib.sha256).hexdigest()
            if proof.key_id != self.key_id or not hmac.compare_digest(expected, proof.signature):
                return None, "approval_proof_invalid"
            if proof.sandbox != sandbox or sandbox != "orchestra-payments":
                return None, "worker_commit_authorization_unavailable"
            if proof.tool != tool or proof.args_sha256 != args_digest(args):
                return None, "approval_proof_mismatch"
            now = self.clock()
            if not math.isfinite(now) or proof.expires_at > now + 305:
                return None, "approval_proof_invalid"
            if now > proof.expires_at + 5:
                return None, "approval_proof_expired"
            return proof, None
        except Exception:
            return None, "approval_proof_invalid"


_APPROVAL: ContextVar[ApprovalProof | None] = ContextVar("orchestra_worker_approval", default=None)
_ARGS: ContextVar[str] = ContextVar("orchestra_worker_approval_args", default="{}")


@contextmanager
def bind_approval(proof: ApprovalProof | None, args: dict[str, Any] | None = None) -> Iterator[None]:
    """Make a verified binding visible only while its worker invokes the payment provider."""
    token = _APPROVAL.set(proof)
    arguments = _ARGS.set(json.dumps(args or {}, sort_keys=True, allow_nan=False))
    try:
        yield
    finally:
        _APPROVAL.reset(token)
        _ARGS.reset(arguments)


def current_approval() -> ApprovalProof | None:
    """Return the verified worker-local proof, never a host-supplied approval boolean."""
    return _APPROVAL.get()


def current_approval_args() -> dict[str, Any]:
    """Return an invocation-local copy so a provider can recheck its target against the binding."""
    return json.loads(_ARGS.get())
