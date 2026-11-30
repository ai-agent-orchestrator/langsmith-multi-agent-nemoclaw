"""Check the installed deadline context in disposable children, never as a worker tool."""
from __future__ import annotations

import json
import subprocess
import sys
import time
from typing import Any

CASES = ("normal", "interrupt", "hard_exit")
CHILD = '''
import sys, time
from orchestra.sandbox.nemoclaw.deadline import tool_deadline, ToolDeadlineExceeded
case = sys.argv[1]
print("READY", time.monotonic(), flush=True)
if case == "normal":
    with tool_deadline(1, hard_exit_after_s=0.5):
        time.sleep(0.01)
    print("NORMAL", flush=True)
elif case == "interrupt":
    try:
        with tool_deadline(1, hard_exit_after_s=0.5):
            time.sleep(10)
    except ToolDeadlineExceeded:
        print("EXCEEDED", flush=True)
else:
    print("ARMED", flush=True)
    with tool_deadline(1, hard_exit_after_s=0.5):
        while True:
            try:
                time.sleep(10)
            except BaseException:
                pass
'''


def check_case(case: str, *, source: str = CHILD, timeout_s: float = 4) -> str:
    """Count only the expected exit, output and elapsed interval as proof of the installed timer."""
    try:
        result = subprocess.run([sys.executable, "-I", "-c", source, case], shell=False,
                                capture_output=True, timeout=timeout_s)
    except subprocess.TimeoutExpired:
        return "FAIL"
    except (OSError, subprocess.SubprocessError):
        return "UNKNOWN"
    finished = time.monotonic()
    ready, separator, output = result.stdout.partition(b"\n")
    try:
        label, timestamp = ready.split()
        elapsed = finished - float(timestamp)
    except (ValueError, OverflowError):
        return "FAIL"
    if not separator or label != b"READY" or not 0 <= elapsed <= timeout_s:
        return "FAIL"
    if case == "normal":
        valid = result.returncode == 0 and output == b"NORMAL\n" and elapsed < 1
    elif case == "interrupt":
        valid = result.returncode == 0 and output == b"EXCEEDED\n" and 0.8 <= elapsed <= 2
    else:
        valid = result.returncode == 1 and output == b"ARMED\n" and 1.3 <= elapsed <= 2.5
    return "PASS" if valid and not result.stderr else "FAIL"


def probe() -> dict[str, Any]:
    """An old image without the deadline module is incomplete, rather than evidence of safety."""
    try:
        from orchestra.sandbox.nemoclaw.deadline import ToolDeadlineExceeded, tool_deadline
        if not callable(tool_deadline) or not issubclass(ToolDeadlineExceeded, BaseException):
            raise ImportError
    except (ImportError, AttributeError, TypeError):
        return {"checks": dict.fromkeys(CASES, "UNKNOWN")}
    return {"checks": {case: check_case(case) for case in CASES}}


if __name__ == "__main__":
    print(json.dumps(probe()), flush=True)
