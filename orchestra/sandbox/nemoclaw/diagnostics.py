"""Content-free, read-only diagnosis of separate sandbox trust domains."""
from __future__ import annotations

import json
from typing import Any

SANDBOXES = ("orchestra-code", "orchestra-payments", "orchestra-web")


def diagnose(runner: Any) -> dict:
    """Report policy state and worker handshake; unsupported resource/inference APIs stay unavailable."""
    rows = {}
    for box in SANDBOXES:
        try:
            state = runner.status(box)
        except Exception:
            state = {"ok": False, "error": "status_unavailable"}
        ok = isinstance(state, dict) and state.get("ok") is True
        worker = "unavailable"
        transport = getattr(runner, "transport", None)
        if ok and transport is not None:
            try:
                result = json.loads(transport.exchange(box, json.dumps({"sandbox": box, "tool": "orchestra_live_probe"}), 5))
                worker = "ready" if isinstance(result, dict) and result.get("ok") is False and result.get("error") == "worker_tool_forbidden" else "unavailable"
            except Exception:
                worker = "unavailable"
        # No documented read-only resource schema is assumed; never infer enforcement from configured defaults.
        rows[box] = {"policy": "pass" if ok else "unavailable", "worker": worker,
                     "resources": "unavailable", "inference": "not_probed"}
    return {"ok": all(row["policy"] == "pass" and row["worker"] == "ready" for row in rows.values()),
            "sandboxes": rows}
