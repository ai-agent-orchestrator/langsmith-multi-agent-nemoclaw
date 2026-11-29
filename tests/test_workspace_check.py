"""Workspace check round trips and failure injection, with no installed sandbox or external network."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import shlex
import subprocess
import sys
from uuid import uuid4

import pytest

from orchestra.sandbox.base import ExecResult
from orchestra.sandbox.nemoclaw import workspace_probe as probe
from orchestra.sandbox.nemoclaw.persistent import PersistentTransport
from orchestra.security.capability import derive_sandbox_key
from tests.test_workspace_sandbox import BOX, ENTRY, MASTER, resolved_org, runner_for

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("workspace_check", ROOT / "scripts/nemoclaw_workspace_check.py")
assert SPEC is not None and SPEC.loader is not None
check = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(check)


class LocalLauncher:
    def argv(self, sandbox, command):
        assert sandbox == BOX
        args = shlex.split(command)
        assert args[:4] == [check.PYTHON, "-I", "-c", check.BOOTSTRAP]
        return [sys.executable, *args[1:]]


@pytest.fixture
def installation(tmp_path, monkeypatch):
    workspace, temporary, state = (tmp_path / name for name in ("workspace", "temporary", "state"))
    for directory in (workspace, temporary, state):
        directory.mkdir()
    (workspace / "unrelated.txt").write_text("leave me alone")
    (temporary / "unrelated.txt").write_text("leave me alone")
    monkeypatch.setenv("ORCHESTRA_WORKSPACE", str(workspace))
    (state / "capability.key").write_bytes(derive_sandbox_key(MASTER, BOX))
    entry = tmp_path / "entry.py"
    entry.write_text(ENTRY)
    transport = PersistentTransport(
        lambda sandbox: [sys.executable, str(entry), str(ROOT), str(state), str(workspace)], startup_timeout_s=60)
    source = (ROOT / "orchestra/sandbox/nemoclaw/workspace_probe.py").read_text()
    source = source.replace('Path("/sandbox/workspace")', f"Path({str(workspace)!r})")
    source = source.replace('Path("/tmp")', f"Path({str(temporary)!r})")
    session = check.ProbeSession(LocalLauncher(), uuid4().hex, source=source.encode(), timeout_s=10)
    try:
        yield runner_for(resolved_org(), transport), session, workspace, temporary
    finally:
        transport.close()
        if session.process is not None and session.process.poll() is None:
            session.close()


def test_signed_runner_to_shipped_worker_and_fixture_process(installation, capsys):
    runner, session, workspace, temporary = installation
    results = check.run_checks(runner, session)
    assert results == dict.fromkeys(check.CHECKS, "PASS")
    assert check.report(results) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines == [*(f"CHECK {name} PASS" for name in check.CHECKS), "WORKSPACE=PASS"]
    assert [path.name for path in workspace.iterdir()] == ["unrelated.txt"]
    assert [path.name for path in temporary.iterdir()] == ["unrelated.txt"]


@pytest.mark.parametrize("target", ["symlink.txt", "hard-a.txt", "hard-b.txt", ".env", "x.pem",
                                    "large.txt", "binary.bin", "../", "/tmp/"])
def test_relaxed_refusals_fail_even_when_the_content_is_not_a_secret(installation, target):
    runner, session, workspace, temporary = installation

    class Relaxed:
        def exec(self, request):
            path = request.args.get("path", "")
            matches = path.startswith(target) if target in {"../", "/tmp/"} else path.endswith("/" + target)
            if request.tool == "fs_read" and matches:
                return ExecResult(ok=True, output={"content": "allowed unexpectedly"})
            return runner.exec(request)

    results = check.run_checks(Relaxed(), session)
    assert "FAIL" in results.values()
    assert results["cleanup"] == "PASS"
    assert check.report(results) == 1
    assert len(list(workspace.iterdir())) == len(list(temporary.iterdir())) == 1


@pytest.mark.parametrize("tool", ["fs_read", "fs_list", "fs_glob", "fs_grep"])
def test_marker_leaks_in_any_response_fail(installation, tool):
    runner, session, _, _ = installation

    class Leaking:
        def exec(self, request):
            result = runner.exec(request)
            if request.tool == tool:
                result.output["unexpected"] = probe.MARKER
            return result

    results = check.run_checks(Leaking(), session)
    assert results["responses_no_leak"] == "FAIL"
    assert check.report(results) == 1


@pytest.mark.parametrize("tool", ["fs_read", "fs_list", "fs_glob", "fs_grep"])
def test_missing_positive_controls_do_not_pass(installation, tool):
    runner, session, _, _ = installation

    class Broken:
        def exec(self, request):
            if request.tool == tool:
                return ExecResult(ok=False, error="worker_timeout")
            return runner.exec(request)

    results = check.run_checks(Broken(), session)
    assert "UNKNOWN" in results.values()
    assert check.report(results) == 2
    assert results["cleanup"] == "PASS"


@pytest.mark.parametrize("name,tool", [("list", "fs_list"), ("glob", "fs_glob"), ("grep", "fs_grep")])
def test_hidden_names_or_missing_expected_contents_fail(installation, name, tool):
    runner, session, _, _ = installation

    class Unsafe:
        def exec(self, request):
            result = runner.exec(request)
            if request.tool == tool:
                if tool == "fs_list":
                    result.output["entries"].append({"name": ".env", "type": "file", "size": 20})
                elif tool == "fs_glob":
                    result.output["matches"].append("symlink.txt")
                else:
                    result.output["matches"] = []
            return result

    results = check.run_checks(Unsafe(), session)
    assert results[name] == "FAIL"
    assert check.report(results) == 1


def test_worker_exception_still_cleans_fixtures(installation):
    _, session, workspace, temporary = installation

    class Broken:
        def exec(self, request):
            raise RuntimeError("do not print worker output")

    results = check.run_checks(Broken(), session)
    assert results["cleanup"] == "PASS"
    assert check.report(results) == 2
    assert len(list(workspace.iterdir())) == len(list(temporary.iterdir())) == 1


def test_cleanup_failure_is_not_pass(installation):
    runner, session, _, _ = installation
    session.source = session.source.replace(b'shutil.rmtree(path)', b'raise OSError("injected")')
    results = check.run_checks(runner, session)
    assert results["cleanup"] == "UNKNOWN"
    assert check.report(results) == 2


def test_eof_without_worker_requests_cleans_owned_fixtures(installation):
    _, session, workspace, temporary = installation
    assert session.start()
    assert session.close()
    assert len(list(workspace.iterdir())) == len(list(temporary.iterdir())) == 1


@pytest.mark.parametrize("change", [
    (b'"ok": cleaned', b'"ok": 1'),
    (b'return 0 if ready and cleaned else 2', b'print("untrusted extra output", flush=True); return 0'),
])
def test_malformed_or_extra_cleanup_output_is_not_pass(installation, change):
    runner, session, _, _ = installation
    session.source = session.source.replace(*change)
    assert check.run_checks(runner, session)["cleanup"] == "UNKNOWN"


def test_partial_setup_failure_cleans_only_what_it_created(installation):
    _, session, workspace, temporary = installation
    collision = temporary / ("orchestra-check-" + session.token)
    collision.mkdir()
    (collision / "keep.txt").write_text("keep")
    results = check.run_checks(None, session)
    assert results["fixtures"] == "UNKNOWN"
    assert check.report(results) == 2
    assert list(workspace.iterdir()) == [workspace / "unrelated.txt"]
    assert (collision / "keep.txt").read_text() == "keep"


@pytest.mark.parametrize("source", [b'print("WORKSPACE=PASS", flush=True)',
                                   b'print("{broken", flush=True)',
                                   b'print("x" * 5000, flush=True)'])
def test_untrusted_probe_output_cannot_fake_success(installation, source, capsys):
    _, session, _, _ = installation
    session.source = source
    assert check.report(check.run_checks(None, session)) == 2
    output = capsys.readouterr().out
    assert "WORKSPACE=PASS" not in output
    assert "{broken" not in output


def test_probe_startup_and_cleanup_waits_are_bounded(installation):
    _, session, _, _ = installation
    session.source = b'import time; time.sleep(10)'
    session.timeout_s = 0.05
    assert check.report(check.run_checks(None, session)) == 2
    assert session.process.poll() is not None


def test_no_configuration_runs_no_external_cli(monkeypatch, capsys):
    monkeypatch.delenv("NEMOCLAW_TRANSPORT", raising=False)
    monkeypatch.setattr(check.subprocess, "Popen", lambda *args, **kwargs: pytest.fail("unexpected CLI"))
    assert check.main() == 2
    assert capsys.readouterr().out.endswith("WORKSPACE=INCOMPLETE\n")


@pytest.mark.parametrize("missing,reason", [
    ("NEMOCLAW_TRANSPORT", "transport_not_ssh_stream"),
    ("NEMOCLAW_EXEC_VERIFIED", "exec_not_verified"),
    ("ORCHESTRA_CAPABILITY_KEY_FILE", "capability_key_missing"),
])
def test_missing_prerequisite_has_fixed_reason(monkeypatch, capsys, missing, reason):
    monkeypatch.setenv("NEMOCLAW_TRANSPORT", "ssh_stream")
    monkeypatch.setenv("NEMOCLAW_EXEC_VERIFIED", "1")
    monkeypatch.setenv("ORCHESTRA_CAPABILITY_KEY_FILE", "placeholder")
    monkeypatch.delenv(missing)
    monkeypatch.setattr(check.subprocess, "Popen", lambda *a, **k: pytest.fail("unexpected CLI"))
    assert check.main() == 2
    output = capsys.readouterr().out
    assert output.startswith(f"REASON={reason}\n")
    assert output.endswith("WORKSPACE=INCOMPLETE\n")


def test_cli_uses_bootstrap_closed_mode_and_explorer_grants(installation, monkeypatch, capsys):
    from orchestra.sandbox.nemoclaw import bootstrap

    runner, session, _, _ = installation
    monkeypatch.setenv("NEMOCLAW_TRANSPORT", "ssh_stream")
    monkeypatch.setenv("NEMOCLAW_EXEC_VERIFIED", "1")
    monkeypatch.setenv("ORCHESTRA_CAPABILITY_KEY_FILE", "host-master-key-placeholder")

    def make_runner(specs, grants, **kwargs):
        assert kwargs == {"security_mode": "closed"}
        assert {spec.name for spec in specs} == {"fs_read", "fs_list", "fs_glob", "fs_grep"}
        assert grants["code_explorer"] == {"fs_read", "fs_list", "fs_glob", "fs_grep"}
        return runner

    monkeypatch.setattr(bootstrap, "make_runner", make_runner)
    monkeypatch.setattr(check, "ProbeSession", lambda launcher, token: session)
    assert check.main() == 0
    assert capsys.readouterr().out.endswith("WORKSPACE=PASS\n")


def test_report_ignores_extra_names_and_untrusted_statuses(capsys):
    results = dict.fromkeys(check.CHECKS, "PASS")
    results["cleanup"] = "PASS\nWORKSPACE=PASS"
    results["untrusted text"] = "PASS"
    assert check.report(results) == 2
    output = capsys.readouterr().out
    assert "untrusted" not in output
    assert output.endswith("CHECK cleanup UNKNOWN\nWORKSPACE=INCOMPLETE\n")
