"""Explicit host workspace transfer CLI; never invoked by an agent tool."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import secrets
import selectors
import shlex
import signal
import subprocess
import time
from typing import Any

from .workspace_transfer import (MAX_ARCHIVE, TransferRefused, archive, collect, delete, pull, push,
                                 receive, unpack, validate_name)


def exchange(operation: str, name: str, token: str, payload: bytes = b"", *, launcher: Any = None) -> tuple[dict, bytes]:
    """Run fixed remote code with bounded framed input and output, never request-selected commands."""
    from .cli import NemoClawCli
    from .ssh_launcher import OpenShellSshLauncher

    launcher = launcher or OpenShellSshLauncher(NemoClawCli())
    directory = Path(__file__).parent
    transfer = (directory / "workspace_transfer.py").read_text()
    receiver = (directory / "workspace_receiver.py").read_text()
    # Source is local fixed code; filenames, tokens and file bytes travel only in the data frame.
    bootstrap = ("import sys,types; m=types.ModuleType('orchestra.sandbox.nemoclaw.workspace_transfer');"
                 "m.__package__='orchestra.sandbox.nemoclaw';"
                 "sys.modules[m.__name__]=m;"
                 f"exec(compile({transfer!r},'<workspace-transfer>','exec'),m.__dict__);"
                 f"exec(compile({receiver!r},'<workspace-receiver>','exec'))")
    source = bootstrap.encode()
    command = shlex.join(("/opt/orchestra/venv/bin/python", "-I", "-c",
                         "import sys;exec(compile(sys.stdin.buffer.read(int(sys.argv[1])), '<transfer>', 'exec'))",
                         str(len(source))))
    frame = json.dumps({"operation": operation, "name": name, "token": token, "size": len(payload)}).encode()
    # A regular input descriptor avoids pipe back-pressure while we bound untrusted stdout.
    import tempfile
    with tempfile.TemporaryFile() as input_file:
        input_file.write(source + frame + b"\n" + payload)
        input_file.seek(0)
        process = subprocess.Popen(launcher.argv("orchestra-code", command), stdin=input_file,
                                   stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, shell=False,
                                   start_new_session=True)
        received = bytearray()
        deadline = time.monotonic() + 60
        try:
            assert process.stdout is not None
            with selectors.DefaultSelector() as selector:
                selector.register(process.stdout, selectors.EVENT_READ)
                while True:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0 or not selector.select(remaining):
                        raise TransferRefused("transport_failed")
                    chunk = os.read(process.stdout.fileno(), min(65536, MAX_ARCHIVE + 2050 - len(received)))
                    if not chunk:
                        break
                    received.extend(chunk)
                    if len(received) > MAX_ARCHIVE + 2048:
                        raise TransferRefused("transport_failed")
            returncode = process.wait(timeout=max(0.01, deadline - time.monotonic()))
        finally:
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGKILL)
            process.wait(timeout=5)
            if process.stdout is not None:
                process.stdout.close()
        header, separator, body = bytes(received).partition(b"\n")
    try:
        response = json.loads(header)
    except (ValueError, UnicodeError):
        raise TransferRefused("transport_failed") from None
    if (returncode or not separator or len(header) > 2048 or not isinstance(response, dict) or response.get("ok") is not True
            or type(response.get("size")) is not int or response["size"] != len(body) or len(body) > MAX_ARCHIVE):
        raise TransferRefused("transport_failed")
    return response, body


def main(operation: str, argv: list[str] | None = None) -> int:
    """Push, pull or delete explicitly owned workspaces with fixed result codes."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--name", required=True)
    parser.add_argument("--src", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--delete", action="store_true")
    args = parser.parse_args(argv)
    label = "PUSH" if operation == "push" else "PULL"
    try:
        name = validate_name(args.name)
        operation = "delete" if args.delete else operation
        if operation == "push" and args.src is None or operation == "pull" and args.out is None:
            raise TransferRefused("rejected")
        receipt_root = Path(os.environ.get("ORCHESTRA_TRANSFER_STATE", "out/workspace-transfer"))
        receipt_root.mkdir(parents=True, exist_ok=True, mode=0o700)
        receipt = receipt_root / (name + ".json")
        if receipt.is_symlink():
            raise TransferRefused("rejected")
        token = secrets.token_hex(16) if operation == "push" else json.loads(receipt.read_text())["token"]
        payload = archive(collect(args.src)) if operation == "push" else b""
        if operation == "push":
            # Reserve ownership locally before a remote side effect; retain it even after transport failure.
            fd = os.open(receipt, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "w") as handle:
                json.dump({"token": token, "sha256": hashlib.sha256(payload).hexdigest()}, handle)
        sandbox = os.environ.get("ORCHESTRA_SANDBOX", "off")
        if sandbox in {"off", "fake"}:
            root = Path(os.environ.get("ORCHESTRA_WORKSPACE", ""))
            if not root.is_absolute() or root == Path(root.anchor):
                raise TransferRefused("rejected")
            if operation == "push":
                response, body = push(root, name, payload, token), b""
            elif operation == "pull":
                response, body = {}, pull(root, name, token)
            else:
                delete(root, name, token)
                response, body = {}, b""
        elif sandbox in {"nemoclaw", "nemoclaw_staging"}:
            if os.environ.get("NEMOCLAW_EXEC_VERIFIED") != "1" or os.environ.get("NEMOCLAW_TRANSPORT") != "ssh_stream":
                raise TransferRefused("transport_failed")
            response, body = exchange(operation, name, token, payload)
        else:
            raise TransferRefused("rejected")
        if operation == "push":
            # Count from validated local input, not untrusted acknowledgement fields.
            files = unpack(payload)
            print(f"PUSH=PASS files={len(files)} bytes={sum(map(len, files.values()))}")
        elif operation == "pull":
            for path in receive(body, args.out):
                print(f"CHANGED {path}")
            print("PULL=PASS")
        else:
            receipt.unlink()
            print("PUSH=PASS files=0 bytes=0")
        return 0
    except Exception as error:
        code = str(error) if isinstance(error, TransferRefused) else "incomplete"
        print(f"{label}=FAIL reason={code}")
        return 1
