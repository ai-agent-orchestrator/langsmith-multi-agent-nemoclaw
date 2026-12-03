"""Bounded deterministic workspace archives; never follow links or extract tar paths."""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import io
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import stat
import tarfile
import tempfile
from typing import Any, Iterator

from ...catalog.tool_mapping import _denied

MAX_FILE = 2_000_000
MAX_TOTAL = 50_000_000
MAX_FILES = 5_000
MAX_DEPTH = 12
MAX_ARCHIVE = MAX_TOTAL + 12_000_000
MANIFEST = ".orchestra-manifest.json"
MARKER = ".orchestra-push.json"
NAME = re.compile(r"[A-Za-z0-9_-]{1,64}")


class TransferRefused(ValueError):
    """Only a fixed reason code may cross the transfer boundary."""


def validate_name(name: str) -> str:
    """Accept a single bounded directory identifier, never a path."""
    if not isinstance(name, str) or NAME.fullmatch(name) is None:
        raise TransferRefused("name_invalid")
    return name


def parts(name: str) -> list[str]:
    """Validate archive names before using them relative to a directory descriptor."""
    if not isinstance(name, str) or not name or len(name) > 512 or name.startswith("/") or "\\" in name:
        raise TransferRefused("rejected")
    result = name.split("/")
    if len(result) > MAX_DEPTH:
        raise TransferRefused("too_large")
    if any(p in {"", ".", "..", MANIFEST, MARKER} or _denied(p)
           or any(ord(c) < 32 or ord(c) == 127 for c in p) for p in result):
        raise TransferRefused("rejected")
    return result


def _json(data: bytes) -> Any:
    def unique(pairs: list[tuple[str, Any]]) -> dict:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise TransferRefused("rejected")
            result[key] = value
        return result

    try:
        return json.loads(data, object_pairs_hook=unique)
    except (ValueError, UnicodeError, RecursionError):
        raise TransferRefused("rejected") from None


@contextmanager
def _directory(root: Path) -> Iterator[int]:
    if not hasattr(os, "O_NOFOLLOW") or os.open not in os.supports_dir_fd:
        raise TransferRefused("rejected")
    # The caller selects the trusted workspace root; all descendant opens are relative and no-follow.
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        yield fd
    finally:
        os.close(fd)


def collect(root: Path) -> dict[str, bytes]:
    """Collect allowed regular files through no-follow descriptors within hard limits."""
    files: dict[str, bytes] = {}
    total, entries = 0, 0

    def walk(fd: int, prefix: list[str]) -> None:
        nonlocal total, entries
        for name in sorted(os.listdir(fd)):
            entries += 1
            if entries > 2 * MAX_FILES:
                raise TransferRefused("too_many")
            if name in {MARKER, MANIFEST} or _denied(name):
                continue
            components = prefix + [name]
            relative = "/".join(components)
            parts(relative)
            info = os.stat(name, dir_fd=fd, follow_symlinks=False)
            if stat.S_ISLNK(info.st_mode) or not (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode)):
                continue
            flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK
            if stat.S_ISDIR(info.st_mode):
                child = os.open(name, flags | os.O_DIRECTORY, dir_fd=fd)
                try:
                    walk(child, components)
                finally:
                    os.close(child)
                continue
            if info.st_nlink != 1:
                continue
            descriptor = os.open(name, flags, dir_fd=fd)
            try:
                before = os.fstat(descriptor)
                if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
                    raise TransferRefused("rejected")
                if before.st_size > MAX_FILE:
                    raise TransferRefused("too_large")
                with os.fdopen(os.dup(descriptor), "rb") as source:
                    data = source.read(MAX_FILE + 1)
                after = os.fstat(descriptor)
                if (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns) != (
                        after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns):
                    raise TransferRefused("incomplete")
            finally:
                os.close(descriptor)
            total += len(data)
            if len(data) > MAX_FILE or total > MAX_TOTAL:
                raise TransferRefused("too_large")
            if len(files) >= MAX_FILES:
                raise TransferRefused("too_many")
            files[relative] = data

    with _directory(root) as descriptor:
        walk(descriptor, [])
    return files


def hashes(files: dict[str, bytes]) -> dict[str, str]:
    """Return a stable relative-path manifest containing only SHA-256 digests."""
    return {name: hashlib.sha256(data).hexdigest() for name, data in sorted(files.items())}


def archive(files: dict[str, bytes]) -> bytes:
    """Build a deterministic tar with fixed ownership, modes, ordering and timestamps."""
    if len(files) > MAX_FILES:
        raise TransferRefused("too_many")
    if any(len(data) > MAX_FILE for data in files.values()) or sum(map(len, files.values())) > MAX_TOTAL:
        raise TransferRefused("too_large")
    for name in files:
        parts(name)
    output = io.BytesIO()
    manifest = json.dumps(hashes(files), sort_keys=True, separators=(",", ":")).encode()
    with tarfile.open(fileobj=output, mode="w", format=tarfile.USTAR_FORMAT) as tar:
        for name, data in [(MANIFEST, manifest), *sorted(files.items())]:
            info = tarfile.TarInfo(name)
            info.size, info.mode, info.mtime, info.uid, info.gid = len(data), 0o644, 0, 0, 0
            tar.addfile(info, io.BytesIO(data))
    data = output.getvalue()
    if len(data) > MAX_ARCHIVE:
        raise TransferRefused("too_large")
    return data


def unpack(data: bytes) -> dict[str, bytes]:
    """Validate a complete tar into bounded memory; never call extract or extractall."""
    if len(data) > MAX_ARCHIVE:
        raise TransferRefused("too_large")
    files: dict[str, bytes] = {}
    directories: set[str] = set()
    seen: set[str] = set()
    manifest = None
    total = 0
    try:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as tar:
            for item in tar:
                if item.name in seen or len(seen) >= 2 * MAX_FILES + 1:
                    raise TransferRefused("rejected")
                seen.add(item.name)
                if item.name != MANIFEST:
                    components = parts(item.name)
                    directories.update("/".join(components[:i]) for i in range(1, len(components)))
                if item.isdir():
                    directories.add(item.name)
                    continue
                if not item.isfile() or item.size < 0 or item.size > MAX_FILE:
                    raise TransferRefused("rejected")
                total += item.size
                if total > MAX_TOTAL + MAX_FILE:
                    raise TransferRefused("too_large")
                source = tar.extractfile(item)
                if source is None:
                    raise TransferRefused("rejected")
                content = source.read(MAX_FILE + 1)
                if len(content) != item.size:
                    raise TransferRefused("rejected")
                if item.name == MANIFEST:
                    manifest = _json(content)
                else:
                    files[item.name] = content
                    if len(files) > MAX_FILES:
                        raise TransferRefused("too_many")
    except (tarfile.TarError, EOFError, OSError):
        raise TransferRefused("rejected") from None
    if directories.intersection(files) or not isinstance(manifest, dict) or manifest != hashes(files):
        raise TransferRefused("rejected")
    if sum(map(len, files.values())) > MAX_TOTAL:
        raise TransferRefused("too_large")
    return files


def push(root: Path, name: str, data: bytes, token: str) -> dict[str, int]:
    """Atomically publish a new owned workspace; existing destinations are never replaced."""
    validate_name(name)
    if re.fullmatch(r"[0-9a-f]{32}", token) is None:
        raise TransferRefused("rejected")
    files = unpack(data)
    with _directory(root) as root_fd:
        try:
            os.stat(name, dir_fd=root_fd, follow_symlinks=False)
        except FileNotFoundError:
            pass
        else:
            raise TransferRefused("exists")
        # mkdir is the no-replace claim; a second sender cannot overwrite even an empty directory.
        os.mkdir(name, mode=0o700, dir_fd=root_fd)
        target = root / name
        try:
            staging = Path(tempfile.mkdtemp(prefix=".orchestra-stage-", dir=root))
            try:
                for relative, content in files.items():
                    path = staging.joinpath(*parts(relative))
                    path.parent.mkdir(parents=True, exist_ok=True, mode=0o755)
                    with path.open("xb") as handle:
                        handle.write(content)
                    path.chmod(0o644)
                marker = staging / MARKER
                marker.write_text(json.dumps({"token": token, "manifest": hashes(files)}, sort_keys=True))
                marker.chmod(0o600)
                staging.chmod(0o755)
                os.rename(staging, target)
            finally:
                if staging.exists():
                    shutil.rmtree(staging)
        except BaseException:
            # Only remove our still-empty claim; never recursively remove a published directory here.
            try:
                os.rmdir(name, dir_fd=root_fd)
            except OSError:
                pass
            raise
    return {"files": len(files), "bytes": sum(map(len, files.values()))}


def _owned(root: Path, name: str, token: str) -> tuple[Path, dict]:
    validate_name(name)
    path = root / name
    with _directory(root) as root_fd:
        fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=root_fd)
        try:
            marker_fd = os.open(MARKER, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
            with os.fdopen(marker_fd, "rb") as handle:
                info = os.fstat(handle.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > MAX_FILE:
                    raise TransferRefused("rejected")
                value = _json(handle.read(MAX_FILE + 1))
        finally:
            os.close(fd)
    if (not isinstance(value, dict) or set(value) != {"token", "manifest"}
            or not isinstance(value["token"], str) or not secrets.compare_digest(value["token"], token)
            or not isinstance(value["manifest"], dict)):
        raise TransferRefused("rejected")
    return path, value["manifest"]


def pull(root: Path, name: str, token: str) -> bytes:
    """Return only changed and new allowed regular files from an owned workspace."""
    path, original = _owned(root, name, token)
    files = collect(path)
    return archive({name: content for name, content in files.items()
                    if original.get(name) != hashlib.sha256(content).hexdigest()})


def delete(root: Path, name: str, token: str) -> None:
    """Delete only a token-owned workspace using symlink-safe descriptor-relative rmtree."""
    _owned(root, name, token)
    if not shutil.rmtree.avoids_symlink_attacks:
        raise TransferRefused("rejected")
    with _directory(root) as fd:
        shutil.rmtree(name, dir_fd=fd)


def receive(data: bytes, out: Path) -> list[str]:
    """Extract validated changed files to a new or empty output directory."""
    files = unpack(data)
    out.mkdir(parents=True, exist_ok=True)
    if out.is_symlink() or any(out.iterdir()):
        raise TransferRefused("exists")
    token = secrets.token_hex(16)
    stage = out.parent / ("orchestra-pull-" + token)
    push(out.parent, stage.name, data, token)
    try:
        (stage / MARKER).unlink()
        os.rename(stage, out)
    finally:
        if stage.exists():
            shutil.rmtree(stage)
    return sorted(files)
