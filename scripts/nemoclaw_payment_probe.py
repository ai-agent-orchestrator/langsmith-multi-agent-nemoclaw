"""Fixed mock-provider fixture channel; never registered as an agent or worker tool."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import sys
import time

from domains.common.holds import HoldStore
from domains.payment.providers import PersistentMockPaymentProvider


def serve(token: str) -> int:
    """Create only a synthetic mock intent and hold the channel for a final provider-count check."""
    try:
        if re.fullmatch(r"[0-9a-f]{32}", token) is None:
            raise ValueError
        if os.environ.get("ORCHESTRA_WORKER_SANDBOX") != "orchestra-payments" or os.environ.get("PAYMENT_PROVIDER", "mock") != "mock":
            raise ValueError
        key = Path(os.environ["ORCHESTRA_WORKER_APPROVAL_KEY_FILE"]).read_bytes()
        path = Path(os.environ["ORCHESTRA_WORKER_JOURNAL"]).with_name("provider.sqlite")
        holds = HoldStore(time.time)
        provider = PersistentMockPaymentProvider(holds, path, key)
        hold = holds.create("seat", "synthetic-payment-check", "synthetic verification only", 100)
        intent = provider.create_intent([hold.hold_id], "probe-" + token)
        print(json.dumps({"phase": "ready", "token": token, "intent_id": intent["intent_id"],
                          "amount": 100, "captures": provider.captures}), flush=True)
        if sys.stdin.buffer.readline(32) != b"finish\n":
            raise ValueError
        value = provider.intents.get(intent["intent_id"])
        print(json.dumps({"phase": "final", "token": token, "status": value.status if value else "missing",
                          "captures": provider.captures}), flush=True)
        return 0
    except Exception:
        print('{"phase":"unavailable"}', flush=True)
        return 2


if __name__ == "__main__":
    raise SystemExit(serve(sys.argv[2]))
