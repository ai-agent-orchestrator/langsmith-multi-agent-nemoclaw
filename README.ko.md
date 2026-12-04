# LangSmith 평가·보안 최종 구현 기록

**한국어** · [English](README.md)

보안 실행 코드는 [ai-security-architecture/nemoclaw-runtime](https://github.com/ai-agent-orchestrator/ai-security-architecture/tree/main/nemoclaw-runtime)으로 통합했습니다. 공개 main에는 문서를 보존하고, 평가 전용 코드는 [langsmith-evaluation 브랜치](https://github.com/ai-agent-orchestrator/langsmith-multi-agent-nemoclaw/tree/langsmith-evaluation)에 모았습니다.

- [LangSmith 평가 — 구현 기능·실행 방법·검증 정리](docs/LANGSMITH_EVALUATION.md)
- [최종 구현 기록 — 설계안 제외](docs/IMPLEMENTED_FINAL_2026-12-04.md)
- [기존 37개 보안 통제 표](docs/SECURITY_CONTROLS.md)
- [51개 원본 브랜치 보관·정리 목록](docs/BRANCH_ARCHIVE_2026-12-04.md)
- [이전 한국어 런타임 README](docs/archive/RUNTIME_README.ko.md)
- [운영 절차](nemoclaw/README.md)

기존 447개 파일은 내용·Git blob·실행 모드 그대로 이전했고, 51개 원격 branch head는 private Git bundle에서 복원·SHA 검증했습니다. 원본 시험 1149 passed / 4 deselected와 실제 3개 박스 quick·기본 전체 14/14 PASS 기록을 보존했습니다. 원본 브랜치는 승인 후 정리해 `main`과 `langsmith-evaluation` 두 개만 유지합니다. 과거 이력은 비공개 복구 묶음에 보관했습니다.
