"""Payment provider boundary: durable mock state and an explicitly test-only HTTP adapter."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
from pathlib import Path
from typing import Protocol
import urllib.request

from domains.common.holds import HoldStore
from orchestra.ledger import SQLiteLedgerStore
from orchestra.security.approval_proof import current_approval, current_approval_args

from .ledger import Intent, MockPaymentProvider


class PaymentProvider(Protocol):
    """Tool-facing operations; providers must atomically deduplicate their own idempotency keys."""

    def create_intent(self, hold_ids: list[str], key: str = "") -> dict: ...
    def capture(self, intent_id: str, key: str = "") -> dict: ...
    def confirm(self, intent_id: str, key: str = "") -> dict: ...
    def refund(self, intent_id: str, amount: int, reason: str, key: str = "") -> dict: ...
    def receipt(self, intent_id: str) -> dict: ...


def approved_key(tool: str, intent_id: str, amount: int, key: str, *, reason: str | None = None) -> str:
    """Recheck the provider target and server-computed amount against the verified worker context."""
    proof, arguments = current_approval(), current_approval_args()
    if (proof is None or proof.tool != tool or proof.amount != amount or type(amount) is not int
            or amount < 0 or arguments.get("intent_id") != intent_id):
        raise ValueError("approval_proof_mismatch")
    if tool == "refund_payment" and (arguments.get("amount") != amount or arguments.get("reason") != reason):
        raise ValueError("approval_proof_mismatch")
    return proof.key


class PersistentMockPaymentProvider(MockPaymentProvider):
    """Persist provider state beside the worker journal; require verified bindings for money movement."""

    def __init__(self, holds: HoldStore, path: Path, key: bytes) -> None:
        provider_key = hmac.new(key, b"orchestra-payment-ledger:v1", hashlib.sha256).digest()
        super().__init__(holds, store=SQLiteLedgerStore(path, key=provider_key))

    def capture(self, intent_id: str, key: str = "") -> dict:
        with self.store.transaction():
            intent = self.intents.get(intent_id)
            if intent is None:
                raise ValueError("payment_intent_unavailable")
            binding = approved_key("capture_payment", intent_id, intent.amount, key)
            return super().capture(intent_id, binding)

    def refund(self, intent_id: str, amount: int, reason: str, key: str = "") -> dict:
        with self.store.transaction():
            binding = approved_key("refund_payment", intent_id, amount, key, reason=reason)
            return super().refund(intent_id, amount, reason, binding)


class HttpPaymentProvider(MockPaymentProvider):
    """Test-mode PG protocol only; configuration can never opt this adapter into live charging."""

    def __init__(self, holds: HoldStore, *, host: str, key_file: Path, mode: str = "test") -> None:
        if mode != "test" or not host or any(character in host for character in "/:@?#\\"):
            raise ValueError("payment_test_configuration_invalid")
        try:
            canonical = host.encode("idna").decode("ascii").lower()
            key = key_file.read_bytes()
        except (OSError, UnicodeError):
            raise ValueError("payment_key_unavailable") from None
        forbidden = {b"sk_live_", b"rk_live_"} | {
            value.encode() for value in os.environ.get("PAYMENT_LIVE_KEY_PREFIXES", "").split(",") if value}
        if (len(key) > 4096 or any(key.startswith(prefix) for prefix in forbidden)
                or not key.startswith((b"sk_test_", b"rk_test_"))):
            raise ValueError("live_payment_keys_forbidden")
        try:
            self._credential = key.decode("ascii").strip()
        except UnicodeError:
            raise ValueError("payment_key_unavailable") from None
        if any(ord(c) < 33 or ord(c) > 126 for c in self._credential):
            raise ValueError("payment_key_unavailable")
        super().__init__(holds)
        self._host = canonical

    def _call(self, method: str, path: str, payload: dict | None, key: str = "") -> dict:
        headers = {"Authorization": "Bearer " + self._credential, "Content-Type": "application/json"}
        if key:
            headers["Idempotency-Key"] = key
        request = urllib.request.Request("https://" + self._host + path, method=method, headers=headers,
                                         data=None if payload is None else json.dumps(payload, allow_nan=False).encode())
        try:
            # Never allow redirects to forward a provider credential to a different endpoint.
            class NoRedirect(urllib.request.HTTPRedirectHandler):
                def redirect_request(self, req, fp, code, msg, hdrs, newurl):
                    return None

            opener = urllib.request.build_opener(NoRedirect())
            with opener.open(request, timeout=10) as response:
                raw = response.read(1_000_001)
                if not 200 <= response.status < 300 or len(raw) > 1_000_000:
                    raise ValueError
            result = json.loads(raw)
            if not isinstance(result, dict) or result.get("error"):
                raise ValueError
            return result
        except Exception:
            raise ValueError("payment_provider_failed") from None

    @staticmethod
    def _identifier(value: str) -> str:
        import re

        if not isinstance(value, str) or re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value) is None:
            raise ValueError("payment_identifier_invalid")
        return value

    def create_intent(self, hold_ids: list[str], key: str = "") -> dict:
        result = self._call("POST", "/v1/payment_intents", {"hold_ids": hold_ids}, key)
        amount = result.get("amount")
        intent_id = self._identifier(result.get("intent_id"))
        if type(amount) is not int or amount < 0 or result.get("currency") != "KRW" or result.get("status") != "created":
            raise ValueError("payment_provider_failed")
        self._intents[intent_id] = Intent(intent_id, amount, "KRW", list(hold_ids))
        self._save()
        return result

    def capture(self, intent_id: str, key: str = "") -> dict:
        receipt = self.receipt(intent_id)
        binding = approved_key("capture_payment", intent_id, receipt["amount"], key)
        result = self._call("POST", f"/v1/payment_intents/{self._identifier(intent_id)}/capture", {}, binding)
        if result.get("intent_id") != intent_id or result.get("amount") != receipt["amount"] or result.get("status") != "captured":
            raise ValueError("payment_provider_failed")
        return result

    def confirm(self, intent_id: str, key: str = "") -> dict:
        return self._call("POST", f"/v1/payment_intents/{self._identifier(intent_id)}/confirm", {}, key)

    def refund(self, intent_id: str, amount: int, reason: str, key: str = "") -> dict:
        binding = approved_key("refund_payment", intent_id, amount, key, reason=reason)
        return self._call("POST", "/v1/refunds", {"intent_id": self._identifier(intent_id), "amount": amount, "reason": reason}, binding)

    def receipt(self, intent_id: str) -> dict:
        result = self._call("GET", f"/v1/payment_intents/{self._identifier(intent_id)}", None)
        if result.get("intent_id") != intent_id or type(result.get("amount")) is not int or result["amount"] < 0:
            raise ValueError("payment_provider_failed")
        return result


def worker_provider(holds: HoldStore) -> MockPaymentProvider:
    """Choose only explicit test or durable mock mode inside the dedicated payment worker."""
    mode = os.environ.get("PAYMENT_PROVIDER", "mock")
    if mode == "test":
        return HttpPaymentProvider(holds, host=os.environ.get("PAYMENT_PROVIDER_HOST", ""),
                                   key_file=Path(os.environ.get("PAYMENT_PROVIDER_KEY_FILE", "")))
    if mode != "mock":
        raise ValueError("live_payment_mode_forbidden")
    try:
        key = Path(os.environ["ORCHESTRA_WORKER_APPROVAL_KEY_FILE"]).read_bytes()
        path = Path(os.environ["ORCHESTRA_WORKER_JOURNAL"]).with_name("provider.sqlite")
    except (OSError, KeyError):
        raise ValueError("payment_worker_configuration_unavailable") from None
    return PersistentMockPaymentProvider(holds, path, key)
