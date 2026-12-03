"""Fixed framed workspace receiver, delivered through SSH stdin rather than worker RPC."""
from __future__ import annotations

import json
from pathlib import Path
import sys

from orchestra.sandbox.nemoclaw.workspace_transfer import MAX_ARCHIVE, delete, pull, push


def serve() -> int:
    """Process one bounded framed request, reporting only fixed errors and archive bytes."""
    try:
        header = sys.stdin.buffer.readline(2049)
        if len(header) > 2048 or not header.endswith(b"\n"):
            raise ValueError
        request = json.loads(header)
        if not isinstance(request, dict) or set(request) != {"operation", "name", "token", "size"}:
            raise ValueError
        size = request["size"]
        if type(size) is not int or not 0 <= size <= MAX_ARCHIVE:
            raise ValueError
        payload = sys.stdin.buffer.read(size)
        if len(payload) != size or sys.stdin.buffer.read(1):
            raise ValueError
        root = Path("/sandbox/workspace")
        operation = request["operation"]
        response: dict = {"ok": True}
        archive = b""
        if operation == "push":
            response.update(push(root, request["name"], payload, request["token"]))
        elif operation == "pull" and not size:
            archive = pull(root, request["name"], request["token"])
        elif operation == "delete" and not size:
            delete(root, request["name"], request["token"])
        else:
            raise ValueError
        response["size"] = len(archive)
        sys.stdout.buffer.write(json.dumps(response, sort_keys=True).encode() + b"\n" + archive)
        return 0
    except Exception:
        sys.stdout.buffer.write(b'{"ok":false,"reason":"rejected","size":0}\n')
        return 1


if __name__ == "__main__":
    raise SystemExit(serve())
