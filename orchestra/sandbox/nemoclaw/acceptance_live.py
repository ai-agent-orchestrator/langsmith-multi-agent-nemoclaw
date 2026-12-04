"""Live acceptance adapter: fixed commands, explicit prerequisites, and signed worker requests."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import fcntl
import os
from pathlib import Path
import re
import sys
import time
from typing import Any, Iterator
from urllib.parse import urlsplit

from .acceptance import STEPS, Status, finish, marker_status, run_steps
from .acceptance_exercises import exec_check, transfer_check, web_check
from .cli import CLI_LOCK_FD_ENV, _run_bounded, cli_lease

ROOT = Path(__file__).resolve().parents[3]
BOXES = ("orchestra-code", "orchestra-payments", "orchestra-web")


@contextmanager
def suite_lease() -> Iterator[int]:
    """Share the real CLI mutex and the legacy probe lock without changing native NemoClaw locks."""
    with cli_lease(time.monotonic() + 0.2) as inherited:
        path = Path(os.environ.get("TMPDIR") or "/tmp") / "nemoclaw_probe.lock"
        fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            yield inherited
        finally:
            os.close(fd)


def external_lock_busy(home: Path | None = None, *, proc: Path = Path("/proc")) -> bool:
    """Treat any native lifecycle lock as unknown/busy; never clean, rename or kill its owner."""
    home = home or Path.home()
    if Path(os.environ.get("NEMOCLAW_LOCK") or home / ".nemoclaw-portable-host.lock").exists():
        return True
    base = home / ".nemoclaw"
    for directory, folders, files in os.walk(base):
        if len(Path(directory).relative_to(base).parts) >= 6:
            folders[:] = []
        if Path(directory).name == "mcp-lifecycle-locks" and any(name.endswith(".lock") for name in [*folders, *files]):
            return True
    for entry in proc.iterdir():
        if not entry.name.isdecimal():
            continue
        try:
            with (entry / "cmdline").open("rb") as handle:
                arguments = handle.read(8192).split(b"\0")
            if (arguments and os.path.basename(os.fsdecode(arguments[0])) in {"node", "nodejs"}
                    and any(re.search(rb"(?:^|/)nemoclaw(?:\.js)?$", value) for value in arguments[1:3])):
                return True
        except OSError:
            continue
    return False


class LiveChecks:
    """Resolve policy expectations per box; all requests still pass the existing drift/signing layer."""

    def __init__(self, lease_fd: int, *, quick: bool = False, control_host: str = "example.com") -> None:
        self.lease_fd, self.quick, self.control_host = lease_fd, quick, control_host
        self.runners: dict[str, Any] = {}
        self._built: set[str] = set()
        self._states: dict[str, dict] = {}
        self._closed = False
        self.receipts = ROOT / "out/acceptance/.receipts"

    def runner(self, box: str) -> Any:
        """Configuration errors affect that box only, preserving independent code diagnostics."""
        if box in self._built:
            return self.runners.get(box)
        self._built.add(box)
        try:
            from ...org import load_org
            from ...registry import build_packs, resolve
            from .bootstrap import make_runner
            from ...catalog.web_tools import allowed_hosts

            org_name = {"orchestra-code": "claude_dev_full", "orchestra-payments": "concert_payment", "orchestra-web": "web_worker"}[box]
            if box == "orchestra-web" and not allowed_hosts():
                runner = make_runner([], {}, security_mode="closed")
                runner.expected = {box: {}}
            else:
                org = load_org(ROOT / "orgs" / (org_name + ".yaml"))
                resolved = resolve(org, build_packs(org.domains, {}))
                specs = [spec for _, spec in resolved.tools.values() if spec.sandbox_name == box]
                grants = {agent.name: set(agent.tools) for agent in resolved.org.agents.values()}
                runner = make_runner(specs, grants, security_mode="closed")
            self.runners[box] = runner
            return runner
        except Exception:
            return None

    def state(self, box: str) -> dict:
        """Only an explicit not-found signal proves absence; connectivity errors stay unknown."""
        if box not in self._states:
            runner = self.runner(box)
            self._states[box] = runner.status(box) if runner else {"ok": False, "error": "configuration_unavailable"}
        return self._states[box]

    def available(self, box: str) -> Status:
        """Reject drift and distinguish absent/unknown resources without interpreting raw stderr."""
        state = self.state(box)
        if state.get("ok") is True:
            return "PASS"
        if state.get("error") == "policy_drift":
            return "FAIL"
        return "SKIP" if state.get("error") == "sandbox_not_found" else "INCOMPLETE"

    def command(self, script: str, marker: str, *, args: tuple[str, ...] = (), timeout: float = 300) -> Status:
        """Run only an internal fixed script and reduce its bounded stdout to a strict marker."""
        try:
            env = {**os.environ, CLI_LOCK_FD_ENV: str(self.lease_fd), "PYTHONDONTWRITEBYTECODE": "1",
                   "NEMOCLAW_DISABLE_TELEMETRY": "1"}
            result = _run_bounded([sys.executable, "-I", str(ROOT / "scripts" / script), *args], timeout=timeout,
                                  input_text=None, env=env, cwd=str(ROOT))
            return marker_status(result.stdout, result.returncode, marker)
        except Exception:
            return "INCOMPLETE"

    def doctor(self) -> Status:
        """Reuse the existing doctor logic across all three independently declared policy domains."""
        from .diagnostics import diagnose

        checks = self
        class Composite:
            def status(self, box: str) -> dict:
                return checks.state(box)

            @property
            def transport(self) -> Any:
                return self

            def exchange(self, box: str, request: str, timeout: float) -> str:
                runner = checks.runner(box)
                if runner is None or runner.transport is None:
                    raise ValueError("transport_unavailable")
                return runner.transport.exchange(box, request, timeout)
        result = diagnose(Composite())
        return "PASS" if result.get("ok") is True else "FAIL" if any(self.available(box) == "FAIL" for box in BOXES) else "INCOMPLETE"

    def close(self) -> bool:
        """Close only transports this acceptance run created; never terminate another process's worker."""
        if self._closed:
            return True
        good = True
        for runner in self.runners.values():
            try:
                close = getattr(runner.transport, "close", None)
                if callable(close):
                    close()
            except Exception:
                good = False
        self._closed = good
        return good

    def __call__(self, name: str) -> Status:
        """Dispatch the fixed acceptance phase allow-list; user input cannot select a command."""
        if name == "lock":
            if external_lock_busy():
                return "INCOMPLETE"
            result = _run_bounded(["bash", str(ROOT / "scripts/nemoclaw_lock_doctor.sh")], timeout=30,
                                  input_text=None, env=dict(os.environ), cwd=str(ROOT))
            return "PASS" if result.returncode == 0 and not external_lock_busy() else "INCOMPLETE"
        if name == "cleanup":
            return "PASS" if self.close() else "INCOMPLETE"
        if name == "doctor":
            return self.doctor()
        if name == "drift":
            self._states.clear()
            values = [self.available(box) for box in BOXES]
            return "FAIL" if "FAIL" in values else "SKIP" if "SKIP" in values else "PASS" if all(v == "PASS" for v in values) else "INCOMPLETE"
        if name.startswith("isolation_"):
            box = {"isolation_code": "orchestra-code", "isolation_payments": "orchestra-payments", "isolation_web": "orchestra-web"}[name]
        else:
            box = "orchestra-payments" if name == "payments" else "orchestra-web" if name == "web" else "orchestra-code"
        if name == "web":
            from ...catalog.web_tools import allowed_hosts
            if not allowed_hosts():
                return "SKIP"
        available = self.available(box)
        if available != "PASS":
            return available
        runner = self.runner(box)
        if name.startswith("isolation_"):
            inference = urlsplit(os.environ.get("NEMOCLAW_INFERENCE_BASE_URL", "")).hostname or "inference.local"
            args: tuple[str, ...] = ("--dns", "--box", box, "--web-host", self.control_host, "--inference-host", inference)
            pg = os.environ.get("PAYMENT_PROVIDER_HOST")
            if pg and box in {"orchestra-code", "orchestra-web"}:
                args += ("--pg-host", pg)
            return self.command("nemoclaw_isolation_check.py", "ISOLATION", args=args, timeout=900)
        if name in {"workspace", "deadline", "payments"}:
            if name == "payments" and os.environ.get("PAYMENT_PROVIDER", "mock") != "mock":
                return "INCOMPLETE"
            return self.command("nemoclaw_" + name + "_check.py", name.upper(), timeout=300)
        if name in {"transfer", "exec_tools"}:
            from .ssh_launcher import OpenShellSshLauncher
            from .workspace_cli import exchange
            launcher = OpenShellSshLauncher(runner.cli, ssh=os.environ.get("SSH_BIN", "ssh"))
            def transfer(*args: Any) -> Any:
                return exchange(*args, launcher=launcher)
            return transfer_check(runner, transfer, self.receipts) if name == "transfer" else exec_check(runner, transfer, self.receipts)
        if name == "web":
            from ...catalog.web_tools import allowed_hosts
            return web_check(runner, sorted(allowed_hosts()))
        if name == "load":
            if not self.close():
                return "INCOMPLETE"
            args = ("--requests", "3", "--callers", "1", "--workers", "1") if self.quick else ()
            return self.command("nemoclaw_load_check.py", "LOAD", args=args, timeout=900)
        return "INCOMPLETE"


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> Any:
        raise ValueError("acceptance_arguments_invalid")


def main(argv: list[str] | None = None) -> int:
    """Require existing verified SSH deployment; never provision, apply policies or call a paid model."""
    results: dict[str, Any] = dict.fromkeys(STEPS, "INCOMPLETE")
    checks = None
    try:
        parser = _Parser(prog="nemoclaw_acceptance.py", description=__doc__)
        parser.add_argument("--quick", action="store_true", help="reduce load samples only; never skip mandatory phases")
        parser.add_argument("--control-web-host", default="example.com", help="reachable public control host outside every sandbox allow-list")
        args = parser.parse_args(argv)
        from ...catalog.web_tools import canonical_host
        canonical_host(args.control_web_host)
        if os.environ.get("ORCHESTRA_SANDBOX") not in {"nemoclaw", "nemoclaw_staging"}:
            raise ValueError("live_sandbox_mode_required")
        if os.environ.get("NEMOCLAW_TRANSPORT") != "ssh_stream" or os.environ.get("NEMOCLAW_EXEC_VERIFIED") != "1":
            raise ValueError("deployment_unverified")
        with Path(os.environ["ORCHESTRA_CAPABILITY_KEY_FILE"]).open("rb") as handle:
            if not 32 <= len(handle.read(4097)) <= 4096:
                raise ValueError("key_unavailable")
        with suite_lease() as lease_fd:
            checks = LiveChecks(lease_fd, quick=args.quick, control_host=args.control_web_host)
            try:
                results = run_steps(checks)
            finally:
                if not checks.close():
                    results["cleanup"] = "INCOMPLETE"
    except (Exception, KeyboardInterrupt):
        pass
    return finish(results, ROOT / "out/acceptance")
