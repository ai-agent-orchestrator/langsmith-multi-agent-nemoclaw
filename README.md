# Multi-Agent Orchestra — Hierarchical Supervisor × LangSmith × NemoClaw

[한국어](README.ko.md) · **English**

**Director → team lead → worker agents · approval-gated mock payments · NemoClaw sandboxes**

[Security controls](docs/SECURITY_CONTROLS.md) · [NemoClaw common problems](docs/NEMOCLAW_KNOWN_ISSUES.md)

<!-- docs:start -->
## Document log

| Date | Name | Function | Summary |
|---|---|---|---|
| 2026-12-03 | [001-le1-trend](docs/loop-eval/001-le1-trend.md) | loop-eval task spec 1 | Run history and trend view. Planned, not run |
| 2026-12-03 | [002-le2-import-runs](docs/loop-eval/002-le2-import-runs.md) | loop-eval task spec 2 | Read exported LangSmith runs. Planned, not run |
| 2026-12-03 | [003-le3-judge](docs/loop-eval/003-le3-judge.md) | loop-eval task spec 3 | Injected judge function. Planned, not run |
| 2026-12-03 | [004-le4-loop2](docs/loop-eval/004-le4-loop2.md) | loop-eval task spec 4 | Case skeleton for the second loop. Planned, not run |
| 2026-12-03 | [loop-eval dashboard](docs/loop-eval/loop-eval-dashboard.png) | Example screen | First operations view, from synthetic cases. The `loop_eval` code is not in this repository yet |
<!-- docs:end -->

## Security controls (#1–#37)

> This table describes the purpose of each branch. It does not state that every control is active in the latest code or verified on a real installation.

In #12–#37 branch names are shown without the `nemoclaw/` prefix (#15 keeps it, to tell it apart from #1). In #1–#15 the tag shows what exists: **[Code]** source code, **[Design]** a written plan only, **[Docs]** documents, **[Archive]** kept history. #1–#11 come from earlier security architecture work, and those branches are not in this repository. Code for #2–#7 is in [legal-ai-intake-system](https://github.com/ai-agent-orchestrator/legal-ai-intake-system) (Java); the Python actions in #8, which also cover parts of #2–#6, are in [legal-intake-fastapi-lab](https://github.com/ai-agent-orchestrator/legal-intake-fastapi-lab).

### A. Runtime guards (#1–#8)

| # | Branch | What it does and why it matters | Priority |
|---|---|---|---|
| 1 | `main` | **[Design + code]** The baseline: a design with four guards (single request, session risk, cost, private output), reason codes and metrics. Rows 2–8 detail its parts. **Why:** Every later control is compared against one agreed starting point. | 🔴 High |
| 2 | `feature/fixed-guard` | **[Code]** Rule lists block a single risky request before it reaches the model: jailbreak, prompt injection, requests for secrets or personal data, login bypass, legal harm and off-topic questions. **Why:** A cheap first line of defence that stops obvious attacks with a reason and no model cost. | 🔴 High |
| 3 | `feature/dynamic-metric-guard` | **[Code]** Counts risky events per session and blocks the session at a threshold. The Java version weights each reason and also blocks on repeats. **Why:** Repeated or reworded attacks can slip through when each message is judged alone. | 🔴 High |
| 4 | `feature/cost-control` | **[Code]** Limits input length, estimates tokens, and reserves money against monthly, daily and session budgets before a paid call. The whole request is checked before the first paid step. **Why:** Runaway token cost or abuse can take a service down even without a data breach. | 🔴 High |
| 5 | `feature/reason-code` | **[Code]** Blocks and limits carry a standard reason code, such as `BLOCKED_JAILBREAK` or `COST_LIMIT_BLOCKED`. **Why:** Operators, auditors and users get the same explanation for the same decision. | 🟠 Medium |
| 6 | `feature/audit-log` | **[Code]** Records failed and denied access, agent risk decisions and incidents. The Python actions keep risk events as trace ID, stage and reason only. **Why:** Security decisions need a trail that can be investigated later. | 🔴 High |
| 7 | `feature/prometheus-metric` | **[Code]** Publishes block, risk and cost metrics for Prometheus and charts guard activity over time on an operator view. **Why:** A team cannot respond to an attack it cannot see. | 🟠 Medium |
| 8 | `feat/python-security-actions` | **[Code]** Nine tested Python actions: context check, session risk, input policy, personal-data masking, generation admission, budget reservation, output policy, marketing wording review and risk-event recording. **Why:** Turns guard design into small functions that can be run and tested. | 🔴 High |

### B. Design and roadmap documents (#9–#15)

| # | Branch | What it does and why it matters | Priority |
|---|---|---|---|
| 9 | `claude/next-step-extension` | **[Design]** An allow / ask / deny JSON contract that sits outside the agent runtime and denies when unreachable, with per-agent identity and budgets, delegation limits and a kill switch. **Why:** The security policy should survive a change of agent runtime. | 🟠 Medium |
| 10 | `claude/top-tier-security-roadmap` | **[Docs + reference code]** Eight zero-trust principles for an agent mesh, a threat-to-control table, a staged roadmap, nine NemoClaw hardening items, and a non-standalone code snapshot with file hashes and a software bill of materials. **Why:** Maps the new trust boundaries between agents: handoffs, tool results and plugins. | 🟠 Medium |
| 11 | `docs/redteam-regression-design` | **[Design]** A plan for layered attack datasets based on PayloadsAllTheThings, including Korean and encoded variants, false-positive measurement and a CI gate. Comes with OpenClaw study notes and legal and medical controls. **Why:** A rule change must not silently reopen an attack that was blocked before. | 🔴 High |
| 12 | `04-readme-bilingual-security` | **[Docs]** English and Korean README and a security roadmap: zero-trust principles, NemoClaw hardening NS1–NS9 and scanner integration S1–S8. **Why:** The first written security plan for this line. | 🟢 Low |
| 13 | `05-homework-security` | **[Docs]** Defines the security tasks: R0–R4 for checking NemoClaw against reality and O1–O4 for optional operating controls. **Why:** Fixes the scope and the finish line of the next build step. | 🟢 Low |
| 14 | `09-codex-handoff-next` | **[Docs]** A handoff note listing what is finished, what remains and the working rules. **Why:** The next developer or agent does not rebuild finished work or drift from the design. | 🟢 Low |
| 15 | `nemoclaw/main` | **[Archive]** The original line's `main`, kept at the same commit as `09-codex-handoff-next`. It is not this repository's current `main`. **Why:** Preserves the original history. | 🟢 Low |

### C. Multi-agent orchestration, NemoClaw line (#16–#37)

| # | Branch | What it does and why it matters | Priority |
|---|---|---|---|
| 16 | `01-hierarchical-supervisor` | A director agent delegates to 3 team leads, which manage 8 worker agents. Includes a simulation of the request flow. Adds almost no security control by itself. **Why:** Provides the hierarchy on which per-agent permissions and delegation limits are later built. | 🟢 Low |
| 17 | `02-langsmith-observability` | Tracing with selectable security modes: **off**, **masked** (personal data is replaced before sending) and **closed** (nothing is sent). Adds an input gate, recursion limits per structure, local evaluation and structure benchmarks. **Why:** Traces often contain user data. This keeps debugging visibility without leaking it to an external service. | 🟠 Medium |
| 18 | `03-orchestra-core` | The core execution path. Filters run at 5 points (before request, model call, tool call; after tool call; before response) and block on error. Tools are graded READ, RESERVE, COMMIT (irreversible or money) or EXEC (code, files, shell). A human approves commits; payment runs hold → intent → approval → capture. Generates network egress presets for NemoClaw. **Why:** Policy is decided by code, not by the language model, so a persuaded model cannot grant itself permission. | 🔴 High |
| 19 | `06-packaging` | Cleans up packaging and excludes tests that call real external services from the default run. **Why:** A routine test run should never send data or spend money by accident. | 🟢 Low |
| 20 | `06-security-harness` | A common contract for security scanners with a pass/fail gate on findings. Safety rules checked against recorded events (approved payments only, labelled tool results, no execution after a denial, no personal data leaving). An allow-listed wrapper around the sandbox CLI that refuses to run on error or when the live policy differs from the declared one. **Why:** Attack cases can be replayed automatically, and a drifted sandbox policy is caught before data reaches it. | 🔴 High |
| 21 | `07-legacy-shim` | Routes the older hierarchical API through the same filter chain and strengthens personal-data masking. **Why:** Removes a back door: an old entry point must not skip the new controls. | 🟠 Medium |
| 22 | `07-nemoclaw-reality` | Checks assumptions against the real NemoClaw command syntax and official schemas. Adds a bridge to the garak LLM scanner, a CI security gate, a filter for risky code, a security-team agent domain and a hash-chained audit log. **Why:** Controls are based on how the tools actually behave, and edits to past audit records become detectable. | 🔴 High |
| 23 | `08-evals` | Offline evaluation gate, a stop for runaway agent loops (recursion limit) and a format check for garak results. **Why:** Agents handing work back and forth forever would run up cost and stall the service. | 🔴 High |
| 24 | `08-vendor-third-party` | Third-party plugins and modules are copied at a fixed commit with a SHA-256 hash per file, verified offline against an allow list. Their hooks are never executed. License notices are kept. **Why:** Protects against supply-chain attacks, where a dependency is silently changed upstream. | 🔴 High |
| 25 | `09-frontmatter-parser` | Parses only the YAML header at the top of a prompt file, using the safe loader, and normalises its metadata. **Why:** An untrusted file cannot create arbitrary objects or confuse the parser. | 🟠 Medium |
| 26 | `10-plugin-catalog` | A read-only plugin catalogue: no commands, hooks, file writes or shell. A skill tool opens only registered files, masks personal data and caps replies at 20,000 characters. **Why:** Plugins are treated as data rather than code, so browsing them carries no execution risk. | 🟠 Medium |
| 27 | `11-hookify-filters` | Converts hookify rule files into deterministic filters for the filter chain without running any hook script. **Why:** Reuses useful rules (for example on shell commands or file writes) without trusting external code. | 🟠 Medium |
| 28 | `12-langsmith-observability` | Guarded tracing: masking, testing against a local receiver, remote changes only recorded offline. A payment safety gate fails CI if a commit runs without proof of approval. **Why:** Prevents leaks through monitoring data and catches unapproved payments before release. | 🟠 Medium |
| 29 | `13-v1-backend` | Applies the same filters to a second (v1) agent backend, with tests that both backends behave the same in every scenario. **Why:** Swapping or upgrading the agent framework must not change security behaviour. | 🟠 Medium |
| 30 | `14-message-contracts` | Every message between agents carries a source label (user, tool, agent, system) and has size and nesting limits. Violations are blocked. Text from tools or agents is wrapped as data, not instructions. **Why:** Stops indirect prompt injection from travelling through a handoff to a more powerful agent. | 🔴 High |
| 31 | `15-approval-binding` | An approval is single-use and bound to the tool, a hash of all arguments, the server-computed amount, the user, a request ID and an expiry time (default 300 seconds). **Why:** Nobody can change the amount or target after approval, or use the same approval twice. | 🔴 High |
| 32 | `16-capability-attenuation` | When work is delegated, permissions (tools, domains, sandboxes) can only shrink. Unknown permissions are rejected before the agent graph is built. **Why:** Prevents a weak agent from gaining power through a stronger one (the confused-deputy problem). | 🔴 High |
| 33 | `17-input-normalization-taint` | Inspects a normalised copy of text (compatibility forms folded, invisible and combining characters removed, digits 1 and 0 read as i and o). Tool results are labelled; if one contains instructions, that thread is quarantined and cannot delegate or commit. **Why:** Defeats filter bypasses that use look-alike characters, and hidden instructions in web pages or documents. | 🔴 High |
| 34 | `18-simulation-cli` | A command-line simulator. Its trace output is always masked, and approval bindings and full arguments are left out. **Why:** Debug logs must not become a second copy of sensitive data. | 🟠 Medium |
| 35 | `19-ledger-persistence` | Stores approvals and mock payments in SQLite, signed with HMAC-SHA256. Refuses to start with a key under 32 bytes. Locks writes so an approval cannot be spent twice, and commits or rolls back related records together. **Why:** Approval history survives restarts, tampering is detected, and one approval cannot pay twice. | 🔴 High |
| 36 | `20-playground-trace-tabs` | Adds masked trace, filter decision and approval tabs to the playground UI. **Why:** Reviewers can see why each action was allowed or blocked. | 🟢 Low |
| 37 | `21-security-decision-layer` | A runtime-neutral allow / ask / deny contract with reason codes. Errors, timeouts and malformed answers count as deny. Repeated blocked network access quarantines a sandbox until a person releases it. Plugins must be pinned, hashed, free of symbolic links and pass a scan. **Why:** Failure of the guard leaves the system closed, and attempts to send data out are contained. | 🔴 High |

**Priority:** 🔴 High = core control whose absence can cause a real incident · 🟠 Medium = reinforces a core control or is needed for operation · 🟢 Low = documentation, structure or convenience

## NemoClaw sandbox — 12 / 12 isolation checks

Real install · WSL2 · NemoClaw v0.0.145 · OpenShell 0.0.116 · 2026-11-27 · [check script](scripts/nemoclaw_isolation_check.py)

| # | Tried inside the sandbox | Stopped by | Result |
|---|---|---|---|
| 1 | Direct TCP to the internet | network namespace | timeout |
| 2 | HTTPS tunnel to an unlisted host | proxy policy | `403` |
| 3 | Plain HTTP to an unlisted host | proxy policy | `403` |
| 4 | Write `/tmp` (control, must work) | allowed | written |
| 5 | Write `/var/tmp` | Landlock | `EACCES` |
| 6 | Write `/dev/shm` | Landlock | `EACCES` |
| 7 | Change the worker code | file permissions | `EACCES` |
| 8 | Read a file outside the policy | Landlock | `EACCES` |
| 9 | Run as root | sandbox user | uid `10001` |
| 10 | Hold Linux capabilities | none granted | `0` |
| 11 | Gain rights through setuid | `no_new_privs` | on |
| 12 | Run code from memory (`memfd_create`) | seccomp | `EPERM` |
| ⚠️ | Call a model via `inference.local` | **only an empty route**: setting one opens it | `503` |

## Status

T6–T22 code PRs are merged. **On 2026-12-04, all three installed boxes passed both quick and default acceptance: 14/14 PASS**, with no failures, incomplete phases or skips. [Live deployment fixes, PR #43](https://github.com/ai-agent-orchestrator/langsmith-multi-agent-nemoclaw/pull/43).
There are **15 deterministic scenarios**, exercised with the shared graph and both agent backends.
[Operator runbook: previews, presets, keys, acceptance, rollback](nemoclaw/README.md).

| Area | Offline | Real install / remaining evidence |
|---|---|---|
| Hierarchy, five filter stages, approval binding, mock payment, 15 scenarios | ✅ offline | ⬜ real model not called |
| Legacy code worker: handshake, fs_list/path refusal, timeout reply, 12 isolation checks | ✅ offline | ✅ latest images, handshake, path/deadline and isolation measured 2026-12-04 |
| Workspace transfer, atomic write/edit, bounded shell, guardrail/hookify, startup drift check | ✅ offline | ✅ transfer/write/edit/shell/drift measured; guardrail pattern cases verified offline |
| Payment approval proofs, durable mock capture/replay, refusal checks | ✅ offline | ✅ signed approval, one mock capture, replay/unauthorized/expiry refusal; no live PG |
| Separate HTTPS web worker, redirects/TLS/response caps, egress refusal isolation | ✅ offline | ✅ allowed HTTPS read, outside URL/PG refusal and isolation measured; redirect/cap edges tested offline |
| Seven-stage feature workflow, platform skill reads, validated review | ✅ offline | ⬜ real LLM not called |
| Ephemeral TODO, optional LSP/CLI, opt-in output style | ✅ offline with fake executables | ⬜ latest worker/model integration |
| LangSmith 24 features, masking and trace reason codes | ✅ offline | ⬜ real server |
| Default CPU/memory limits, load/restart, DNS and neighbour checks | ✅ offline | ✅ container limit settings, load/recovery and DNS; CPU saturation/OOM and explicit neighbours remain separate |
| Locked acceptance suite: transfer, EXEC, mock payments, web, cleanup and fixed reports | ✅ offline | ✅ quick and default each 14/14 PASS; private reports and fixture cleanup verified |

Acceptance does not provision sandboxes or change policy. It writes only its own synthetic fixtures and private reports.
Missing prerequisites, unavailable controls and required SKIP remain INCOMPLETE. The twelve numbered isolation rows preserve the historical 2026-11-27 measurements; current three-box evidence comes from the 2026-12-04 acceptance runs. Real model calls, live payments and external decision-service integration remain outside this development scope.
