"""Check only the sandbox's installed deadline module, not the entire worker request path.

Sends a probe via SSH stdin to an existing sandbox. Does not change tools, images or policy.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
BOX = "orchestra-code"
PYTHON = "/opt/orchestra/venv/bin/python"
CASES = ("normal", "interrupt", "hard_exit")


def judge(output: bytes, returncode: int) -> str:
    """Accept one bounded exact result object; never echo sandbox output."""
    try:
        if len(output) > 4096:
            return "INCOMPLETE"
        data = json.loads(output)
        checks = data["checks"]
        if (set(data) != {"checks"} or not isinstance(checks, dict) or set(checks) != set(CASES)
                or not all(isinstance(value, str) and value in {"PASS", "FAIL", "UNKNOWN"}
                           for value in checks.values())):
            return "INCOMPLETE"
        if "FAIL" in checks.values():
            return "FAIL"
        return "PASS" if returncode == 0 and set(checks.values()) == {"PASS"} else "INCOMPLETE"
    except (ValueError, TypeError, KeyError):
        return "INCOMPLETE"


def run(launcher: Any, *, source: bytes | None = None) -> int:
    """Run fixed probe source over the same allowlisted SSH launcher used by the worker."""
    verdict = "INCOMPLETE"
    try:
        source = source if source is not None else (ROOT / "orchestra/sandbox/nemoclaw/deadline_probe.py").read_bytes()
        command = launcher.argv(BOX, shlex.join((PYTHON, "-I", "-")))
        done = subprocess.run(command, shell=False, input=source, capture_output=True, timeout=20)
        verdict = judge(done.stdout, done.returncode)
    except (ValueError, RuntimeError, OSError, subprocess.SubprocessError):
        pass
    print(f"DEADLINE={verdict}")
    return {"PASS": 0, "FAIL": 1, "INCOMPLETE": 2}[verdict]


def main() -> int:
    """Only prepare a launcher here; real installation checks require explicit user execution."""
    sys.path.insert(0, str(ROOT))
    from orchestra.sandbox.nemoclaw.cli import NemoClawCli
    from orchestra.sandbox.nemoclaw.ssh_launcher import OpenShellSshLauncher

    cli = NemoClawCli(openshell=os.environ.get("OPENSHELL_BIN", "openshell"), dialect="modern")
    return run(OpenShellSshLauncher(cli, ssh=os.environ.get("SSH_BIN", "ssh")))


if __name__ == "__main__":
    raise SystemExit(main())
