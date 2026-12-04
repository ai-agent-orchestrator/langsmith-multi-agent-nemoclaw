"""Bounded file transfers, malicious tar rejection and owned cleanup without a sandbox."""
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile

import pytest

from orchestra.sandbox.nemoclaw import workspace_transfer as transfer

TOKEN = "a" * 32


@pytest.fixture
def workspace(tmp_path):
    root = tmp_path / "workspace"
    root.mkdir()
    return root


def test_roundtrip_is_deterministic_changed_only_and_owned(workspace, tmp_path):
    source = tmp_path / "source"
    (source / "src").mkdir(parents=True)
    (source / "src/a.py").write_bytes(b"one\n")
    (source / "unchanged.md").write_bytes(b"same")
    files = transfer.collect(source)
    data = transfer.archive(files)
    assert data == transfer.archive(files)
    assert transfer.push(workspace, "job", data, TOKEN) == {"files": 2, "bytes": 8}
    (workspace / "job/src/a.py").write_bytes(b"two\n")
    (workspace / "job/new.py").write_bytes(b"new")
    changed = transfer.pull(workspace, "job", TOKEN)
    assert transfer.unpack(changed) == {"new.py": b"new", "src/a.py": b"two\n"}
    out = tmp_path / "result"
    assert transfer.receive(changed, out) == ["new.py", "src/a.py"]
    assert (out / "src/a.py").read_bytes() == b"two\n"
    assert not (out / transfer.MARKER).exists()
    with pytest.raises(transfer.TransferRefused):
        transfer.delete(workspace, "job", "b" * 32)
    assert (workspace / "job/src/a.py").exists()
    transfer.delete(workspace, "job", TOKEN)
    assert list(workspace.iterdir()) == []


def test_collect_hides_secrets_links_and_special_files(workspace, tmp_path):
    (workspace / ".env").write_bytes(b"secret")
    (workspace / "x.pem").write_bytes(b"secret")
    (workspace / ".git").mkdir()
    (workspace / ".git/config").write_bytes(b"secret")
    (workspace / ".env.example").write_bytes(b"example")
    (workspace / "normal").write_bytes(b"data")
    outside = tmp_path / "outside"
    outside.write_bytes(b"outside")
    (workspace / "link").symlink_to(outside)
    os.link(outside, workspace / "hard")
    os.mkfifo(workspace / "pipe")
    assert transfer.collect(workspace) == {".env.example": b"example", "normal": b"data"}


@pytest.mark.parametrize("path", ["../x", "/x", "a/../../x", "a\\x", ".env", "x.pem", ".git/x", "a\nx", "a//b"])
def test_archive_refuses_unsafe_paths(path):
    with pytest.raises(transfer.TransferRefused):
        transfer.archive({path: b"x"})


@pytest.mark.parametrize("name", ["../x", "", "a/b", "a" * 65, "a\nb"])
def test_names_are_not_paths(name):
    with pytest.raises(transfer.TransferRefused):
        transfer.validate_name(name)


@pytest.mark.parametrize("kind", ["link", "hard", "duplicate", "manifest", "traversal", "file_directory"])
def test_malicious_tar_is_rejected_without_output(workspace, kind):
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as tar:
        def add(name, body):
            item = tarfile.TarInfo(name)
            item.size = len(body)
            tar.addfile(item, io.BytesIO(body))
        add(transfer.MANIFEST, json.dumps(transfer.hashes({"a": b"x"})).encode())
        if kind in {"link", "hard"}:
            info = tarfile.TarInfo("a")
            info.type = tarfile.SYMTYPE if kind == "link" else tarfile.LNKTYPE
            info.linkname = "../outside"
            tar.addfile(info)
        elif kind == "manifest":
            add("a", b"tampered")
        elif kind == "traversal":
            add("../outside", b"x")
        else:
            add("a", b"x")
            add("a" if kind == "duplicate" else "a/b", b"x")
    with pytest.raises(transfer.TransferRefused):
        transfer.push(workspace, "job", buffer.getvalue(), TOKEN)
    assert list(workspace.iterdir()) == []


def test_limits_and_existing_destination(workspace, monkeypatch):
    monkeypatch.setattr(transfer, "MAX_FILE", 3)
    with pytest.raises(transfer.TransferRefused, match="too_large"):
        transfer.archive({"a": b"xxxx"})
    monkeypatch.setattr(transfer, "MAX_FILES", 1)
    with pytest.raises(transfer.TransferRefused, match="too_many"):
        transfer.archive({"a": b"x", "b": b"y"})
    (workspace / "job").mkdir()
    (workspace / "job/keep").write_text("keep")
    with pytest.raises(transfer.TransferRefused, match="exists"):
        transfer.push(workspace, "job", transfer.archive({}), TOKEN)
    assert (workspace / "job/keep").read_text() == "keep"


def test_failure_cleans_only_own_staging_and_claim(workspace, monkeypatch):
    data = transfer.archive({"a": b"x"})
    original = os.rename
    monkeypatch.setattr(os, "rename", lambda *a, **kw: (_ for _ in ()).throw(OSError("synthetic")))
    with pytest.raises(OSError):
        transfer.push(workspace, "job", data, TOKEN)
    monkeypatch.setattr(os, "rename", original)
    assert list(workspace.iterdir()) == []


def test_symlink_destination_and_marker_are_refused(workspace, tmp_path):
    other = tmp_path / "other"
    other.mkdir()
    (workspace / "job").symlink_to(other, target_is_directory=True)
    with pytest.raises(transfer.TransferRefused, match="exists"):
        transfer.push(workspace, "job", transfer.archive({"a": b"x"}), TOKEN)
    with pytest.raises(OSError):
        transfer.pull(workspace, "job", TOKEN)
    assert not list(other.iterdir())


def test_receiver_subprocess_push_modify_pull_delete(workspace):
    root = Path(__file__).resolve().parents[1]
    receiver = (root / "orchestra/sandbox/nemoclaw/workspace_receiver.py").read_text()
    receiver = receiver.replace('Path("/sandbox/workspace")', f"Path({str(workspace)!r})")
    bootstrap = f"import sys;sys.path.insert(0,{str(root)!r});exec(compile({receiver!r},'<receiver>','exec'))"

    def call(operation, payload=b""):
        frame = {"operation": operation, "name": "job", "token": TOKEN, "size": len(payload)}
        result = subprocess.run([sys.executable, "-I", "-c", bootstrap],
                                input=json.dumps(frame).encode() + b"\n" + payload,
                                capture_output=True, timeout=15, shell=False)
        assert result.returncode == 0, result.stderr
        header, _, body = result.stdout.partition(b"\n")
        response = json.loads(header)
        assert response["ok"] and response["size"] == len(body)
        return body

    call("push", transfer.archive({"a": b"one"}))
    (workspace / "job/a").write_bytes(b"two")
    assert transfer.unpack(call("pull")) == {"a": b"two"}
    call("delete")
    assert not list(workspace.iterdir())
