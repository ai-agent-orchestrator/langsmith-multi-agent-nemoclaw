"""Explicit verification of an existing mock payment sandbox, with no real provider network calls."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from orchestra.sandbox.nemoclaw.payments_check import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
