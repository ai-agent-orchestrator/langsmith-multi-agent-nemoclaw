"""Create the OpenShell worker sandbox, give it its key, and probe the persistent worker.

Run inside WSL2 from a checkout with the project installed. Without --yes nothing outside the
staging directory changes; with --yes it creates one new sandbox and writes the host key file if
it is missing. It never changes, rebuilds or deletes an existing sandbox.

    python scripts/nemoclaw_worker_sandbox.py --python-base 'python:3.11-slim@sha256:<digest>'
    python scripts/nemoclaw_worker_sandbox.py --python-base ... --yes
    python scripts/nemoclaw_worker_sandbox.py --python-base ... --cpu 1 --memory 1Gi --yes

--cpu and --memory override per-sandbox defaults. --no-limits explicitly disables those defaults.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import secrets
import shlex
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
# The image's profile settings name this sandbox, so the name is not configurable here.
SANDBOX = "orchestra-code"
DEFAULT_LIMITS = {"orchestra-code": ("2", "4Gi"), "orchestra-payments": ("0.5", "512Mi"),
                  "orchestra-web": ("0.5", "512Mi")}
KEY_PATH = "/sandbox/state/capability.key"
APPROVAL_KEY_PATH = "/sandbox/state/approval.key"
CONTEXT_PATHS = ("nemoclaw/requirements-worker.lock", "orchestra", "domains", "orgs", "third_party")
_BASE_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/:-]{0,200}@sha256:[0-9a-f]{64}")
# The forms OpenShell 0.0.116 accepts, except a bare memory number: it means bytes, so a unit is required.
_CPU_RE = re.compile(r"[0-9]{1,6}m|[0-9]{1,4}(?:\.[0-9]{1,3})?")
_MEMORY_RE = re.compile(r"[0-9]{1,12}(?:Ki|Mi|Gi|Ti|K|M|G|T)")
_INSTALL_KEY = f"umask 077 && cat > {KEY_PATH}.new && chmod 400 {KEY_PATH}.new && mv -f {KEY_PATH}.new {KEY_PATH}"


def stage_context(destination: Path, python_base: str, root: Path = ROOT, *, sandbox: str = SANDBOX, code_org: str | None = None) -> int:
    """Copy only git-tracked image inputs into an empty directory; return the number of files."""
    if code_org is not None and (sandbox != SANDBOX or code_org not in {"claude_dev", "claude_dev_full"}):
        raise ValueError("code_organization_invalid")
    if _BASE_RE.fullmatch(python_base) is None:
        raise ValueError("python base must be an image reference with a sha256 digest")
    if destination.exists() and any(destination.iterdir()):
        raise ValueError("staging directory is not empty")
    listed = subprocess.run(["git", "-C", str(root), "ls-files", "-z", "--", *CONTEXT_PATHS], shell=False,
                            check=True, capture_output=True, timeout=60).stdout
    names = [name for name in listed.decode("utf-8").split("\0") if name]
    if not names:
        raise ValueError("no tracked image inputs found")
    for name in names:
        source, target = root / name, destination / name
        if source.is_symlink() or not source.is_file():
            raise ValueError(f"not a regular file: {name}")
        target.parent.mkdir(parents=True, exist_ok=True)
        # Host umask must not make root-owned image inputs unreadable to the sandbox user.
        for parent in target.parents:
            if parent == destination:
                break
            parent.chmod(0o755)
        shutil.copyfile(source, target)
        target.chmod(0o644)
    if sandbox not in DEFAULT_LIMITS:
        raise ValueError("sandbox_not_supported")
    dockerfile = (root / "nemoclaw" / "Dockerfile.worker").read_text(encoding="utf-8")
    dockerfile = dockerfile.replace("ORCHESTRA_WORKER_SANDBOX=orchestra-code", f"ORCHESTRA_WORKER_SANDBOX={sandbox}")
    if sandbox != SANDBOX:
        organization = "concert_payment" if sandbox == "orchestra-payments" else "web_worker"
        dockerfile = dockerfile.replace("/opt/orchestra/orgs/claude_dev.yaml", f"/opt/orchestra/orgs/{organization}.yaml")
    if sandbox == SANDBOX and code_org is not None:
        dockerfile = dockerfile.replace("/opt/orchestra/orgs/claude_dev.yaml", f"/opt/orchestra/orgs/{code_org}.yaml")
    if sandbox == "orchestra-payments" and os.environ.get("PAYMENT_PROVIDER_HOST"):
        from orchestra.catalog.web_tools import canonical_host

        host = canonical_host(os.environ["PAYMENT_PROVIDER_HOST"])
        lines = dockerfile.splitlines(keepends=True)
        expanded = []
        for line in lines:
            expanded.append(line)
            if "NEMOCLAW_DISABLE_TELEMETRY=1" in line:
                expanded.append(line.replace("NEMOCLAW_DISABLE_TELEMETRY=1", "PAYMENT_PROVIDER_HOST=" + host))
        dockerfile = "".join(expanded)
    if sandbox == "orchestra-web":
        from orchestra.catalog.web_tools import allowed_hosts

        hosts = allowed_hosts()
        if not hosts:
            raise ValueError("web_hosts_required")
        configured = ",".join(sorted(hosts))
        lines = dockerfile.splitlines(keepends=True)
        expanded = []
        for line in lines:
            expanded.append(line)
            if "NEMOCLAW_DISABLE_TELEMETRY=1" in line:
                expanded.append(line.replace("NEMOCLAW_DISABLE_TELEMETRY=1", "ORCHESTRA_WEB_ALLOW_HOSTS=" + configured))
        dockerfile = "".join(expanded)
    if dockerfile.count("\nARG PYTHON_BASE\nFROM ") != 1:
        raise ValueError("unexpected Dockerfile layout")
    (destination / "Dockerfile").write_text(
        dockerfile.replace("\nARG PYTHON_BASE\nFROM ", f"\nARG PYTHON_BASE={python_base}\nFROM "), encoding="utf-8")
    (destination / "Dockerfile").chmod(0o644)
    return len(names) + 1


def _quantity(value: str, pattern: re.Pattern[str], example: str) -> str:
    if pattern.fullmatch(value) is None or not value.strip("0.mKiMGT"):
        raise argparse.ArgumentTypeError(f"expected a value above zero such as {example}")
    return value


def cpu_quantity(value: str) -> str:
    """An argparse type for cores or millicores."""
    return _quantity(value, _CPU_RE, "2, 0.5 or 500m")


def memory_quantity(value: str) -> str:
    """An argparse type for a memory size with its unit."""
    return _quantity(value, _MEMORY_RE, "512Mi, 2Gi or 4G")


def create_command(openshell: str, context: Path, policy: Path, *, cpu: str | None = None,
                   memory: str | None = None, sandbox: str = SANDBOX) -> list[str]:
    """Fixed argv; `sleep infinity` keeps the main process alive because its exit stops the sandbox."""
    limits = [part for flag, value in (("--cpu", cpu), ("--memory", memory)) if value is not None
              for part in (flag, value)]
    return [openshell, "sandbox", "create", "--name", sandbox, "--from", str(context), "--policy", str(policy),
            *limits, "--no-auto-providers", "--no-tty", "--detach", "--", "sleep", "infinity"]


def load_or_create_master_key(path: Path) -> bytes:
    """Read the host master key, creating it with owner-only permissions the first time."""
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(secrets.token_hex(32).encode())
    if path.stat().st_mode & 0o077:
        raise ValueError("the key file is readable by other users; run chmod 600 on it")
    key = path.read_bytes()
    if len(key) < 32:
        raise ValueError("the key file is too short")
    return key


def install_key(launcher: object, key: bytes, *, wait_s: float = 180, pause_s: float = 5, sandbox: str = SANDBOX, remote_path: str = KEY_PATH) -> bool:
    """Write the key over ssh stdin (never argv), retrying while the new sandbox becomes ready."""
    if remote_path not in {KEY_PATH, APPROVAL_KEY_PATH}:
        raise ValueError("invalid_key_destination")
    install_command = _INSTALL_KEY.replace(KEY_PATH, remote_path)
    deadline = time.monotonic() + wait_s
    while True:
        try:
            argv = launcher.argv(sandbox, install_command)  # type: ignore[attr-defined]
            if subprocess.run(argv, shell=False, input=key, capture_output=True, timeout=60).returncode == 0:
                return True
        except (RuntimeError, ValueError, OSError, subprocess.SubprocessError):
            pass
        if time.monotonic() >= deadline:
            return False
        time.sleep(pause_s)


def _probe(launcher: object, sandbox: str = SANDBOX) -> bool:
    from orchestra.sandbox.nemoclaw.persistent import PersistentTransport

    transport = PersistentTransport(launcher, startup_timeout_s=60)  # type: ignore[arg-type]
    try:
        payload = json.dumps({"sandbox": sandbox, "tool": "orchestra_live_probe"})
        for index in range(3):
            started = time.monotonic()
            reply = json.loads(transport.exchange(sandbox, payload, 30))
            print(f"  probe {index + 1}: error={reply.get('error')} ({time.monotonic() - started:.3f}s)")
            if reply.get("error") != "worker_tool_forbidden":
                return False
        return True
    except RuntimeError as error:
        print(f"  probe failed: {error}")
        return False
    finally:
        transport.close()


def main(argv: list[str] | None = None) -> int:
    """Stage the context; with --yes also create the sandbox, install its key and probe the worker."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--python-base", help="reviewed base image, e.g. python:3.11-slim@sha256:<digest>")
    parser.add_argument("--yes", "--run", dest="yes", action="store_true", help="create the sandbox (otherwise only show the plan)")
    parser.add_argument("--probe-only", action="store_true", help="probe an existing worker sandbox")
    parser.add_argument("--key-file", type=Path, default=None,
                        help="host master key (default: $ORCHESTRA_CAPABILITY_KEY_FILE or ~/.config/orchestra/)")
    parser.add_argument("--cpu", type=cpu_quantity, default=None, help="CPU limit for the new sandbox")
    parser.add_argument("--memory", type=memory_quantity, default=None, help="memory limit for the new sandbox")
    parser.add_argument("--box", choices=sorted(DEFAULT_LIMITS), default=SANDBOX)
    parser.add_argument("--org", dest="code_org", choices=["claude_dev", "claude_dev_full"], default=None,
                        help="code worker organization; existing default remains claude_dev")
    parser.add_argument("--print", action="store_true", dest="print_only")
    parser.add_argument("--no-limits", action="store_true")
    args = parser.parse_args(argv)
    if args.code_org is not None and args.box != SANDBOX:
        parser.error("--org applies only to orchestra-code")
    if args.print_only and args.yes:
        parser.error("--print and --run cannot be combined")
    if args.no_limits and (args.cpu or args.memory):
        parser.error("--no-limits cannot be combined with explicit limits")
    if args.probe_only and (args.cpu or args.memory):
        parser.error("limits apply only when a sandbox is created, not with --probe-only")
    sys.path.insert(0, str(ROOT))
    from orchestra.sandbox.nemoclaw.cli import NemoClawCli
    from orchestra.sandbox.nemoclaw.ssh_launcher import OpenShellSshLauncher
    from orchestra.security.capability import derive_sandbox_key
    from orchestra.security.approval_proof import derive_approval_key

    openshell, ssh = os.environ.get("OPENSHELL_BIN", "openshell"), os.environ.get("SSH_BIN", "ssh")
    launcher = OpenShellSshLauncher(NemoClawCli(openshell=openshell, dialect="modern"), ssh=ssh)
    if args.probe_only:
        passed = _probe(launcher, args.box)
        print(f"WORKER_PROBE={'PASS' if passed else 'FAIL'}")
        return 0 if passed else 1
    cpu, memory = DEFAULT_LIMITS[args.box]
    args.cpu = None if args.no_limits else (args.cpu or cpu)
    args.memory = None if args.no_limits else (args.memory or memory)
    policy_name = {"orchestra-code": "policy-worker.yaml", "orchestra-payments": "policy-payments.yaml",
                   "orchestra-web": "policy-web.yaml"}[args.box]
    if not args.python_base:
        if args.yes:
            parser.error("--python-base is required")
        print(f"PLAN box={args.box} policy=nemoclaw/{policy_name}")
        print(f"LIMITS cpu={args.cpu or 'none'} memory={args.memory or 'none'}")
        if args.code_org is not None:
            print(f"ORG name={args.code_org}")
        print("DRY RUN - set --python-base to a reviewed digest-pinned image; --run is required to create.")
        return 0
    key_file = args.key_file or Path(os.environ.get("ORCHESTRA_CAPABILITY_KEY_FILE")
                                     or Path.home() / ".config" / "orchestra" / "capability.key")
    policy = ROOT / "nemoclaw" / policy_name
    with tempfile.TemporaryDirectory(prefix="orchestra-worker-") as directory:
        context = Path(directory)
        try:
            count = stage_context(context, args.python_base, sandbox=args.box, code_org=args.code_org)
        except (ValueError, OSError, subprocess.SubprocessError) as error:
            print(f"FAIL staging: {error}")
            return 1
        command = create_command(openshell, context, policy, cpu=args.cpu, memory=args.memory, sandbox=args.box)
        print(f"staged {count} files")
        print("create:", shlex.join(command))
        print(f"limits: cpu={args.cpu or 'not set'} memory={args.memory or 'not set'}")
        print(f"then: install the derived key at {KEY_PATH} over ssh and probe the worker")
        if not args.yes:
            print("DRY RUN - nothing was created. Add --yes to create the sandbox.")
            return 0
        if shutil.which(openshell) is None or shutil.which(ssh) is None:
            print("FAIL openshell and ssh must both be on PATH")
            return 1
        try:
            master = load_or_create_master_key(key_file)
            subprocess.run(command, shell=False, check=True, timeout=1800)
            if not install_key(launcher, derive_sandbox_key(master, args.box), sandbox=args.box):
                print("FAIL could not install the key; the sandbox exists but the worker cannot start")
                print(f"remove with: {openshell} sandbox delete {args.box}")
                return 1
            if args.box == "orchestra-payments" and not install_key(
                    launcher, derive_approval_key(master, args.box), sandbox=args.box, remote_path=APPROVAL_KEY_PATH):
                print("FAIL could not install the approval verification key")
                return 1
        except (ValueError, OSError, subprocess.SubprocessError, RuntimeError) as error:
            # Messages here come from argument lists and fixed codes; key bytes are only ever stdin.
            print(f"FAIL {type(error).__name__}: {error}")
            return 1
    print("key installed")
    passed = _probe(launcher, args.box)
    print(f"WORKER_PROBE={'PASS' if passed else 'FAIL'}")
    print(f"remove with: {openshell} sandbox delete {args.box}")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
