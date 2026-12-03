# Multi-Agent Orchestra — 계층형 슈퍼바이저 × LangSmith × NemoClaw

**한국어** · [English](README.md)

**총괄 → 팀장 → 실무자 에이전트 · 승인 기반 mock 결제 · NemoClaw 샌드박스**

[보안 통제 표](docs/SECURITY_CONTROLS.md) · [NemoClaw 흔한 문제](docs/NEMOCLAW_KNOWN_ISSUES.ko.md)

<!-- docs:start -->
## 문서 누적표

| 날짜 | 이름 | 기능 | 간단 설명 |
|---|---|---|---|
| 2026-12-03 | [001-le1-trend](docs/loop-eval/001-le1-trend.md) | loop-eval 작업 명세 1 | 실행 이력과 추이 화면. 계획, 실행 전 |
| 2026-12-03 | [002-le2-import-runs](docs/loop-eval/002-le2-import-runs.md) | loop-eval 작업 명세 2 | 내보낸 LangSmith run 읽기. 계획, 실행 전 |
| 2026-12-03 | [003-le3-judge](docs/loop-eval/003-le3-judge.md) | loop-eval 작업 명세 3 | 주입식 판정자. 계획, 실행 전 |
| 2026-12-03 | [004-le4-loop2](docs/loop-eval/004-le4-loop2.md) | loop-eval 작업 명세 4 | Loop 2차 시작용 사례 뼈대. 계획, 실행 전 |
| 2026-12-03 | [loop-eval 화면 예시](docs/loop-eval/loop-eval-dashboard.png) | 화면 예시 | 합성 사례로 만든 운영 첫 화면. `loop_eval` 코드는 아직 이 저장소에 없음 |
<!-- docs:end -->

## NemoClaw 샌드박스 — 격리 점검 12 / 12

실설치 · WSL2 · NemoClaw v0.0.145 · OpenShell 0.0.116 · 2026-11-27 · [점검 스크립트](scripts/nemoclaw_isolation_check.py)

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

| 영역 | 상태 |
|---|---|
| 계층 구조, 5단계 필터, 승인, mock 결제, 시나리오 11개 | ✅ 오프라인 |
| LangSmith 24개 기능 | ✅ 오프라인 · ⬜ 실제 서버 |
| NemoClaw egress 정책 생성 | ✅ 오프라인 |
| NemoClaw 워커: 읽기 전용 툴, 시간 초과 응답, 격리 | ✅ 실설치 |
| 툴 시간 제한, 외부 중지 파일 | ✅ 오프라인 |
| 실제 LLM | ⬜ |
| egress 격리, 플러그인 도입 게이트, 차단 사유 코드 트레이스 | ✅ 오프라인 |
| 샌드박스 CPU·메모리 상한, 부하, 재시작, DNS·이웃 점검 | ✅ 오프라인 · ⬜ 실설치 |
| 샌드박스에 파일 올리기 | ⬜ |
| 쓰기·셸 툴, Claude 툴 어댑터, 추가 시나리오 | ⬜ |
