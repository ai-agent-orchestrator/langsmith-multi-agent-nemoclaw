"""Explicit bounded workspace upload (or token-owned deletion)."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from orchestra.sandbox.nemoclaw.workspace_cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main("push"))
