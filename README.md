# Standalone LangSmith evaluation

[한국어](README.ko.md) · **English**

Runtime-independent LangSmith evaluation and SDK utilities, consolidated on the **langsmith-evaluation** branch. Security/orchestration/sandbox code is maintained in [ai-security-architecture/nemoclaw-runtime](https://github.com/ai-agent-orchestrator/ai-security-architecture/tree/main/nemoclaw-runtime).

[Implemented evaluation features and commands](docs/LANGSMITH_EVALUATION.md) · [Final implemented release — no design proposals](docs/IMPLEMENTED_FINAL_2026-12-04.md) · [37-control inventory](docs/SECURITY_CONTROLS.md) · [Original branch archive](docs/BRANCH_ARCHIVE_2026-12-04.md)

```bash
python -m pip install -e '.[dev]'
python -m langsmith_eval --out out/evaluation.json
python -m pytest -q
```

The default command evaluates a synthetic local echo target. No hosted SDK experiment, model call or sandbox is started. Use the Python helpers for explicit target/evaluator injection. Reports are masked and owner-only, with overwrite refused. Package dependencies are LangSmith and PyYAML; no orchestration/agent framework is required.
