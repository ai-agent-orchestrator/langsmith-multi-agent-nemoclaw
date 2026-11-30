# 다음 세션 인수인계 (2026-11-27)

> Codex 가 맡을 남은 작업은 [`CODEX_HANDOFF.md`](CODEX_HANDOFF.md)(2차, 2026-11-30)에 있다.
> 새 세션은 이 문서부터 읽는다. 그다음 `AGENTS.md`(절대 규칙 10개), `docs/NEMOCLAW_REALITY.md`, `docs/NEMOCLAW_KNOWN_ISSUES.ko.md` 순서.
> 원칙: **한 번에 한 단계.** 각 단계는 완료 조건을 통과한 뒤 커밋·푸시하고 다음으로 넘어간다.

## 0. 현재 상태

| 항목 | 상태 |
|---|---|
| 작업 브랜치 | `21-nemoclaw-cli` (main 위). 멈췄던 로컬 작업을 `ai-security-architecture` 저장소의 `reference-implementation/` 스냅샷(SHA-256 검증)에서 복원 |
| NemoClaw 실설치 | 사용자 PC, WSL2 Ubuntu 26.04 + Docker Desktop. nemoclaw v0.0.145, openshell 0.0.116, 샌드박스 `my-assistant`(OpenClaw, ollama `qwen3:1.7b`, GPU) |
| 실측 완료 | CLI 문법, `openshell policy get --base` 출력 형식, `exec`(약 1초, `uid=998(sandbox)`, Python 3.13.5), 우리 프리셋 2개 dry-run 통과 → `docs/NEMOCLAW_REALITY.md` §3 |
| 해결한 장애 | 이전 WSL 부팅이 남긴 샌드박스 잠금 때문에 nemoclaw 샌드박스 명령이 전부 멈춤 → `scripts/nemoclaw_lock_doctor.sh --clean`으로 해결(45초 이상 → 1.15초) |
| 남은 환경 문제 | 샌드박스 추론 HTTP 502(Ollama 인증 프록시 미기동). 개발엔 영향 없음(ScriptedChatModel). 실제 대화가 필요하면 사용자가 `nemoclaw my-assistant connect` |
| 테스트 | **558 통과 / 실패 0** (3개 제외 마커), Python 3.11 + `.[dev]` 새 환경에서 확인. 1단계 시작 전에는 319 통과 / 22 실패 + 1 파일 import 오류 |
| 정적 검사 | `ruff` 통과, `mypy orchestra` 오류 0 |

## 1단계 — 복원 마무리: 실패 테스트 22개 + import 오류 1개 (완료)

> **완료 (2026-11-27).** 다음 작업은 2단계다. 아래 표는 당시 명세 기록이다.
> 빠진 파일의 원본을 찾지 못해 테스트를 명세로 새로 구현했다. 설계(`docs/DESIGN.md`)와 다른 점:
> - 샌드박스(`nemoclaw*`) 모드의 실제 모델은 호스트가 `inference.local` 인 openai_compatible 만 허용하고, 샌드박스 밖 openai_compatible 은 loopback 만 허용한다.
> - 승인은 `True` / `{"approved": True}` 만 인정한다. 서명 도입 전에 기록된 승인은 다시 받아야 한다.
> - 감사 로그는 식별자 형태의 정해진 필드만 원문으로 남기고 나머지는 digest 로 남긴다. 감사 DB 경로용 환경변수는 없다(`services["audit_log"]` 로 주입).
> - 팀 회로 차단기는 자동 분할 전 선언 팀 기준으로 묶는다. 오프라인 평가는 SDK 를 호출하지 않는다.
> - `claude_dev` 는 리뷰 팀만 있다(§7.4 의 glob 확장, feature/platform 팀, cli 실행 방식 미구현). 리뷰 결과 feedback `review_kept_ratio` 는 없다. **갱신(T4·T6·T8): feedback은 요청 트레이스에 연결했고 READ 전용 feature 반복 팀을 추가했다. platform 팀·7단계 워크플로·CLI 방식은 미구현이다.**
> - `concert_payment` 조직과 도메인 교체 테스트(§12.3 보너스의 결제 부분)는 만들지 않았다.

실패 테스트가 곧 명세다. **테스트를 고치지 말고 코드를 채운다.** 기존 통과 테스트는 수정 금지(AGENTS.md 규칙 1).

| 빠진 것 | 근거가 되는 테스트 |
|---|---|
| `orchestra/models/providers.py` — `ProviderBuilder(env, constructors=…)` | `tests/test_security_foundation.py` (import 오류로 파일 전체가 안 돎) |
| `orchestra/modules/loop_adapter.py` — `loop_node(...)` | `domains/security/pack.py` 가 import, 같은 파일 |
| `ExecRequest.agent` 필드 (`orchestra/sandbox/base.py`) | `tests/test_nemoclaw_runtime.py` 5개 |
| 승인 서명 (`ApprovalRecord.signature`, `signature_algorithm == "hmac-sha256"`, 키 ID) | `tests/test_security_integration.py::test_approval_signature_tampering_and_cross_store_replay` |
| 런타임 감사 훅 (중첩 인자는 다이제스트로만 기록) | `…::test_runtime_audit_hook_records_nested_arguments_only_as_digest` |
| 전역 kill switch (모델 호출 전에 그래프 중단) | `…::test_global_kill_stops_graph_before_model` |
| `orgs/concert_demo.yaml`, `domains/concert_demo/` | `test_simulation_golden[concert_swap]`, `test_backends_parity[concert_swap]`, `test_langsmith_offline` 2개 |
| `scenarios/pr_review_parallel.yaml` (리뷰어 6명 팬아웃) | `…::test_six_reviewer_fanout_is_normalized_and_aggregates_three_issues` |
| 재귀 실패를 차단 결과로 반환, 오프라인 평가가 SDK 클라이언트를 만들지 않음 | `test_security_integration.py` 나머지 2개 |
| `cli_adapter` 사람 승인은 명시적 `True`만 허용, 실제 하위 프로세스 stdin 왕복 | `tests/test_cli_limits.py` 6개 |
| `FilterChain.security_control` | `mypy` 오류(`orchestra/sandbox/nemoclaw/worker.py:61`) |

참고 자료: `ai-agent-orchestrator/ai-security-architecture` 브랜치 `claude/top-tier-security-roadmap`의 `reference-implementation/`(이미 복원한 파일의 원본), `nemoclaw/21-security-decision-layer` 브랜치(결정 계층·egress 격리·플러그인 도입 게이트).

**완료 조건**
```bash
ruff check . && mypy orchestra
pytest -q                      # 실패 0
python -I examples/simulate_hierarchical.py --mode graph --sandbox fake --security-mode closed
python -m orchestra.observability.showcase all --offline
python scripts/gen_nemoclaw_presets.py --check
python scripts/sync_third_party.py --check
```
작은 단위로 나눠 커밋한다(예: providers+loop_adapter → ExecRequest.agent → 승인 서명 → 감사 훅·kill switch → concert_demo·pr_review 시나리오 → cli_adapter).

## 2단계 — 워커 연결 (N2): 한 번 띄워 계속 쓰는 실행 경로 (실설치 워커 왕복·읽기 툴·격리 확인, 파일 올리기·부하·자원 상한 남음)

> **오프라인 구현 완료 (2026-11-27).** 아래 "방향"의 `nemoclaw exec` 상시 실행은 소스 확인 결과 동작하지 않아(입력을 EOF 까지 모음, 실행 내내 잠금 보유) **OpenShell SSH**로 바꿨다. 근거와 실설치에서 남은 확인은 [`NEMOCLAW_REALITY.md`](NEMOCLAW_REALITY.md) §3.1.
> - 구현: `orchestra/sandbox/nemoclaw/persistent.py`, `ssh_launcher.py`, 워커 `--serve`. 기본값은 기존 1회 실행이며 `NEMOCLAW_TRANSPORT=ssh_stream`으로 켠다. 1회 실행 명령에는 `--stdin`을 추가했다.
> - 완료 조건: `tests/test_nemoclaw_persistent.py`(실프로세스 오프라인 왕복 + `-m nemoclaw` 실연동 1개, 기본 skip).
> - 실설치 SSH 점검: 통과(2026-11-27, `scripts/nemoclaw_ssh_stream_check.sh`, REALITY §3.1).
> - 설치 경로: `nemoclaw onboard --from`은 워커 이미지에 쓸 수 없어(REALITY §3.2) `scripts/nemoclaw_worker_sandbox.py`가 `openshell sandbox create --from`을 쓴다. `docs/DESIGN.md`의 `onboard --from` 서술과 다르다. 키는 샌드박스별 파생 키.
> - 실설치(2026-11-27): 사용자가 `orchestra-code` 샌드박스를 생성했고 워커 점검이 통과했다(REALITY §3.2). 되돌리기 `openshell sandbox delete orchestra-code`.
> - `-m nemoclaw` 실연동 pytest 통과, 적용 정책 확인(REALITY §3.2).
> - 샌드박스 툴(오프라인, 2026-11-27): 읽기 전용 `fs_read`·`fs_list`·`fs_glob`·`fs_grep`(`orchestra/catalog/tool_mapping.py`, DESIGN §7.3)을 `claude_dev` 팩의 `code_explorer`에게만 주고 `orchestra-code`에서 실행한다. 러너 → 서명 → 실제 워커 프로세스 → 필터 왕복을 `tests/test_workspace_sandbox.py`가 확인한다.
> - 설계와 다른 점: `fs_grep`은 정규식이 아니라 문자열 검색(비용이 입력 크기에 비례하도록), `nb_read`와 쓰기·셸·웹 툴 없음, `code_explorer`는 아직 어느 팀에도 넣지 않음.
> - 실설치 툴 실행(2026-11-27, 사용자 실행): 샌드박스를 다시 만들어 `fs_list` 성공·워크스페이스 밖 경로 거부 확인(REALITY §3.3). 그 이미지에는 4단계 병합 코드가 없었다.
> - 시간 초과 중단(오프라인, 2026-11-27): 워커가 제한 시간(요청·툴 중 짧은 쪽)에 툴을 중단하고 `worker_timeout`을 돌려준다. 중단이 통하지 않으면 2초 뒤 워커 프로세스가 종료하고, 같은 idempotency key 재시도는 `worker_execution_indeterminate`다(`deadline.py`, `tests/test_worker_deadline.py`). 호스트는 응답을 5초 더 기다린다. 툴 실행과 post_tool 필터에 적용되고, pre_tool 필터는 별도 2초 제한(+2초 강제 종료)이다. 실설치에서는 시간 초과 응답과 세션 유지만 확인했고(4단계 병합 코드가 든 이미지, REALITY §3.3), 긴 툴 중단·강제 종료는 오프라인 확인이다.
> - 긴급 중지(2026-11-27): `ORCHESTRA_KILL_SWITCH_FILE`에 지정한 경로에 무엇이든 있으면 새 모델·툴 호출을 막는다. 확인할 수 없어도 막는다(`security/control.py`, `tests/test_stop_file.py`). 실행 중인 호출은 중단하지 않는다. 호스트에 설정하는 값이며 워커 이미지에는 넣지 않았다.
> - 격리 점검 도구(2026-11-27): `scripts/nemoclaw_isolation_check.py` 가 샌드박스 안에서 네트워크·파일·권한 거부를 시험한다. 실설치 `ISOLATION=PASS`(REALITY §3.4). `inference.local` 터널은 네트워크 규칙 없이도 열리지만, 라우트가 없어 모델에는 닿지 않는다(`PASS no_route`). 모델을 연결할 때 다시 점검.
> - pre_tool 제한과 워커 교체(2026-11-27, 오프라인): 멈춘 필터가 워커를 남기지 않는다. 툴 실행 전이라 같은 idempotency key 재시도가 안전하다. 교체된 워커는 저장된 결과를 저널에서 돌려준다(`tests/test_nemoclaw_restart.py`). 워커 이미지를 다시 만들어야 실설치에 반영된다.
> - 부하·재시작·메모리 점검 도구(2026-11-27): `scripts/nemoclaw_load_check.py` (REALITY §3.5). **실설치 미실행.**
> - CPU·메모리 상한(2026-11-27): `scripts/nemoclaw_worker_sandbox.py --cpu … --memory …`. 주지 않으면 상한 없음. 값은 사용자 결정, 적용하려면 샌드박스를 다시 만든다(REALITY §3.5).
> - DNS·이웃 점검(2026-11-27): `nemoclaw_isolation_check.py --dns --peer HOST:PORT` (REALITY §3.4). **실설치 미실행.**
> - 남음: 워크스페이스에 파일을 올리는 경로 결정, 부하 점검·상한·DNS·이웃 점검의 실설치 확인. 모델 연결 시 `inference.local` 재점검·워크스페이스 분리 검토.
> - 아래는 당시 명세 기록이다.

- 이유: nemoclaw 호출은 무겁고 호스트 잠금으로 직렬화된다. 툴 호출마다 `exec`를 새로 띄우면 멀티 에이전트가 사실상 멈춘다(KNOWN_ISSUES §2, §4).
- 방향: `nemoclaw <sb> exec --stdin -- /opt/orchestra/venv/bin/python -m orchestra.sandbox.nemoclaw.worker`를 **한 번** 띄우고, 줄 단위 JSON 요청·응답을 주고받는 지속형 transport. 재시작·타임아웃·크기 상한·fail-closed. `exec`는 `--stdin`을 명시해야 파이프가 전달된다(실측).
- 필요: 샌드박스 이미지에 워커 설치(`nemoclaw/Dockerfile.worker` 참고, `nemoclaw onboard --from` 또는 `upload`). **이미지 재생성은 사용자 승인 후.**
- 완료 조건: fake 프로세스로 왕복 테스트(오프라인) + `-m nemoclaw` 마커 실연동 테스트 1개(기본 skip).

## 3단계 — 샌드박스 안 2차 필터 (N3) (워커에 구현돼 있음, 오프라인 확인)

> **확인 완료 (2026-11-27).** `Worker._execute` 가 pre_tool·post_tool 필터와 지시문 검사를 다시 적용하고 COMMIT 을 거부한다. 근거 테스트 통과. 코드 변경 없음. 실설치 워커에서의 확인은 2단계의 남은 항목에 포함된다.

워커가 받은 요청에 pre_tool/post_tool 필터를 다시 적용한다. 호스트 체인을 우회해도 막힌다. 근거 테스트: `test_nemoclaw_runtime.py::test_worker_rechecks_pre_post_and_commit_without_host_chain`.

## 4단계 — 결정 계층 병합 (완료, 일부는 연결 전)

> **구현 완료 (2026-11-27).**
> - 결정 계약 `orchestra/security/decision.py`: `allow`/`ask`/`deny` + `ReasonCode`. `EventLog` 가 `blocked` 와 실패한 `sandbox` 이벤트에 `reason_code` 를 붙이고, 감사 로그·trace export·서비스의 차단 응답이 같은 값을 쓴다. 응답 필터(`pre_response`) 차단도 이제 `blocked` 이벤트로 남는다.
> - 툴이 돌려주는 오류 dict 의 모양은 바꾸지 않았다. `from_tool_output` 으로 해석한다.
> - egress 격리 `orchestra/security/egress_isolation.py`, 도입 게이트 `orchestra/security/intake.py` + `scripts/intake_gate.py`.
> - 테스트: `tests/test_security_decision.py`, `test_egress_isolation.py`, `test_intake_gate.py`.
>
> **원본 브랜치와 다른 점:** 스캐너 계약은 이 저장소의 `scanner.py`(바이트에 묶인 `ScanReport`)를 쓴다(`needs_validation` 없음, 보고서가 없으면 불합격, 차단 기준은 high 보다 약하게 할 수 없음). 도입 게이트는 해시한 바이트를 그대로 스캔하고, 잠금에 없는 플러그인·소스 디렉터리도 불합격 처리한다. 격리 기록은 `egress_isolation` 이벤트다. 결정 서비스의 모순 응답(`deny` + `ALLOWED`)도 거부한다.
>
> **연결 (2026-11-27, 오프라인 확인):**
> - egress 격리: 툴 래퍼의 모든 샌드박스 호출이 `Runtime.egress_guard` 를 거친다(같은 샌드박스에서 5분 안에 3회 거부 → 격리, 해제는 `runtime.egress_guard.release(..., by=, reason=)`). 상태는 런타임별 프로세스 메모리다. 워커는 프록시가 터널을 403 으로 거부한 예외를 `egress_denied` 로 보고하고, 호스트는 요청이 선언한 호스트만 받아들인다(`proxy_refusal.py`, `tests/test_egress_wiring.py`). 한계: 평문 HTTP 의 403, 툴이 예외를 삼키고 정상 값을 돌려주는 경우는 보지 못한다. 지금 워커의 툴은 네트워크를 쓰지 않아 실설치에서 발동한 적은 없다.
> - `reason_code`: 관측을 켠 서비스에서 차단·샌드박스 실패마다 `security:decision` run 의 metadata 로 남는다. 사유 원문·인자는 보내지 않는다. closed 모드는 보내지 않는다(`tests/test_decision_tracing.py`). 실제 LangSmith 서버 확인은 안 했다.
> - 도입 게이트: CI(`security.yml`)와 플러그인 카탈로그 로딩에 연결했다. 잠금과 다르거나 목록에 없는 플러그인은 카탈로그에서 빠지고 `errors` 에 남는다. `__pycache__` 는 카탈로그만 무시한다.
>
> **T3 정리 (2026-11-29):** 호출처가 없고 도입 게이트와 겹치던 `orchestra/security/ingestion.py`를 제거했다. `intake.py`·`scanner.py` 동작은 바꾸지 않았다.
>
> **아직 연결하지 않은 것:**
> - `FailClosedClient`/`ChainDecisionClient` 는 계약만 있다. 외부 결정 서비스가 없다.
>
> 아래는 당시 명세 기록이다.

`nemoclaw/21-security-decision-layer`의 `decision.py`(allow/ask/deny + ReasonCode + FailClosedClient), `egress_isolation.py`, `intake.py`를 이 브랜치로 가져와 흩어진 차단 경로를 하나의 계약으로 묶는다.

## 5단계 — 정책 정리 (사용자 승인 필요)
- `brew-balanced` 제거 검토(`access: full` + `tls: skip`): `nemoclaw my-assistant policy remove brew-balanced --dry-run` → 승인 후 `--yes`.
- 우리 프리셋 1개를 승인된 경로(`orchestra/security/policy_change.py`)로 적용 → `openshell policy get --base`로 커스텀 키 형식(REALITY ⚠️1b) 확인 → `drift_errors` 기대값 확정.

---

## T 작업 기록

### T4 — 리뷰 유지 비율 feedback (2026-11-29, 오프라인)

병렬 팀이 `review_document`의 최종 개수만 `review_counts` 이벤트(`kept`, `dropped`)로 남긴다.
관측 리스너는 `review:counts` run에 `review_kept_ratio = kept / (kept + dropped)` feedback을
`safe_call()`로 보낸다. 원본 리뷰의 파일명·요약은 이 이벤트와 feedback에 포함하지 않는다.
빈 결과는 전송하지 않으며 closed·관측 꺼짐은 0바이트, 전송 실패는 리뷰 응답에 영향이 없다.
루프백 수신 서버와 실제 병렬 리뷰로 검증하며 실제 LangSmith 서버는 미확인이다.

### T5 — 콘서트 결제 도메인 교체 (2026-11-29, 오프라인)

`orgs/concert_payment.yaml`과 승인·거절 시나리오를 추가해 공용 hold 저장소와 기존 payment 팩을 조합했다.
T5 완료 당시 시나리오는 11개였다(approved/rejected 2개 포함). 승인 시 capture 정확히 1회·예약 확정,
거절 시 capture 0회·확정 없음이며 여행과 같은 결제 필터를 사용한다. 두 백엔드와 preset drift를 검사한다.
T5에서 `orchestra/` 변경은 없다. 설계 §11.5·§12.3의 `book_tickets` 대신 기존 payment의
`confirm_booking`을 쓴다. 실제 결제·실설치는 미확인이다.

### T6 — 요청 트레이스에 리뷰 feedback 연결 (2026-11-30, 오프라인)

요청 스레드에서는 현재 run의 `dotted_order` 문자열만 검증·캡처한다(최대 2048자).
백그라운드에서 `langsmith-trace` 헤더만으로 부모를 복원하며 baggage·요청 metadata·tags는 복사하지 않는다.
복원된 부모에도 명시한 SafeClient를 지정해 SDK 기본 전송 경로를 상속하지 않게 한다.
잘못된 값은 독립 span으로 강등한다. 루프백 요청 트레이스 연결과 기존 장애·5초 시험을 확인했다.
실제 LangSmith 서버는 미확인이다.

### T7 — 백그라운드 전송기 fork 안전 (2026-11-30, 오프라인)

`register_at_fork`를 한 번 등록하고 약한 참조로 인스턴스를 관리한다. 자식은 큐·락·worker를
새로 만들고 부모 대기 항목을 버린다. API가 없는 플랫폼은 등록하지 않는다.
부모가 스레드를 시작한 뒤 fork한 자식의 submit 실행과 부모 큐 보존, 미사용 인스턴스 회수를 확인했다.
기존 대기 64개·처리 1개·초과 버림·데몬 종료 동작은 유지한다.

### T8 — feature 팀 출구 반복 (2026-11-30, 오프라인)

`feature_lead`에 툴 없는 `feature_architect`·`feature_reviewer`를 연결했다. 기존 에이전트 grant와
`code_explorer` 선언·배치는 유지한다. 직접 멤버 judge, 비루트·비병렬, 하위 에이전트 READ 전용을
그래프 생성 전에 검증한다. JSON 판정이 잘못되면 `verdict_invalid`로 재작업하며 통과로 세지 않는다.
`loop_node`를 재사용하고 입력은 원래 메시지와 직전 판정의 재작업 지시 한 개로 한정한다.
반복별 `loop_iter:N` run, 코드·개수 이벤트와 최종 report를 남기고 상한이면 고정 중단 문구를 붙인다.
부모에게 judge reasons 원문은 넘기지 않는다. 동기·비동기 및 두 백엔드에서 검증한다.
`last_message`에서도 judge 마지막 출력이 남아 full_history 전환은 필요하지 않았다.
`ralph_loop_cap`을 포함해 시나리오는 12개다. 2회째 승인과 잘못된 판정·3회 거절 상한,
루프백 반복 run과 closed·관측 꺼짐 0바이트를 확인했다. 실모델·실제 LangSmith 서버는 미확인이다.
7단계 워크플로·platform 팀·탐색 에이전트 배치는 이번 범위에 포함하지 않는다.

## 작업 환경 주의 (반드시 읽기)

- **실행 위치:** 사용자 PC 는 Windows. NemoClaw 는 **WSL2 안**에 있다. 사용자에게 명령을 줄 때는 PowerShell 에서 `bash -lc "…"`로 실행하게 하거나 WSL 셸 안에서 실행하게 한다.
- **PowerShell 함정:** `~`는 확장되지 않는다(git clone 이 `system32\~`에 생긴 적 있음). `$!`, 중첩 따옴표가 깨진다 → 긴 명령은 스크립트 파일로. 사용자 체크아웃이 CRLF 일 수 있어 스크립트는 `bash -c "tr -d '\r' < scripts/X.sh > scripts/X_lf.sh && bash -l scripts/X_lf.sh"`로 실행.
- **nemoclaw 명령을 동시에 돌리지 않는다.** 호스트 잠금 경합으로 둘 다 실패한다.
- **샌드박스 명령이 말없이 멈추면** 먼저 `scripts/nemoclaw_lock_doctor.sh`(읽기 전용) → 필요 시 `--clean`.
- **Docker Desktop 이 꺼져 있으면** 게이트웨이가 다운된다 → 켜고 `nemoclaw my-assistant recover`.
- **바꾸면 안 되는 것:** `policy set` 금지(전체 교체). 정책 변경·이미지 재생성·프리셋 제거는 사용자 승인 후. 비밀값·`.env` 커밋 금지. 사용자 PC 경로나 사용자명 같은 개인 정보는 공개 저장소 문서에 쓰지 않는다.
- **점검 도구:** `scripts/nemoclaw_probe.sh`(읽기 전용 실측), `nemoclaw_hang_diag.sh`(멈춤 지점), `nemoclaw_lock_doctor.sh`(잠금). 결과는 사용자 Windows 폴더 `nemoclaw-probe\`에 저장된다.
- **PR 규칙:** `AGENTS.md`의 PR 본문 템플릿(무엇을 / 설계서 대응 절 / 검증 기록 / 설계 이탈 / 실행 결과).
