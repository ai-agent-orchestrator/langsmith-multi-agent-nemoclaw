files: loop_eval/init.py, loop_eval/__main__.py, tests/test_init.py, README.md
forbid: .github, pyproject.toml
effort: medium
coder: codex
purpose: feature
after: 003-le3-judge

# Loop 2차 시작용 사례 뼈대

`python -m loop_eval init --out cases.jsonl` 이 정상·실패·차단 사례 뼈대를 각 1개 만든다. 이미 파일이 있으면 덮어쓰지 않고 종료 2. 뼈대는 사람이 inputs 를 채우기 전에는 평가에서 설정 오류가 난다.
완료: 생성, 덮어쓰기 거부, 미작성 거부 시험. 기존 평가 호출 방식은 그대로 동작한다.

## 공통 규칙
- 시험: `python -m pytest -q`. 기존 시험은 고치거나 약하게 만들지 않는다.
- 코어에 새 필수 의존성을 넣지 않는다. 시험은 합성 데이터와 가짜 함수만 쓰고 외부 호출을 하지 않는다.
- 값이 없거나 알 수 없으면 통과가 아니라 실패로 판정한다.
- 정상 · 실패 · 차단 사례의 시험을 각각 넣고 README 를 같이 고친다.
