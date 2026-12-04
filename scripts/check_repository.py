"""Validate the documentation/evaluation repository after security-runtime relocation."""
from pathlib import Path
import json
import re
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
layout = json.loads((ROOT / "REPOSITORY_LAYOUT.json").read_text())
assert layout["mode"] in {"documentation", "evaluation"}
assert layout["security_source_commit"] == "e670b3c8890449973a572dfa95b8d83bc7c29a89"
for name in ("orchestra", "domains", "travel_planner", "orgs", "third_party", "nemoclaw/Dockerfile.worker"):
    path = ROOT / name
    if path.is_dir():
        assert all(p.is_dir() or p.suffix == ".pyc" and "__pycache__" in p.parts for p in path.rglob("*")), name
    else:
        assert not path.exists(), name
doc = (ROOT / "docs/SECURITY_CONTROLS.md").read_text()
rows = [line for line in doc.splitlines() if re.match(r"^\| \d+ \|", line)]
assert len(rows) == 37
assert [int(line.split("|")[1]) for line in rows] == list(range(1, 38))
if layout["mode"] == "documentation":
    block = (ROOT / "README.md").read_text().split("<!-- security-controls:start -->", 1)[1].split("<!-- security-controls:end -->", 1)[0]
    assert doc.split("\n\n", 1)[1] in block
else:
    assert (ROOT / "langsmith_eval/evals.py").is_file()
    assert not (ROOT / "langsmith_eval/worker.py").exists()
for path in [ROOT / "README.md", ROOT / "README.ko.md", *ROOT.glob("docs/**/*.md"), ROOT / "nemoclaw/README.md"]:
    for target in re.findall(r"\]\(([^)]+)\)", path.read_text()):
        parsed = urlsplit(target)
        if parsed.scheme or target.startswith("#"):
            continue
        local = unquote(target.split("#", 1)[0])
        assert (path.parent / local).exists(), (str(path.relative_to(ROOT)), target)
assert (ROOT / "docs/IMPLEMENTED_FINAL_2026-12-04.md").is_file()
print("REPOSITORY_LAYOUT=PASS mode=" + layout["mode"] + " controls=37 links=PASS security_runtime=RELOCATED")
