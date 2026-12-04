"""Synthetic, token-owned transfer/EXEC exercises; never modify an operator workspace file."""
from __future__ import annotations

import json
import os
from pathlib import Path
import secrets
import time
from typing import Any, Callable
from uuid import uuid4

from ..base import ExecRequest
from .acceptance import Status
from .workspace_transfer import archive, unpack


class OwnedWorkspace:
    """Retain an ownership receipt before push, including after uncertain transport failures."""

    def __init__(self, transfer: Callable[..., Any], receipts: Path):
        self.transfer, self.receipts = transfer, receipts
        self.name, self.token = "acceptance-" + uuid4().hex, secrets.token_hex(16)
        self.receipt = receipts / (self.name + ".json")
        self.claimed = False

    def exchange(self, operation: str, payload: bytes = b"") -> bytes:
        """Check fixed receiver acknowledgements before trusting creation, transfer or deletion."""
        response = self.transfer(operation, self.name, self.token, payload)
        if (not isinstance(response, tuple) or len(response) != 2 or not isinstance(response[0], dict)
                or not isinstance(response[1], bytes) or response[0].get("ok") is not True
                or type(response[0].get("size")) is not int or response[0]["size"] != len(response[1])
                or operation != "pull" and response[1]):
            raise ValueError("transfer_acknowledgement_invalid")
        return response[1]

    def open(self) -> None:
        """Reserve a private receipt before sending any fixed synthetic fixture bytes."""
        self.receipts.mkdir(parents=True, exist_ok=True, mode=0o700)
        if self.receipts.is_symlink() or sum(1 for _ in self.receipts.glob("*.json")) >= 128:
            raise ValueError("acceptance_receipt_unavailable")
        fd = os.open(self.receipt, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "w") as handle:
            json.dump({"token": self.token}, handle)
            handle.flush()
            os.fsync(handle.fileno())
        self.claimed = True
        self.exchange("push", archive({"fixture.txt": b"before\n"}))

    def close(self) -> bool:
        """Delete only the successfully authenticated fixture; leave the receipt on uncertainty."""
        if not self.claimed:
            return False
        try:
            self.exchange("delete")
            self.receipt.unlink()
            self.claimed = False
            return True
        except Exception:
            return False


def tool_result(runner: Any, name: str, args: dict, *, key: str | None = None) -> dict | None:
    """Only the declared implementer identity and fixed code sandbox are used."""
    result = runner.exec(ExecRequest(sandbox="orchestra-code", agent="feature_implementer", tool=name, args=args,
                                     idempotency_key=key or uuid4().hex, timeout_s=10))
    return result.output if result.ok and isinstance(result.output, dict) else None


def transfer_check(runner: Any, transfer: Callable[..., Any], receipts: Path) -> Status:
    """Push, read/write through the signed worker, pull changed bytes, then delete by ownership."""
    fixture = OwnedWorkspace(transfer, receipts)
    result: Status = "INCOMPLETE"
    try:
        fixture.open()
        path = fixture.name + "/fixture.txt"
        initial = tool_result(runner, "fs_read", {"path": path})
        changed = tool_result(runner, "fs_write", {"path": path, "content": "after\n"})
        body = fixture.exchange("pull")
        result = "PASS" if (initial and initial.get("content") == "before\n" and changed
                            and "error" not in changed and unpack(body) == {"fixture.txt": b"after\n"}) else "FAIL"
    except Exception:
        result = "INCOMPLETE"
    finally:
        if not fixture.close():
            result = "INCOMPLETE" if result != "FAIL" else "FAIL"
    return result


def exec_check(runner: Any, transfer: Callable[..., Any], receipts: Path, *, wait: Callable[[float], None] = time.sleep) -> Status:
    """Check writes, stable edit replay, command denial and the timed-out grandchild's absence."""
    fixture = OwnedWorkspace(transfer, receipts)
    result: Status = "INCOMPLETE"
    try:
        fixture.open()
        path = fixture.name + "/edit.txt"
        write = tool_result(runner, "fs_write", {"path": path, "content": "value = 1\n"})
        args = {"path": path, "old": "value = 1", "new": "value = 2"}
        key = uuid4().hex
        edit = tool_result(runner, "fs_edit", args, key=key)
        replay = tool_result(runner, "fs_edit", args, key=key)
        read = tool_result(runner, "fs_read", {"path": path})
        allowed = tool_result(runner, "shell_run", {"argv": ["python", "-c", "print('accepted')"], "cwd": fixture.name})
        denied = tool_result(runner, "shell_run", {"argv": ["sh"], "cwd": fixture.name})
        child = "from pathlib import Path;import time;Path('started.txt').write_text('ready');time.sleep(3);Path('late.txt').write_text('escaped')"
        parent = "import subprocess,sys,time;subprocess.Popen([sys.executable,'-c'," + repr(child) + "]);time.sleep(30)"
        timed = tool_result(runner, "shell_run", {"argv": ["python", "-c", parent], "cwd": fixture.name, "timeout_s": 1})
        started = tool_result(runner, "fs_read", {"path": fixture.name + "/started.txt"})
        wait(3.2)
        inspect = "from pathlib import Path;import sys;sys.exit(1 if Path('late.txt').exists() else 0)"
        absent = tool_result(runner, "shell_run", {"argv": ["python", "-c", inspect], "cwd": fixture.name})
        valid = (write and "error" not in write and edit and "error" not in edit and replay == edit
                 and read and read.get("content") == "value = 2\n" and allowed and allowed.get("exit_code") == 0
                 and allowed.get("stdout") == "accepted\n" and denied == {"error": "command_not_allowed"}
                 and timed and timed.get("timed_out") is True and absent and absent.get("exit_code") == 0)
        result = "PASS" if valid and started and started.get("content") == "ready" else "FAIL" if not valid else "INCOMPLETE"
    except Exception:
        result = "INCOMPLETE"
    finally:
        if not fixture.close():
            result = "INCOMPLETE" if result != "FAIL" else "FAIL"
    return result


def web_check(runner: Any, hosts: list[str]) -> Status:
    """Require an allowed text fetch and a pre-connection URL refusal for an undeclared host."""
    if not hosts:
        return "SKIP"
    try:
        good = runner.exec(ExecRequest(sandbox="orchestra-web", agent="web_reader", tool="web_fetch",
            args={"url": "https://" + sorted(hosts)[0] + "/"}, egress=[host + ":443" for host in sorted(hosts)], timeout_s=20))
        bad_host = "denied-" + uuid4().hex + ".invalid"
        bad = runner.exec(ExecRequest(sandbox="orchestra-web", agent="web_reader", tool="web_fetch",
            args={"url": "https://" + bad_host + "/"}, egress=[host + ":443" for host in sorted(hosts)], timeout_s=20))
        if bad.ok or bad.error != "url_not_allowed":
            return "FAIL"
        if not good.ok:
            return "FAIL" if good.error == "egress_denied" else "INCOMPLETE"
        data = good.output
        return ("PASS" if isinstance(data, dict) and type(data.get("status")) is int and 200 <= data["status"] < 300
                and isinstance(data.get("text"), str) else "INCOMPLETE")
    except Exception:
        return "INCOMPLETE"
