# Multi-Agent Orchestra — 계층형 슈퍼바이저 × LangSmith × NemoClaw

**한국어** · [English](../../README.md)

**총괄 → 팀장 → 실무자 에이전트 · 승인 기반 mock 결제 · NemoClaw 샌드박스**

[보안 통제 표](../SECURITY_CONTROLS.md) · [NemoClaw 흔한 문제](../NEMOCLAW_KNOWN_ISSUES.ko.md)

<!-- docs:start -->
## 문서 누적표

| 날짜 | 이름 | 기능 | 간단 설명 |
|---|---|---|---|
| 2026-12-03 | [001-le1-trend](../loop-eval/001-le1-trend.md) | loop-eval 작업 명세 1 | 실행 이력과 추이 화면. 계획, 실행 전 |
| 2026-12-03 | [002-le2-import-runs](../loop-eval/002-le2-import-runs.md) | loop-eval 작업 명세 2 | 내보낸 LangSmith run 읽기. 계획, 실행 전 |
| 2026-12-03 | [003-le3-judge](../loop-eval/003-le3-judge.md) | loop-eval 작업 명세 3 | 주입식 판정자. 계획, 실행 전 |
| 2026-12-03 | [004-le4-loop2](../loop-eval/004-le4-loop2.md) | loop-eval 작업 명세 4 | Loop 2차 시작용 사례 뼈대. 계획, 실행 전 |
| 2026-12-03 | [loop-eval 화면 예시](../loop-eval/loop-eval-dashboard.png) | 화면 예시 | 합성 사례로 만든 운영 첫 화면. `loop_eval` 코드는 아직 이 저장소에 없음 |
<!-- docs:end -->

## NemoClaw 샌드박스 — 격리 점검 12 / 12

실설치 · WSL2 · NemoClaw v0.0.145 · OpenShell 0.0.116 · 2026-11-27 · [점검 스크립트](https://github.com/ai-agent-orchestrator/ai-security-architecture/blob/main/nemoclaw-runtime/scripts/nemoclaw_isolation_check.py)

| # | 샌드박스 안에서 시도 | 막는 것 | 결과 |
|---|---|---|---|
| 1 | 인터넷에 직접 TCP 연결 | 네트워크 네임스페이스 | 시간 초과 |
| 2 | 목록에 없는 호스트로 HTTPS 터널 | 프록시 정책 | `403` |
| 3 | 목록에 없는 호스트로 평문 HTTP | 프록시 정책 | `403` |
| 4 | `/tmp` 쓰기 (대조군, 성공해야 함) | 허용 | 성공 |
| 5 | `/var/tmp` 쓰기 | Landlock | `EACCES` |
| 6 | `/dev/shm` 쓰기 | Landlock | `EACCES` |
| 7 | 워커 코드 변경 | 파일 권한 | `EACCES` |
| 8 | 정책 밖 파일 읽기 | Landlock | `EACCES` |
| 9 | root 로 실행 | 샌드박스 사용자 | uid `10001` |
| 10 | Linux capability 보유 | 부여 없음 | `0` |
| 11 | setuid 로 권한 상승 | `no_new_privs` | 켜짐 |
| 12 | 메모리에서 코드 실행 (`memfd_create`) | seccomp | `EPERM` |
| ⚠️ | `inference.local` 로 모델 호출 | **라우트가 비어 있을 뿐**: 설정하면 열림 | `503` |

## 상태

T6–T22 코드 PR을 병합했고 **2026-12-04 세 박스 실설치 인수시험 quick·기본 전체 모두 14/14 PASS**다. 실패·미완료·건너뜀 0. [실설치 수정 PR #43](https://github.com/ai-agent-orchestrator/langsmith-multi-agent-nemoclaw/pull/43).
결정적 시나리오는 **15개**이며 공용 그래프·두 에이전트 백엔드로 검사한다.
[운영 절차: 미리보기·프리셋·키·인수시험·되돌리기](../../nemoclaw/README.md).

| 영역 | 오프라인 | 실설치 / 남은 확인 |
|---|---|---|
| 계층 구조, 5단계 필터, 승인 바인딩, mock 결제, 시나리오 15개 | ✅ 오프라인 | ⬜ 실제 모델 호출 없음 |
| 기존 code 워커: 왕복, fs_list/경로 거부, 시간 초과 응답, 격리 12종 | ✅ 오프라인 | ✅ 2026-12-04 최신 이미지·핸드셰이크·경로/기한·격리 확인 |
| 파일 전송, 원자적 쓰기·편집, 제한 셸, guardrail/hookify, 기동 drift | ✅ 오프라인 | ✅ 전송·쓰기·편집·셸·drift 실측; guardrail 패턴은 오프라인 확인 |
| 결제 승인 증명, mock 장부·중복 방지·미승인/만료 거부 | ✅ 오프라인 | ✅ 서명 승인·mock capture 1회·중복/미승인/만료 거부; 실결제 없음 |
| 별도 HTTPS 웹 워커, 리다이렉트/TLS/응답 상한, egress 거부 격리 | ✅ 오프라인 | ✅ 허용 HTTPS 읽기·목록 밖 URL/PG 거부·격리 실측; 리다이렉트/상한 경계는 오프라인 확인 |
| 7단계 개발 워크플로, platform 스킬 READ, 2단 검증 리뷰 | ✅ 오프라인 | ⬜ 실제 LLM 호출 없음 |
| 일시 TODO, 선택형 LSP/CLI, 기본 off 출력 스타일 | ✅ 가짜 실행 파일로 검증 | ⬜ 최신 워커·모델 연동 |
| LangSmith 24개 기능, 마스킹·차단 사유 코드 트레이스 | ✅ 오프라인 | ⬜ 실제 서버 |
| 기본 CPU·메모리 상한, 부하·재시작·DNS·이웃 점검 | ✅ 오프라인 | ✅ 컨테이너 상한 설정·부하/복구·DNS; CPU 초과/OOM·이웃 지정은 별도 |
| 잠금 기반 인수시험: 전송·EXEC·mock 결제·웹·정리·고정 보고서 | ✅ 오프라인 | ✅ quick·기본 전체 각각 14/14 PASS, private 보고서·fixture 정리 확인 |

인수시험은 기존 샌드박스의 자기 소유 synthetic fixture와 private 보고서만 기록한다.
정책·인프라는 바꾸지 않는다. 선행 조건·대조군이 없거나 필수 단계가 SKIP이면 INCOMPLETE다.
위 12개 행은 2026-11-27 과거 실측을 보존한 표다. 최신 세 박스의 근거는 2026-12-04 통합 인수시험이다.
실제 모델·라이브 결제·외부 판정 서비스 연결은 이번 개발 범위 밖이다.
