"""Atomic workspace writes and bounded foreground process groups inside the code sandbox."""
from __future__ import annotations

import difflib
import os
from pathlib import Path
import re
import secrets
import selectors
import signal
import stat
import subprocess
import time
from typing import Any

from langchain_core.tools import BaseTool, tool

from .execution_scope import memoized_write
from .tool_mapping import MAX_FILE_BYTES, MAX_OUTPUT_CHARS, _codes, _open, _parts, _read_text, _Refused
from ..specs import SideEffect, ToolSpec

DEFAULT_COMMANDS = frozenset({"python", "pytest", "ruff", "mypy", "pyright"})


def _diff(path: str, before: str, after: str) -> dict:
    value = "".join(difflib.unified_diff(before.splitlines(keepends=True), after.splitlines(keepends=True),
                                        fromfile=f"a/{path}", tofile=f"b/{path}"))
    return {"path": path, "bytes": len(after.encode()), "diff": value[:MAX_OUTPUT_CHARS],
            "truncated": len(value) > MAX_OUTPUT_CHARS}


def _content(text: str) -> bytes:
    if not isinstance(text, str) or "\x00" in text:
        raise _Refused("not_text")
    try:
        data = text.encode("utf-8")
    except UnicodeError:
        raise _Refused("not_text") from None
    if len(data) > MAX_FILE_BYTES:
        raise _Refused("file_too_large")
    return data


def _before(path: str) -> str:
    components = _parts(path)
    if not components:
        raise _Refused("path_not_allowed")
    with _open(components[:-1]) as fd:
        try:
            info = os.stat(components[-1], dir_fd=fd, follow_symlinks=False)
        except FileNotFoundError:
            return ""
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise _Refused("path_not_allowed")
    return _read_text(components)


def _replacement(before: str, old: str, new: str, replace_all: bool) -> str:
    if not old or type(replace_all) is not bool:
        raise _Refused("edit_no_match")
    count = before.count(old)
    if not count:
        raise _Refused("edit_no_match")
    if count != 1 and not replace_all:
        raise _Refused("edit_ambiguous")
    after = before.replace(old, new) if replace_all else before.replace(old, new, 1)
    _content(after)
    return after


def _atomic(path: str, data: bytes) -> None:
    components = _parts(path)
    if not components:
        raise _Refused("path_not_allowed")
    with _open(components[:-1]) as directory:
        name = ".orchestra-write-" + secrets.token_hex(16)
        descriptor = None
        try:
            try:
                current = os.stat(components[-1], dir_fd=directory, follow_symlinks=False)
                if not stat.S_ISREG(current.st_mode) or current.st_nlink != 1:
                    raise _Refused("path_not_allowed")
            except FileNotFoundError:
                pass
            descriptor = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
                                 0o644, dir_fd=directory)
            with os.fdopen(descriptor, "wb") as output:
                descriptor = None
                output.write(data)
                output.flush()
                os.fsync(output.fileno())
            os.rename(name, components[-1], src_dir_fd=directory, dst_dir_fd=directory)
            os.fsync(directory)
        except OSError:
            raise _Refused("cannot_write") from None
        finally:
            if descriptor is not None:
                os.close(descriptor)
            try:
                os.unlink(name, dir_fd=directory)
            except FileNotFoundError:
                pass


@tool
@_codes
@memoized_write
def fs_write(path: str, content: str) -> dict[str, Any]:
    """Atomically write bounded UTF-8 text inside an existing workspace directory."""
    data = _content(content)
    before = _before(path)
    result = _diff(path, before, content)
    _atomic(path, data)
    return result


@tool
@_codes
@memoized_write
def fs_edit(path: str, old: str, new: str, replace_all: bool = False) -> dict[str, Any]:
    """Atomically replace one exact text match, or all matches when explicitly requested."""
    before = _read_text(_parts(path))
    after = _replacement(before, old, new, replace_all)
    result = _diff(path, before, after)
    _atomic(path, _content(after))
    return result


@_codes
def preview_write(args: dict) -> dict:
    """Read-only unified diff for sandbox-off writes."""
    path, content = args["path"], args["content"]
    _content(content)
    return _diff(path, _before(path), content)


@_codes
def preview_edit(args: dict) -> dict:
    """Read-only unified diff for sandbox-off edits."""
    path = args["path"]
    before = _read_text(_parts(path))
    after = _replacement(before, args["old"], args["new"], args.get("replace_all", False))
    return _diff(path, before, after)


object.__setattr__(fs_write, "preview", preview_write)
object.__setattr__(fs_edit, "preview", preview_edit)


def command_path(name: str) -> str:
    """Resolve a command name only against fixed, image-owned binary directories."""
    configured = os.environ.get("ORCHESTRA_SHELL_ALLOW")
    allowed = set(configured.split(",")) if configured is not None else DEFAULT_COMMANDS
    if re.fullmatch(r"[A-Za-z0-9_-]{1,64}", name) is None or name not in allowed:
        raise _Refused("command_not_allowed")
    for directory in ("/opt/orchestra/venv/bin", "/usr/bin"):
        path = Path(directory) / name
        if path.is_file() and os.access(path, os.X_OK):
            return str(path)
    raise _Refused("command_unavailable")


def _kill_group(pid: int, sig: int) -> None:
    try:
        os.killpg(pid, sig)
    except ProcessLookupError:
        pass


def run_process(argv: list[str], cwd: str = ".", timeout_s: int = 60) -> dict[str, Any]:
    """Bound both output streams and kill the complete foreground process group at timeout."""
    if (not isinstance(argv, list) or not 1 <= len(argv) <= 64
            or any(not isinstance(arg, str) or len(arg) > 1000 or "\x00" in arg for arg in argv)
            or type(timeout_s) is not int or not 1 <= timeout_s <= 120):
        raise _Refused("command_invalid")
    executable = command_path(argv[0])
    with _open(_parts(cwd)) as directory:
        if not stat.S_ISDIR(os.fstat(directory).st_mode):
            raise _Refused("path_not_allowed")
        # Pin cwd by descriptor so a concurrent directory rename cannot redirect the process.
        location = f"/proc/self/fd/{directory}"
        env = {"PATH": "/opt/orchestra/venv/bin:/usr/bin", "HOME": os.readlink(location),
               "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1"}
        process = subprocess.Popen([executable, *argv[1:]], cwd=location, env=env,
                                   stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   shell=False, start_new_session=True, pass_fds=(directory,))
        streams = {"stdout": bytearray(), "stderr": bytearray()}
        truncated, timed_out = False, False
        deadline = time.monotonic() + timeout_s
        terminate_at: float | None = None
        try:
            with selectors.DefaultSelector() as selector:
                for kind, stream in (("stdout", process.stdout), ("stderr", process.stderr)):
                    assert stream is not None
                    selector.register(stream, selectors.EVENT_READ, kind)
                while selector.get_map():
                    now = time.monotonic()
                    if now >= deadline and terminate_at is None:
                        timed_out, terminate_at = True, now
                        _kill_group(process.pid, signal.SIGTERM)
                    if terminate_at is not None and now - terminate_at >= 1:
                        _kill_group(process.pid, signal.SIGKILL)
                        break
                    for key, _ in selector.select(0.05):
                        chunk = os.read(key.fd, 65536)
                        if not chunk:
                            selector.unregister(key.fileobj)
                            continue
                        buffer = streams[key.data]
                        remaining = 4 * MAX_OUTPUT_CHARS - len(buffer)
                        buffer.extend(chunk[:remaining])
                        truncated |= len(chunk) > remaining
            try:
                process.wait(timeout=max(0.01, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                timed_out = True
                _kill_group(process.pid, signal.SIGTERM)
                try:
                    process.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    _kill_group(process.pid, signal.SIGKILL)
                    process.wait(timeout=2)
        finally:
            _kill_group(process.pid, signal.SIGKILL)
            process.wait(timeout=2)
            for stream in (process.stdout, process.stderr):
                if stream is not None:
                    stream.close()
    text = {key: bytes(data).decode("utf-8", errors="replace") for key, data in streams.items()}
    truncated |= any(len(value) > MAX_OUTPUT_CHARS for value in text.values())
    return {"exit_code": process.returncode, "stdout": text["stdout"][:MAX_OUTPUT_CHARS],
            "stderr": text["stderr"][:MAX_OUTPUT_CHARS], "timed_out": timed_out, "truncated": truncated}


@tool
@_codes
def shell_run(argv: list[str], cwd: str = ".", timeout_s: int = 60) -> dict[str, Any]:
    """Run one allowed executable without a shell, within the code workspace and a bounded deadline."""
    return run_process(argv, cwd, timeout_s)


def execution_tools(sandbox_name: str = "orchestra-code") -> dict[str, tuple[BaseTool, ToolSpec]]:
    """Return execution tools separately from the unchanged read-only workspace tool factory."""
    return {item.name: (item, ToolSpec(name=item.name, side_effect=SideEffect.EXEC, sandbox="required",
                                      sandbox_name=sandbox_name, sensitivity="internal", timeout_s=125))
            for item in (fs_write, fs_edit, shell_run)}
