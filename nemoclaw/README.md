# NemoClaw 워커 운영 절차

> 실행 코드 위치가 [비공개 통합 저장소](https://github.com/ai-agent-orchestrator/ai-security-architecture/tree/main/nemoclaw-runtime)로 이동했다. 아래 명령은 그 저장소의 nemoclaw-runtime 디렉터리에서 실행한다.

[한국어 상태](../README.ko.md) · [English status](../README.md) · [장애 대응](../docs/NEMOCLAW_KNOWN_ISSUES.ko.md)

T6–T22 코드 PR 병합 후 **2026-12-04 실제 세 박스에서 quick·기본 전체 인수시험 모두 14/14 PASS**를 확인했다.
기본 부하는 요청 100회·호출자 8·워커 4이며 실패·미완료·건너뜀은 0이다. 아래는 검토 후 실행한 운영 절차다.
이미지는 스테이징 umask와 무관하게 코드 파일 0644·하위 디렉터리 0755로 만들고, private 호스트 context는 유지한다.
Python을 venv에 복사해 기존 binary 정책과 실제 /proc/self/exe 경로를 일치시킨다. 정책 범위·TLS 검증은 유지한다.
기존 박스·시험 상태·mock 장부를 로컬 private 백업에 보존했다. 복원 뒤 UID/GID와 key mode를 확인한다.
설계·인수인계·전체 이탈 원문은 비공개 문서 저장소에서 관리한다.

## 1. 실행 전 준비

Linux/WSL2, Python 3.11 이상에서 코드 PR을 검수·병합한 checkout을 사용한다. Docker·게이트웨이를 준비하고,
다른 터미널의 nemoclaw connect/launch 및 점검 작업을 종료한다. 현재 설치본의 --help로 CLI 문법을 확인한다.
이번 실측은 NemoClaw v0.0.145 / OpenShell 0.0.116 / Docker 29.9.3 / 워커 Python 3.11.18(2026-12-04)이다.

```bash
cd ~/ai-security-architecture-codex/nemoclaw-runtime
. .venv/bin/activate
export PYTHONDONTWRITEBYTECODE=1
export ORCHESTRA_SECURITY_MODE=closed
export ORCHESTRA_SANDBOX=nemoclaw
export NEMOCLAW_TRANSPORT=ssh_stream
export NEMOCLAW_EXEC_VERIFIED=1
export NEMOCLAW_DISABLE_TELEMETRY=1
export LANGSMITH_TRACING=false
export ORCHESTRA_CAPABILITY_KEY_FILE="$HOME/.config/orchestra/capability.key"
export PAYMENT_PROVIDER=mock
```

`NEMOCLAW_EXEC_VERIFIED=1`은 SSH 경로를 검토·확인한 뒤 설정하는 값이다. 이 값 자체가 격리 검증 결과는 아니다.
호스트 마스터 키는 최소 32바이트·다른 사용자에게 읽히지 않는 파일이어야 한다. 키를 출력하거나 이미지에 넣지 않는다.
생성 스크립트의 `--run`은 키가 없으면 소유자 전용 파일을 만들며, 박스별 capability 파생 키만 SSH 표준입력으로 전달한다.
결제 박스에는 별도 approval 파생 키도 설치한다. code/web에 결제 approval 키를 전달하지 않는다.

호스트 마스터 키를 바꾸면 해당 파생 키의 재설치가 필요하다. 기존 승인·결제 장부를 임의 삭제해 재시도하지 않는다.

## 2. 박스 3개 — 먼저 미리보기

```bash
python scripts/nemoclaw_worker_sandbox.py --box orchestra-code --org claude_dev_full --print
python scripts/nemoclaw_worker_sandbox.py --box orchestra-payments --print
python scripts/nemoclaw_worker_sandbox.py --box orchestra-web --print
```

베이스를 생략한 `--print`의 고정 계획은 다음과 같다.

```text
PLAN box=orchestra-code policy=nemoclaw/policy-worker.yaml
LIMITS cpu=2 memory=4Gi
ORG name=claude_dev_full
PLAN box=orchestra-payments policy=nemoclaw/policy-payments.yaml
LIMITS cpu=0.5 memory=512Mi
PLAN box=orchestra-web policy=nemoclaw/policy-web.yaml
LIMITS cpu=0.5 memory=512Mi
```

각 실행에는 추가로 DRY RUN 안내가 나온다. 전체 staged 명령을 보려면 검토한 digest-pinned 베이스를 지정한다.
`--python-base` 값은 운영자가 준비한 이미지이며, 베이스를 내려받거나 빌드한 것으로 가정하지 않는다.

```bash
export WORKER_BASE_IMAGE='python:3.11-slim@sha256:<reviewed-digest>'
export PAYMENT_PROVIDER_HOST='<reviewed-test-provider-host>'
export ORCHESTRA_WEB_ALLOW_HOSTS='<approved-documentation-host>'
python scripts/nemoclaw_worker_sandbox.py --box orchestra-code --org claude_dev_full --python-base "$WORKER_BASE_IMAGE" --print
python scripts/nemoclaw_worker_sandbox.py --box orchestra-payments --python-base "$WORKER_BASE_IMAGE" --print
python scripts/nemoclaw_worker_sandbox.py --box orchestra-web --python-base "$WORKER_BASE_IMAGE" --print
```

꺾쇠 값은 실제 검토값으로 채운다. code 기본 조직은 호환성을 위해 여전히 `claude_dev`다.
새 EXEC·워크플로 grant와 통합 인수시험에는 `--org claude_dev_full`을 명시한다. 조직 옵션은 code 박스에만 적용된다.
web은 허용 호스트 목록이 비면 도구가 없으며, 웹 이미지의 staging도 거부한다.
결제 테스트 호스트는 mock에서도 정책 선언·drift 비교에 필요하다. 실제 키는 mock 점검에 필요하지 않다.
호스트 이름은 이미지 프로필에 반영되지만 결제 API 키·호스트 마스터 키는 이미지에 복사하지 않는다.

미리보기의 생성 명령 형태는 다음과 같다(실제 임시 경로는 출력값 사용).

```text
openshell sandbox create --name orchestra-code --from <staged-context> --policy <policy-worker.yaml> --cpu 2 --memory 4Gi --no-auto-providers --no-tty --detach -- sleep infinity
```

검토가 끝나면 위 Python 명령의 `--print`를 `--run`으로 바꿔 생성·파생 키 설치·워커 점검을 실행한다.
기존 박스를 자동 교체하지 않는다. 재생성이 필요하면 영향과 보존할 장부를 먼저 확인한다.
`--no-limits`는 CPU·메모리 제한을 생략한다. 실제 컨테이너의 code 2 CPU/4Gi·payments/web 0.5 CPU/512Mi 설정을 확인했다. CPU 포화·OOM 강제 시험은 하지 않았다.

## 3. 프리셋 생성·검토·적용

```bash
python scripts/gen_nemoclaw_presets.py --domains claude_dev_full,payment,web --security-mode closed --strict
```

code에는 네트워크 선언이 없고, payments와 web은 각 ToolSpec의 호스트·L7 규칙으로 생성된다.
같은 host:port를 서로 다른 박스에 열 수 없고, 추론 호스트를 egress에 넣을 수 없다.
closed에서는 LangSmith 프리셋을 생성하지 않는다. 기본 `--domains travel,payment`의 저장된 프리셋과
운영용 환경 설정으로 생성한 파일은 구분해 검토한다.

승인된 프리셋 파일만 기존 allowlist 형식으로 미리보기한 뒤 적용한다.

```text
nemoclaw orchestra-payments policy add --from-file nemoclaw/presets/orchestra-payments-egress.yaml --dry-run
nemoclaw orchestra-web policy add --from-file nemoclaw/presets/orchestra-web-egress.yaml --dry-run
```

승인 후 해당 명령의 `--dry-run`을 `--yes`로 바꾼다. 적용 뒤 `openshell policy get --base <box>`와
통합 인수시험으로 실제 규칙을 대조한다. `openshell policy set`은 전체 교체이므로 사용하지 않는다.
기존 brew-balanced 등 광범위 프리셋 정리도 별도 검토·승인 대상이다. 인수시험이 이를 자동 제거하지 않는다.

## 4. 통합 인수시험

```bash
python scripts/nemoclaw_acceptance.py --quick
python scripts/nemoclaw_acceptance.py
```

`--quick`은 load 샘플만 3회·호출자 1·워커 1로 줄이며 필수 검사를 건너뛰지 않는다.
외부 네트워크 대조군이 필요하면 `--control-web-host <public-control-host>`를 지정한다.
이 호스트는 박스 허용 목록 밖이고 호스트 PC에서 443·80에 닿아야 한다. PG 호스트·공개 DNS 대조군에
호스트에서도 닿지 않으면 격리 성공으로 간주하지 않는다. 추론 검사는 모델 목록만 확인하며 생성 프롬프트를 보내지 않는다.

| 단계 | 확인 |
|---|---|
| lock | 실제 CLI 공용 flock·기존 probe lock, native 잠금·진행 중 명령 검사 |
| doctor | 3개 박스의 정책·워커 핸드셰이크. 박스별 선언을 합쳐 확인 |
| drift | 3개 박스 정책을 다시 읽어 기대 프리셋과 비교 |
| isolation_code/payments/web | DNS·직접 TCP·프록시·파일시스템·추론 경로, web의 허용 응답·PG 거부 |
| workspace/deadline | 기존 읽기 제한·시간 제한 점검기 |
| transfer | 임의 이름·소유권 토큰으로 synthetic 파일 push → 서명 워커 읽기/쓰기 → 변경분 pull → delete |
| exec_tools | 임시 폴더 안 쓰기·편집·멱등 재실행, 셸 허용/거부, 시간 초과 뒤 손자 프로세스 없음 |
| payments | mock fixture 승인·중복·미승인·만료·실제 장부 capture 증가 1회 |
| web | 명시한 HTTPS 호스트 읽기와 허용 밖 URL의 연결 전 거부 |
| load | 기존 지연·워커 수·연결 손실·정리 점검 |
| cleanup | 이 실행이 연 transport 정리 확인 |

출력은 고정된 `STEP name PASS|FAIL|INCOMPLETE|SKIP`, `ACCEPTANCE=PASS|FAIL|INCOMPLETE`와 집계 1줄이다.
원문 stdout·키·파일 내용·경로를 출력하지 않는다. 종료 코드는 0/1/2이고, `out/acceptance/<UTC>.txt`에
같은 안전한 결과를 소유자 전용 파일로 저장한다. 저장에 실패하면 PASS를 출력하지 않는다.

필수는 lock·doctor·drift·isolation_code·workspace·deadline·transfer·exec_tools와 추가 cleanup이다.
필수 SKIP도 INCOMPLETE다. optional의 명시적 미존재는 SKIP이지만, 단순 연결/정책 조회 실패는 INCOMPLETE다.
doctor·drift가 3개 박스를 확인하므로 박스 준비가 덜 됐으면 optional web이 꺼져 있어도 최종 PASS가 보장되지 않는다.
FAIL 이후 독립 단계는 계속한다. 잠금 실패는 모든 live 단계의 선행 조건 실패이므로 이후 호출을 하지 않는다.

일부 mock 테스트가 통과해도 실제 설치 결과로 기록하지 않는다. 과거 확인한 단일 code 박스 결과와
현재 세 박스의 통합 인수시험도 구분한다. doctor의 resources=unavailable·inference=not_probed는 별도 미확인이다.

## 5. 복구·되돌리기

- 잠금: `bash scripts/nemoclaw_lock_doctor.sh`로 읽기 전용 확인. 인수시험은 native 잠금을 회수하거나 다른 프로세스를 종료하지 않는다.
- FAIL: 정책 drift·서명/조직/grant·허용 호스트를 검토하고 다시 실행한다. 허용 정책을 자동으로 넓히지 않는다.
- INCOMPLETE: CLI/SSH/키·모듈 설치·대조군 접근·정리 여부를 확인한다. 상태만으로 격리 성공을 추정하지 않는다.
- 전송 정리 미확인: `out/acceptance/.receipts/`의 소유권 receipt를 남긴다. 로컬 파일명에서 확인한 폴더만 T10 `--delete`로 재시도한다. receipt나 결제 journal을 먼저 지우지 않는다.
- `worker_execution_indeterminate`: 이미 실행됐을 수 있다. 새 키로 무조건 재결제하지 말고 mock/테스트 장부를 대조한다.
- 백업은 기존 /sandbox의 workspace·상태/장부를 private archive로 보존하고 hash를 확인한다. Docker 29.9.3 stdin cp -a 복원에서 UID/GID가 root로 바뀌는 현상을 확인했다. 검토한 대상 컨테이너의 /sandbox만 원래 sandbox UID/GID 10001:10001로, 링크를 따라가지 않고 복구한다. key 파일 0400 등 기존 mode는 유지한다. 읽기/핸드셰이크 확인 전 운영을 재개하지 않는다.
- 박스 되돌리기는 운영자가 보존할 상태를 확인한 뒤 해당 이름만 삭제한다.

```text
openshell sandbox delete orchestra-code
openshell sandbox delete orchestra-payments
openshell sandbox delete orchestra-web
```

[한국어 장애 문서](../docs/NEMOCLAW_KNOWN_ISSUES.ko.md) · [English troubleshooting](../docs/NEMOCLAW_KNOWN_ISSUES.md)

## English operator summary

The roadmap code PRs are merged. On 2026-12-04, quick and default real-install acceptance both passed all 14 phases across the three boxes (zero failures, incomplete phases or skips).
Use `--org claude_dev_full` when staging the code image, keep the approved payment policy host and web allow-list aligned
with the worker profiles, review every generated command and preset, and apply infrastructure changes separately.
`nemoclaw_acceptance.py` never provisions sandboxes or changes policies. It uses only synthetic token-owned fixtures,
mock payments, fixed diagnostic commands and signed worker requests. Reports contain fixed statuses only.
Do not treat SKIP/INCOMPLETE, old single-box measurements, or local fake-worker tests as real-install acceptance.
