# Multi-Agent Orchestra — Hierarchical Supervisor × LangSmith × NemoClaw

[한국어](README.ko.md) · **English**

**Director → team lead → worker agents · approval-gated mock payments · NemoClaw sandboxes**

[Security controls](docs/SECURITY_CONTROLS.md) · [NemoClaw common problems](docs/NEMOCLAW_KNOWN_ISSUES.md) · [Design](docs/DESIGN.md) · [Implementation notes](docs/IMPLEMENTATION.md)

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

**Reading the table**

- **Network (1–3):** neither a direct connection nor a proxy request to an unlisted host gets out. The script counts these only if the host machine can reach the same targets.
- **Files (4–8):** `/tmp` is writable (the control), while the other writes and the read are refused. In 5, 6 and 8, ordinary file permissions would allow the access, so the sandbox policy is what stops it.
- **Privileges (9–11):** the worker runs without root or effective capabilities and cannot gain rights through setuid. These checks read the process state.
- **System calls (12):** `memfd_create` is blocked. This does not stop an interpreter such as Python from running code.
- **⚠️ `inference.local`:** not one of the 12. The proxy opens this tunnel even without a network rule; the `503` only means no model route is configured. Once one is set, sandbox requests can reach that model.

## 1. What is implemented

<p align="center">
  <img src="docs/diagrams/implemented-flow-dark.png" width="780"
       alt="Request, pre_request, pre_model; director, team lead, worker; pre_tool, one-shot approval for COMMIT, sandbox runner; post_tool, pre_response, response and trace">
</p>

## 2. Key design decisions (payments are mock)

| Remember this | How | Checked by |
|---|---|---|
| **The model never sets the charge** | The server totals the holds | [tool signature](domains/payment/tools.py) |
| **No approval, no charge** | Ledger check in the tool wrapper, even with approval filters off | [test](tests/test_simulation_golden.py) |
| **An approval works once** | Bound to arguments, amount, user and expiry | [test](tests/test_approval_binding.py) |
| **Resume never charges twice** | The tool node re-runs; capture happens once | [test](tests/test_simulation_golden.py) |
| **Network rules come from code** | Generated from tool declarations; wildcards and duplicate hosts fail | [test](tests/test_policy.py), CI |
| **Isolation is measured** | A probe attempts each action on a real install | [script](scripts/nemoclaw_isolation_check.py) |

## 3. Division of work and what remains

| Area | Status |
|---|---|
| Hierarchy, 5-stage filters, approval, mock payment, 11 scenarios | ✅ offline |
| LangSmith, 24 features | ✅ offline · ⬜ real server |
| NemoClaw egress policy generation | ✅ offline |
| NemoClaw worker: read-only tools, timeout reply, isolation | ✅ real install |
| Tool time limit, external stop file | ✅ offline |
| Real LLM | ⬜ |
| Egress isolation, plugin intake, refusal codes in traces | ✅ offline |
| Sandbox CPU / memory limits, load, restart, DNS and neighbour checks | ✅ offline · ⬜ real install |
| File upload into the sandbox | ⬜ |
| Write and shell tools, Claude tool adapters, more scenarios | ⬜ |

## Implementation details

<details>
<summary><b>Contracts, backends, LangSmith, catalog and repository layout</b></summary>

Message contracts require a source label (`user/tool/agent/system`) and bounded
fields/nesting. The host maps explicit SDK roles to source labels; external
TaskBrief/TeamReport DTOs cannot omit the label. Pre-model and handoff validation
fail closed. Agent/tool text is JSON-framed as data with escaped delimiters;
this is defense in depth and cannot guarantee semantic injection resistance.
The `handoff_oversized` scenario verifies rejection on both backends.


Agent construction supports `prebuilt` (the compatibility default) and `v1`.
Install `pip install -e ".[agent-v1]"` and set `ORCHESTRA_AGENT_BACKEND=v1` to use
`langchain.agents.create_agent` for both workers and team supervisors. The builder
also accepts `backend="v1"` explicitly. Development installs include both backends
so parity tests run rather than skip. Missing v1 dependencies produce a clear error.

```powershell
$env:ORCHESTRA_AGENT_BACKEND = 'v1'
python -I examples/simulate_hierarchical.py --mode graph --sandbox fake --security-mode closed
```

Both backends share tool wrappers, approval ledgers, model filters and checkpoint
handling. V1 supports synchronous/asynchronous team handoffs without deprecated
agent factories. Compatibility `prebuilt` and legacy non-hierarchical builders
still emit their existing deprecation warnings. Real provider models remain unverified.

LangSmith observation is available under `orchestra.observability`; the original
`travel_planner.observability` and `monitoring` imports remain compatibility shims.
Run `python -m orchestra.observability.showcase all --offline` to generate a local
24-feature manifest and session report. Real SDK traces terminate at a loopback
receiver; remote mutations are explicitly recorded offline. The payment safety
gate fails CI on an executed COMMIT without matching approval evidence.
See [LangSmith setup and verified limits](docs/langsmith-ui-setup.md) for service
hook integration, Prompt Hub fallbacks, UI procedures and unsupported capabilities.

### Operator stops and audit

`ORCHESTRA_KILL_SWITCH=1` is read on every call and stops new model and tool calls.
A running process cannot see a changed environment, so to stop it from outside set
`ORCHESTRA_KILL_SWITCH_FILE=/absolute/path/stop` before it starts: while anything exists
at that path, new calls are blocked, and removing it releases them. A relative path, a
missing parent directory or a path that cannot be checked also blocks. A call already
running is not interrupted by the stop; it ends or reaches its time limit. Keep the
directory writable only by operators, outside any workspace an agent can write to.
Five consecutive blocked tool decisions open a team's circuit; successes do not
close it, only `runtime.security_control.reset(team)` does. Passing
`services={"audit_log": AuditLog(path, key)}` writes every runtime event to the HMAC
hash chain: identifier-like fields stay readable, everything else is stored as a
digest, and an event whose audit write fails is rolled back and raises.

Third-party snapshots are pinned in `third_party/LOCK.json` with per-file SHA-256
hashes. Run `python scripts/sync_third_party.py --check` without network access to
check integrity. To update a snapshot, use only this script:

```bash
python scripts/sync_third_party.py --component claude_plugins --source /path/to/claude-10-plugin-for-multi-agent --commit <40-character-sha>
python scripts/sync_third_party.py --component multi_agent_module_lib --source /path/to/multi-agent-module-lib --commit <40-character-sha>
pytest -q tests/third_party
```

`--source` also accepts the component's allowlisted HTTPS Git URL. Source trees
are never modified; selected Git blobs are copied unchanged. See
`third_party/NOTICE.md`: plugin Apache licenses are retained, while the pinned
module-lib examples have no upstream LICENSE and need license clarification.
Vendored hooks are catalog data and are never executed during synchronization.

Inspect the read-only plugin catalog without LLMs or external services:

```bash
python -m orchestra.catalog list
python -m orchestra.catalog show pr-review-toolkit/code-reviewer
python -m orchestra.catalog validate
```

The pinned snapshot contains 14 plugins, 16 original agents, 12 skills and 12
commands. Plugin directory names define stable namespaces even when the manifest
uses a renamed alias. `CLAUDE_PLUGINS_DIR` or `--root` selects the input directory.
The original `silent-failure-hunter.md` has invalid YAML; validation reports its
legacy-parser fallback as a warning. Hooks and declared tool names are metadata.
No plugin commands, hooks, file writes or shell tools are executed by this catalog.

`SkillLoader.index()` exposes only skill names and descriptions. `make_skill_tools`
provides READ-only `load_skill(name)` and `load_skill_reference(name, file)` tools
for registered files. Responses pass through PII/PCI masking and are capped at
`ORCHESTRA_SKILL_MAX_CHARS` (default and hard ceiling: 20000); long responses
include a contents summary and prefix. References cannot select arbitrary files.

```
orchestra/                    domain-agnostic core
  specs.py  org.py            declarative OrgSpec, validation, automatic fan-out splitting (≤5 options per lead)
  filters/                    FilterChain (5 stages) + built-ins + tool wrapper (approval/sandbox/last-line defense)
  patterns/                   hierarchical_graph.py, hierarchical_tools.py  <- hierarchy + handoff + report/escalate
  models/                     ScriptedChatModel (run real graphs without an LLM), ModelFactory, privacy routing
  sandbox/                    SandboxRunner contract, fake runner, nemoclaw/policy.py (egress preset generation/validation)
  hitl.py runtime.py service.py simulation.py
domains/                      swappable domain packs
  travel/                     17 tools; bookings stop at a temporary hold
  payment/                    intent -> user approval -> capture -> confirm; state machine, idempotency, limits, hold expiry
orgs/travel_payment.yaml      org chart (1 director + 4 leads + 10 workers)
scenarios/*.yaml              11 scenarios shared by simulation and tests
nemoclaw/presets/*.yaml       egress policies generated from ToolSpecs (CI drift check)
```

The 11 scenarios include `concert_payment_approved` and `concert_payment_rejected`: seat holds use the same payment filters as travel, with one capture after approval and none after rejection. They use payment's `confirm_booking`; no `book_tickets` tool is added.

**Hierarchy bug fixed:** `langgraph_supervisor` adds a static `member->supervisor` edge per member, which woke the team lead mid-handoff; fixed with `_detach_to_supervisor`.

</details>

<details>
<summary><b>Sample run and scenarios</b></summary>

**Sample run (`python -I examples/simulate_hierarchical.py`, payment segment)**

Only routing is scripted; the **real graph, filter, approval, and sandbox code paths** all execute. Values are mock.

```text
  [LLM #19] payment_lead: checkout_agent 호출 → 호출 transfer_to_checkout_agent
⑫ checkout_agent (실무자)
  [LLM #20] checkout_agent: 호출 create_payment_intent(hold_ids=['hold_0001'])
      [FILTER] pre_tool idempotency(create_payment_intent): modify — idempotency_key injected
      [FILTER] pre_tool side_effect_policy(create_payment_intent): route_sandbox — create_payment_intent runs in orchestra-payments
      [SANDBOX orchestra-payments] create_payment_intent ok (policy rev 1)
      · tool create_payment_intent(hold_ids=['hold_0001']) -> {'intent_id': 'pi_0001', 'amount': 180000, 'currency': 'KRW', 'status': 'created', 'hold_ids': ['hold_0001']}
  [LLM #21] checkout_agent: 호출 capture_payment(intent_id='pi_0001')
      [FILTER] pre_tool idempotency(capture_payment): modify — idempotency_key injected
      [FILTER] pre_tool amount_limit(capture_payment): require_approval — 결제 180,000원 사용자 승인 필요
      [FILTER] pre_tool side_effect_policy(capture_payment): require_approval — commit tool capture_payment needs user approval
      [HITL] 사용자 승인: 예
      [FILTER] pre_tool side_effect_policy(capture_payment): route_sandbox — capture_payment runs in orchestra-payments
      [SANDBOX orchestra-payments] capture_payment ok (policy rev 1)
      · tool capture_payment(intent_id='pi_0001') -> {'intent_id': 'pi_0001', 'status': 'captured', 'receipt_id': 'rcpt_0001', 'amount': 180000, 'currency': 'KRW'}
  [LLM #22] checkout_agent: 호출 confirm_booking(intent_id='pi_0001')
      [FILTER] pre_tool idempotency(confirm_booking): modify — idempotency_key injected
      [FILTER] pre_tool side_effect_policy(confirm_booking): route_sandbox — confirm_booking runs in orchestra-payments
      [SANDBOX orchestra-payments] confirm_booking ok (policy rev 1)
      · tool confirm_booking(intent_id='pi_0001') -> {'intent_id': 'pi_0001', 'status': 'confirmed', 'receipt_id': 'rcpt_0001', 'bookings': ['h1 standard 2026-11-28 1박 2명']}
  [LLM #23] checkout_agent: 결제 180,000원 완료, 영수증 rcpt_0001, 예약 확정
⑬ payment_lead (총괄/팀장)
  [LLM #24] payment_lead: 호출 report_to_parent(status='done', summary='결제 완료 및 예약 확정', artifacts={'receipt_id': 'rcpt_0001'})
      [REPORT payment_lead] done: 결제 완료 및 예약 확정
  [LLM #25] payment_lead: 결제·확정 완료 → 총괄에 보고
⑭ travel_director (총괄/팀장)
  [LLM #26] travel_director: 최종: 비(70%) → 실내 코스(고기국수 → 흑돼지), 제주시내 호텔 1박 hold → 180,000원 승인·결제·예약 확정 완료.

[interrupt #1] 180,000원을 Orchestra Travel (mock)에 결제할까요? (결제 후 환불 가능)  → 응답: 예

최종 답변:
  최종: 비(70%) → 실내 코스(고기국수 → 흑돼지), 제주시내 호텔 1박 hold → 180,000원 승인·결제·예약 확정 완료.

슈퍼바이저(총괄/팀장) LLM 호출 13회, 전체 LLM 호출 26회 (조직 깊이 2)

--- expect 검증 ---
PASS
```

Full flow: `travel_director -> planning_lead -> (weather_agent -> restaurant_agent) -> booking_lead -> hotel_agent -> payment_lead -> checkout_agent`.

| Scenario | What it verifies |
|---|---|
| `jeju_trip_payment` | Full hierarchy + in-team handoff + HITL approval + sandboxed payment + booking confirmation |
| `jeju_payment_rejected` | User declines -> no capture, no confirmation |
| `payment_over_limit` | 2,400,000 KRW suite -> blocked by `amount_limit`, no approval request, alternatives offered |
| `pii_bulk_blocked` | Blocked at the gate, zero LLM calls |
| `sandbox_egress_denied` | Payment host missing from policy -> sandbox denies egress -> no payment, operator-approval notice |
| `handoff_oversized` | Oversized delegation contract is blocked before handoff |

</details>

<details>
<summary><b>Playground and LangGraph Studio</b></summary>

Run `python examples/playground.py` and open `http://127.0.0.1:8765`.
The legacy demo remains the first tab. The three diagnostic tabs can run closed/Fake
scripted scenarios or import a C13 `--trace --json` file (up to 2 MB). CLI and viewer
share `export_simulation`; imports are validated, minimized and masked again, and
rendered as text. Approval history replays fixture decisions; it does not approve
live payments. Live HITL controls, Org/Catalog tabs and hosted LangSmith views from
the broader §9.4 design are not implemented by this C14 scope.

`langgraph.json` declares `orchestra.service:studio_graph`. The symbol is importable
and builds a scripted/Fake graph locally. `langgraph-cli` is absent here, so running
`langgraph dev` and viewing Studio remain unverified.

</details>

## Appendix — Original skeleton (supervisor / handoff / hybrid / hierarchical, LangSmith)

Quick summary of the legacy structures:

| Structure | Idea |
|---|---|
| A: supervisor | `supervisor <-> {weather, restaurant, hotel}`; rain -> indoor restaurants -> hotel near the route -> summary; the hotel agent has no booking tool |
| B: handoff | `weather <-> restaurant <-> hotel` pass control via `transfer_to_*` tools; `MemorySaver` keeps multi-turn state |
| A+B: hybrid | `planner(A) -> approval(interrupt) -> hotel_booking`; reject/change returns to `planner`; `draft_plan` is passed as state |
| Hierarchical | Team-lead supervisors under a director, keeping each manager to 3–5 options (now superseded by `orchestra/`) |

LangSmith wrapper modes (`TRAVEL_SECURITY_MODE`): `off` / `masked` / `closed` — in `closed`, tracing is disabled and, under NemoClaw, the LangSmith egress preset is not generated at all (physical block).
