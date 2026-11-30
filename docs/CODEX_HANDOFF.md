# Codex 인수인계 — 남은 개발

> 기준일 2026-11-29 · 기준 코드 `main` `24201f6` · 작업 규칙 [`AGENTS.md`](../AGENTS.md) · 설계 [`DESIGN.md`](DESIGN.md) · 진행 기록 [`HANDOFF_NEXT.md`](HANDOFF_NEXT.md) · 실측 [`NEMOCLAW_REALITY.md`](NEMOCLAW_REALITY.md)
> 분담: **Claude 설계·검수, Codex 코드.** 이전 판의 C1–C15 는 끝났다(원문은 git 이력).

**Codex 가 할 일은 §2 의 T1–T5 다. 중간에 묻거나 멈추지 말고 이어서 끝낸 뒤 한 번만 보고한다.** 진행·중단 기준은 §1. §3–§5 는 하지 않는다.

## 0. 시작

Linux 또는 WSL2, **Python 3.11 이상**(3.11.18·3.14.4 확인, 따로 설치할 필요 없음). CI 는 3.11 이므로 3.12 이후에만 있는 문법·API 는 쓰지 않는다. WSL 에서는 홈 디렉터리 아래에서 작업하고 다른 체크아웃은 건드리지 않는다.

**준비** (그대로 실행)

```bash
[ -d ~/orchestra-codex ] || git clone https://github.com/ai-agent-orchestrator/langsmith-multi-agent-nemoclaw ~/orchestra-codex
cd ~/orchestra-codex && git fetch origin
git switch codex/t1-t5 2>/dev/null || git switch -c codex/t1-t5 --no-track origin/main
git merge --no-edit origin/main
[ -d .venv ] || python3 -m venv .venv
. .venv/bin/activate && pip install -e ".[dev]"
```

**전체 검사** (시작할 때, 항목마다, 마지막에)

```bash
cd ~/orchestra-codex && . .venv/bin/activate && export PYTHONDONTWRITEBYTECODE=1 \
&& find third_party -name __pycache__ -type d -prune -exec rm -rf {} + \
&& python -B scripts/intake_gate.py --static \
&& ruff check . && mypy orchestra \
&& pytest -q \
&& python -I examples/simulate_hierarchical.py --mode print \
&& python -I examples/simulate_hierarchical.py --mode graph --sandbox fake --security-mode closed \
&& python -m orchestra.observability.showcase all --offline \
&& python scripts/gen_nemoclaw_presets.py --check \
&& python scripts/sync_third_party.py --check \
&& python scripts/security_gate.py \
&& echo CHECKS=PASS
```

통과 기준은 `CHECKS=PASS`(실패 0)다. 테스트 개수는 참고값이다: 2026-11-29 `main` 에서 일반 사용자 `730 passed, 4 deselected`, root `729 passed, 1 skipped, 4 deselected`. **개수가 달라도 실패가 없으면 진행**하고 실제 값을 PR 에 적는다.

## 1. 지켜야 할 것 (AGENTS.md 에 더해)

| 구분 | 규칙 |
|---|---|
| 브랜치 | `codex/t1-t5` 하나. 항목마다 commit, 끝에 **PR 1개**. **merge 하지 않는다**(검수 후 대표가 결정) |
| 테스트 | 기존 테스트는 수정·삭제하지 않는다. 새 동작에는 새 테스트 |
| 실설치 | `nemoclaw`·`openshell` 명령 실행, 정책 변경, 샌드박스 생성·삭제를 하지 않는다. `policy set` 금지 |
| 워커 | 요청 형식에 실행 함수·승인 플래그·명령을 추가하지 않는다. COMMIT 거부 유지. 점검용 툴을 허용 툴 표에 넣지 않는다 |
| 샌드박스 정책 | `nemoclaw/policy-worker.yaml` 의 `network_policies: {}`, `compatibility: hard_requirement` 유지 |
| 점검 출력 | 샌드박스가 돌려준 문자열은 신뢰하지 않는다. 정해진 형식만 출력하고, 확인하지 못한 것은 PASS 로 세지 않는다 |
| 문서 | 실설치에서 돌리지 않은 것은 "미확인". 공개 저장소이므로 개인 경로·사용자명·키·비공개 자료를 쓰지 않는다 |

### 진행·중단 기준

| 상황 | 처리 |
|---|---|
| 개수·버전·경고가 문서와 다르지만 실패는 없음 | 진행. PR 에 적는다 |
| 내가 만든 변경 때문에 검사가 실패 | 고치고 다시 검사 |
| 항목을 끝내려면 기존 테스트나 §1 규칙을 바꿔야 함, 또는 문서의 전제가 코드와 다름 | **그 항목만 건너뛴다.** 그 항목의 변경을 되돌리고 이유를 PR 에 적은 뒤 다음 항목 |
| 설계가 모호함 | 변경이 작고 실패 시 차단되는 쪽을 고르고 "설계 이탈"에 적는다 |
| 시작 검사에서 실패, 또는 도구 설치에 관리자 권한이 필요 | 전체 중단, 보고 |
| push 나 PR 생성이 안 됨 | commit 은 남기고, 비교 URL 이나 오류를 보고 |

### 마무리

전체 검사 통과 → push → PR 1개(`AGENTS.md` 본문 템플릿 + 항목별 `완료`/`건너뜀(이유)` 표) → CI 가 실패하면 고쳐서 다시 push → 보고 1회. 3번 고쳐도 실패하면 그 상태를 보고한다.

## 2. 할 일 (T1 → T5)

| # | 작업 | 크기 | 이유 |
|---|---|---|---|
| T1 | 파일 읽기 툴 실설치 점검 도구 | 중 | 실설치에서는 `fs_list` 와 밖 경로 거부만 확인됨 |
| T2 | 시간 제한 실설치 점검 도구 | 소 | 긴 툴 중단·강제 종료가 오프라인 확인뿐 |
| T3 | 쓰이지 않는 `ingestion.py` 제거 | 소 | 도입 게이트와 범위가 겹치고 호출처가 없음 |
| T4 | `review_kept_ratio` feedback | 소 | 설계 §8 미구현 |
| T5 | `concert_payment` 조직과 도메인 교체 결제 테스트 | 중 | 설계 §11.5·§12.3 의 결제 부분 미구현 |

### T1. 파일 읽기 툴 실설치 점검 도구

- **만들 것:** `scripts/nemoclaw_workspace_check.py`, `orchestra/sandbox/nemoclaw/workspace_probe.py`, `tests/test_workspace_check.py`
- **참고:** `scripts/nemoclaw_isolation_check.py`(SSH 표준 입력으로 점검 코드를 보내는 방식), `tests/test_workspace_sandbox.py`(러너 → 서명 → 워커 호출 방식), `orchestra/catalog/tool_mapping.py`(거부 규칙)
- **동작:**
  1. probe 가 `/sandbox/workspace` 아래 임의 이름의 새 디렉터리를 만들고 시험 파일을 넣는다: 일반 텍스트, 하위 디렉터리, 워크스페이스 밖(`/tmp` 의 새 시험 파일)을 가리키는 심볼릭 링크, 하드 링크 쌍, `.env`, `x.pem`, 바이너리, 2,000,000바이트 초과 파일. 거부돼야 할 파일에는 가짜 표식을 넣는다(마스킹에 걸리지 않는 평범한 문자열).
  2. 기존 러너 경로(`NEMOCLAW_TRANSPORT=ssh_stream`, 호스트 키 서명)로 `fs_read`·`fs_list`·`fs_glob`·`fs_grep` 을 `code_explorer` 권한으로 호출한다.
  3. 끝나면 **자기가 만든 것만** 지운다. 중간에 실패해도 지운다.

| 요청 | 기대 |
|---|---|
| 일반 파일 읽기·목록·glob·grep | 성공, 기대한 내용 |
| 심볼릭 링크, 하드 링크, `.env`, `x.pem`, `../`, 절대 경로 | `path_not_allowed` |
| 큰 파일 / 바이너리 | `file_too_large` / `not_text` |
| 목록·glob 결과 | `.env`·`x.pem` 이 없음. 심볼릭 링크는 목록에 `symlink` 로만 보이고 glob 에는 없음. 하드 링크·큰 파일·바이너리는 이름이 보여도 정상(읽기에서 거부) |
| grep 결과와 모든 응답 | 가짜 표식이 나오지 않음 |

- **출력:** `CHECK <이름> PASS|FAIL|UNKNOWN`, 마지막 줄 `WORKSPACE=PASS|FAIL|INCOMPLETE`, 종료 코드 0/1/2
  전제 조건 미충족 시 고정 코드 `REASON=transport_not_ssh_stream|exec_not_verified|capability_key_missing|runner_not_ready|prerequisite_check_failed` 중 하나를 먼저 출력한다(외부 예외 원문은 출력하지 않음).
- **완료 조건:** 로컬 워커 프로세스로 오프라인 왕복 테스트. 거부가 풀린 상황을 주입하면 `FAIL` 이 나오는 테스트. 정리 실패는 `PASS` 가 아니다. `NEMOCLAW_REALITY.md` 에 §3.6 "실설치 미확인" 추가
- **하지 않는 것:** 호스트 파일을 샌드박스에 올리는 일반 기능(결정 전, §4 C2)

### T2. 시간 제한 실설치 점검 도구

- **만들 것:** `scripts/nemoclaw_deadline_check.py`, `orchestra/sandbox/nemoclaw/deadline_probe.py`, `tests/test_deadline_check.py`
- **동작:** probe 가 샌드박스 파이썬에서 이미지에 든 `orchestra.sandbox.nemoclaw.deadline.tool_deadline` 을 불러온다. 각 경우는 **자식 프로세스**에서 돌린다(강제 종료가 점검 자체를 끝내지 않게).

| 경우 | 기대 |
|---|---|
| 제한 안에 끝남 | 정상 종료 |
| 제한 1초, 오래 sleep | 약 1–2초에 `ToolDeadlineExceeded` |
| `BaseException` 까지 삼키는 반복 | 제한 + 강제 종료 유예 뒤 자식 프로세스 종료 |

- **출력:** `DEADLINE=PASS|FAIL|INCOMPLETE`. 모듈을 불러오지 못하면 `INCOMPLETE`(이미지가 오래됨)
  시간 판정은 자식의 모듈 import 및 준비 완료 직후 monotonic 시각부터 계산한다. 프로세스 시작 시간은 제외하되 전체 프로세스 timeout은 유지한다.
- **완료 조건:** 오프라인 테스트(실패 주입 포함). 워커 허용 툴 표와 이미지 설정은 바꾸지 않는다. 문서에 "시간 제한 모듈을 샌드박스에서 확인하는 것이며 워커 요청 전 구간 확인은 아니다" 명시

### T3. `orchestra/security/ingestion.py` 제거

- **먼저 확인:** `admit_plugin`·`security.ingestion` 을 코드·테스트·스크립트에서 부르는 곳이 없는지. 있으면 지우지 말고 건너뜀
- **함께:** `HANDOFF_NEXT.md` 4단계의 "아직 연결하지 않은 것" 갱신
- **완료 조건:** §0 전체 검사 통과. `intake.py`·`scanner.py` 의 동작은 바꾸지 않는다

### T4. `review_kept_ratio` feedback

- **내용:** 병렬 리뷰 결과(`orchestra/modules/review_adapter.py` `review_document`)의 `kept / (kept + dropped)` 를 LangSmith feedback 으로 남긴다
- **방식:** 코어에는 개수만 담은 이벤트를 남기고, 전송은 `orchestra/observability/` 에서 `safe_call()` 로 한다. `tracing.py` 의 `security:decision` 처리와 `tests/test_decision_tracing.py` 를 따른다
- **완료 조건:** 오프라인 수신 서버 테스트. 이슈가 0건이면 보내지 않음. closed 모드와 관측 꺼짐에서는 0바이트. 파일명·요약 등 리뷰 내용은 보내지 않음. 전송 실패가 응답에 영향 없음
  전송은 단일 데몬 스레드에서 수행하며 대기 큐는 64개, 처리 중 1개로 제한한다. 가득 차면 새 항목을 버리고 종료 시 배출을 기다리지 않는다. span 및 feedback 생성은 모두 요청 스레드 밖에서 수행한다. feedback은 1회만 시도한다. 기본 SDK 클라이언트로 루프백 404·500·무응답·연결 거부에서도 병렬 리뷰 결과가 동일하고 5초 내 반환되는지 검사한다.

### T5. `concert_payment` 조직

- **만들 것:** `orgs/concert_payment.yaml`(concert_demo + payment), `scenarios/concert_payment_approved.yaml`, `scenarios/concert_payment_rejected.yaml`, 테스트
- **흐름:** 좌석 `hold_seats` → `create_payment_intent(hold_ids)` → 승인 → `capture_payment` → `confirm_booking`. 설계의 `book_tickets` 는 만들지 않고 payment 의 확정 툴을 쓴다(설계 이탈로 기록)
- **완료 조건:** 승인 시 capture 정확히 1회, 거절 시 0회. 여행 결제와 같은 결제 필터가 적용됨. `orchestra/` 변경 0(필요해지면 건너뜀). `test_core_never_imports_domains`, 두 백엔드 동일성 테스트, preset drift 검사 통과. README·문서의 시나리오 수 갱신(두 언어)

## 3. 설계 후에 착수 (지금 코드를 쓰지 않는다)

Claude 가 설계를 먼저 쓴다.

| # | 항목 | 설계에서 정할 것 |
|---|---|---|
| D1 | 쓰기·셸 툴(`fs_write`·`fs_edit`·`shell_run`), Claude 툴 어댑터 | 샌드박스 off 일 때 지금은 인자만 돌려줌(설계 §7.3 은 diff), 승인 여부, 시간 제한이 하위 프로세스를 끝내지 못함, hookify 규칙 연결 |
| D3 | 외부 판정 서비스 연결 | 서비스 선정, 장애 시 동작 |
| D8 | 샌드박스를 거치는 결제 | 승인 증명, 제공자 쪽 원자적 장부. 지금은 거부가 정상 |
| W1 | 웹 툴과 egress | 평문 HTTP 403 과 예외를 삼키는 툴은 감지 못 함. 추론 호스트 허용 금지 |
| L1 | `ralph_loop_cap`, feature/platform 팀, 7단계 워크플로 | 설계 §7.4·§7.6·§12.3. `loop_adapter.py` 는 있고 팀 출구 연결이 없음 |

## 4. 사용자 몫 (Codex 가 하지 않는다)

**실행** — WSL2 에서, 다른 nemoclaw 작업이 없을 때. 출력이 붙어 오면 원인을 고치는 PR 을 만든다.

| # | 할 일 | 명령·조건 |
|---|---|---|
| B1 | 부하·재시작·메모리 점검 | `python scripts/nemoclaw_load_check.py`, `docker stats --no-stream` |
| B2 | 샌드박스 다시 만들기(워커 수정·상한 반영) | 승인 필요. `scripts/nemoclaw_worker_sandbox.py` |
| B3·B4 | 파일 툴, 시간 제한 실설치 확인 | T1·T2 완료 후 |
| B5 | DNS·이웃 점검 | `python scripts/nemoclaw_isolation_check.py --dns` (`--peer HOST:PORT`) |
| B6 | egress 거절 → 격리 실설치 확인 | 네트워크를 쓰는 툴이 생긴 뒤(W1) |

**결정**

| # | 항목 |
|---|---|
| C1 | 샌드박스 CPU·메모리 상한 값 (B1 결과 필요) |
| C2 | 작업 파일을 샌드박스에 넣는 방식 |
| C3 | 정책 정리: `brew-balanced` 제거, 프리셋 적용, 키 형식 확인 (`HANDOFF_NEXT.md` 5단계) |
| C4 | Claude API 연결 (나중). `ProviderBuilder` 는 있고 서비스에서 부르지 않음 |
| D2 | `code_explorer` 를 어느 팀에 둘지 |
| D6·D7 | 실제 LangSmith 서버 확인, garak 전체 실행 (계정·키·환경) |

## 5. 설계에만 있고 순서가 없는 것 (요청이 있을 때만)

`nb_read`(기존 `test_tool_mapping.py` 가 `NotebookRead` 제외를 기대하므로 결정 필요) · `todo_write`(`state.py` 없음) · `lsp_diagnostics` · `render_playground` · `docs_steward` · `output_style` 필터 · 2단 검증 코드 리뷰 · 조직도에서 `ClaudeCliAgent` 사용(`exec: cli`) · `release_hold`

## 6. 설계 이탈 (구현이 우선)

| 항목 | 설계서 | 실제 구현 | 이유 |
|---|---|---|---|
| `ToolSpec.egress` | `list[str]` | `list[EgressRule]`(host/port/protocol/rules) | preset 에 L7 규칙 필요 |
| `orchestra/state.py` | OrchestraState 등 | 없음. `TaskBrief`/`TeamReport` 는 `hierarchical_tools.py` | 상태는 `Runtime`(승인 장부·이벤트)이 담당 |
| 멱등성 | 필터가 이전 결과 반환 | 필터는 키 주입만, 중복 방지는 장부 | 필터는 결과를 돌려줄 수 없음 |
| 결제 금액 | `create_intent(amount)` | `create_payment_intent(hold_ids)`, 서버가 계산 | 금액 위조 방지 |
| `confirm_booking` | COMMIT | RESERVE | 금전 이동 없음, 이중 승인 방지 |
| 승인 필터 | payment 도메인 | 코어 `side_effect_policy` + 툴 래퍼 마지막 방어선 | 도메인과 무관하게 보호 |
| 상주 워커 실행 | `nemoclaw exec` | OpenShell SSH | `exec` 는 입력을 EOF 까지 모음 |
| 워커 이미지 | `onboard --from` | `openshell sandbox create --from` | NemoClaw 런타임 없는 이미지 |
| `fs_grep` | 정규식 | 문자열 검색 | 비용을 입력 크기에 비례하게 |
| 승인 payload | 1개 | 체인의 첫 `REQUIRE_APPROVAL` 것을 사용 | 금액·가맹점 문구가 쓰이도록 순서 지정 |
| 시뮬레이션 `--mode` | print 는 툴 직접 호출 | 둘 다 실제 그래프(print 는 서사 출력) | 직접 호출은 검증 가치가 없음 |
| 객실 hold 해제 | 거절 시 해제 | TTL(15분) 자동 만료 | 에이전트당 툴 3개 제한 |

그 밖의 이탈(승인 값, 감사 로그, 결정 계층)은 `HANDOFF_NEXT.md` 1·4단계에 있다.

## 7. 건드리기 전에 알 것

1. **interrupt 재개 = 툴 노드 재실행.** `tool_wrapper.run` 에서 `hitl.request()` 앞의 코드는 부작용이 없어야 한다. 깨면 결제가 두 번 된다(`test_approval_resume_runs_capture_exactly_once`).
2. `_detach_to_supervisor` 를 지우면 팀 내 handoff 중 팀장이 끼어든다(`test_handoff_does_not_wake_team_supervisor_midway`).
3. `thread_id` 는 LangGraph config 에서 읽는다. 새 코드에서 `rt.thread_id` 를 쓰지 않는다.
4. 영속 장부(SQLite)의 COMMIT 은 로컬 mock/Fake 경로만 허용한다. 체크포인트·hold·모델 큐는 영속화하지 않는다.
5. egress 격리 상태는 런타임별 프로세스 메모리다.
6. 지속 워커는 샌드박스당 요청을 하나씩 처리한다. 시간 제한은 툴이 띄운 하위 프로세스를 끝내지 못한다.
7. 실모델·실제 LangSmith 서버는 확인하지 않았다. 실설치 확인 범위는 `NEMOCLAW_REALITY.md` §3 이 기준이다.
8. `budget` 필터는 재개 시 호출 수가 1–2 늘 수 있다. 프롬프트 `file:` 경로는 저장소 루트 기준이다.
