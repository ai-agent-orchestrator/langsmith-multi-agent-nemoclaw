# Codex 인수인계 — NemoClaw 완료까지 전체 로드맵 (3차)

> 기준일 2026-11-30 · 기준 코드 `main` `d5d04a8` · 작업 규칙 [`AGENTS.md`](../AGENTS.md) · 설계 [`DESIGN.md`](DESIGN.md) · 직전 묶음 [`CODEX_HANDOFF.md`](CODEX_HANDOFF.md)(T6–T9)
> 분담: **Claude 설계·검수, Codex 코드, 대표(사용자) 실설치 실행·결정.**
> 이 문서는 지금까지 "설계 후 착수"(D1·D3·D8·W1·L2)와 "순서 없음"(§5)으로 남겨 둔 것을 **전부 설계해 순서를 매긴 것**이다. 여기 적힌 결정이 기본값이다. 대표가 다르게 정하면 그 항목만 바꾼다.

## 0. 완료 정의 — "NemoClaw 끝"

아래가 모두 참이면 끝이다. 각 줄은 담당 묶음을 가리킨다.

| # | 조건 | 묶음 |
|---|---|---|
| 1 | 설계서 §7.3 의 툴(읽기·쓰기·셸·웹)이 `orchestra-code`·`orchestra-web` 샌드박스에서 실행되고, 샌드박스가 없으면 dry-run diff 또는 fail-closed | B·D |
| 2 | 결제 COMMIT 이 `orchestra-payments` 샌드박스 안에서 **서명된 승인 증명**으로만 실행되고, 재시도·재개·워커 재시작에도 capture 가 최대 1회 | C |
| 3 | 샌드박스 3개(`orchestra-code`·`orchestra-payments`·`orchestra-web`)의 egress 가 서로 겹치지 않고, 추론 호스트는 어느 정책에도 없음 | B·C·D |
| 4 | 설계서 §12.3 필수 시나리오 8종 + 보너스 전부가 graph·print·fake 샌드박스에서 통과 | A·E |
| 5 | 설계서 §7.4 의 claude_dev 구성(리뷰·feature·platform 팀, 7단계 워크플로, guardrail·hookify 필터)이 동작 | A·E |
| 6 | 실설치 인수 시험 `scripts/nemoclaw_acceptance.py` 가 대표 PC 에서 `ACCEPTANCE=PASS` | F + 대표 |
| 7 | 문서(README 두 언어, `nemoclaw/README.md`, REALITY, DESIGN 이탈 표)가 실제 상태와 일치하고 "미확인" 이 남는 곳은 이유가 적혀 있음 | F |
| 8 | §8 "범위 밖" 항목은 구현하지 않고 이탈로 확정 기록 | F |

## 1. 진행 방식

### 1.1 묶음과 브랜치

| 묶음 | 항목 | 브랜치 | 시작점 |
|---|---|---|---|
| A | T6–T9 ([`CODEX_HANDOFF.md`](CODEX_HANDOFF.md)) | `codex/t6-t9` | `origin/main` |
| B | T10–T13 코드 샌드박스 완성 | `codex/b-code-sandbox` | A 브랜치 head |
| C | T14–T15 결제 샌드박스 | `codex/c-payments` | B 브랜치 head |
| D | T16 웹 툴 | `codex/d-web` | C 브랜치 head |
| E | T17–T20 claude_dev 완성 | `codex/e-claude-dev` | D 브랜치 head |
| F | T21–T22 인수 시험·문서 마감 | `codex/f-finish` | E 브랜치 head |

- **A → F 를 멈추지 않고 이어서 한다.** 묶음마다 PR 1개. PR 의 base 는 바로 앞 묶음 브랜치(A 만 `main`). **merge 하지 않는다.**
- 앞 묶음이 이미 `main` 에 merge 됐으면 그 묶음의 시작점은 `origin/main` 이고 base 도 `main` 이다. 시작할 때마다 `git fetch origin` 후 판단한다.
- 검수 수정 요청이 오면 그 묶음 브랜치에 commit 하고, 뒤 묶음 브랜치에는 **merge** 로 반영한다. 리베이스·강제 push 금지.
- 묶음 하나를 건너뛰어야 하면(§1.3) 다음 묶음은 그 앞 묶음 head 에서 시작하고, 건너뛴 묶음에 기대는 항목도 건너뛴다.

### 1.2 규칙 (CODEX_HANDOFF §1 을 그대로 따르고, 아래만 바뀐다)

| 바뀌는 규칙 | 이전 | 이후 | 적용 |
|---|---|---|---|
| 워커 툴 표 | READ 만 | `orchestra-code` 는 EXEC(`fs_write`·`fs_edit`·`shell_run`) 추가, `orchestra-web` 은 `web_fetch` | T11·T16 |
| 워커 COMMIT | 항상 거부 | `orchestra-payments` 에서 **유효한 승인 증명이 있을 때만** 실행. 그 밖의 샌드박스·증명 없음은 계속 `worker_commit_authorization_unavailable` | T14 |
| 워커 요청 형식 | 필드 추가 금지 | `approval_proof` 필드 1개만 추가 허용(서명된 데이터, 플래그 아님) | T14 |
| `claude_dev.yaml` grant | 기존 grant 변경 금지 | 기존 에이전트의 grant 는 여전히 바꾸지 않는다. **새 에이전트**에 새 툴을 줄 수 있다 | T17 |
| 샌드박스 정책 파일 | `policy-worker.yaml` 고정 | 그대로 고정. 새 샌드박스는 새 파일(`policy-payments.yaml`·`policy-web.yaml`) | T15·T16 |

변하지 않는 것: 실설치 명령 실행 금지, 기존 테스트 수정·삭제 금지, `third_party/` 원본 수정 금지, 비밀값·개인 정보 금지, 새 LangSmith 호출은 `safe_call()`.

### 1.3 진행·중단

CODEX_HANDOFF §1 의 표를 따른다. 추가:
- **이미지·샌드박스가 필요한 확인**은 오프라인 테스트(로컬 워커 프로세스)로 대신하고, 실설치 확인은 T21 인수 시험에 항목으로 넣는다. "실설치 미확인" 으로 문서화.
- `[VERIFY]` 대상이 설치본에 없으면 기능 탐지 후 해당 기능을 `unavailable` 로 두고 진행한다(그 항목 실패로 보지 않는다).
- 보고는 **F 까지 끝난 뒤 1회**. 묶음별 PR URL, 항목별 `완료`/`건너뜀(이유)`, 묶음별 CI 결과를 표로.

## 2. 기본 결정 (대표가 바꾸지 않으면 이대로 구현)

| # | 결정할 것 | 기본값 | 이유 |
|---|---|---|---|
| C1 | 샌드박스 CPU·메모리 | code `2` / `4Gi`, payments `0.5` / `512Mi`, web `0.5` / `512Mi`. `--no-limits` 로 끔 | B1 실측 전에도 폭주를 막는 보수적 상한. 실측 후 바꾼다 |
| C2 | 작업 파일을 샌드박스에 넣는 방식 | 호스트 스크립트가 허용 규칙을 통과한 파일만 tar 로 묶어 SSH 표준입력으로 보내고, 샌드박스의 고정 수신 코드가 안전하게 푼다(T10). 워커 요청으로 보내지 않는다 | 워커 요청 형식을 키우지 않고, 읽기 툴과 같은 거부 규칙을 재사용 |
| D1a | 샌드박스 안 쓰기·셸의 승인 | 승인 없음. 대신 `shell_run` 은 실행 파일 허용 목록만, 쓰기는 워크스페이스 안만 | 샌드박스가 격리 경계이고, 매 호출 승인은 개발 루프를 멈춘다 |
| D1b | 샌드박스 off 의 쓰기 | unified diff 만 반환(설계 §7.3) | 설계 그대로 |
| D2 | `code_explorer` 위치 | `feature_lead`(7단계 워크플로의 Exploration) | 설계 §7.6 |
| D3 | 외부 판정 서비스 | **연결하지 않는다.** `FailClosedClient` 계약 유지, 범위 밖 확정 | 운영 서비스가 없고, 없어도 로컬 결정 계층이 fail-closed |
| D8a | 승인 증명 서명 | 기존 HMAC-SHA256. 키는 마스터 키에서 `approval:<sandbox>` 로 파생, 해당 샌드박스에만 전달 | 새 암호 의존성(SBOM·잠금 파일 변경) 없이 샌드박스 간 위조 차단 |
| D8b | 실제 PG | 테스트 모드만. 실키(`live` 접두어 등, 설정값)는 기동 거부. 실결제 확인은 범위 밖 | 공개 저장소·개인 PC 에서 실결제 금지 |
| W1a | 웹 툴 | `web_fetch` 만, HTTPS 만, 허용 호스트 목록(`ORCHESTRA_WEB_ALLOW_HOSTS`)이 비면 툴 미등록. `web_search` 는 범위 밖 | 평문 HTTP 403 감지 공백을 HTTPS 강제로 없앰. 검색 제공자 없음 |
| L2 | 7단계 워크플로 | 자체 LangGraph 서브그래프. module-lib `orchestrator.build_langgraph` 는 쓰지 않음(툴 호출 불가 시그니처) | `pipeline_adapter` 는 범위 밖 이탈 |
| §5 | 순서 없던 항목 | `todo_write`·`lsp_diagnostics`·`output_style`·2단 검증 리뷰·`exec: cli`·`docs_steward` 는 구현(E). `nb_read`·`render_playground`·`release_hold`·`sandbox_cli` 는 범위 밖 | `nb_read` 는 기존 `test_tool_mapping.py` 가 제외를 기대. 나머지는 §8 |

## 3. 묶음 B — 코드 샌드박스 완성 (T10–T13)

### T10. 작업 파일 넣기·꺼내기 (C2)

- **만들 것:** `scripts/nemoclaw_workspace_push.py`, `scripts/nemoclaw_workspace_pull.py`, `orchestra/sandbox/nemoclaw/workspace_transfer.py`(호스트 쪽 수집·검증 순수 함수), `orchestra/sandbox/nemoclaw/workspace_receiver.py`(SSH 표준입력으로 보내는 고정 수신 코드), `tests/test_workspace_transfer.py`
- **push** `--src <호스트 디렉터리> --name <영문·숫자·-_ 1–64자>`
  1. 호스트에서 `src` 를 걷는다. 심볼릭 링크·장치·소켓은 건너뛴다. 이름 거부 규칙은 `tool_mapping.py` 의 `_DENIED_NAMES`·`_DENIED_PATTERNS`·`_ALLOWED_NAMES` 를 **그대로 import** 해 쓴다(규칙 복제 금지). `.git` 포함.
  2. 상한: 파일당 2,000,000바이트, 합계 50,000,000바이트, 파일 5,000개, 깊이 12. 넘으면 아무것도 보내지 않고 실패.
  3. 메모리에 tar 를 만든다: 일반 파일·디렉터리만, 모드 `0644`/`0755`, uid/gid 0, 이름 정규화, 시각 고정. 매니페스트(상대경로 → sha256)를 함께 넣는다.
  4. `workspace_probe` 와 같은 방식(SSH 표준입력, 바이트 수 지정 부트스트랩)으로 수신 코드를 보낸 뒤 tar 를 보낸다. 수신 코드는 `/sandbox/workspace/<name>` 이 **없을 때만** 같은 부모의 임시 디렉터리에 풀고 `rename` 한다. 절대경로·`..`·링크·장치·중복 이름·매니페스트 불일치는 거부하고 임시 디렉터리를 지운다. 표식 파일 `.orchestra-push.json`(토큰, 매니페스트) 을 남긴다.
  5. 출력은 고정 형식 `PUSH=PASS files=<n> bytes=<n>` 또는 `PUSH=FAIL reason=<code>`(코드: `name_invalid`·`exists`·`too_large`·`too_many`·`transport_failed`·`rejected`·`incomplete`). 샌드박스 출력 원문은 찍지 않는다.
- **pull** `--name <name> --out <호스트 디렉터리>`: 수신 코드가 표식의 매니페스트와 현재 내용을 비교해 **바뀌거나 새로 생긴 일반 파일만** tar 로 돌려준다(같은 상한·거부 규칙). 호스트는 `out` 이 비어 있을 때만 풀고, 바뀐 목록을 `CHANGED <상대경로>` 로, 마지막에 `PULL=PASS|FAIL` 을 출력한다. 파일 내용은 출력하지 않는다.
- `--delete --name <name>`: 표식 토큰이 맞을 때만 그 디렉터리를 지운다.
- **sandbox off/fake:** 같은 수집·검증 함수로 `ORCHESTRA_WORKSPACE/<name>` 에 복사한다(SSH 없이). 이 경로로 오프라인 테스트한다.
- **완료 조건:** 로컬 수신 프로세스 왕복(push → 수정 → pull 로 바뀐 파일만), 거부 규칙별 테스트(링크·`..`·`.env`·`x.pem`·상한·기존 이름), tar 조작 주입(매니페스트 불일치, 링크 멤버) 거부, 중간 실패 시 임시 디렉터리 잔여 없음. `NEMOCLAW_REALITY.md` §3.8 "실설치 미확인".

### T11. 쓰기·셸 툴 (D1)

- **위치:** `orchestra/catalog/tool_mapping.py` 에 추가(같은 경로 해석·거부 규칙 재사용), `CLAUDE_TOOLS` 에 `Write→fs_write`, `Edit→fs_edit`, `MultiEdit→fs_edit`, `Bash→shell_run`. `BashOutput`·`KillShell` 은 계속 dropped.
- **`fs_write(path, content)`**, **`fs_edit(path, old, new, replace_all=False)`** — `SideEffect.EXEC`, `sandbox="required"`, `sandbox_name="orchestra-code"`.
  - 경로는 읽기 툴과 같은 규칙(워크스페이스 안, 링크 따라가지 않음, 거부 이름). 새 파일의 상위 디렉터리는 이미 있어야 한다(`mkdir -p` 없음).
  - `content`·결과 파일 ≤ 2,000,000바이트, UTF-8 텍스트만. `fs_edit` 은 `old` 가 정확히 1번(또는 `replace_all`) 있어야 하고, 없으면 `edit_no_match`, 여럿이면 `edit_ambiguous`.
  - 쓰기는 디렉터리 fd 기준 임시 파일(`O_NOFOLLOW|O_EXCL`) → `fsync` → `rename`. 기존 하드 링크 파일은 `path_not_allowed`.
  - 반환: `{"path": 상대경로, "bytes": n, "diff": unified diff(최대 100,000자, 넘으면 truncated)}`.
- **샌드박스 off(D1b):** `tool_wrapper._execute` 의 EXEC dry-run 분기에서, 툴이 `preview(args) -> dict` 를 제공하면 그 결과를 기존 dict 에 **키를 더해** 돌려준다: `{"dry_run": True, "tool", "args", "note", "diff"}`. `preview` 는 로컬 워크스페이스를 **읽기만** 한다. 기존 키를 빼거나 바꾸지 않는다(기존 테스트 보호). `preview` 가 없는 EXEC 툴은 지금과 같다.
- **`shell_run(argv: list[str], cwd: str = ".", timeout_s: int = 60)`** — EXEC, required, `orchestra-code`.
  - `shell=False`. `argv[0]` 은 허용 목록의 이름만: 기본 `python`·`pytest`·`ruff`·`mypy`·`pyright`, 워커 설정 `ORCHESTRA_SHELL_ALLOW`(쉼표 목록)으로만 바꾼다. 이름은 `/opt/orchestra/venv/bin/<name>` 또는 `/usr/bin/<name>` 으로 해석, 없으면 `command_unavailable`. 그 밖은 `command_not_allowed`.
  - `argv` ≤ 64개, 각 ≤ 1,000자. `cwd` 는 읽기 툴 규칙으로 해석한 워크스페이스 안 디렉터리. `timeout_s` 1–120.
  - 환경변수는 고정 목록만(`PATH`, `HOME=<cwd>`, `LANG=C.UTF-8`, `PYTHONDONTWRITEBYTECODE=1`). 호스트·워커의 키·프록시 자격증명을 넘기지 않는다.
  - `start_new_session=True` 로 실행하고, 기한이 지나면 **프로세스 그룹 전체**에 SIGTERM → 1초 → SIGKILL. 이것으로 §7 "시간 제한이 하위 프로세스를 끝내지 못함" 을 `shell_run` 에서는 해소한다(다른 툴은 그대로).
  - 반환: `{"exit_code", "stdout", "stderr", "timed_out", "truncated"}`, stdout·stderr 각 100,000자 상한. 실패한 종료 코드도 `ok` 응답이다(툴 오류가 아님).
- **워커:** `orchestra-code` 허용 툴 표에 3개 추가. 워커 쪽 필터 재검사(pre_tool·post_tool·지시문 검사)를 그대로 통과해야 한다. 워커 이미지 재생성이 필요하다(대표 B2).
- **grant:** T11 에서는 어느 에이전트에도 주지 않는다(T17 의 `feature_implementer` 가 받는다). 테스트는 러너 → 서명 → 로컬 워커 프로세스 경로로 직접 호출(`tests/test_workspace_sandbox.py` 방식).
- **완료 조건:** 쓰기·편집 정상/거부, 원자성(쓰기 중 실패 주입 시 원본 유지), 허용 외 명령·`sh -c` 거부, 손자 프로세스까지 기한 후 종료(`sleep` 을 띄우는 자식으로 확인), 환경변수 누출 없음, off 모드 diff 반환과 기존 dry-run 키 유지, 병렬·반복 팀이 EXEC 툴을 가진 멤버를 거부(기존 검증이 막는지 테스트).

### T12. guardrail·code_guardrail·hookify 연결 (§7.4·§8)

- **`orchestra/modules/guardrail_adapter.py` `GuardrailFilter`**: 벤더 `guardrail.check(text, verifier=None)` 을 pre_request(요청 텍스트), pre_tool(`fs_write`·`fs_edit` 의 content/new, `shell_run` 의 argv 를 공백으로 이은 문자열), post_tool(툴 출력 문자열화)에 적용. 발견 시 pre 단계는 BLOCK, post_tool 은 MODIFY(해당 부분 무력화 표식). findings 는 규칙 이름만 metadata 로(원문 아님). LLM verifier 는 끔(설정으로만 켬, 이번 범위에서 켜지 않음).
- **`orchestra/filters/builtin/code_guardrail.py`**: `third_party/claude_plugins/plugins/security-guidance/hooks/patterns.py` 의 `SECURITY_PATTERNS` 를 **어댑터에서 import**(원본 수정 금지) + module-lib `guardrail.RULES` 합집합으로 `fs_write`·`fs_edit` 의 경로·내용을 검사. 일치 시 BLOCK, 이유 코드 `code_guardrail:<pattern_name>`. `[VERIFY]` 벤더 파일의 실제 상수 이름·구조.
- **hookify 연결:** `hookify_rules.load_rule` 은 있고 조직도 연결이 없다. 조직 `filters:` 에 `{name: hookify, params: {rules: [<저장소 기준 경로>, ...]}}` 를 쓰면 각 `.local.md` 를 FilterSpec 으로 바꿔 체인에 넣는다. 경로는 저장소 루트 아래만, 파일 수 ≤ 50. `warn` 은 ALLOW + 경고 메시지 주입(설계 §7.4).
- **조직도:** `claude_dev` 에 `guardrail`(pre_request·pre_tool·post_tool), `code_guardrail`(pre_tool), `hookify`(벤더 `examples/*.local.md` 중 bash·file 예시 1개씩)를 추가. **워커는 같은 조직도로 필터를 다시 만들므로** 워커 쪽에도 같은 필터가 걸리는지 테스트한다.
- **완료 조건:** 각 필터 단위 테스트, `injection_in_tool_output` 등 기존 시나리오 무변화, 위험 패턴 쓰기(`eval(` 등 벤더 패턴 1개)가 호스트와 워커 양쪽에서 BLOCK, `rm -rf` 류 hookify bash 예시가 `shell_run` 을 BLOCK.

### T13. 운영 기동 검사·기본 상한·doctor (§10.5·§10.6, C1)

- `scripts/nemoclaw_worker_sandbox.py`: `--box orchestra-code|orchestra-payments|orchestra-web` 를 받고, `--cpu`·`--memory` 를 주지 않으면 §2 C1 기본값을 쓴다. `--no-limits` 로 끈다. 실제 명령 실행 대신 **`--print` 가 기본**이고, 실행은 `--run` 을 줄 때만(대표가 직접 실행).
- `OrchestraService` 기동: `ORCHESTRA_SANDBOX` 가 `nemoclaw*` 이면 조직도가 쓰는 샌드박스마다 `runner.status()` 와 `drift_errors()` 를 확인하고, 하나라도 어긋나면 **기동 실패**(설계 §10.5). 이미 있으면 테스트만 추가하고, 없으면 구현한다. closed 모드에서 `orchestra-langsmith` 프리셋이 적용돼 있으면 실패.
- `python -m orchestra.sandbox.nemoclaw doctor`: 샌드박스 3개 각각의 존재·적용 프리셋·워커 응답·자원 상한(`[VERIFY]` `openshell sandbox get` 류에서 읽을 수 있으면)·추론 경로를 표로. 읽기 전용.
- **완료 조건:** FakeRunner 로 기동 실패 경우(샌드박스 없음, 프리셋 drift, closed+langsmith) 테스트. `--print` 출력 golden 테스트.

## 4. 묶음 C — 결제 샌드박스 (T14–T15, D8)

### T14. 승인 증명과 샌드박스 COMMIT

**목표:** capture 가 `orchestra-payments` 워커 안에서만, 호스트가 서명한 승인 증명이 있을 때만, 정확히 1회.

1. **증명 데이터** `orchestra/security/approval_proof.py`
   ```python
   class ApprovalProof(BaseModel):          # frozen, extra=forbid
       key: str                             # ApprovalRecord.key (64 hex) = 제공자 idempotency key
       tool: str
       args_sha256: str                     # 정규화 JSON(정렬 키, 구분자 고정)의 sha256
       amount: int | None
       expires_at: float                    # 발급 후 최대 300초
       sandbox: str                         # "orchestra-payments"
       key_id: str
       signature: str                       # HMAC-SHA256, 키 = derive(master, "approval:" + sandbox)
   ```
   파생 함수는 `capability.py` 의 파생과 **다른 도메인 문자열**(`orchestra-approval-key:v1\0`)을 쓴다. 능력 토큰 키로 승인 증명을 만들 수 없어야 한다.
2. **호스트** `tool_wrapper`: COMMIT 이고 라우팅 대상이 `orchestra-payments` 이면, 기존 `rt.approvals.claim(record)` 가 성공한 **뒤에** 증명을 만들어 `ExecRequest.approval_proof` 에 넣는다. 증명은 능력 토큰 서명 대상(요청 전체)에 포함된다. `hitl.request()` 앞에는 아무것도 추가하지 않는다(§7 의 1번).
3. **워커** `Worker._execute`: COMMIT 은 아래를 모두 만족할 때만 실행, 아니면 고정 오류 코드.
   - 이 워커의 샌드박스가 `orchestra-payments`, 증명 `sandbox` 일치 → 아니면 `worker_commit_authorization_unavailable`(기존 코드 유지)
   - 서명 검증 → `approval_proof_invalid`; `tool`·`args_sha256` 이 요청과 일치 → `approval_proof_mismatch`; 만료 → `approval_proof_expired`(워커 시계 기준, 허용 오차 5초)
   - 저널에 `key` 가 없으면 `claimed` 를 **fsync 후** 기록하고 제공자 호출. 결과를 저널에 기록. 같은 `key` 재요청은 저장된 결과 반환. `claimed` 만 있고 결과가 없으면(재시작) **제공자를 다시 부르지 않고** `worker_execution_indeterminate`.
   - pre_tool·post_tool 필터 재검사는 지금처럼.
4. **제공자** `domains/payment/`: 샌드박스 안에서 쓰는 `PaymentProvider` 프로토콜. 기본은 지금의 `MockPaymentProvider`(워커 저널 옆 SQLite 에 상태 보관, `idempotency_key` 로 중복 방지). `HttpPaymentProvider`(테스트 모드 PG, `PAYMENT_PROVIDER_HOST`·`PAYMENT_PROVIDER_KEY_FILE`)는 `-m integration` 에서만 실제 호출. 키가 설정된 실키 접두어(`PAYMENT_LIVE_KEY_PREFIXES`, 기본 `sk_live_,rk_live_`)로 시작하면 기동 거부. 키 원문은 로그·예외·트레이스에 남기지 않는다. `[VERIFY]` OpenShell 의 비밀값 주입 방식이 있으면 그것, 없으면 대표가 샌드박스 생성 시 키 파일을 넣는다(T15 `--print` 에 안내).
5. **영속 장부 규칙:** 지금 `persistent_payment_transport_not_transactional` 로 막는 조건에, "라우팅이 `orchestra-payments` 이고 증명이 붙음" 경우를 허용으로 추가한다. 다른 조합은 그대로 차단.

**완료 조건** (전부 로컬 워커 프로세스로, 오프라인)
- 승인 → capture 1회, 거절 → 워커 호출 0회.
- 위조 서명, 능력 키로 만든 증명, args 바꿔치기, 만료, 다른 샌드박스(`orchestra-code`)로 보낸 증명 → 각 코드로 거부, 제공자 호출 0회.
- 같은 증명 재전송 → 저장된 결과, 제공자 호출 1회 유지.
- 제공자 호출 직후 워커 강제 종료 주입 → 재시작 후 `worker_execution_indeterminate`, 제공자 호출 1회 유지.
- `test_approval_resume_runs_capture_exactly_once` 와 같은 흐름을 `--sandbox` 로컬 워커 경로로 하는 새 테스트.
- `payment_safety` 평가자 1점 유지, 기존 결제 시나리오 무변화.

### T15. `orchestra-payments` 샌드박스 정의와 점검 도구

- `nemoclaw/policy-payments.yaml`: 파일시스템·프로세스는 `policy-worker.yaml` 과 같은 수준, 네트워크는 생성된 `orchestra-payments-egress` 프리셋만. 추론 호스트·LangSmith·패키지 인덱스 없음.
- `policy.py` 교차 검사에 `orchestra-code`·`orchestra-payments`·`orchestra-web` 3개를 모두 넣는다(설계 §10.2 "egress 집합이 다른 실행자는 다른 샌드박스").
- `scripts/nemoclaw_payments_check.py`: 기존 `orchestra-payments` 에만 접속. 호스트가 **mock 제공자 모드로** 승인 증명을 발급해 워커에서 capture 1회 → 재전송이 같은 결과 → 증명 없는 COMMIT 거부 → 만료 증명 거부를 확인. 출력 `CHECK <이름> PASS|FAIL|UNKNOWN`, 마지막 `PAYMENTS=PASS|FAIL|INCOMPLETE`. 실결제·외부 네트워크 없음.
- `nemoclaw_isolation_check.py` 확장: `--box orchestra-payments` 에서 PG 호스트 외 거부, `--box orchestra-code` 에서 PG 호스트 거부.
- **완료 조건:** 오프라인 테스트(로컬 워커), preset drift 통과, REALITY §3.9 "실설치 미확인".

## 5. 묶음 D — 웹 툴 (T16, W1)

- **`web_fetch(url: str)`** `orchestra/catalog/web_tools.py`, `SideEffect.READ`, `sandbox="required"`, `sandbox_name="orchestra-web"`, `egress` 는 허용 호스트마다 `EgressRule(host, 443, rest, GET "/**")`.
  - `ORCHESTRA_WEB_ALLOW_HOSTS` 가 비어 있으면 툴을 등록하지 않는다(카탈로그 `unavailable`). 프리셋 `orchestra-web-egress` 는 이 값으로 생성, 비어 있으면 생성하지 않는다.
  - `https` 만. 사용자 정보·포트 지정·IP 리터럴·IDN 변환 후 허용 목록 밖 → `url_not_allowed`. 추론 호스트(`inference.local` 및 `NEMOCLAW_INFERENCE_BASE_URL` 호스트)·LangSmith 호스트는 허용 목록에 있어도 거부.
  - 리다이렉트 ≤ 3, 각 목적지도 같은 검사. 쿠키·인증 헤더 없음. 응답 2,000,000바이트·15초 상한, `text/*`·`application/json` 만. 반환 `{"url", "status", "content_type", "text", "truncated"}`(text ≤ 100,000자).
  - **예외를 삼키지 않는다:** 프록시 터널 403 은 기존 `proxy_refusal` 로 `egress_denied`, 그 밖은 고정 오류 코드(`fetch_timeout`·`fetch_failed`·`fetch_too_large`·`fetch_type`). 평문 HTTP 를 아예 쓰지 않으므로 "평문 HTTP 403 미감지" 공백이 없어진다.
  - post_tool 지시문 검사·guardrail(T12) 이 그대로 적용된다.
- `web_search`: 제공자가 없으므로 범위 밖(카탈로그 `unavailable`, §8).
- **grant:** feature-dev 에이전트의 `WebFetch` 를 `web_fetch` 로 매핑하되, 툴이 등록된 경우에만. 기본(목록 비어 있음)에서는 grant 변화 없음.
- `nemoclaw/policy-web.yaml`, `scripts/nemoclaw_worker_sandbox.py --box orchestra-web`, `nemoclaw_isolation_check.py --box orchestra-web`(허용 호스트만 통과, 나머지·PG·추론 거부).
- **완료 조건:** 로컬 HTTPS 수신 서버(자체 서명 + 테스트 전용 CA 주입)로 정상·리다이렉트·크기·형식·거부 테스트, 프록시 403 주입 → egress 격리 3회 발동(기존 `egress_guard`), 허용 목록 비었을 때 툴·프리셋 없음. `sandbox_egress_denied` 시나리오 무변화. REALITY §3.10 "실설치 미확인". 대표 B6 은 이 묶음 이후 가능.

## 6. 묶음 E — claude_dev 완성 (T17–T20)

### T17. 7단계 워크플로 `feature_dev_7phase` (L2)

- `TeamSpec.workflow: Optional[Literal["feature_dev_7phase"]] = None`. `workflow` 가 있으면 supervisor 대신 `orchestra/catalog/workflows.py` 의 빌더로 팀을 만든다. `workflow` 와 `parallel`·`loop`(T8) 는 함께 쓸 수 없다.
- 노드(순서 고정, 각 노드는 해당 에이전트 1회 호출):

| 단계 | 에이전트 | 툴 | 비고 |
|---|---|---|---|
| Discovery | 팀장(feature_lead 모델) | 없음 | 요청을 요구사항 목록으로 정리 |
| Exploration | `code_explorer` | 읽기 4종 | D2 기본값 |
| Clarify | – | – | 질문이 있으면 `hitl` interrupt(질문 목록), 재개 값은 답변 문자열. 질문이 없으면 통과. **이 노드는 interrupt 앞에 부작용이 없어야 한다** |
| Architecture | `feature_architect` | 없음 | |
| Implementation | `feature_implementer`(새 생성 에이전트) | `fs_read`·`fs_write`·`fs_edit`·`shell_run` | 샌드박스 off 면 diff 만 |
| Review | `feature_reviewer` | 없음 | Implementation↔Review 반복, T8 `parse_verdict`·`max_iterations=3` 재사용 |
| Summary | 팀장 | 없음 | 바뀐 파일 목록·검토 결과·stop_reason |

  - Implementation↔Review 반복에는 EXEC 툴이 있으므로 T8 의 "READ 만" 검증을 **워크플로 내부 반복에는 적용하지 않는다.** 대신 반복마다 `fs_write`·`fs_edit` 은 같은 입력이면 같은 결과(멱등)이고, `shell_run` 은 샌드박스 안 실행이라는 근거를 이탈 표에 적는다. 결제 등 COMMIT 툴을 가진 에이전트가 워크플로에 있으면 그래프를 만들지 않는다.
  - `feature_implementer` 프롬프트는 벤더 `feature-dev/commands/feature-dev.md` 의 Implementation 단계 지침 + 출력 규칙. `exec`·`source` 는 생성 에이전트로 표시.
- 조직도 `claude_dev`: 새 팀 `feature_dev_lead`(`workflow: feature_dev_7phase`, 멤버 `code_explorer`·`feature_architect`·`feature_implementer`·`feature_reviewer`)를 `engineering_director` 아래에 추가한다. T8 의 `feature_lead`(loop)와 `ralph_loop_cap` 은 **그대로 둔다.** 설계 §7.6 은 `feature_lead` 하나에 워크플로를 두지만, 반복만 하는 팀과 7단계 팀을 나눠 기존 시나리오를 깨지 않는다(이탈 기록). 같은 에이전트가 두 팀에 있어도 되는지 `[VERIFY]` 하고, 안 되면 워크플로 쪽에 별도 id(`feature-dev/code-architect@workflow` 등)로 선언한다. 기존 에이전트 grant 는 바꾸지 않는다.
- 시나리오 `feature_dev_flow.yaml`: 질문 1개 interrupt → 답변 재개 → 구현(fake 샌드박스에서 `fs_edit` 1회) → 검토 approve → 요약. `interrupts: 1`, `tools_in_order` 지정.
- **완료 조건:** 노드 순서, Clarify 재개 시 앞 노드 미재실행, off 모드 diff, fake 샌드박스 실행, 두 백엔드 동일성, golden.

### T18. `platform_lead`·`docs_steward`·skills

- 멤버: `plugin-dev/agent-creator`·`plugin-dev/plugin-validator`·`plugin-dev/skill-reviewer`·`hookify/conversation-analyzer`·`claude-md-management/docs_steward`(생성 에이전트). 이름은 다른 팀과 겹치지 않게 접두어 `platform_` 를 붙인다.
- 툴: plugin-dev 3명에게 `load_skill`·`load_skill_reference`(이미 있는 `catalog/skills.py`, READ). 나머지는 툴 없음. `docs_steward` 는 `AGENTS.md` 개선안을 **diff 텍스트로만** 출력(쓰기 툴 없음).
- `conversation-analyzer` 의 "LangSmith 트레이스를 읽어 규칙 후보 제안" 은 오프라인 범위에서 요청에 담긴 요약만 읽는다(실서버 조회는 범위 밖, §8).
- 시나리오 `platform_validate.yaml`: director → platform_lead → plugin-validator 가 `load_skill` 1회 → 결과 요약.
- **완료 조건:** 카탈로그 CLI `python -m orchestra.catalog list` 가 원본 에이전트 16개 + 생성 에이전트 매핑 상태를 표시(설계 §7.6), 시나리오 통과.

### T19. 2단 검증 리뷰 (`code-review` command)

- reducer `review_validate`: 1차 `review_aggregate` 결과의 각 이슈(최대 `MAX_ISSUES`)마다 validator 에이전트를 `Send` 로 팬아웃 → 각자 `{"valid": bool, "confidence": 0–100}` JSON → 유효하고 확신도 ≥ 80 인 것만 남김. 형식 오류는 무효(fail-closed).
- validator 는 툴 없음, 프롬프트는 벤더 `code-review/commands/code-review.md` 의 검증 단계. 병렬 팀 제약(READ 만) 그대로.
- `review_kept_ratio`(T4·T6) 는 최종 단계 개수로 보낸다.
- 시나리오 `pr_review_validated.yaml`(기존 `pr_review_parallel` 은 그대로).
- **완료 조건:** 팬아웃 수 = 이슈 수, 무효·형식 오류 제거, 시나리오·두 백엔드 통과.

### T20. 남은 소항목

| 항목 | 내용 | 완료 조건 |
|---|---|---|
| `todo_write` | READ. 요청(thread)별 런타임 메모리 `todos: list[{id, text, status}]`, 최대 50개, 각 200자. 체크포인트·영속화 안 함(§7 의 4번) | 단위 테스트, thread 간 섞이지 않음 |
| `lsp_diagnostics` | EXEC, `orchestra-code`. 내부적으로 T11 `shell_run` 실행기로 `pyright --outputjson <paths>` 실행, 결과를 `{file, line, severity, message}` 목록(최대 200)으로. `pyright` 가 없으면 카탈로그 `unavailable`. `jdtls` 는 항상 `unavailable` | 가짜 pyright 실행 파일로 테스트 |
| `output_style` 필터 | pre_model 에 "Insight" 블록 규칙을 시스템 프롬프트에 덧붙임. 기본 꺼짐, 조직 `filters:` 로만 켬 | 켜고 끔 테스트 |
| `exec: cli` | `AgentSpec.exec: Literal["ported", "cli"] = "ported"`. `cli` 면 기존 `cli_adapter.ClaudeCliAgent` 로 감쌈. `claude` 실행 파일이 없으면 카탈로그 `unavailable` 이고 그 에이전트를 쓰는 조직도는 로드 실패. `[VERIFY]` `--plugin-dir`·`--output-format json` | 가짜 `claude` 실행 파일로 테스트 |

## 7. 묶음 F — 인수 시험·문서 마감 (T21–T22)

### T21. 실설치 인수 시험 `scripts/nemoclaw_acceptance.py`

- **읽기 전용.** 정책 변경·샌드박스 생성/삭제·이미지 변경을 하지 않는다. 다른 nemoclaw 명령과 동시에 돌지 않도록 기존 `scripts/worker_lock.py` 잠금을 잡는다.
- 순서대로 실행하고 앞 단계가 `FAIL` 이어도 독립 단계는 계속한다:

| 단계 | 실행 | 건너뛰는 조건 |
|---|---|---|
| `lock` | `nemoclaw_lock_doctor.sh`(읽기 전용) | – |
| `doctor` | `python -m orchestra.sandbox.nemoclaw doctor` | – |
| `drift` | 3개 샌드박스 프리셋 drift | 샌드박스 없음 → `SKIP` |
| `isolation_code`·`isolation_payments`·`isolation_web` | `nemoclaw_isolation_check.py --dns --box …` | 샌드박스 없음 |
| `workspace` | `nemoclaw_workspace_check.py` | – |
| `deadline` | `nemoclaw_deadline_check.py` | – |
| `transfer` | push → pull → delete 왕복(T10, 임시 이름) | – |
| `exec_tools` | `fs_write`·`fs_edit`·`shell_run`(허용·거부·손자 프로세스 종료) | – |
| `payments` | `nemoclaw_payments_check.py` | `orchestra-payments` 없음 |
| `web` | 허용 호스트 1개 fetch + 미허용 거부 | `ORCHESTRA_WEB_ALLOW_HOSTS` 비어 있음 |
| `load` | `nemoclaw_load_check.py` | `--quick` 이면 짧게 |

- 출력: 단계마다 `STEP <이름> PASS|FAIL|INCOMPLETE|SKIP`, 마지막 `ACCEPTANCE=PASS|FAIL|INCOMPLETE`. `SKIP` 은 필수 단계(`lock`·`doctor`·`drift`·`isolation_code`·`workspace`·`deadline`·`transfer`·`exec_tools`)에 대해서는 `INCOMPLETE` 로 센다. 샌드박스 출력 원문·키·경로는 찍지 않는다. 결과를 `out/acceptance/<UTC 시각>.txt` 에 같은 형식으로 저장(`.gitignore` 확인).
- 대표가 붙여 줄 수 있게 마지막에 한 줄 요약을 출력한다.
- **완료 조건:** FakeRunner·로컬 워커로 모든 단계의 PASS/FAIL/INCOMPLETE/SKIP 분기 테스트.

### T22. 문서 마감

- `nemoclaw/README.md`(설계 §10.6 운영 절차): 샌드박스 3개 생성(`--print` 출력 인용), 프리셋 적용, 키 파일 준비, 인수 시험, 되돌리기(`openshell sandbox delete …`), 장애 대응(KNOWN_ISSUES 링크).
- README 두 언어 상태 표: 항목마다 ✅ offline / ✅ real install / ⬜ 미확인(이유). 시나리오 수 갱신.
- `DESIGN.md` 를 직접 고치지 않는다. 대신 `docs/DESIGN_DEVIATIONS.md` 를 새로 만들어 CODEX_HANDOFF §6 표 + 이 문서의 이탈 + §8 범위 밖을 한 곳에 모은다. `DESIGN.md` 첫머리에 이 파일 링크 한 줄만 추가.
- `HANDOFF_NEXT.md` 맨 위에 "완료 상태" 요약(남은 것은 대표 실행뿐), `NEMOCLAW_REALITY.md` §3.8–§3.10 정리, `NEMOCLAW_KNOWN_ISSUES` 두 언어에 새 점검 도구 반영.
- `CODEX_HANDOFF.md`·이 문서 첫머리에 "완료됨, 실설치 인수 시험 대기" 표시.

## 8. 범위 밖 — 구현하지 않고 이탈로 확정 (대표가 뒤집을 수 있음)

| 항목 | 설계 위치 | 이유 |
|---|---|---|
| 외부 판정 서비스 연결(D3) | 결정 계층 | 운영 서비스 없음. 로컬 결정 계층이 fail-closed |
| `nemoclaw-full` 단일 박스 | §10.2 [SHOULD] | 샌드박스 분리 원칙(§10.2)과 충돌, 우선순위 낮음 |
| `nb_read` | §7.3 | 기존 `test_tool_mapping.py` 가 `NotebookRead` 제외를 기대 |
| `web_search` | §7.3 | 검색 제공자 없음 |
| `shell_output`·`shell_kill` | §7.3 | 백그라운드 프로세스를 두지 않음(`shell_run` 은 동기) |
| `exec: sandbox_cli` | §7.6 | 샌드박스 이미지에 `claude` CLI·인증이 필요, 자격증명 경계 문제 |
| `pipeline_adapter`(module-lib orchestrator 재사용) | §8 | `Callable[[str,str],str]` 시그니처로는 툴 호출 불가. 자체 워크플로(T17)로 대체 |
| `render_playground`·playground 탭 확장 | §7.4·§9.4 [SHOULD] | 핵심 경로 아님 |
| `release_hold`(거절 시 hold 즉시 해제) | §12.3 | TTL 15분 자동 만료로 대체(기존 이탈) |
| `max_cost` 반복 상한 | §7.4 | 단계별 비용 측정 수단 없음, `budget` 필터로 대체 |
| 실결제(라이브 PG), Claude API 연결(C4) | – | 공개 저장소·개인 PC. 테스트 모드까지만 |
| `conversation-analyzer` 의 실 LangSmith 조회 | §7.4 | 실서버 확인(D6) 이후 별도 |

## 9. 대표(사용자) 몫 — 순서대로

Codex 묶음 A–F 가 merge 된 뒤 WSL2 에서, 다른 nemoclaw 작업이 없을 때.

| 순서 | 할 일 | 방법 | 결과물 |
|---|---|---|---|
| 1 | 정책 정리 승인(C3) | `nemoclaw my-assistant policy remove brew-balanced --dry-run` 확인 후 `--yes` | 승인 여부 |
| 2 | 샌드박스 3개 (재)생성(B2) | `python scripts/nemoclaw_worker_sandbox.py --box <각 이름> --print` 로 나온 명령을 확인하고 실행. 상한은 §2 C1 기본값 | 생성 성공 여부 |
| 3 | 키 파일 준비 | 호스트 마스터 키(기존). 결제 테스트 키는 선택(없으면 mock 으로 점검) | – |
| 4 | 인수 시험 | `python scripts/nemoclaw_acceptance.py` | 출력 전체를 붙여 준다 → 실패 원인을 고치는 PR |
| 5 | (선택) 웹 | `ORCHESTRA_WEB_ALLOW_HOSTS=<호스트>` 로 `orchestra-web` 생성 후 4 재실행(B6) | – |
| 6 | (선택) 실제 LangSmith(D6) | 키를 설정하고 `python -m orchestra.observability.showcase all` (offline 없이) | 출력 |
| 7 | (선택) garak 전체(D7) | `scripts/security_gate.py` 의 garak 경로 | 출력 |

4 가 `ACCEPTANCE=PASS` 이면 §0 의 6번이 참이 되고, Claude 가 문서 최종 표시(T22 의 "실설치 확인")를 갱신해 끝낸다.
