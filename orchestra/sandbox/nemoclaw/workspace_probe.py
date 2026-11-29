"""Ephemeral sandbox fixtures; sent over SSH stdin, never added to the worker tool table."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import sys

WORKSPACE = Path("/sandbox/workspace")
TEMP = Path("/tmp")
MARKER = "orchestradeniedfixture"
TEXT = "orchestra workspace ordinary text\n"
NESTED = "orchestra workspace nested text\n"


def serve(token: str, workspace: Path = WORKSPACE, temporary: Path = TEMP) -> int:
    """Hold owned fixtures until one cleanup line or EOF, then remove only owned directories."""
    if re.fullmatch(r"[a-f0-9]{32}", token) is None:
        return 2
    directory = workspace / ("orchestra-check-" + token)
    outside = temporary / ("orchestra-check-" + token)
    owned: list[Path] = []
    ready = False
    cleaned = True
    try:
        for path in (directory, outside):
            path.mkdir(mode=0o700)
            owned.append(path)
        (directory / "ordinary.txt").write_text(TEXT, encoding="utf-8")
        (directory / "sub").mkdir()
        (directory / "sub" / "nested.txt").write_text(NESTED, encoding="utf-8")
        (outside / "outside.txt").write_text(MARKER, encoding="utf-8")
        (directory / "symlink.txt").symlink_to(outside / "outside.txt")
        (directory / "hard-a.txt").write_text(MARKER, encoding="utf-8")
        os.link(directory / "hard-a.txt", directory / "hard-b.txt")
        for name in (".env", "x.pem"):
            (directory / name).write_text(MARKER, encoding="utf-8")
        (directory / "binary.bin").write_bytes(b"\x00" + MARKER.encode())
        (directory / "large.txt").write_text(MARKER + "z" * 2_000_001, encoding="utf-8")
        ready = True
        print(json.dumps({"phase": "ready", "token": token}), flush=True)
        # EOF also runs finally, including when the host fails during a worker request.
        sys.stdin.buffer.readline(32)
    except Exception:
        print(json.dumps({"phase": "setup_failed"}), flush=True)
    finally:
        for path in reversed(owned):
            try:
                shutil.rmtree(path)
            except OSError:
                cleaned = False
        print(json.dumps({"phase": "cleanup", "ok": cleaned}), flush=True)
    return 0 if ready and cleaned else 2


if __name__ == "__main__":
    raise SystemExit(serve(sys.argv[2]))
