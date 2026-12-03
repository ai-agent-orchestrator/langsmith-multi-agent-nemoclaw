"""Download only changed allowed workspace files to an empty directory."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from orchestra.sandbox.nemoclaw.workspace_cli import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main("pull"))
