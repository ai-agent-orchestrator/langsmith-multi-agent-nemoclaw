"""Image inputs remain readable by a non-root worker under a private host umask."""
import importlib.util
import os
from pathlib import Path
import stat

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(os.name != "posix", reason="POSIX image staging permissions")
@pytest.mark.parametrize("box", ["orchestra-code", "orchestra-payments", "orchestra-web"])
def test_private_host_umask_does_not_lock_worker_out_of_its_image(tmp_path, monkeypatch, box):
    spec = importlib.util.spec_from_file_location("live_setup", ROOT / "scripts/nemoclaw_worker_sandbox.py")
    setup = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(setup)
    monkeypatch.setenv("PAYMENT_PROVIDER_HOST", "pg.unit.test")
    monkeypatch.setenv("ORCHESTRA_WEB_ALLOW_HOSTS", "docs.unit.test")
    context = tmp_path / "private-context"
    original = os.umask(0o077)
    try:
        setup.stage_context(context, "python:3.11@sha256:" + "a" * 64, sandbox=box,
                            code_org="claude_dev_full" if box == "orchestra-code" else None)
    finally:
        os.umask(original)
    assert stat.S_IMODE(context.stat().st_mode) == 0o700
    for path in context.rglob("*"):
        assert stat.S_IMODE(path.stat().st_mode) == (0o755 if path.is_dir() else 0o644), path.relative_to(context)
    assert (context / "orchestra/__init__.py").is_file()
