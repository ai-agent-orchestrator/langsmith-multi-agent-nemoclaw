# Original branch preservation and cleanup inventory

All 51 original remote heads are preserved in the private [bundle/archive](https://github.com/ai-agent-orchestrator/ai-security-architecture/tree/main/archives/nemoclaw). Every head was recovered in an empty repository and matched its SHA. Original refs are retained until explicit deletion approval. `main` and the new `langsmith-evaluation` branch are the intended active public branches.

| Original branch | Original SHA | Ancestor of accepted release | Archive |
|---|---|---|---|
| `01-hierarchical-supervisor` | `0882671130c18c9b97b7c8c06dc8212832001520` | no; historical alternate lineage | verified |
| `02-langsmith-observability` | `ac9675c7902d526e93e9186381fa87fdfad96eb9` | no; historical alternate lineage | verified |
| `03-orchestra-core` | `a88b545c45f52ec81d6eab3bc0519124f61e1da0` | no; historical alternate lineage | verified |
| `04-readme-bilingual-security` | `c9eb328c4ca805e4b38802c296741a893b00c318` | no; historical alternate lineage | verified |
| `05-homework-security` | `a8566b41e7513b37ff2d4b620275cb1f015a5ddd` | no; historical alternate lineage | verified |
| `06-packaging` | `8a4bd18381f16ebccb6719683db0c71991cb9190` | no; historical alternate lineage | verified |
| `06-security-harness` | `d7db79b693a73fef5cdf1261fa103cba1af89837` | no; historical alternate lineage | verified |
| `07-legacy-shim` | `404900efadfe70563666896d0d153005390a51b0` | no; historical alternate lineage | verified |
| `07-nemoclaw-reality` | `f138c9cc69c4a2f8c3369df34ea0015620ef6e04` | no; historical alternate lineage | verified |
| `08-evals` | `37cd0af7e65f8817c1e3bc08995f550a12051554` | no; historical alternate lineage | verified |
| `08-vendor-third-party` | `1e91dfbdfd8fbfcae643dafddbc421d16e458ce4` | no; historical alternate lineage | verified |
| `09-codex-handoff-next` | `1f177935f526564acf8a0771334e427e4eae9507` | no; historical alternate lineage | verified |
| `09-frontmatter-parser` | `9920f7da828418faa8e98b3c9a7a3979136be9f4` | no; historical alternate lineage | verified |
| `10-plugin-catalog` | `035b8cd47f2a1546cfb576a3b6ba3ab53dcb853f` | no; historical alternate lineage | verified |
| `11-hookify-filters` | `0fe3dc27822dbc8752bad619e881ec45fe2bafdd` | no; historical alternate lineage | verified |
| `12-langsmith-observability` | `8e667af200335a6fbce77bad69cd3249f275178e` | no; historical alternate lineage | verified |
| `13-v1-backend` | `ccedb47c04c2a963846ea4155fe1138d5ffb25b6` | no; historical alternate lineage | verified |
| `14-message-contracts` | `628518984137fb28b4d55c599ff97a4a12db31b9` | no; historical alternate lineage | verified |
| `15-approval-binding` | `e51c12f733f64d3a521b2e2c606e04f444a70028` | no; historical alternate lineage | verified |
| `16-capability-attenuation` | `c05e49b93890a1f3e53cd9b8a6f4c6929a459a4b` | no; historical alternate lineage | verified |
| `17-input-normalization-taint` | `688c6b93360bd87f3c95e35aa524770489a419a3` | no; historical alternate lineage | verified |
| `18-simulation-cli` | `e3bd50f355af9d5b9b26664233792aa06d2acb8d` | no; historical alternate lineage | verified |
| `19-ledger-persistence` | `5dedcc26ad0d451df1b755e660532bdd4f6872ed` | no; historical alternate lineage | verified |
| `20-playground-trace-tabs` | `a09753bd35d379c12d5483ab3dd3da4edd7fdbbb` | no; historical alternate lineage | verified |
| `21-nemoclaw-cli` | `093dae284a411ca74e1bbc46e815ddc01d8a0fbf` | yes | verified |
| `21-security-decision-layer` | `ed619f70eeb1af695d2070bad5a10dc7b359d6dc` | no; historical alternate lineage | verified |
| `claude/codex-handoff` | `b0250aeec3913b294b7d30524cebb222f913c0e8` | yes | verified |
| `claude/codex-handoff-baseline` | `63cf77f975b65e9f451b6905cde5c6a4c9e5ff15` | yes | verified |
| `claude/codex-handoff-python` | `a28dba40a707c50ba548cea19f546c16e1da0404` | yes | verified |
| `claude/codex-handoff-t6-t9` | `a891ba96bc6820ab1ecf75599924ae6bc98f7903` | yes | verified |
| `claude/codex-oneshot` | `38078db890e0dd3db58691bee8aefd1b636b3ca3` | yes | verified |
| `claude/docs-to-private` | `786f3849ef468c82d0fa0c78043401e3699f34d9` | yes | verified |
| `claude/git-common-rule` | `ad48d77e5b9d8fc004e429740d7830dbc055c74a` | yes | verified |
| `claude/loop-eval-docs` | `582502d6c81169d42e0434881b9ab5efa83622fe` | yes | verified |
| `claude/nemoclaw-roadmap` | `4136d082cd13785e30010252f3047657ecb0d20b` | yes | verified |
| `claude/readme-controls-table` | `6ff7b7a93881562f020ea0c8db509f0c9b12362f` | yes | verified |
| `claude/security-controls-rows-1-15` | `23198ecda4c695372602b95e7c299c27334b6be4` | yes | verified |
| `claude/security-controls-table` | `3e3298a99c1b61db96fd99206aab40368ab5b6ab` | yes | verified |
| `codex/b-code-sandbox` | `fcc7a13818816ae0e45de521c158fcd093fbc003` | yes | verified |
| `codex/c-payments` | `73c2b119e5259026e26b0a70730e8c3cfc26dcda` | yes | verified |
| `codex/d-web` | `8bf1b4a4a0127e7819ecc15aae8557b0f08f0e81` | yes | verified |
| `codex/e-claude-dev` | `13ae619d923c3523dc476750d209071008ff45a1` | yes | verified |
| `codex/f-finish` | `d02c7891bd0bae4d9aa1f4f5537a4aeb9fb03103` | yes | verified |
| `codex/live-deployment-fixes` | `2d39fffee46dda1fd2a7716c28048103aec0a859` | yes | verified |
| `codex/security-controls-current` | `50ddad2bc056b1cc8783602db5a5e9088a9f745e` | yes | verified |
| `codex/t1-t5` | `cfee14f0d57b781d2042235c982afd583b114764` | yes | verified |
| `codex/t6-t9` | `5a78a7386e64547e023dbb8025e697dbfb62c236` | yes | verified |
| `docs/nemoclaw-known-issues` | `865b0990d128cccc16f5feef3960b07197b5c328` | yes | verified |
| `docs/readme-isolation-notes` | `b8966373bb609b9bfd2fff13872c837a0c3ecf62` | yes | verified |
| `docs/readme-nemoclaw-links` | `4c6f9ffab73296e28d1c335c5a25aed27b8a9041` | yes | verified |
| `main` | `e670b3c8890449973a572dfa95b8d83bc7c29a89` | yes | verified |
