"""Fixed-status acceptance orchestration; raw subprocess or sandbox data never becomes a report."""
from __future__ import annotations

from datetime import datetime, timezone
import os
from pathlib import Path
import re
from typing import Any, Callable, Literal, cast
from uuid import uuid4

Status = Literal["PASS", "FAIL", "INCOMPLETE", "SKIP"]
STEPS = ("lock", "doctor", "drift", "isolation_code", "isolation_payments", "isolation_web",
         "workspace", "deadline", "transfer", "exec_tools", "payments", "web", "load", "cleanup")
REQUIRED = frozenset({"lock", "doctor", "drift", "isolation_code", "workspace", "deadline", "transfer", "exec_tools", "cleanup"})


def status(value: Any) -> Status:
    """Unknown objects, including containers, become INCOMPLETE without being formatted."""
    return cast(Status, value) if isinstance(value, str) and value in {"PASS", "FAIL", "INCOMPLETE", "SKIP"} else "INCOMPLETE"


def run_steps(check: Callable[[str], Any]) -> dict[str, Status]:
    """Continue independent checks after failure; a failed lock prohibits subsequent live calls."""
    results: dict[str, Status] = {}
    for name in STEPS:
        if name != "lock" and results["lock"] != "PASS":
            results[name] = "INCOMPLETE"
            continue
        try:
            results[name] = status(check(name))
        except Exception:
            results[name] = "INCOMPLETE"
    return results


def verdict(results: dict[str, Any], *, report_ok: bool = True) -> Status:
    """Any failed phase fails; unknown or skipped mandatory evidence cannot pass."""
    values = {name: status(results.get(name)) for name in STEPS}
    if "FAIL" in values.values():
        return "FAIL"
    if not report_ok or "INCOMPLETE" in values.values() or any(values[name] == "SKIP" for name in REQUIRED):
        return "INCOMPLETE"
    return "PASS"


def render(results: dict[str, Any], *, report_ok: bool = True) -> str:
    """Produce only fixed phase labels, statuses and aggregate counts."""
    values = {name: status(results.get(name)) for name in STEPS}
    final = verdict(values, report_ok=report_ok)
    lines = [f"STEP {name} {value}" for name, value in values.items()]
    lines.append("ACCEPTANCE=" + final)
    counts = " ".join(f"{value.lower()}={list(values.values()).count(value)}" for value in ("PASS", "FAIL", "INCOMPLETE", "SKIP"))
    lines.append(f"SUMMARY {counts} report={'saved' if report_ok else 'unavailable'} scope=real-install")
    return "\n".join(lines) + "\n"


def marker_status(output: str, returncode: int, marker: str) -> Status:
    """Require one complete marker and its matching exit code; repeated success is ambiguous."""
    if len(output) > 1_048_576 or re.fullmatch(r"[A-Z_]{1,32}", marker) is None:
        return "INCOMPLETE"
    found = re.findall(r"^" + marker + r"=(PASS|FAIL|INCOMPLETE)$", output, flags=re.MULTILINE)
    if "FAIL" in found:
        return "FAIL"
    if len(found) != 1 or returncode != {"PASS": 0, "FAIL": 1, "INCOMPLETE": 2}[found[0]]:
        return "INCOMPLETE"
    return status(found[0])


def save_report(directory: Path, text: str) -> None:
    """Create a private, unique report file without following a substituted output-directory link."""
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    if any(part.is_symlink() for part in (directory, *directory.parents)):
        raise ValueError("report_directory_invalid")
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    name = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ-") + uuid4().hex[:8] + ".txt"
    try:
        target = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=fd)
        with os.fdopen(target, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.fsync(fd)
    finally:
        os.close(fd)


def finish(results: dict[str, Any], directory: Path, *, writer: Callable[[Path, str], None] = save_report) -> int:
    """Save exactly the sanitized report; persistence failure cannot print ACCEPTANCE=PASS."""
    saved = True
    try:
        writer(directory, render(results))
    except Exception:
        saved = False
    print(render(results, report_ok=saved), end="")
    return {"PASS": 0, "FAIL": 1, "INCOMPLETE": 2}[verdict(results, report_ok=saved)]
