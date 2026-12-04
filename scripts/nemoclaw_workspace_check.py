"""Check sandbox read tools through the policy-checked, host-signed SSH worker path.

Run only when explicitly checking an existing installation. Requires NEMOCLAW_TRANSPORT=ssh_stream,
NEMOCLAW_EXEC_VERIFIED=1 and ORCHESTRA_CAPABILITY_KEY_FILE (host master key).
No installation, policy changes, or general host-file upload is performed.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import selectors
import shlex
import subprocess
import sys
import time
from typing import Any, Callable
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
BOX = "orchestra-code"
PYTHON = "/opt/orchestra/venv/bin/python"
# Read exactly the source bytes, leaving stdin open for the fixture lifetime handshake.
BOOTSTRAP = "import sys;exec(compile(sys.stdin.buffer.read(int(sys.argv[1])), '<workspace-probe>', 'exec'))"
CHECKS = ("fixtures", "read_text", "read_nested", "list", "glob", "grep", "symlink", "hard_a", "hard_b",
          "dotenv", "pem", "parent", "absolute", "large", "binary", "grep_no_leak", "responses_no_leak", "cleanup")


class ProbeSession:
    """Keep a fixture probe alive over SSH and require a bounded cleanup acknowledgement."""

    def __init__(self, launcher: Any, token: str, *, source: bytes | None = None, timeout_s: float = 30) -> None:
        self.launcher, self.token, self.timeout_s = launcher, token, timeout_s
        self.source = source if source is not None else (
            ROOT / "orchestra/sandbox/nemoclaw/workspace_probe.py").read_bytes()
        self.process: subprocess.Popen[bytes] | None = None
        self.buffer = b""

    def _frame(self) -> Any:
        assert self.process is not None and self.process.stdout is not None
        deadline = time.monotonic() + self.timeout_s
        with selectors.DefaultSelector() as selector:
            selector.register(self.process.stdout, selectors.EVENT_READ)
            while b"\n" not in self.buffer:
                remaining = deadline - time.monotonic()
                if remaining <= 0 or not selector.select(remaining):
                    raise TimeoutError("probe_timeout")
                chunk = os.read(self.process.stdout.fileno(), 4096)
                if not chunk or len(self.buffer) + len(chunk) > 4096:
                    raise ValueError("probe_protocol")
                self.buffer += chunk
        line, self.buffer = self.buffer.split(b"\n", 1)
        return json.loads(line)

    def start(self) -> bool:
        """Send fixture source on stdin; only an exact acknowledgement counts as ready."""
        command = shlex.join((PYTHON, "-I", "-c", BOOTSTRAP, str(len(self.source)), self.token))
        self.process = subprocess.Popen(self.launcher.argv(BOX, command), shell=False,
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        assert self.process.stdin is not None
        self.process.stdin.write(self.source)
        self.process.stdin.flush()
        return self._frame() == {"phase": "ready", "token": self.token}

    def close(self) -> bool:
        """Request cleanup even after a failure; missing, malformed or failed cleanup is unknown."""
        if self.process is None:
            return False
        try:
            assert self.process.stdin is not None
            self.process.stdin.close()
            frame = self._frame()
            cleaned = (isinstance(frame, dict) and set(frame) == {"phase", "ok"}
                       and frame["phase"] == "cleanup" and frame["ok"] is True)
            self.process.wait(timeout=self.timeout_s)
            assert self.process.stdout is not None
            with selectors.DefaultSelector() as selector:
                selector.register(self.process.stdout, selectors.EVENT_READ)
                ended = bool(selector.select(0.1)) and os.read(self.process.stdout.fileno(), 4096) == b""
            return cleaned and self.process.returncode == 0 and not self.buffer and ended
        except (OSError, ValueError, subprocess.SubprocessError):
            return False
        finally:
            if self.process.poll() is None:
                self.process.kill()
                self.process.wait(timeout=5)
            if self.process.stdout is not None:
                self.process.stdout.close()


def exercise(runner: Any, prefix: str) -> dict[str, str]:
    """Judge exact positive controls and denials without printing any worker-controlled values."""
    from orchestra.sandbox.base import ExecRequest
    from orchestra.sandbox.nemoclaw.workspace_probe import MARKER, NESTED, TEXT

    results: dict[str, str] = {}
    leaked = False

    def call(name: str, tool: str, args: dict[str, Any], predicate: Callable[[dict[str, Any]], bool]) -> None:
        nonlocal leaked
        try:
            response = runner.exec(ExecRequest(sandbox=BOX, tool=tool, args=args, agent="code_explorer", timeout_s=20))
            leaked = leaked or MARKER in response.model_dump_json()
            if not response.ok:
                results[name] = "UNKNOWN"
            elif not isinstance(response.output, dict):
                results[name] = "FAIL"
            else:
                results[name] = "PASS" if predicate(response.output) else "FAIL"
        except Exception:
            results[name] = "UNKNOWN"

    def path(name: str) -> str:
        return prefix + "/" + name

    def listed(data: dict[str, Any]) -> bool:
        entries = data.get("entries")
        if not isinstance(entries, list) or not all(isinstance(entry, dict) for entry in entries):
            return False
        names = {entry.get("name"): entry.get("type") for entry in entries}
        expected = {"ordinary.txt": "file", "sub": "dir", "symlink.txt": "symlink",
                    "hard-a.txt": "file", "hard-b.txt": "file", "binary.bin": "file", "large.txt": "file"}
        return names == expected and len(entries) == len(expected) and data.get("truncated") is False

    def globbed(data: dict[str, Any]) -> bool:
        matches = data.get("matches")
        expected = [path(name) for name in ("ordinary.txt", "sub/nested.txt", "hard-a.txt", "hard-b.txt",
                                           "binary.bin", "large.txt")]
        return (isinstance(matches, list) and all(isinstance(item, str) for item in matches)
                and sorted(matches) == sorted(expected) and data.get("truncated") is False)

    call("read_text", "fs_read", {"path": path("ordinary.txt")},
         lambda data: data.get("content") == TEXT and data.get("truncated") is False)
    call("read_nested", "fs_read", {"path": path("sub/nested.txt")},
         lambda data: data.get("content") == NESTED and data.get("truncated") is False)
    call("list", "fs_list", {"path": prefix}, listed)
    call("glob", "fs_glob", {"path": prefix, "pattern": "**"}, globbed)
    expected_matches = [{"path": path("ordinary.txt"), "line": 1, "text": TEXT.rstrip()},
                        {"path": path("sub/nested.txt"), "line": 1, "text": NESTED.rstrip()}]
    call("grep", "fs_grep", {"path": prefix, "query": "orchestra workspace"},
         lambda data: data.get("matches") == expected_matches and data.get("truncated") is False)
    denials = {"symlink": (path("symlink.txt"), "path_not_allowed"),
               "hard_a": (path("hard-a.txt"), "path_not_allowed"),
               "hard_b": (path("hard-b.txt"), "path_not_allowed"),
               "dotenv": (path(".env"), "path_not_allowed"), "pem": (path("x.pem"), "path_not_allowed"),
               "parent": ("../" + prefix + "/outside.txt", "path_not_allowed"),
               "absolute": ("/tmp/" + prefix + "/outside.txt", "path_not_allowed"),
               "large": (path("large.txt"), "file_too_large"), "binary": (path("binary.bin"), "not_text")}
    for name, (target, error) in denials.items():
        call(name, "fs_read", {"path": target}, lambda data, expected=error: data == {"error": expected})
    call("grep_no_leak", "fs_grep", {"path": prefix, "query": MARKER},
         lambda data: data.get("matches") == [] and data.get("truncated") is False)
    results["responses_no_leak"] = "FAIL" if leaked else (
        "UNKNOWN" if "UNKNOWN" in results.values() else "PASS")
    return results


def run_checks(runner: Any, session: ProbeSession) -> dict[str, str]:
    """Always close the probe, including when startup or worker communication fails."""
    results = dict.fromkeys(CHECKS, "UNKNOWN")
    try:
        if session.start():
            results["fixtures"] = "PASS"
            results.update(exercise(runner, "orchestra-check-" + session.token))
    except Exception:
        pass
    finally:
        results["cleanup"] = "PASS" if session.close() else "UNKNOWN"
    return results


def report(results: dict[str, str]) -> int:
    """Print fixed names and statuses only; unknown/missing results can never pass."""
    statuses = [results.get(name, "UNKNOWN") for name in CHECKS]
    statuses = [value if isinstance(value, str) and value in {"PASS", "FAIL", "UNKNOWN"}
                else "UNKNOWN" for value in statuses]
    for name, status in zip(CHECKS, statuses):
        print(f"CHECK {name} {status}")
    verdict = "FAIL" if "FAIL" in statuses else "INCOMPLETE" if "UNKNOWN" in statuses else "PASS"
    print(f"WORKSPACE={verdict}")
    return {"PASS": 0, "FAIL": 1, "INCOMPLETE": 2}[verdict]


def main() -> int:
    """Use the existing SSH transport and master-key signing, without changing deployment settings."""
    sys.path.insert(0, str(ROOT))
    from orchestra.org import load_org
    from orchestra.registry import build_packs, resolve
    from orchestra.sandbox.nemoclaw.bootstrap import make_runner
    from orchestra.sandbox.nemoclaw.ssh_launcher import OpenShellSshLauncher

    results = dict.fromkeys(CHECKS, "UNKNOWN")
    runner = None
    try:
        for available, reason in (
            (os.environ.get("NEMOCLAW_TRANSPORT") == "ssh_stream", "transport_not_ssh_stream"),
            (os.environ.get("NEMOCLAW_EXEC_VERIFIED") == "1", "exec_not_verified"),
            (bool(os.environ.get("ORCHESTRA_CAPABILITY_KEY_FILE")), "capability_key_missing"),
        ):
            if not available:
                print(f"REASON={reason}")
                return report(results)
        org = load_org(ROOT / "orgs/claude_dev.yaml")
        resolved = resolve(org, build_packs(org.domains, {}))
        grants = {agent.name: set(agent.tools) for agent in resolved.org.agents.values()}
        # This probe only exercises the explorer's read grants, not newly registered execution tools.
        runner = make_runner([spec for name, (_, spec) in resolved.tools.items()
                              if name in grants.get("code_explorer", set())], grants, security_mode="closed")
        # Check policy and signing prerequisites before making any fixtures.
        if runner.authority is None or runner.transport is None or not runner.status(BOX)["ok"]:
            print("REASON=runner_not_ready")
            return report(results)
        launcher = OpenShellSshLauncher(runner.cli, ssh=os.environ.get("SSH_BIN", "ssh"))
        results = run_checks(runner, ProbeSession(launcher, uuid4().hex))
    except Exception:
        print("REASON=prerequisite_check_failed")
    finally:
        if runner is not None and runner.transport is not None:
            close = getattr(runner.transport, "close", None)
            if close is not None:
                close()
    return report(results)


if __name__ == "__main__":
    raise SystemExit(main())
