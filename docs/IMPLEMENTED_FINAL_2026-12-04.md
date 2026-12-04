# Final implemented release — 2026-12-04

This record covers delivered code and measured results. The active security runtime is now in [ai-security-architecture/nemoclaw-runtime](https://github.com/ai-agent-orchestrator/ai-security-architecture/tree/main/nemoclaw-runtime) (repository access required). The original public release is `e670b3c8890449973a572dfa95b8d83bc7c29a89`.

| Delivered component | Implementation retained |
|---|---|
| Reference guards | Nine Python actions: context/risk/input-output policy, PII/PCI masking, generation admission, budget reservation, marketing checks and risk events. 121 tests passed; 22 real NeMo cases excluded. |
| External decision service | Authenticated agent identity, allow/ask/deny, budgets, delegation/repeat limits, kill switch and fail-closed client/server. 83 tests; separate from the orchestration runtime connection. |
| Red-team regression | Dataset extraction/mutations, tool-result cases, manifest hashes and CI gate. 24 tooling tests; 888 evaluated cases with zero ERROR results. |
| Agent runtime | Hierarchical teams, five filter stages, READ/RESERVE/COMMIT/EXEC, message provenance, taint quarantine, capability attenuation, kill/circuit controls. |
| Code sandbox | Owned transfer, bounded path-safe reads, atomic writes/edits, allowed foreground commands, sanitized environments, process-group deadlines and sandbox-off previews. |
| Payment sandbox | Separate capability/approval keys, argument/amount/expiry-bound HMAC approval, durable SQLite/worker journals, mock capture/replay/refusal and indeterminate-result reconciliation. |
| Web sandbox | Separate HTTPS host/L7 allowlist, TLS/redirect/response limits and out-of-list/provider refusals. |
| Plugins and workflows | Pinned/hash-checked vendor inputs, bounded catalogs, host/worker guardrail and hookify, seven-stage feature flow, clarification resume, idempotent edits, platform skills, bounded validated review, ephemeral TODO and optional LSP/CLI. |
| Observation/evaluation/UI | Original 24-feature local LangSmith showcase, masked/closed delivery, parent correlation/fork safety, two backends, 15 scripted scenarios and masked trace/filter/approval views. The complete graph-dependent implementation remains with the security runtime. |
| Deployment and acceptance | CLI/probe lease, doctor/drift, three isolation phases, workspace/deadline/transfer/EXEC/mock payments/web/load/cleanup; fixed private reports and recovery. Image umask/binary identity and restore ownership findings are included. |

**Validation:** the accepted runtime passed **1149 tests / 4 deselected**, static/type/security checks and CI. On 2026-12-04, real code/payments/web quick and default acceptance each passed **14/14 phases**, with no FAIL/INCOMPLETE/SKIP, default load 100 requests / 8 callers / 4 workers, private 0600 reports and zero fixture receipts. Resource configuration was code 2 CPUs/4Gi and payments/web 0.5 CPU/512Mi.

**Measured limits:** red-team blocking was 246/742=33.15%, false positives 2/146=1.37%, with 498 known gaps; the 95% target was not met. Live payments, paid models, hosted LangSmith, real LSP/CLI integration, CPU saturation/OOM and explicit neighbour targets were not exercised. These are not counted as completed live checks.

**Preservation:** 447 tracked release files were imported byte-for-byte with original Git blobs/modes. All 51 original branch heads and reachable history were restored from a verified Git bundle and matched their original SHAs. Original tests, vendor inputs, documents, keys, journals, reports and the local pre-t6 stash were preserved.

| Current location | Contents |
|---|---|
| [Security implementation](https://github.com/ai-agent-orchestrator/ai-security-architecture/tree/main/nemoclaw-runtime) | Full accepted runtime, original tests/dependencies and per-file import manifest |
| [Recoverable branch archive](https://github.com/ai-agent-orchestrator/ai-security-architecture/tree/main/archives/nemoclaw) | Original 51-branch bundle, SHA map and restore instructions; access required |
| [LangSmith evaluation branch](https://github.com/ai-agent-orchestrator/langsmith-multi-agent-nemoclaw/tree/langsmith-evaluation) | Runtime-independent evaluation/SDK utilities, explicit offline execution, masked reports and migration tests |
| [37-control inventory](SECURITY_CONTROLS.md) | Detailed implementation scope and verification evidence for the accepted release |

The original public Git history is retained. This relocation does not rerun acceptance, re-create the deployed boxes, publish private designs, or certify every control as production-complete.
