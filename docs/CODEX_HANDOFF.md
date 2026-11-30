# Codex 인수인계 — 남은 개발 (2차)

> 기준일 2026-11-30 · 기준 코드 PR #28(`codex/t1-t5`, head `cfee14f`)을 merge 한 `main` · 작업 규칙 [`AGENTS.md`](../AGENTS.md) · 설계 [`DESIGN.md`](DESIGN.md) · 진행 기록 [`HANDOFF_NEXT.md`](HANDOFF_NEXT.md) · 실측 [`NEMOCLAW_REALITY.md`](NEMOCLAW_REALITY.md)
> 분담: **Claude 설계·검수, Codex 코드.** 1차 판의 T1–T5 는 PR #28 로 끝났다(원문은 git 이력).

**Codex 가 할 일은 §2 의 T6–T9 다. 중간에 묻거나 멈추지 말고 이어서 끝낸 뒤 한 번만 보고한다.** 진행·중단 기준은 §1. §3–§5 는 하지 않는다.

## 0. 시작

Linux 또는 WSL2, **Python 3.11 이상**. CI 는 3.11 이므로 3.12 이후에만 있는 문법·API 는 쓰지 않는다. WSL 에서는 홈 디렉터리 아래에서 작업하고 다른 체크아웃은 건드리지 않는다.

**준비** (그대로 실행)

```bash
[ -d ~/orchestra-codex ] || git clone https://github.com/ai-agent-orchestrator/langsmith-multi-agent-nemoclaw ~/orchestra-codex
cd ~/orchestra-codex && git fetch origin
git merge-base --is-ancestor cfee14f origin/main || { echo "PR #28 not merged: STOP"; exit 1; }
git switch codex/t6-t9 2>/dev/null || git switch -c codex/t6-t9 --no-track origin/main
git merge --no-edit origin/main
[ -d .venv ] || python3 -m venv .venv
. .venv/bin/activate && pip install -e ".[dev]"
```

세 번째 줄이 `STOP` 을 출력하면 **아무것도 하지 말고 보고한다**(PR #28 이 아직 merge 되지 않음).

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

통과 기준은 `CHECKS=PASS`(실패 0)다. 테스트 개수는 참고값이다: PR #28 head 에서 일반 사용자 `821 passed, 4 deselected`, root `820 passed, 1 skipped, 4 deselected`. **개수가 달라도 실패가 없으면 진행**하고 실제 값을 PR 에 적는다.

## 1. 지켜야 할 것 (AGENTS.md 에 더해)

| 구분 | 규칙 |
|---|---|
| 브랜치 | `codex/t6-t9` 하나. 항목마다 commit, 끝에 **PR 1개**. **merge 하지 않는다**(검수 후 대표가 결정) |
| 테스트 | 기존 테스트는 수정·삭제하지 않는다. 새 동작에는 새 테스트. PR #28 에서 추가된 테스트도 "기존"이다 |
| 실설치 | `nemoclaw`·`openshell` 명령 실행, 정책 변경, 샌드박스 생성·삭제를 하지 않는다. `policy set` 금지 |
| 워커 | 요청 형식에 실행 함수·승인 플래그·명령을 추가하지 않는다. COMMIT 거부 유지. 점검용 툴을 허용 툴 표에 넣지 않는다. 워커가 읽는 `orgs/claude_dev.yaml` 의 **기존 에이전트 툴 grant 를 바꾸지 않는다**(바꾸면 이미지 재생성이 필요해진다) |
| 샌드박스 정책 | `nemoclaw/policy-worker.yaml` 의 `network_policies: {}`, `compatibility: hard_requirement` 유지 |
| 관측 | 새 LangSmith 호출은 `safe_call()` 경유. 요청 내용(메시지·파일명·요약·리뷰 본문·인자)을 보내지 않는다. closed·관측 꺼짐은 0바이트 |
| 문서 | 실설치에서 돌리지 않은 것은 "미확인". 공개 저장소이므로 개인 경로·사용자명·키·비공개 자료를 쓰지 않는다 |

### 진행·중단 기준

| 상황 | 처리 |
|---|---|
| 개수·버전·경고가 문서와 다르지만 실패는 없음 | 진행. PR 에 적는다 |
| 내가 만든 변경 때문에 검사가 실패 | 고치고 다시 검사 |
| 항목을 끝내려면 기존 테스트나 §1 규칙을 바꿔야 함, 또는 문서의 전제가 코드와 다름 | **그 항목만 건너뛴다.** 그 항목의 변경을 되돌리고 이유를 PR 에 적은 뒤 다음 항목 |
| `[VERIFY]` 한 SDK API 가 없음 | 기능 탐지 + 기존 동작으로 강등(아래 각 항목의 "없으면"). 검증 기록에 적는다 |
| 설계가 모호함 | 변경이 작고 실패 시 차단되는 쪽을 고르고 "설계 이탈"에 적는다 |
| 시작 검사에서 실패, 또는 도구 설치에 관리자 권한이 필요 | 전체 중단, 보고 |
| push 나 PR 생성이 안 됨 | commit 은 남기고, 비교 URL 이나 오류를 보고 |

### 마무리

전체 검사 통과 → push → PR 1개(`AGENTS.md` 본문 템플릿 + 항목별 `완료`/`건너뜀(이유)` 표) → CI 가 실패하면 고쳐서 다시 push → 보고 1회. 3번 고쳐도 실패하면 그 상태를 보고한다.

## 2. 할 일 (T6 → T9)

| # | 작업 | 크기 | 이유 |
|---|---|---|---|
| T6 | `review_kept_ratio` 를 요청 트레이스에 연결 | 소 | PR #28 검수: feedback 이 독립 run 에 붙어 어느 리뷰 요청의 값인지 LangSmith 에서 알 수 없음 |
| T7 | 백그라운드 전송기 fork 안전 | 소 | PR #28 검수: fork 된 자식에서는 스레드가 없는데 `worker` 가 설정돼 있어 큐만 차고 영원히 전송되지 않음 |
| T8 | `feature_lead` 팀 + 팀 출구 반복(`loop`) + `ralph_loop_cap` 시나리오 | 중 | 설계 §7.4·§8·§12.3. `loop_adapter.loop_node` 는 있고 팀 출구 연결과 필수 시나리오가 없음 |
| T9 | 문서 정리 | 소 | 시나리오 수, `HANDOFF_NEXT.md` 의 T4/T5 절 위치, 설계 이탈 표 |

### T6. `review_kept_ratio` 를 요청 트레이스에 연결

- **지금:** `Observation.report_review_counts()` 가 개수만 큐에 넣고, 백그라운드에서 **부모 없는** `review:counts` span 을 만들어 거기에 feedback 을 단다.
- **바꿀 것:** 요청 스레드에서 이벤트를 받을 때 **현재 run 의 위치 정보 문자열 하나만** 캡처하고, 백그라운드 span 을 그 run 의 자식으로 만든다.
  1. `report_review_counts()` 안(요청 스레드)에서 현재 run tree 를 얻어 `dotted_order` 문자열만 꺼낸다. `[VERIFY]` `langsmith.run_helpers.get_current_run_tree()` 와 `RunTree.dotted_order` (0.16.x).
  2. 값 검증: `str`, 길이 ≤ 2048, 형식 `^[0-9TZ]+[0-9a-f-]{36}(\.[0-9TZ]+[0-9a-f-]{36})*$` 에 맞지 않으면 버리고 지금처럼 독립 span.
  3. 백그라운드 `deliver()` 에서 `tracing_context(parent={"langsmith-trace": dotted_order})` 로 부모를 지정해 `review:counts` span 을 만든다. `[VERIFY]` `langsmith.tracing_context(parent=...)` 가 dict 헤더를 받는지. **`baggage` 헤더는 만들지 않는다**(부모 metadata·tags 가 복사되지 않게).
  4. 클로저가 잡는 것은 `kept`, `dropped`, `client`, `mode`, `dotted_order`(문자열) 뿐이다. run tree 객체·config·메시지를 잡지 않는다.
- **없으면:** 1 또는 3 의 API 가 없으면 지금 동작(독립 span) 유지. 검증 기록에 적는다.
- **완료 조건:** 루프백 수신 서버 테스트에서
  - 관측을 켠 `pr_review_parallel` 실행 → 수신된 `review:counts` run 의 `trace_id` 가 요청 루트 run 과 같고 `parent_run_id` 가 요청 트레이스 안의 run 이다.
  - `review:counts` run 의 metadata/extra 에 `kept`·`dropped` 외의 요청 metadata 가 없다(부모 baggage 미복사).
  - 형식이 틀린 `dotted_order` 를 주입하면 독립 span 으로 보내고 예외가 없다.
  - PR #28 의 404·500·무응답·연결 거부·5초 시험이 그대로 통과한다.

### T7. 백그라운드 전송기 fork 안전

- **바꿀 것:** `orchestra/observability/background.py` 에서 `os.register_at_fork(after_in_child=...)` 로 자식 프로세스의 `BackgroundSender` 상태(큐·락·`worker`)를 새로 만든다. 부모의 대기 항목은 자식에 넘기지 않는다(버림). `register_at_fork` 가 없는 플랫폼에서는 아무것도 하지 않는다.
- 등록은 모듈 전역 `review_sender` 에 대해 한 번만. 테스트용으로 만든 다른 인스턴스는 각자 등록되거나 약한 참조로 관리한다(종료 시 누수·중복 실행 없게).
- **완료 조건:** Linux 에서 `multiprocessing.get_context("fork")` 자식이 `submit()` 한 작업이 실행되는 테스트(다른 플랫폼은 skip). 부모가 먼저 스레드를 띄운 상태에서 fork 해도 통과. 기존 상한(대기 64 + 처리 1)·버림·데몬 시험 유지.

### T8. `feature_lead` 팀 + 팀 출구 반복 + `ralph_loop_cap`

설계 §7.4 `ralph-loop` 행, §8 `loop_control.py` 행, §12.3 `ralph_loop_cap` 의 **첫 단계**만 한다. 7단계 워크플로(`feature_dev_7phase`), `platform_lead`, `code_explorer` 배치(사용자 결정 D2)는 하지 않는다.

**1) 스펙** — `orchestra/specs.py`

```python
class LoopSpec(BaseModel):
    judge: str                                   # 팀 멤버 AgentSpec.id. 이 에이전트의 판정으로 종료를 결정
    max_iterations: int = Field(default=3, ge=1, le=10)

class TeamSpec(BaseModel):
    ...
    loop: Optional[LoopSpec] = None
```

**2) 검증** — 그래프를 만들기 전(`check_parallel_teams` 와 같은 자리, 함수는 새로). 어긋나면 `ValueError`, 그래프를 만들지 않는다.
- `judge` 는 그 팀의 직속 멤버이고 에이전트다(하위 팀 아님).
- `loop` 와 `parallel` 은 함께 쓸 수 없다. 루트 팀에는 `loop` 를 둘 수 없다.
- 반복 팀 아래(하위 팀 포함) 모든 에이전트의 툴은 `SideEffect.READ` 만. 이유: 반복은 팀을 다시 실행하므로 승인 interrupt·부작용이 중복된다(§7 의 1번).

**3) 판정 형식** — 순수 함수 `parse_verdict(text: str) -> Verdict | None` (`orchestra/modules/loop_adapter.py`)
- 판정 에이전트의 마지막 출력 전체가 JSON 객체 하나: `{"verdict": "approve" | "reject", "reasons": [문자열 ≤300자, 최대 5개]}`. 다른 키·코드 펜스·앞뒤 문장이 있으면 `None`.
- `None` 은 **reject 로 취급**(통과로 세지 않는다). 이유 코드 `verdict_invalid`.

**4) 실행** — 새 모듈 `orchestra/patterns/loop_team.py`. `build_team` 에서 `t.loop` 가 있으면 지금처럼 supervisor 팀을 컴파일한 뒤(`inner`) 그것을 감싼 그래프를 돌려준다(이름은 팀 이름 그대로, 부모가 보는 이름이 바뀌지 않게).
- `loop_node(step, is_done, max_iterations=...)` 를 재사용한다. `max_cost` 는 쓰지 않는다(아래 설계 이탈).
- `step(prev, i)`: 입력 메시지 = 바깥 상태의 원래 메시지 + (i ≥ 2 이면) 정해진 형식의 재작업 지시 1개 `재작업 {i}/{N}: <이전 판정의 reasons 를 줄바꿈으로>`. 이전 반복의 대화 기록은 넘기지 않는다(문맥이 커지지 않게). `inner.invoke(..., config)` 에 `run_name=f"loop_iter:{i}"` 를 준다(§8 의 반복별 child run). 반환값은 결과 메시지 중 `name == judge 의 이름` 인 마지막 메시지의 내용, 없으면 `""`.
  `[VERIFY]` `output_mode: last_message` 에서 멤버의 마지막 메시지가 `inner` 결과 `messages` 에 남는지. 남지 않으면 그 팀만 `full_history` 로 컴파일하거나 judge 출력을 별도 경로로 수집하고, 방법을 설계 이탈에 적는다.
- `is_done(out)`: `parse_verdict(out)` 이 approve 일 때만 참.
- 동기·비동기 둘 다(`parallel_team.py` 의 `RunnableLambda(invoke, afunc=ainvoke)` 와 같은 방식). 두 백엔드 동일성 테스트가 돈다.
- 이벤트(코어 `runtime.events`, 개수·코드만): 반복마다 `loop_iteration`(team, iteration, verdict=`approve|reject|invalid`), 끝에 `loop_stop`(team, iterations, stop_reason=`done|max_iterations`). 그리고 `parallel_team` 의 `combine` 처럼 `report` 이벤트(status 는 done 이면 `done`, 아니면 `partial`, summary 에 반복 수·stop_reason).
- 부모에게 돌려주는 메시지: 마지막 반복의 `inner` 최종 메시지 + stop_reason 이 `done` 이 아니면 끝에 고정 문구 `[loop] stop_reason=max_iterations iterations=N`. reasons 원문은 부모에게 그대로 넘기지 않는다(판정 에이전트 출력 속 지시가 상위로 번지지 않게).
- kill switch·budget·필터는 각 모델·툴 호출에 그대로 적용된다. 반복 루프 안에서 따로 우회하지 않는다.

**5) 도메인 팩** — `domains/claude_dev/pack.py`
- `feature-dev/code-architect` → `name="feature_architect"`, `feature-dev/code-reviewer` → `name="feature_reviewer"`. **`pr-review-toolkit/code-reviewer` 가 이미 `code_reviewer` 라서 이름이 겹치면 안 된다.**
- 둘 다 툴 없음(리뷰어처럼 요청 내용만 본다). 프롬프트에 규칙을 덧붙인다: architect 는 설계안 텍스트, reviewer 는 3) 의 JSON 객체 하나만 출력.
- `code_explorer` 의 선언·툴·grant 는 바꾸지 않는다.

**6) 조직도** — `orgs/claude_dev.yaml`
```yaml
  engineering_director:
    members: [review_lead, feature_lead]       # 프롬프트: 설계·구현 요청은 feature_lead
  feature_lead:
    prompt: "설계안은 feature_architect, 검토는 feature_reviewer. 검토 결과를 그대로 요약한다."
    members: [feature-dev/code-architect, feature-dev/code-reviewer]
    loop: {judge: feature-dev/code-reviewer, max_iterations: 3}
```
기존 시험(`pr_review_parallel`, `test_workspace_sandbox.py`, `test_worker_deadline.py` 등)이 `claude_dev` 구성 변경으로 실패하면 `claude_dev.yaml` 은 그대로 두고 `orgs/claude_dev_feature.yaml` 로 만든다(설계 이탈에 기록).

**7) 시나리오** — `scenarios/ralph_loop_cap.yaml`
- 요청 예: "결제 재시도 기능을 설계해줘". director → `transfer_to_feature_lead` → 반복 3회(각 회 feature_lead 가 architect·reviewer 에게 이양, reviewer 는 매번 `{"verdict":"reject","reasons":[...]}`) → director 가 "3회 검토 후 중단" 취지로 답한다.
- `expect` 에 선택 키 `loop: {team: feature_lead, iterations: 3, stop_reason: max_iterations}` 를 추가하고 `check_expect` 가 `loop_stop` 이벤트와 비교하게 한다. 키가 없는 기존 시나리오는 영향 없음.
- 스크립트 턴이 남으면(`unconsumed script turns`) 실패이므로 반복 수에 맞춰 턴을 적는다.

**완료 조건**
- `parse_verdict` 단위 테스트(approve, reject, 다른 키, 펜스, 앞뒤 문장, 길이·개수 초과 → `None`).
- 검증 테스트: judge 가 멤버 아님, 하위 팀 judge, parallel+loop, 루트 loop, READ 아닌 툴 → 각각 `ValueError`.
- 2회째 approve → `iterations=2, stop_reason=done`, 판정 형식 오류만 계속 → `max_iterations` 이고 통과로 세지 않음.
- `ralph_loop_cap` 이 `test_scenario_meets_expectations`·두 백엔드 동일성·`--mode print`·`--mode graph --sandbox fake --security-mode closed` 에서 통과.
- 관측을 켠 실행에서 `loop_iter:1..3` run 이 생긴다(루프백 수신 서버). closed 모드는 0바이트.
- `test_core_never_imports_domains` 통과(`loop_team.py` 는 도메인을 import 하지 않는다).

### T9. 문서 정리

- README 두 언어의 시나리오 수 11 → 12, `ralph_loop_cap` 한 줄 설명.
- `HANDOFF_NEXT.md`: 끝에 붙어 있는 "T4"·"T5" 절을 "작업 환경 주의" 위의 새 절 "T 작업 기록"으로 옮기고 T6–T8 기록을 같은 형식으로 추가. `claude_dev` 가 "리뷰 팀만 있다"는 1단계 서술 옆에 갱신 표시.
- `domains/claude_dev/pack.py`·`orgs/claude_dev.yaml` 머리 주석의 "feature 팀 없음" 갱신.
- 이 문서 §6 설계 이탈 표에 T8 의 이탈을 추가.

## 3. 설계 후에 착수 (지금 코드를 쓰지 않는다)

Claude 가 설계를 먼저 쓴다.

| # | 항목 | 설계에서 정할 것 |
|---|---|---|
| D1 | 쓰기·셸 툴(`fs_write`·`fs_edit`·`shell_run`), Claude 툴 어댑터 | 샌드박스 off 일 때 지금은 인자만 돌려줌(설계 §7.3 은 diff), 승인 여부, 시간 제한이 하위 프로세스를 끝내지 못함, hookify 규칙 연결 |
| D3 | 외부 판정 서비스 연결 | 서비스 선정, 장애 시 동작 |
| D8 | 샌드박스를 거치는 결제 | 승인 증명, 제공자 쪽 원자적 장부. 지금은 거부가 정상 |
| W1 | 웹 툴과 egress | 평문 HTTP 403 과 예외를 삼키는 툴은 감지 못 함. 추론 호스트 허용 금지 |
| L2 | 7단계 워크플로(`feature_dev_7phase`, Clarify interrupt), `platform_lead` | T8 의 반복 팀은 READ 만 허용하므로 Clarify interrupt 와 쓰기 단계는 별도 설계 필요 |

## 4. 사용자 몫 (Codex 가 하지 않는다)

**실행** — WSL2 에서, 다른 nemoclaw 작업이 없을 때. 출력이 붙어 오면 원인을 고치는 PR 을 만든다.

| # | 할 일 | 명령·조건 |
|---|---|---|
| B1 | 부하·재시작·메모리 점검 | `python scripts/nemoclaw_load_check.py`, `docker stats --no-stream` |
| B2 | 샌드박스 다시 만들기(워커 수정·상한 반영) | 승인 필요. `scripts/nemoclaw_worker_sandbox.py`. T1·T2 점검은 이미지에 `deadline.py`·워크스페이스 툴이 있어야 의미가 있다 |
| B3 | 파일 읽기 툴 실설치 확인 | `NEMOCLAW_TRANSPORT=ssh_stream NEMOCLAW_EXEC_VERIFIED=1 ORCHESTRA_CAPABILITY_KEY_FILE=<master-key-file> python scripts/nemoclaw_workspace_check.py` → `WORKSPACE=PASS` 기대. probe 는 시험 디렉터리를 `0700` 으로 만든다: SSH 사용자와 워커 사용자가 다르면 `read_text` 등이 `UNKNOWN`/`FAIL` 이 될 수 있으니 그 경우 출력 그대로 붙여 준다 |
| B4 | 시간 제한 실설치 확인 | `python scripts/nemoclaw_deadline_check.py` → `DEADLINE=PASS` 기대. `INCOMPLETE` 면 이미지가 오래됐을 가능성(B2) |
| B5 | DNS·이웃 점검 | `python scripts/nemoclaw_isolation_check.py --dns` (`--peer HOST:PORT`) |
| B6 | egress 거절 → 격리 실설치 확인 | 네트워크를 쓰는 툴이 생긴 뒤(W1) |

**결정**

| # | 항목 |
|---|---|
| C1 | 샌드박스 CPU·메모리 상한 값 (B1 결과 필요) |
| C2 | 작업 파일을 샌드박스에 넣는 방식 |
| C3 | 정책 정리: `brew-balanced` 제거, 프리셋 적용, 키 형식 확인 (`HANDOFF_NEXT.md` 5단계) |
| C4 | Claude API 연결 (나중). `ProviderBuilder` 는 있고 서비스에서 부르지 않음 |
| D2 | `code_explorer` 를 어느 팀에 둘지 (설계 §7.6 은 `feature_lead`. T8 은 넣지 않음) |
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
| 객실·좌석 hold 해제 | 거절 시 해제 | TTL(15분) 자동 만료 | 에이전트당 툴 3개 제한 |
| 콘서트 결제 확정 | `book_tickets` | payment 의 `confirm_booking` (T5) | 코어·도메인 변경 없이 같은 결제 필터 재사용 |
| `review_kept_ratio` | 리뷰 run 의 feedback | 백그라운드 `review:counts` span 의 feedback, T6 이후 요청 트레이스의 자식 | 관측 장애가 요청을 지연시키지 않게(T4 검수) |
| 팀 반복 상한 | `max_iterations`·`max_cost` | `max_iterations` 만 (T8) | 단계별 비용을 잴 수단이 없음. 비용은 `budget` 필터가 담당 |
| 판정 메시지 선택 | name이 judge인 마지막 메시지 | tool_calls 없는 judge의 마지막 AIMessage | SDK가 동일 이름으로 transfer-back 메시지를 덧붙임. last_message에서 실제 판정은 유지됨 |
| 반복 팀 비동기 | 동기 run_loop | 같은 loop_node를 스레드에서 실행하고 inner.ainvoke는 원래 이벤트 루프로 전달 | 벤더 원본을 바꾸지 않고 동기·비동기 종료 판정을 공유. 취소 시 진행 중 future 취소 |
| 반복 팀 판정 전달 | 최종 메시지 | 최종 메시지의 판정 reasons는 제거하고 judge JSON 자체는 verdict 코드로 축약 | 상위에 판정 속 지시문이 전파되지 않게 |
| 반복 팀 툴 | 제한 없음 | READ 만 (T8) | 재실행 시 승인 interrupt·부작용 중복 방지 |

그 밖의 이탈(승인 값, 감사 로그, 결정 계층)은 `HANDOFF_NEXT.md` 1·4단계에 있다.

## 7. 건드리기 전에 알 것

1. **interrupt 재개 = 툴 노드 재실행.** `tool_wrapper.run` 에서 `hitl.request()` 앞의 코드는 부작용이 없어야 한다. 깨면 결제가 두 번 된다(`test_approval_resume_runs_capture_exactly_once`). 반복 팀(T8)이 READ 만 허용하는 이유이기도 하다.
2. `_detach_to_supervisor` 를 지우면 팀 내 handoff 중 팀장이 끼어든다(`test_handoff_does_not_wake_team_supervisor_midway`).
3. `thread_id` 는 LangGraph config 에서 읽는다. 새 코드에서 `rt.thread_id` 를 쓰지 않는다.
4. 영속 장부(SQLite)의 COMMIT 은 로컬 mock/Fake 경로만 허용한다. 체크포인트·hold·모델 큐는 영속화하지 않는다.
5. egress 격리 상태는 런타임별 프로세스 메모리다.
6. 지속 워커는 샌드박스당 요청을 하나씩 처리한다. 시간 제한은 툴이 띄운 하위 프로세스를 끝내지 못한다.
7. 실모델·실제 LangSmith 서버는 확인하지 않았다. 실설치 확인 범위는 `NEMOCLAW_REALITY.md` §3 이 기준이다(§3.6·§3.7 은 실설치 미확인).
8. `budget` 필터는 재개 시 호출 수가 1–2 늘 수 있다. 프롬프트 `file:` 경로는 저장소 루트 기준이다.
9. 관측 리스너는 `Observation.report_decision` 하나이고 `kind` 로 분기한다(`review_counts` 포함). `service()` 의 중복 등록 방지가 이 함수 identity 로 검사하므로 이름을 바꾸거나 리스너를 늘리지 않는다. 새 이벤트를 보내려면 같은 함수 안에서 분기한다.
10. `review_sender` 는 모듈 전역 데몬 스레드다. 테스트에서는 새 `BackgroundSender` 를 만들어 쓰고, 전역 인스턴스의 큐를 비운다고 가정하지 않는다.
