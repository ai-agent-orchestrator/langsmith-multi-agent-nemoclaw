files: loop_eval/report.py, loop_eval/__main__.py, tests/test_trend.py, README.md
forbid: .github, pyproject.toml
effort: medium
coder: codex
purpose: feature

# 실행 이력과 추이

`--history 파일.jsonl` 을 주면 실행마다 판정·지표 한 줄을 덧붙이고 dashboard.html 에 최근 20회 추이 표를 보여 준다. 깨진 이력 줄은 건너뛰고 개수를 표시한다. 사용자 입력 원문은 이력에 남기지 않는다.
완료: 두 번 실행하면 이력 2줄, 깨진 줄이 있어도 보고서가 만들어진다.

## 공통 규칙
- 시험: `python -m pytest -q`. 기존 시험은 고치거나 약하게 만들지 않는다.
- 코어에 새 필수 의존성을 넣지 않는다. 시험은 합성 데이터와 가짜 함수만 쓰고 외부 호출을 하지 않는다.
- 값이 없거나 알 수 없으면 통과가 아니라 실패로 판정한다.
- 정상 · 실패 · 차단 사례의 시험을 각각 넣고 README 를 같이 고친다.
