"""Run a synthetic local echo evaluation without hosted SDK or model calls."""
import argparse
import json
import os
from pathlib import Path
from .evals import sdk_evaluate
from .masking import mask_any
from .evaluators import pass_rate

def main(argv=None):
    """Write masked local results; refuse invalid input and overwriting an existing artifact."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--examples", type=Path)
    parser.add_argument("--out", type=Path, default=Path("out/evaluation.json"))
    args = parser.parse_args(argv)
    try:
        examples = json.loads(args.examples.read_text()) if args.examples else [{"inputs": {"answer": "synthetic"}, "outputs": {"answer": "synthetic"}}]
        if not isinstance(examples, list) or not examples or any(not isinstance(row, dict) or not isinstance(row.get("inputs"), dict) or not isinstance(row.get("outputs"), dict) for row in examples):
            raise ValueError("examples_invalid")
        rows = sdk_evaluate(lambda value: {"answer": value.get("answer")}, examples, [lambda output, reference: {"key": "exact", "score": float(output == reference)}])
        report = mask_any({"offline": True, "target": "synthetic_echo", "sdk_executed": False, "pass_rate": pass_rate(score["score"] for row in rows for score in row["scores"]), "rows": rows})
        args.out.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(args.out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as output:
            json.dump(report, output, ensure_ascii=False, indent=2)
        print("EVALUATION=PASS" if report["pass_rate"] == 1 else "EVALUATION=FAIL")
        return 0 if report["pass_rate"] == 1 else 1
    except (OSError, ValueError, KeyError, TypeError):
        print("EVALUATION=CONFIG_ERROR")
        return 2

if __name__ == "__main__":
    raise SystemExit(main())
