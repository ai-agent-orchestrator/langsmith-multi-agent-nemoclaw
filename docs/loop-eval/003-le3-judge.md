files: loop_eval/core.py, loop_eval/judge.py, tests/test_judge.py, README.md
forbid: .github, pyproject.toml
effort: medium
coder: codex
purpose: feature
after: 002-le2-import-runs

# 주입식 판정자

사례의 expect.judge(채점 기준 문장)를 주입한 판정 함수로 채점한다. 기본 판정 함수는 없다. 판정 함수가 없거나 예외·잘못된 반환이면 해당 검사는 실패다. 판정 함수에는 mask 를 거친 값만 넘긴다.
완료: 가짜 판정 함수로 통과·실패·예외·미주입 시험.

## 공통 규칙
- 시험: `python -m pytest -q`. 기존 시험은 고치거나 약하게 만들지 않는다.
- 코어에 새 필수 의존성을 넣지 않는다. 시험은 합성 데이터와 가짜 함수만 쓰고 외부 호출을 하지 않는다.
- 값이 없거나 알 수 없으면 통과가 아니라 실패로 판정한다.
- 정상 · 실패 · 차단 사례의 시험을 각각 넣고 README 를 같이 고친다.
