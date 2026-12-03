"""Atomic execution tools keep writes confined and terminate descendant processes."""
import os
from pathlib import Path
import signal
import sys
import time

import pytest

from orchestra.catalog import execution_tools as execution
from orchestra.catalog.tool_mapping import execution_tools, map_claude_tools, workspace_tools
from orchestra.filters.chain import FilterChain
from orchestra.filters.tool_wrapper import wrap_tool
from orchestra.runtime import Runtime


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    root = tmp_path / "workspace"
    root.mkdir()
    monkeypatch.setenv("ORCHESTRA_WORKSPACE", str(root))
    return root


def test_new_mapping_and_original_read_grants():
    mapped, dropped = map_claude_tools(["Write", "Edit", "MultiEdit", "Bash", "BashOutput", "KillShell"])
    assert mapped == ["fs_write", "fs_edit", "fs_edit", "shell_run"]
    assert dropped == ["BashOutput", "KillShell"]
    assert set(workspace_tools("box")) == {"fs_read", "fs_list", "fs_glob", "fs_grep"}
    assert all(spec.side_effect.value == "exec" for _, spec in execution_tools().values())


def test_atomic_write_edit_and_exact_match(workspace):
    assert execution.fs_write.invoke({"path": "a.py", "content": "value = 1\n"})["bytes"] == 10
    result = execution.fs_edit.invoke({"path": "a.py", "old": "1", "new": "2"})
    assert "-value = 1" in result["diff"] and "+value = 2" in result["diff"]
    assert (workspace / "a.py").read_text() == "value = 2\n"
    assert execution.fs_edit.invoke({"path": "a.py", "old": "missing", "new": "x"}) == {"error": "edit_no_match"}
    execution.fs_write.invoke({"path": "two", "content": "one one"})
    assert execution.fs_edit.invoke({"path": "two", "old": "one", "new": "two"}) == {"error": "edit_ambiguous"}
    assert execution.fs_edit.invoke({"path": "two", "old": "one", "new": "two", "replace_all": True})["bytes"] == 7


@pytest.mark.parametrize("path", ["../outside", "/tmp/outside", ".env", "x.pem", ".git/x", "a\\b"])
def test_execution_paths_cannot_escape(workspace, path):
    assert execution.fs_write.invoke({"path": path, "content": "x"}) == {"error": "path_not_allowed"}


def test_link_and_binary_targets_are_refused(workspace, tmp_path):
    outside = tmp_path / "outside"
    outside.write_text("preserve")
    (workspace / "link").symlink_to(outside)
    os.link(outside, workspace / "hard")
    for name in ("link", "hard"):
        assert execution.fs_write.invoke({"path": name, "content": "bad"}) == {"error": "path_not_allowed"}
    assert outside.read_text() == "preserve"
    assert execution.fs_write.invoke({"path": "a", "content": "x\x00"}) == {"error": "not_text"}
    assert execution.fs_write.invoke({"path": "a", "content": "x" * 2_000_001}) == {"error": "file_too_large"}


def test_failed_atomic_rename_preserves_original(workspace, monkeypatch):
    (workspace / "a").write_text("original")
    monkeypatch.setattr(os, "rename", lambda *a, **kw: (_ for _ in ()).throw(OSError("synthetic")))
    assert execution.fs_write.invoke({"path": "a", "content": "new"}) == {"error": "cannot_write"}
    assert (workspace / "a").read_text() == "original"
    assert sorted(p.name for p in workspace.iterdir()) == ["a"]


def test_sandbox_off_returns_diff_and_never_writes(workspace):
    original, spec = execution_tools()["fs_write"]
    runtime = Runtime(sandbox_mode="off", security_mode="closed")
    wrapped = wrap_tool(original, spec, FilterChain([]), runtime, agent="implementer", domain="demo")
    output = wrapped.invoke({"path": "a", "content": "preview"})
    output = output.get("data", output)
    assert output["dry_run"] and output["tool"] == "fs_write" and "note" in output and "args" in output
    assert "+preview" in output["diff"]
    assert not list(workspace.iterdir())


@pytest.mark.parametrize("argv", [["sh", "-c", "echo unsafe"], ["/usr/bin/python", "-c", "pass"], ["curl"], []])
def test_shell_rejects_unapproved_names(workspace, argv):
    assert execution.shell_run.invoke({"argv": argv})["error"] in {"command_not_allowed", "command_invalid"}


def python_command(monkeypatch):
    monkeypatch.setattr(execution, "command_path", lambda name: sys.executable)


def test_child_environment_is_fixed_and_output_bounded(workspace, monkeypatch):
    python_command(monkeypatch)
    monkeypatch.setenv("SYNTHETIC_SECRET", "must-not-inherit")
    code = "import os; print(sorted(os.environ)); print('x'*500000); raise SystemExit(7)"
    output = execution.shell_run.invoke({"argv": ["python", "-c", code]})
    assert output["exit_code"] == 7 and not output["timed_out"]
    assert "SYNTHETIC_SECRET" not in output["stdout"] and "must-not-inherit" not in output["stdout"]
    assert output["truncated"] and len(output["stdout"]) <= 100_000


def test_timeout_kills_grandchild_that_ignores_term(workspace, monkeypatch):
    python_command(monkeypatch)
    code = ("import subprocess,sys,time,signal;signal.signal(signal.SIGTERM,signal.SIG_IGN);"
            "p=subprocess.Popen([sys.executable,'-c','import signal,time; signal.signal(signal.SIGTERM,signal.SIG_IGN); time.sleep(60)']);"
            "print(p.pid,flush=True);time.sleep(60)")
    started = time.monotonic()
    output = execution.shell_run.invoke({"argv": ["python", "-c", code], "timeout_s": 1})
    assert output["timed_out"] and time.monotonic() - started < 4
    pid = int(output["stdout"].strip())
    for _ in range(40):
        state = Path(f"/proc/{pid}/stat")
        if not state.exists() or state.read_text().split()[2] == "Z":
            break
        time.sleep(0.025)
    else:
        os.kill(pid, signal.SIGKILL)
        pytest.fail("grandchild survived its process group")


def test_signed_local_worker_executes_write_without_expanding_existing_grants(workspace, tmp_path):
    from orchestra.registry import build_packs, resolve
    from orchestra.org import load_org
    from orchestra.security.capability import CapabilityAuthority
    from orchestra.sandbox.base import ExecRequest, ExecResult
    from orchestra.sandbox.nemoclaw.worker import Worker

    org = load_org("orgs/claude_dev.yaml")
    resolved = resolve(org, build_packs(org.domains, {}))
    assert set(resolved.org.agents["feature-dev/code-explorer"].tools) == set(workspace_tools("orchestra-code"))
    authority = CapabilityAuthority(b"synthetic-test-master-key-material" * 2, {"implementer": {"fs_write"}})
    worker = Worker("orchestra-code", execution_tools(), FilterChain([]), journal=tmp_path / "journal.db",
                    grants={"implementer": {"fs_write"}}, authority=authority)
    request = ExecRequest(sandbox="orchestra-code", tool="fs_write", args={"path": "a", "content": "one"},
                          agent="implementer", idempotency_key="synthetic-write-request")
    request.capability_token = authority.issue(request.model_dump(mode="json", exclude={"local_fn"}))
    result = ExecResult.model_validate_json(worker.handle(request.model_dump_json(exclude={"local_fn"})))
    assert result.ok and (workspace / "a").read_text() == "one"
