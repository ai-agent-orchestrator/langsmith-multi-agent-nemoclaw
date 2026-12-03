"""Refuse configured NemoClaw deployments before serving any request when live policy is unavailable."""
from __future__ import annotations

import os
from typing import Any


def check_startup(app: Any) -> None:
    """Enforce live status/drift validation only for explicitly configured deployment mode."""
    if not os.environ.get("ORCHESTRA_SANDBOX", "off").startswith("nemoclaw"):
        return
    runner = app.runtime.sandbox
    boxes = sorted({spec.sandbox_name for _, spec in app.resolved.tools.values()
                    if spec.sandbox != "never" and spec.sandbox_name})
    if boxes and (runner is None or not callable(getattr(runner, "status", None))):
        raise RuntimeError("sandbox_startup_unavailable")
    for box in boxes:
        try:
            result = runner.status(box)
        except Exception:
            raise RuntimeError("sandbox_startup_unavailable") from None
        if not isinstance(result, dict) or result.get("ok") is not True or result.get("problems"):
            raise RuntimeError("sandbox_startup_policy_invalid")
        if app.runtime.security_mode == "closed":
            expected = getattr(runner, "expected", {})
            if isinstance(expected, dict) and any("langsmith" in str(name).lower() for name in expected.get(box, {})):
                raise RuntimeError("sandbox_startup_closed_telemetry")
