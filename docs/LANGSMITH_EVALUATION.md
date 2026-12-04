# Standalone LangSmith evaluation — implemented utilities

The [langsmith-evaluation branch](https://github.com/ai-agent-orchestrator/langsmith-multi-agent-nemoclaw/tree/langsmith-evaluation) extracts the runtime-independent evaluation/SDK utilities from accepted release e670b3c. The full orchestration graph, filters, sandbox execution, signed payment checks, vendor inputs and original 1149-test suite are maintained in [ai-security-architecture/nemoclaw-runtime](https://github.com/ai-agent-orchestrator/ai-security-architecture/tree/main/nemoclaw-runtime), with the 51-branch archive. Those runtime modules are not dependencies of this package.

This document is also kept on public main so the implemented evaluation summary can be read without switching branches. Code lives on the evaluation branch.

## Run locally

```bash
git switch langsmith-evaluation
python -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[dev]'
python scripts/check_repository.py
ruff check .
mypy langsmith_eval
pytest -q
python -m langsmith_eval --out out/evaluation.json
```

The CLI runs a synthetic echo target in process, writes a masked 0600 JSON report and refuses to overwrite an existing file. It does not run an agent graph, hosted experiment or paid model. Use `--examples examples.json` for local rows shaped as `{"inputs":{"answer":"expected"},"outputs":{"answer":"expected"}}`. In Python, `sdk_evaluate(target, examples, evaluators)` accepts your explicit target and graders.

## Included implementation

| Area | Delivered helpers |
|---|---|
| Local evaluation | Runtime-independent local examples and `(outputs, reference_outputs)` evaluators; no implicit SDK experiment upload; ambient SDK tracing suppressed offline |
| Deterministic scores | Ordered trajectory match, schema validity, expected block comparison, PII leak check, latency budget and pass-rate summary |
| Data and feedback | Explicit YAML example conversion, low-feedback run conversion, dataset upload/tag helpers, feedback/token helpers and annotation queue routing |
| SDK boundary | SafeClient masked/closed behavior, local API capability checks, fixed failure fallbacks and blocked implicit public sharing |
| Tracing | Generic context/span and distributed correlation helpers, without runtime/service/filter instrumentation |
| Reports | Node latency/token/error aggregation, HTML escaping, masked prompt samples and explicit model-price estimates |
| Comparison/judges | Explicit injected comparators/judges; unavailable when absent; hosted comparison/evaluation require an explicit open client |
| Local SDK support | Loopback capture server and mutation-recording OfflineClient; records are not claims of cloud execution |

Offline evaluation itself does not invoke hosted SDK experiments. Supplied target/judge callables remain caller code and can have their own I/O. Hosted LangSmith operations are explicit Python API calls; this consolidation did not execute them. Existing ORCHESTRA_SECURITY_MODE/ORCHESTRA_PRICE_TABLE environment names remain compatibility inputs, not a dependency on the security runtime.

## Extraction and verification

[EVALUATION_PROVENANCE.json](https://github.com/ai-agent-orchestrator/langsmith-multi-agent-nemoclaw/blob/langsmith-evaluation/EVALUATION_PROVENANCE.json) lists copied/adapted modules and their source commit. Adaptations remove graph/payment/vendor coupling, supply packaged synthetic data, and expose only generic tracing/explicit judging. The graph-bound payment safety evaluator and the original 24-feature showcase remain intact in the private runtime.

Migration tests cover runtime-import independence, offline/closed zero traffic, masking on actual loopback SDK wire, dataset conversion/recording, deterministic scores, explicit judge behavior, HTML escaping and CLI failure/non-overwrite/file modes. Earlier loop-eval task notes remain separate historical documents; their proposed features are not counted as implemented here.
